import csv
from datetime import timedelta
from io import StringIO

import pytest
from ledger import business_date_at

from tests.test_auth import NOW, issued
from tests.test_corrections import revise
from tests.test_ledger import call, customer, posting

pytest_plugins = ["tests.test_ledger"]

DAILY = "/reports/daily"
OUTSTANDING = "/reports/outstanding"
EXPORT = "/exports/entries.csv"


def csv_query(first=None, last=None):
    today = business_date_at(NOW)
    return {"date_from": (first or today).isoformat(), "date_to": (last or today).isoformat()}


@pytest.mark.contract
def test_daily_separates_cash_zero_and_missing_and_excludes_collections_from_sales(ledger_app):
    app, (token, other), _ = ledger_app
    customer_id = customer(app, token, 600)["id"]
    assert posting(app, token, "credit_sale", 250, customer_id=customer_id).status_code == 201
    assert posting(app, token, "collection", 100, customer_id=customer_id).status_code == 201
    assert posting(app, token, "expense", 80, category="transport").status_code == 201
    assert posting(app, other, "cash_sales", 999).status_code == 201

    missing = call(app, token, DAILY).json()
    assert missing["date"] == business_date_at(NOW).isoformat()
    assert missing["mode"] == "legacy"
    assert missing["counts_by_kind"]["cash_sales"] == 0
    assert missing["recorded_cash_sales_paisa"] is None and missing["recorded_sales_paisa"] is None
    assert missing["totals_by_kind_paisa"]["credit_sale"] == 250

    cash = posting(app, token, "cash_sales", 0).json()["entry"]["id"]
    zero = call(app, token, DAILY).json()
    assert zero["counts_by_kind"]["cash_sales"] == 1
    assert zero["recorded_cash_sales_paisa"] == 0 and zero["recorded_sales_paisa"] == 250
    assert zero["totals_by_kind_paisa"]["collection"] == 100
    assert zero["totals_by_kind_paisa"]["expense"] == 80
    assert zero["totals_by_kind_paisa"]["opening"] == 600
    assert revise(app, token, cash, amount=300).status_code == 201
    assert call(app, token, DAILY).json()["recorded_sales_paisa"] == 550
    assert call(app, token, DAILY).json()["later_revision_count"] == 0
    assert revise(app, token, cash, action="void", version=2).status_code == 201
    assert call(app, token, DAILY).json()["recorded_cash_sales_paisa"] is None
    assert call(app, other, DAILY).json()["recorded_sales_paisa"] == 999


@pytest.mark.integration
def test_day_coverage_versions_distinguish_closed_unknown_and_confirmed_zero(ledger_app):
    app, (token, other), _ = ledger_app
    today = business_date_at(NOW)
    day = (today - timedelta(days=1)).isoformat()
    path = f"/shop/day-coverage/{day}"
    query = {"date": day}
    closed = {"open_status": "closed", "recording_status": "not_applicable", "expected_version": 0}
    complete = {"open_status": "open", "recording_status": "complete", "expected_version": 1}
    assert call(app, None, path, "PUT", json=closed).status_code == 401
    assert (
        call(app, token, f"/shop/day-coverage/{today.isoformat()}", "PUT", json=closed).json()[
            "error"
        ]["code"]
        == "DAY_NOT_ENDED"
    )
    assert call(app, token, f"{path}T00:00:00", "PUT", json=closed).status_code == 422
    assert (
        call(app, token, path, "PUT", json={**closed, "recording_status": "complete"}).status_code
        == 422
    )
    initial = call(app, token, DAILY, params=query).json()
    assert initial["coverage"]["version"] == 0 and initial["recorded_sales_paisa"] is None
    saved = call(app, token, path, "PUT", json=closed)
    assert saved.status_code == 200, saved.text
    assert saved.json()["version"] == 1 and saved.json()["confirmed_at"]
    report = call(app, token, DAILY, params=query).json()
    assert report["coverage"]["open_status"] == "closed" and report["recorded_sales_paisa"] is None
    assert call(app, token, path, "PUT", json=closed).status_code == 409
    assert call(app, other, path, "PUT", json=complete).status_code == 409
    assert call(app, other, DAILY, params=query).json()["coverage"]["version"] == 0
    assert call(app, token, path, "PUT", json=complete).json()["version"] == 2
    report = call(app, token, DAILY, params=query).json()
    assert report["recorded_sales_paisa"] == 0 and report["recorded_cash_sales_paisa"] is None
    assert sum(report["counts_by_kind"].values()) == 0
    assert (
        call(
            app,
            token,
            path,
            "PUT",
            json={**complete, "recording_status": "incomplete", "expected_version": 2},
        ).status_code
        == 200
    )
    report = call(app, token, DAILY, params=query).json()
    assert report["recorded_sales_paisa"] is None and report["coverage"]["version"] == 3


@pytest.mark.integration
def test_daily_counts_later_revisions_for_original_dhaka_day(ledger_app, migrated_engine, owners):
    app, (token, _), clock = ledger_app
    cash = posting(app, token, "cash_sales", 200).json()["entry"]["id"]
    expense = posting(app, token, "expense", 100, category="rent").json()["entry"]["id"]
    clock[0] += 24 * 60 * 60 * 1_000_000
    token = issued(migrated_engine, owners[0], now=clock[0]).token
    assert revise(app, token, cash, amount=90).status_code == 201
    assert revise(app, token, cash, amount=80, version=2).status_code == 201
    assert revise(app, token, expense, action="void").status_code == 201
    original = call(app, token, DAILY, params={"date": business_date_at(NOW).isoformat()}).json()
    assert original["recorded_sales_paisa"] == 80
    assert original["totals_by_kind_paisa"]["expense"] == 0
    assert original["counts_by_kind"]["expense"] == 0
    assert original["later_revision_count"] == 3
    assert call(app, token, DAILY).json()["later_revision_count"] == 0
    assert call(app, token, DAILY, params={"date": "2026-01-28T00:00:00"}).status_code == 422
    today = business_date_at(clock[0])
    next_cash = posting(app, token, "cash_sales", 70, day=today.isoformat()).json()["entry"]["id"]
    downloaded = call(app, token, EXPORT, params=csv_query(business_date_at(NOW), today))
    rows = list(csv.DictReader(StringIO(downloaded.content.decode("utf-8-sig"))))
    assert [row["entry_id"] for row in rows] == [cash, expense, next_cash]


@pytest.mark.contract
def test_outstanding_aggregates_before_paging_and_rejects_stale_or_foreign_cursor(ledger_app):
    app, (token, other), _ = ledger_app
    first = customer(app, token, 900, phone="+8801712345678")
    second = customer(app, token, 500)
    zero = customer(app, token, 0)
    customer(app, other, 5000)
    assert (
        call(
            app,
            token,
            f"/customers/{zero['id']}",
            "PATCH",
            json={
                "archived": True,
                "expected_version": 1,
            },
        ).status_code
        == 200
    )

    first_page = call(app, token, OUTSTANDING, params={"limit": 1}).json()
    cursor = first_page["next_cursor"]
    assert first_page["total_outstanding_paisa"] == 1400 and first_page["customer_count"] == 2
    second_page = call(app, token, OUTSTANDING, params={"limit": 1, "cursor": cursor}).json()
    assert second_page["total_outstanding_paisa"] == 1400 and second_page["customer_count"] == 2
    assert second_page["next_cursor"] is None
    items = first_page["items"] + second_page["items"]
    assert {item["id"] for item in items} == {first["id"], second["id"]}
    assert all("phone" not in item for item in items)
    assert (
        call(app, other, OUTSTANDING, params={"cursor": cursor}).json()["error"]["code"]
        == "INVALID_CURSOR"
    )
    assert call(app, token, OUTSTANDING, params={"cursor": cursor + "0"}).status_code == 400

    collection = posting(app, token, "collection", 100, customer_id=first["id"]).json()["entry"][
        "id"
    ]
    assert revise(app, token, collection, amount=40).status_code == 201
    stale = call(app, token, OUTSTANDING, params={"cursor": cursor})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "REPORT_CHANGED"
    assert call(app, token, OUTSTANDING).json()["total_outstanding_paisa"] == 1360


@pytest.mark.contract
def test_csv_has_bom_escapes_notes_and_includes_corrected_audit_values(ledger_app):
    app, (token, other), _ = ledger_app
    customer_id = customer(app, token, phone="+8801712345678")["id"]
    note = '=@SUM(1,2), "বাংলা"\nsecond line'
    entry_id = posting(app, token, "credit_sale", 500, customer_id=customer_id, note=note).json()[
        "entry"
    ]["id"]
    expense_id = posting(app, token, "expense", 100, category="rent", note="＝1+1").json()["entry"][
        "id"
    ]
    assert revise(app, token, entry_id, amount=450).status_code == 201
    assert revise(app, token, expense_id, action="void").status_code == 201
    assert posting(app, other, "cash_sales", 999).status_code == 201
    exported = call(app, token, EXPORT, params=csv_query())
    assert exported.status_code == 200
    assert exported.headers["content-type"] == "text/csv; charset=utf-8"
    assert exported.headers["cache-control"] == "no-store"
    assert exported.headers["content-disposition"].startswith("attachment;")
    assert exported.content.startswith(b"\xef\xbb\xbf")
    decoded = exported.content.decode("utf-8-sig")
    rows = list(csv.DictReader(StringIO(decoded)))
    assert [row["entry_id"] for row in rows] == [entry_id, expense_id]
    assert rows[0]["note"] == "'" + note and rows[1]["note"] == "'＝1+1"
    assert rows[0]["original_amount_paisa"] == "500" and rows[0]["amount_paisa"] == "450"
    assert rows[0]["version"] == "2" and rows[0]["voided"] == "false"
    assert rows[1]["amount_paisa"] == "0" and rows[1]["voided"] == "true"
    assert "+8801712345678" not in decoded and "phone" not in rows[0]


@pytest.mark.contract
def test_export_range_limits_and_report_authorization(ledger_app):
    app, (token, _), _ = ledger_app
    today = business_date_at(NOW)
    assert (
        call(app, token, EXPORT, params=csv_query(today - timedelta(days=30), today)).status_code
        == 200
    )
    for first, last in ((today - timedelta(days=31), today), (today, today - timedelta(days=1))):
        assert (
            call(app, token, EXPORT, params=csv_query(first, last)).json()["error"]["code"]
            == "INVALID_PERIOD"
        )
    assert call(app, token, EXPORT).status_code == 422
    assert (
        call(
            app,
            token,
            EXPORT,
            params=csv_query(today - timedelta(days=1), today - timedelta(days=1)),
        ).content.count(b"\r\n")
        == 1
    )
    for path in (DAILY, OUTSTANDING, EXPORT):
        assert (
            call(app, None, path, params=csv_query() if path == EXPORT else None).status_code == 401
        )
    paths = app.openapi()["paths"]
    assert paths["/api/v1" + EXPORT]["get"]["security"] == [{"HTTPBearer": []}]
    assert "text/csv" in paths["/api/v1" + EXPORT]["get"]["responses"]["200"]["content"]
    assert call(app, token, "/auth/logout", "POST").status_code == 204
    assert call(app, token, OUTSTANDING).status_code == 401
