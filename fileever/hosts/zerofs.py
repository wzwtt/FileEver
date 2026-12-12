from __future__ import annotations

import math
import time

import httpx

from ..errors import Challenge, Transient, UploadError
from ..http import make_client
from ..util import chunk_ranges, parallel_map
from .base import HostAdapter, Source, UploadResult

BASE = "https://zerofs.link"


class ZeroFSAdapter(HostAdapter):
    name = "zerofs"

    def upload(self, source: Source, name: str, size: int) -> UploadResult:
        part_size = self.config.part_size
        part_count = max(1, math.ceil(size / part_size))
        body = {
            "filename": name,
            "file_size": size,
            "folder_id": None,
            "content_type": "application/octet-stream",
            "bucket_code": self.cfg.get("bucket_code") or "e1",
            "note": "",
            "token": "",
            "chunk_size": part_size,
            "part_count": part_count,
        }
        with make_client(self.timeout, self.proxy) as client:
            try:
                init = client.post(
                    f"{BASE}/api/initiate-upload/",
                    json=body,
                    headers={"Referer": f"{BASE}/", "Origin": BASE},
                    timeout=self.timeout,
                )
            except httpx.HTTPError as exc:
                raise Transient(f"ZeroFS init failed: {exc}") from exc
            if init.status_code in (401, 403, 429):
                raise Challenge(f"ZeroFS init HTTP {init.status_code}")
            if init.status_code >= 400:
                raise UploadError(f"ZeroFS init HTTP {init.status_code}: {init.text[:200]}")
            data = init.json()
            completion_token = data.get("completion_token")
            if not completion_token:
                raise UploadError(f"ZeroFS init response missing completion_token: {data}")
            ssec_headers = _ssec_headers(data)

            if data.get("upload_type") == "single":
                url = data.get("url")
                if not url:
                    raise UploadError("ZeroFS single upload response missing url")
                chunk = source.read(0, size)
                put = client.put(url, content=chunk, headers=ssec_headers, timeout=max(self.timeout, 300))
                if put.status_code >= 400:
                    raise UploadError(f"ZeroFS single PUT HTTP {put.status_code}")
                complete = client.post(
                    f"{BASE}/api/complete-single-upload/",
                    json={"completion_token": completion_token},
                    headers={"Referer": f"{BASE}/", "Origin": BASE},
                    timeout=self.timeout,
                )
            else:
                part_urls = data.get("part_urls") or []
                if not part_urls:
                    raise UploadError("ZeroFS multipart response missing part_urls")

                def upload_part(indexed: tuple[int, dict | str]) -> dict:
                    index, info = indexed
                    offset, length = index * part_size, min(part_size, size - index * part_size)
                    if length <= 0:
                        raise UploadError(f"ZeroFS invalid part {index}")
                    chunk = source.read(offset, length)
                    url = info if isinstance(info, str) else info.get("url")
                    if not url:
                        raise UploadError(f"ZeroFS part {index} has no url")
                    part_number = index + 1 if isinstance(info, str) else int(info.get("part_number") or index + 1)
                    last_error: Exception | None = None
                    for attempt in range(1, 4):
                        try:
                            part = client.put(
                                url,
                                content=chunk,
                                headers=ssec_headers,
                                timeout=max(self.timeout, 300),
                            )
                            if part.status_code >= 500:
                                raise Transient(f"ZeroFS part HTTP {part.status_code}")
                            if part.status_code >= 400:
                                raise UploadError(f"ZeroFS part HTTP {part.status_code}: {part.text[:200]}")
                            etag = (part.headers.get("etag") or "").strip('"')
                            if not etag:
                                raise UploadError("ZeroFS part response missing ETag")
                            return {"part_number": part_number, "etag": etag}
                        except (Transient, httpx.TransportError) as exc:
                            last_error = exc
                            if attempt >= 3:
                                break
                            time.sleep(1.5 * attempt)
                    raise UploadError(f"ZeroFS part {part_number} failed: {last_error}")

                parts = parallel_map(upload_part, enumerate(part_urls), workers=self.config.upload_workers)
                complete = client.post(
                    f"{BASE}/api/complete-multipart-upload/",
                    json={"completion_token": completion_token, "parts": parts},
                    headers={"Referer": f"{BASE}/", "Origin": BASE},
                    timeout=self.timeout,
                )

            if complete.status_code in (401, 403, 429):
                raise Challenge(f"ZeroFS complete HTTP {complete.status_code}")
            if complete.status_code >= 400:
                raise UploadError(f"ZeroFS complete HTTP {complete.status_code}: {complete.text[:200]}")
            result = complete.json()
            file_id = result.get("file_id")
            if not file_id:
                raise UploadError(f"ZeroFS complete response missing file_id: {result}")
            return UploadResult(id=str(file_id), url=f"{BASE}/f/{file_id}/", size=size)


def _ssec_headers(data: dict) -> dict[str, str]:
    algorithm = data.get("ssec_algorithm")
    key = data.get("ssec_key")
    key_md5 = data.get("ssec_key_md5")
    if not (algorithm and key and key_md5):
        return {}
    return {
        "x-amz-server-side-encryption-customer-algorithm": str(algorithm),
        "x-amz-server-side-encryption-customer-key": str(key),
        "x-amz-server-side-encryption-customer-key-MD5": str(key_md5),
    }
