from dataclasses import dataclass, field
from typing import Any


@dataclass
class IngestRequest:
    source: str
    source_hint: str | None = None
    mode: str = "single"
    write_to_investrag: bool = True
    context: str | None = None
    tags: list[str] = field(default_factory=list)


@dataclass
class ProviderResult:
    provider_id: str
    status: str
    payload: dict[str, Any] = field(default_factory=dict)
