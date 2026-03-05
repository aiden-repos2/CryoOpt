"""Fingerprint inline records after unit conversion."""

import hashlib
import json
from dataclasses import asdict, is_dataclass
from typing import Any, cast


def record_content_hash(record: object) -> str:
    if not is_dataclass(record) or isinstance(record, type):
        raise TypeError("record content hashing requires a dataclass instance")
    payload = asdict(cast(Any, record))
    payload.pop("content_hash", None)
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(encoded).hexdigest()}"
