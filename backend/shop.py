"""Owner-scoped shop bootstrap and its durable idempotency receipt."""

import hashlib
import json
from collections.abc import Callable
from uuid import UUID

from auth.auth import Identity
from schemas import ShopDetails
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from table import Shop, ShopBootstrapReceipt


class ShopBootstrapConflict(Exception):
    def __init__(self, code: str, message_bn: str):
        self.code = code
        self.message_bn = message_bn


def owner_shop(db: Session, owner_id: UUID) -> Shop | None:
    return db.scalar(select(Shop).where(Shop.owner_id == owner_id))


def shop_details(shop: Shop) -> ShopDetails:
    return ShopDetails(id=shop.id, name=shop.name)


def post_fingerprint(path: str, body: dict) -> str:
    payload = json.dumps(body, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(f"POST\n{path}\n{payload}".encode()).hexdigest()


def bootstrap_shop(
    db: Session, authenticate: Callable[[], Identity], key: UUID, name: str
) -> tuple[ShopBootstrapReceipt, bool]:
    fingerprint = post_fingerprint("/api/v1/shops", {"name": name})
    db.rollback()
    try:
        # Verify the bearer with the write lock held so logout and rotation cannot race the write.
        db.execute(text("BEGIN IMMEDIATE"))
        owner_id = authenticate().user_id
        receipt = db.get(ShopBootstrapReceipt, owner_id)
        if receipt is not None and receipt.idempotency_key == key:
            if receipt.fingerprint != fingerprint:
                raise ShopBootstrapConflict("KEY_REUSED", "এই অনুরোধের চাবি আগে ব্যবহার করা হয়েছে।")
            db.commit()
            return receipt, True
        if owner_shop(db, owner_id) is not None:
            raise ShopBootstrapConflict("SHOP_EXISTS", "এই অ্যাকাউন্টে ইতিমধ্যে একটি দোকান আছে।")
        shop = Shop(owner_id=owner_id, name=name)
        db.add(shop)
        db.flush()
        receipt = ShopBootstrapReceipt(
            owner_id=owner_id,
            idempotency_key=key,
            fingerprint=fingerprint,
            status_code=201,
            response_body=shop_details(shop).model_dump(mode="json"),
        )
        db.add(receipt)
        db.commit()
        return receipt, False
    except Exception:
        db.rollback()
        raise
