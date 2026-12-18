"""Standalone bounded local extraction worker for the SQLite outbox."""

import argparse
import logging
import multiprocessing
import time

from auth.auth import utc_now_us
from config import get_settings
from database import SessionLocal
from evidence import EvidenceIntegrityError, read_original
from extraction_queue import claim, finish, renew
from ledger import LedgerError
from local_extract import child_extract
from sqlalchemy.exc import OperationalError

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
    cli.add_argument("--once", action="store_true", help="Process at most one queued file.")
    options = cli.parse_args()
    root = get_settings().evidence_storage_path
    try:
        while True:
            try:
                worked = run_once(SessionLocal, root)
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
