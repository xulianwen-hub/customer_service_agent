import hashlib
import json


def build_return_fingerprint(
    *,
    user_id: str,
    order_id: str,
    order_item_id: str,
    quantity: int,
    reason: str,
) -> str:
    payload = {
        "user_id": user_id,
        "order_id": order_id,
        "order_item_id": order_item_id,
        "ticket_type": "RETURN",
        "quantity": quantity,
        "reason": " ".join(reason.split()),
    }
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()
