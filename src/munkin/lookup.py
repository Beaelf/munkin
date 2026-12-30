"""Answers from slow commands, such as `gh`, kept so that the list never waits for them."""
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from typing import Generic, TypeVar

AT_ONCE = 4
T = TypeVar("T")


class Lookup(Generic[T]):  # noqa: UP046
    """`fetch` returns None when it does not know; an earlier answer is then kept."""

    def __init__(self, fetch: Callable[[str], T | None], seconds: float, is_final: Callable[[T], bool] = lambda _: False) -> None:
        self.fetch, self.seconds, self.is_final = fetch, seconds, is_final
        self.found: dict[str, T] = {}
        self.asked: dict[str, float] = {}

    def get(self, key: str) -> T | None:
        return self.found.get(key)

    def is_due(self, key: str) -> bool:
        if key in self.found and self.is_final(self.found[key]):
            return False
        return key not in self.asked or time.monotonic() - self.asked[key] >= self.seconds

    def refresh(self, keys: Iterable[str]) -> bool:
        """Asks again where it is time. Blocks, so call it in a thread. Returns whether anything changed."""
        due = [key for key in dict.fromkeys(keys) if self.is_due(key)]
        if not due:
            return False
        # Marked before the answers are there: the list is read again in the meantime
        self.asked |= dict.fromkeys(due, time.monotonic())
        changed = False
        with ThreadPoolExecutor(AT_ONCE) as pool:
            for key, answer in zip(due, pool.map(self.fetch, due), strict=True):
                if answer is not None and answer != self.found.get(key):
                    self.found[key], changed = answer, True
        return changed
