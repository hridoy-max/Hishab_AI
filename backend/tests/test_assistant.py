from datetime import timedelta

import pytest
from ledger import business_date_at
from sqlalchemy import select
from sqlalchemy.orm import Session
from table import LedgerEntry

from tests.test_catalog import create_product
from tests.test_evidence import create as create_import
from tests.test_ledger import call, customer, posting
from tests.test_purchasing import supplier

pytest_plugins = ["tests.test_ledger"]


def ask(app, token, question, **fields):
    return call(app, token, "/assistant/query", "POST", json={"question": question, **fields})


@pytest.mark.integration
def test_assistant_uses_same_reports_and_only_scoped_entity_choices(ledger_app, migrated_engine):
    app, (token, other), clock = ledger_app
    first = customer(app, token, opening=300, name="Synthetic Sam", label="One")
    second = customer(app, token, opening=100, name="Synthetic Sam", label="Two")
    foreign = customer(app, other, opening=900, name="Synthetic Sam", label="Foreign")
    assert posting(app, token, "credit_sale", 80, customer_id=first["id"]).status_code == 201
    assert posting(app, token, "collection", 25, customer_id=first["id"]).status_code == 201
    assert ask(app, None, "total outstanding").status_code == 401

    response = ask(app, token, "Customer balance for Synthetic Sam?")
    assert response.status_code == 200, response.text
    clarification = response.json()
    assert clarification["kind"] == "clarify" and clarification["entity"] == "customer"
    assert {item["id"] for item in clarification["choices"]} == {first["id"], second["id"]}
    assert {item["label"] for item in clarification["choices"]} == {"One", "Two"}
    assert ask(app, token, "customer balance", customer_id=foreign["id"]).status_code == 404
    assert ask(app, other, "customer balance", customer_id=first["id"]).status_code == 404

    resolved = ask(app, token, "customer balance", customer_id=first["id"]).json()
    assert resolved["kind"] == "answer"
    assert resolved["source"]["path"] == f"/api/v1/customers/{first['id']}/ledger"
    ledger = call(app, token, f"/customers/{first['id']}/ledger").json()
    assert resolved["metrics"] == [
        {"key": "balance_paisa", "unit": "paisa", "value": ledger["balance_paisa"]}
    ]

    daily = call(app, token, "/reports/daily").json()
    for question, value in (
        ("আজ নতুন বকেয়া কত", daily["recorded_new_due_paisa"]),
        ("collections today", daily["totals_by_kind_paisa"]["collection"]),
        ("আজ বিক্রি কত", daily["recorded_sales_paisa"]),
    ):
        answer = ask(app, token, question).json()
        assert answer["source"]["path"] == "/api/v1/reports/daily"
        assert answer["metrics"][0]["value"] == value
    assert daily["recorded_new_due_paisa"] == 80
    assert ask(app, token, "sales and expenses").json()["reason"] == "ambiguous_intent"
    assert ask(app, token, "sales last week").json()["reason"] == "period_required"
    assert (
        ask(app, token, "daily sales", customer_id=first["id"]).json()["reason"]
        == "entity_mismatch"
    )
    unknown = ask(app, token, "write and send an email to https://example.invalid").json()
    assert unknown["kind"] == "clarify" and "source" not in unknown
    assert ask(app, token, "x" * 301).status_code == 422
    with Session(migrated_engine) as db:
        assert len(db.scalars(select(LedgerEntry.id)).all()) == 5
    assert business_date_at(clock[0]).isoformat() == daily["date"]


@pytest.mark.contract
def test_assistant_routes_stock_supplier_and_import_without_exposing_raw_records(ledger_app):
    app, (token, other), clock = ledger_app
    product = create_product(app, token).json()["id"]
    supplier_id = supplier(app, token)
    own_session = create_import(app, token)
    foreign_session = create_import(app, other)

    stock = ask(app, token, "product stock Synthetic bag").json()
    assert stock["intent"] == "stock" and stock["source"]["params"] == {"product_id": product}
    assert stock["metrics"][0]["value"] == "0"
    payable = ask(app, token, "supplier balance", supplier_id=supplier_id).json()
    assert payable["metrics"][0]["value"] == 0
    evidence_status = ask(app, token, "import status", session_id=own_session).json()
    assert evidence_status["metrics"] == [
        {"key": "status", "unit": "status", "value": "staging"},
        {"key": "file_count", "unit": "count", "value": 0},
    ]
    assert ask(app, token, "import status", session_id=foreign_session).status_code == 404
    assert (
        ask(app, token, "product performance", product_id=product).json()["reason"]
        == "period_required"
    )
    day = business_date_at(clock[0]) - timedelta(days=1)
    period = {"date_from": day.isoformat(), "date_to": day.isoformat()}
    demand = ask(app, token, "product demand", product_id=product, period=period).json()
    assert demand["source"]["path"] == "/api/v1/reports/demand"
    assert demand["metrics"][0]["value"] is None
