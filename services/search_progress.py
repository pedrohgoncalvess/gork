"""Share one progress notification across the searches in a conversation turn."""
import asyncio
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from log import logger


MAX_PROGRESS_LENGTH = 180


class SearchProgressRequired(ValueError):
    """An interactive search needs the agent to provide its first notice."""


@dataclass
class _SearchProgress:
    send: Callable[[str], Awaitable[None]]
    started: bool = False


_progress: ContextVar[_SearchProgress | None] = ContextVar("search_progress", default=None)


@contextmanager
def search_progress(send: Callable[[str], Awaitable[None]]) -> Iterator[None]:
    token = _progress.set(_SearchProgress(send))
    try:
        yield
    finally:
        _progress.reset(token)


async def before_search(message: object) -> None:
    progress = _progress.get()
    if progress is None or progress.started:
        return
    if not isinstance(message, str) or not 0 < len(message.strip()) <= MAX_PROGRESS_LENGTH:
        raise SearchProgressRequired("Provide a short progress_message before starting the first search.")

    progress.started = True
    try:
        async with asyncio.timeout(5):
            await progress.send(message.strip())
    except Exception as error:
        await logger.warning("ConversationHandle", "SearchProgress", type(error).__name__)
