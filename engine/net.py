"""HTTP helpers with retries. Never fabricate data: on failure return None."""
from __future__ import annotations

import logging
import time
from typing import Any

import requests

from .config import USER_AGENT

log = logging.getLogger("net")
_session = requests.Session()
_session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})


def get_json(url: str, params: dict | None = None, retries: int = 3, timeout: float = 15,
             backoff: float = 1.5, headers: dict | None = None) -> Any | None:
    last = None
    for attempt in range(retries):
        try:
            r = _session.get(url, params=params, timeout=timeout, headers=headers)
            if r.status_code == 429:
                last = f"429 rate limited"
                time.sleep(backoff * (attempt + 2))
                continue
            if r.status_code >= 400:
                last = f"HTTP {r.status_code}"
                # 4xx other than 429 is usually permanent (geo block, bad symbol)
                if 400 <= r.status_code < 500:
                    break
                time.sleep(backoff * (attempt + 1))
                continue
            return r.json()
        except Exception as e:  # noqa: BLE001
            last = repr(e)
            time.sleep(backoff * (attempt + 1))
    log.warning("GET failed %s %s -> %s", url, params or "", last)
    return None
