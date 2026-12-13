import json
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class StreamEvent:
    """One named Server-Sent Event."""

    name: str
    data: Mapping[str, Any]

    def encode(self) -> str:
        payload = json.dumps(dict(self.data), ensure_ascii=False, separators=(",", ":"))
        return f"event: {self.name}\ndata: {payload}\n\n"


async def encode_events(events: AsyncIterator[StreamEvent]) -> AsyncIterator[str]:
    async for event in events:
        yield event.encode()
