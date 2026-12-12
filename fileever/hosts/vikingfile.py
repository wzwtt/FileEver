from __future__ import annotations

import time

import httpx

from ..errors import Challenge, NotFound, Transient, UploadError
from ..http import make_client
from ..util import parallel_map
from .base import HostAdapter, Source, UploadResult

BASE = "https://vikingfile.com"


class VikingFileAdapter(HostAdapter):
    name = "vikingfile"

    def upload(self, source: Source, name: str, size: int) -> UploadResult:
        with make_client(self.timeout, self.proxy) as client:
            try:
                init = client.post(
                    f"{BASE}/api/get-upload-url",
                    data={"size": str(size)},
                    timeout=self.timeout,
                )
            except httpx.HTTPError as exc:
                raise Transient(f"VikingFile init failed: {exc}") from exc
            if init.status_code in (401, 403, 429):
                raise Challenge(f"VikingFile init HTTP {init.status_code}")
            if init.status_code >= 400:
                raise UploadError(f"VikingFile init HTTP {init.status_code}: {init.text[:200]}")
            data = init.json()
            upload_id = data.get("uploadId")
            key = data.get("key")
            urls = data.get("urls") or []
            part_size = int(data.get("partSize") or 0)
            if not upload_id or not key or not urls or part_size <= 0:
                raise UploadError(f"VikingFile init response incomplete: {data}")

            # VikingFile may hand out 1 GB parts. Upload one at a time in that case
            # so memory stays bounded on a 7 GB runner.
            workers = 1 if part_size > 256 * 1024 * 1024 else self.config.upload_workers

            def upload_part(indexed: tuple[int, str]) -> dict:
                index, url = indexed
                offset = index * part_size
                length = min(part_size, size - offset)
                if length <= 0:
                    raise UploadError(f"VikingFile invalid part {index}")
                chunk = source.read(offset, length)
                last_error: Exception | None = None
                for attempt in range(1, 4):
                    try:
                        part = client.put(url, content=chunk, timeout=max(self.timeout, 600))
                        if part.status_code >= 500:
                            raise Transient(f"VikingFile part HTTP {part.status_code}")
                        if part.status_code >= 400:
                            raise UploadError(f"VikingFile part HTTP {part.status_code}: {part.text[:200]}")
                        etag = (part.headers.get("etag") or "").strip('"')
                        if not etag:
                            raise UploadError("VikingFile part response missing ETag")
                        return {"PartNumber": index + 1, "ETag": etag}
                    except (Transient, httpx.TransportError) as exc:
                        last_error = exc
                        if attempt >= 3:
                            break
                        time.sleep(1.5 * attempt)
                raise UploadError(f"VikingFile part {index + 1} failed: {last_error}")

            parts = parallel_map(upload_part, enumerate(urls), workers=workers)

            form = {
                "key": key,
                "uploadId": upload_id,
                "name": name,
                "user": self.cfg.get("user") or "",
            }
            for index, part in enumerate(parts):
                form[f"parts[{index}][PartNumber]"] = str(part["PartNumber"])
                form[f"parts[{index}][ETag]"] = str(part["ETag"])
            complete = client.post(f"{BASE}/api/complete-upload", data=form, timeout=self.timeout)
            if complete.status_code in (401, 403, 429):
                raise Challenge(f"VikingFile complete HTTP {complete.status_code}")
            if complete.status_code >= 400:
                raise UploadError(f"VikingFile complete HTTP {complete.status_code}: {complete.text[:200]}")
            result = complete.json()
            file_hash = result.get("hash")
            if not file_hash:
                raise UploadError(f"VikingFile complete response missing hash: {result}")
            return UploadResult(
                id=str(file_hash),
                url=str(result.get("url") or f"{BASE}/f/{file_hash}"),
                size=size,
            )

    def exists(self, file_hash: str) -> dict | None:
        with make_client(self.timeout, self.proxy) as client:
            response = client.post(f"{BASE}/api/check-file", data={"hash": file_hash}, timeout=self.timeout)
        if response.status_code in (404, 410):
            return None
        if response.status_code in (401, 403, 429):
            raise Challenge(f"VikingFile check HTTP {response.status_code}")
        if response.status_code >= 400:
            raise Transient(f"VikingFile check HTTP {response.status_code}")
        payload = response.json()
        if isinstance(payload, list):
            for item in payload:
                if item.get("exist"):
                    return item
            return None
        return payload if payload.get("exist") else None
