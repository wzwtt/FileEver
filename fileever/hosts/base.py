from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import httpx

from ..http import read_range_retry


class Source(Protocol):
    size: int

    def read(self, start: int, length: int) -> bytes: ...


class LocalSource:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.size = self.path.stat().st_size

    def read(self, start: int, length: int) -> bytes:
        # Open per read so parallel part uploads never share a file offset.
        with open(self.path, "rb") as f:
            f.seek(start)
            return f.read(length)


class HttpSource:
    def __init__(
        self,
        client: httpx.Client,
        url: str,
        size: int,
        headers: dict[str, str] | None = None,
    ):
        self.client = client
        self.url = url
        self.size = size
        self.headers = headers or {}

    def read(self, start: int, length: int) -> bytes:
        if length <= 0:
            return b""
        return read_range_retry(self.client, self.url, start, start + length - 1, self.headers)


@dataclass
class UploadResult:
    id: str
    url: str
    size: int


class HostAdapter:
    name = "base"

    def __init__(self, config):
        self.config = config
        self.cfg = config.host(self.name)
        self.timeout = config.timeout
        self.proxy = config.proxy()

    def upload(self, source: Source, name: str, size: int) -> UploadResult:
        raise NotImplementedError

    def mint(self, browser, file_id: str):
        return browser.mint(self.name, file_id)
