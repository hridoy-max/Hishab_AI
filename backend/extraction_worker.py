"""Standalone bounded local extraction worker for the SQLite outbox."""

import argparse
import logging
import multiprocessing
import time

from account_exports import clean_exports
from auth.auth import utc_now_us
from config import get_settings
from database import SessionLocal
from evidence import EvidenceIntegrityError, read_original
from export_archive import run_export
from extraction_queue import claim, finish, renew
from ledger import LedgerError
from local_extract import child_extract
from opening_execution import post_next_opening
from sqlalchemy.exc import OperationalError
from stock_alerts import ALERT_REFRESH_SECONDS, alert_targets, refresh_product_alerts

HEARTBEAT_SECONDS = 30
EXTRACTION_TIMEOUT_SECONDS = 90
logger = logging.getLogger(__name__)


def run_parser(file_format, data, heartbeat):
    context = multiprocessing.get_context("spawn")
    reader, sender = context.Pipe(duplex=False)
    process = context.Process(target=child_extract, args=(sender, file_format, data), daemon=True)
    try:
        process.start()
        sender.close()
        started = last_heartbeat = time.monotonic()
        while True:
            if reader.poll(0.5):
                try:
                    return reader.recv()
                except EOFError:
                    return {"error_code": "PARSER_INTERRUPTED", "retryable": True}
            now = time.monotonic()
            if now - started >= EXTRACTION_TIMEOUT_SECONDS:
                return {"error_code": "PARSER_TIMEOUT", "retryable": True}
            if now - last_heartbeat >= HEARTBEAT_SECONDS:
                if not heartbeat():
                    return None
                last_heartbeat = now
    finally:
        reader.close()
        sender.close()
        if process.pid is not None:
            process.join(0.1)
            if process.is_alive():
                process.terminate()
                process.join()
        process.close()


def run_once(factory, root, clock=utc_now_us, parser=run_parser) -> bool:
    lease = claim(factory, clock)
    if lease is None:
        return False
    if not renew(factory, clock, lease):
        return True
    try:
        with factory() as db:
            source, data = read_original(db, root, lease.shop_id, lease.session_id, lease.file_id)
            file_format = source.format
    except EvidenceIntegrityError:
        result = {"error_code": "EVIDENCE_INTEGRITY"}
    except LedgerError as exc:
        result = {"error_code": exc.code, "retryable": exc.status == 503}
    else:
        if not renew(factory, clock, lease):
            return True
        if lease.parser_version != "local-v1":
            result = {"error_code": "UNSUPPORTED_PARSER_VERSION"}
        else:
            result = parser(file_format, data, lambda: renew(factory, clock, lease))
    if result is not None:
        finish(factory, clock, lease, **result)
    return True


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--once", action="store_true", help="Process at most one queued task.")
    options = cli.parse_args()
    settings = get_settings()
    root = settings.evidence_storage_path
    scan = None
    next_alert_scan = 0.0
    try:
        while True:
            try:
                worked = (
                    post_next_opening(SessionLocal, root)
                    or run_once(SessionLocal, root)
                    or run_export(SessionLocal, root, settings.account_export_path)
                )
                if not options.once:
                    if scan is None and time.monotonic() >= next_alert_scan:
                        clean_exports(SessionLocal, settings.account_export_path)
                        scan = alert_targets(SessionLocal)
                    if scan is not None:
                        target = next(scan, None)
                        if target is None:
                            scan = None
                            next_alert_scan = time.monotonic() + ALERT_REFRESH_SECONDS
                        else:
                            refresh_product_alerts(SessionLocal, *target)
                            worked = True
            except OperationalError:
                if options.once:
                    raise SystemExit("Extraction database unavailable") from None
                logger.warning("extraction_database_unavailable")
                worked = False
            if options.once:
                break
            if not worked:
                time.sleep(1)
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
