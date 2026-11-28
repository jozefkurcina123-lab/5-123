"""Spoločné pomôcky pre AI úlohy: perzistentná JSON cache a paralelné dávky."""
from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TypeVar

T = TypeVar("T")
R = TypeVar("R")


class JsonFileCache:
    """Slovník uložený v JSON súbore. Načíta sa lenivo, zapisuje sa celý pri každej aktualizácii."""

    def __init__(self, path: Path):
        self.path = path
        self._data: dict | None = None
        self._lock = threading.Lock()

    @property
    def data(self) -> dict:
        if self._data is None:
            try:
                self._data = json.loads(self.path.read_text())
            except (OSError, json.JSONDecodeError):
                self._data = {}
        return self._data

    def __contains__(self, key: str) -> bool:
        return key in self.data

    def get(self, key: str, default=None):
        return self.data.get(key, default)

    def update(self, values: dict) -> None:
        with self._lock:
            self.data.update(values)
            self.path.parent.mkdir(exist_ok=True)
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1))


def chunks(items: list[T], size: int) -> list[list[T]]:
    return [items[i:i + size] for i in range(0, len(items), size)]


def run_parallel(fn: Callable[[T], R], jobs: Iterable[T], workers: int = 4) -> list[R]:
    """AI volania sú pomalé a nezávislé - púšťame ich paralelne."""
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(fn, jobs))
