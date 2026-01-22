"""
Base protocol for chat providers.
"""

from __future__ import annotations

from typing import Any, AsyncGenerator, Iterable, Protocol


class ChatProvider(Protocol):
    async def generate(
        self,
        messages: Iterable[dict[str, str]],
        *,
        model: str,
        temperature: float = 1.0,
        stream: bool = False,
        **kwargs: Any,
    ) -> str | AsyncGenerator[str, None]:
        ...


ProviderName = str
