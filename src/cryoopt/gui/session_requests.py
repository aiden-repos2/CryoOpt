"""Identities shared by a desktop session and its queued work."""

from dataclasses import dataclass
from typing import Literal

type RequestKind = Literal[
    "validate", "analyze", "compare", "optimize", "open", "save", "render", "report"
]


@dataclass(frozen=True, slots=True)
class SessionRequest:
    session_id: str
    request_id: str
    generation: int
    kind: RequestKind
    data: bytes
    source_path: str | None
