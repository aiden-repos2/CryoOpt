"""Bounded identifiers for derived heat contributions."""

import hashlib
import json
import re

_HASH_PREFIX = "cryoopt-derived-"


def contribution_id(owner_id: str, mechanism: str, qualifier: str | None = None) -> str:
    """Retain readable IDs when their spelling has an unambiguous decomposition."""
    parts = (owner_id, mechanism) if qualifier is None else (
        owner_id, mechanism, qualifier
    )
    readable = "-".join(parts)
    electrical_separators = len(re.findall(r"(?=-electrical-)", readable))
    ambiguous = electrical_separators > (1 if mechanism == "electrical" else 0)
    if mechanism == "electrical":
        ambiguous |= readable.endswith(("-fixed", "-conduction", "-radiation"))
        ambiguous |= re.search(r"-segment-[0-9]+$", readable) is not None
    if len(readable) <= 128 and not readable.startswith(_HASH_PREFIX) and not ambiguous:
        return readable
    encoded = json.dumps(parts, ensure_ascii=True, separators=(",", ":")).encode(
        "ascii"
    )
    return _HASH_PREFIX + hashlib.sha256(encoded).hexdigest()
