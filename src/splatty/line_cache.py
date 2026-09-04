from __future__ import annotations

import os
import threading
from collections import OrderedDict
from typing import Optional

MAX_FILES = 100
MAX_FILE_BYTES = 512 * 1024
MAX_LINE_LENGTH = 1000


class LineCache:
    def __init__(self):
        self._lock = threading.Lock()
        self._files: OrderedDict[tuple, Optional[list[str]]] = OrderedDict()

    def context(self, path: Optional[str], lineno: int, context_lines: int) -> Optional[dict]:
        if not path or lineno < 1 or context_lines < 1:
            return None

        lines = self._lines_for(path)
        if lines is None:
            return None

        index = lineno - 1
        if index >= len(lines):
            return None

        return {
            "pre_context": lines[max(index - context_lines, 0) : index],
            "context_line": lines[index],
            "post_context": lines[index + 1 : index + 1 + context_lines],
        }

    def clear(self) -> None:
        with self._lock:
            self._files.clear()

    def _lines_for(self, path: str) -> Optional[list[str]]:
        stat = self._stat(path)
        if stat is None:
            return None

        key = (path, stat.st_mtime, stat.st_size)
        with self._lock:
            if key in self._files:
                return self._files[key]
            while len(self._files) >= MAX_FILES:
                self._files.popitem(last=False)
            lines = self._read(path)
            self._files[key] = lines
            return lines

    def _stat(self, path: str):
        try:
            stat = os.stat(path)
        except OSError:
            return None
        if not os.path.isfile(path) or stat.st_size <= 0 or stat.st_size > MAX_FILE_BYTES:
            return None
        return stat

    def _read(self, path: str) -> Optional[list[str]]:
        try:
            with open(path, encoding="utf-8", errors="replace") as source:
                return [line.rstrip("\r\n")[:MAX_LINE_LENGTH] for line in source]
        except OSError:
            return None
