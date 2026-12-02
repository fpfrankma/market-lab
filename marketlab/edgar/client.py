"""EDGAR HTTP client: polite, rate-limited, retrying.

SEC rules we honour here:
  * a User-Agent identifying who is calling, with a working contact;
  * no more than 10 requests/second (we default to 6);
  * Accept-Encoding: gzip.

Everything EDGAR returns is treated as untrusted data. Filing text is parsed,
never executed, and never placed in an LLM context that also holds tools.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import requests

from marketlab.config import Config

log = logging.getLogger(__name__)

BASE = "https://www.sec.gov"
ARCHIVES = f"{BASE}/Archives"

# Statuses worth retrying. 403 is included because EDGAR returns it for
# rate-limit violations, not only for genuine authorisation failures.
RETRY_STATUSES = {403, 429, 500, 502, 503, 504}


@dataclass
class Response:
    url: str
    status: int
    body: bytes

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")


class EdgarClient:
    def __init__(self, config: Config, session: requests.Session | None = None):
        self.config = config
        self.session = session or requests.Session()
        self._min_interval = 1.0 / max(config.requests_per_second, 0.1)
        self._last_call = 0.0
        self.session.headers.update({
            # SEC asks for "Sample Company Name AdminContact@<sample company domain>.com".
            "User-Agent": config.sec_user_agent(),
            "Accept-Encoding": "gzip, deflate",
        })

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_call
        if elapsed < self._min_interval:
            time.sleep(self._min_interval - elapsed)
        self._last_call = time.monotonic()

    def get(self, path: str, *, allow_404: bool = False) -> Response | None:
        """GET an absolute URL or a path relative to sec.gov.

        Returns None for a 404 when allow_404 is set -- EDGAR legitimately has
        gaps (holidays have no daily index), and a missing index is not an error.
        """
        url = path if path.startswith("http") else f"{BASE}/{path.lstrip('/')}"
        last_error: Exception | str | None = None

        for attempt in range(self.config.max_retries):
            self._throttle()
            try:
                resp = self.session.get(url, timeout=self.config.http_timeout)
            except requests.RequestException as exc:
                last_error = exc
                log.warning("EDGAR %s attempt %d failed: %s", url, attempt + 1, exc)
            else:
                if resp.status_code == 404 and allow_404:
                    return None
                if resp.status_code == 200:
                    return Response(url=url, status=200, body=resp.content)
                last_error = f"HTTP {resp.status_code}"
                if resp.status_code not in RETRY_STATUSES:
                    raise RuntimeError(f"EDGAR {url}: HTTP {resp.status_code}")
                log.warning("EDGAR %s attempt %d: HTTP %d", url, attempt + 1, resp.status_code)

            # Exponential backoff. EDGAR's rate limiter needs real cooling-off,
            # not a tight retry, or the whole IP gets a temporary block.
            time.sleep(2.0 ** attempt)

        raise RuntimeError(f"EDGAR {url} failed after {self.config.max_retries} attempts: {last_error}")
