"""HTTP 規範：每個來源一個 Http，統一逾時、重試、請求間隔與同時請求數上限。

- delay：相鄰兩次請求「開始」的最短間隔（秒），跨執行緒共用。
- concurrency：Http.map 同時進行的請求數上限。
- 遇到連線錯誤、逾時、429、5xx 會重試（最多 3 次；429 優先遵守 Retry-After 秒數，其餘指數退避）；其他 4xx 不重試。
- 提供 close() 與 context manager（with Http(...) as h:）以正確釋放連線資源。
"""
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx
from tenacity import Retrying, retry_if_exception, stop_after_attempt, wait_exponential
from tenacity.wait import wait_base

UA = "Mozilla/5.0 (personal research)"
RETRY_STATUS = {429, 500, 502, 503, 504}


def _retryable(e: BaseException) -> bool:
    if isinstance(e, httpx.TransportError):
        return True
    return isinstance(e, httpx.HTTPStatusError) and e.response.status_code in RETRY_STATUS


def parse_retry_after(header_value: str | None, *, now: datetime | None = None) -> float | None:
    """解析 HTTP Retry-After 標頭（支援整數秒數與 HTTP-date）。"""
    if header_value is None:
        return None
    raw = header_value.strip()
    if not raw:
        return None
    if re.fullmatch(r"\d+", raw):
        return float(int(raw))
    try:
        target = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None
    if target.tzinfo is None:
        target = target.replace(tzinfo=timezone.utc)
    ref = now or datetime.now(timezone.utc)
    return max((target - ref).total_seconds(), 0.0)


class _RetryAfterWait(wait_base):
    """429 優先遵守 Retry-After，否則退回指數退避。"""

    def __init__(self, fallback: wait_base | None = None, max_wait: float = 60.0):
        self.fallback = fallback or wait_exponential(multiplier=1, max=8)
        self.max_wait = max_wait

    def __call__(self, retry_state) -> float:
        exc = retry_state.outcome.exception() if retry_state.outcome else None
        if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429:
            delay = parse_retry_after(exc.response.headers.get("Retry-After"))
            if delay is not None:
                return min(max(delay, 0.0), self.max_wait)
        return self.fallback(retry_state)


class Http:
    def __init__(self, delay=0.0, concurrency=1, timeout=30.0, headers=None, cookies=None,
                 *, transport=None, max_attempts=3, max_retry_after=60.0, sleep=None):
        self.delay = delay
        self.concurrency = concurrency
        self.max_attempts = max_attempts
        self.max_retry_after = max_retry_after
        self._sleep = sleep or time.sleep
        self.client = httpx.Client(headers={"User-Agent": UA, **(headers or {})}, cookies=cookies,
                                   timeout=timeout, follow_redirects=True, transport=transport)
        self._lock = threading.Lock()
        self._next_start = 0.0

    def _throttle(self):
        with self._lock:
            now = time.monotonic()
            wait = self._next_start - now
            self._next_start = max(now, self._next_start) + self.delay
        if wait > 0:
            self._sleep(wait)

    def get(self, url, params=None, headers=None, check=True) -> httpx.Response:
        """check=True 時 4xx/5xx 丟 httpx.HTTPStatusError；check=False 只對可重試的狀態碼重試，其餘照樣回傳。"""
        retrying = Retrying(
            retry=retry_if_exception(_retryable),
            stop=stop_after_attempt(self.max_attempts),
            wait=_RetryAfterWait(max_wait=self.max_retry_after),
            sleep=self._sleep,
            reraise=True,
        )
        clean_params = {k: v for k, v in (params or {}).items() if v is not None}

        def _once() -> httpx.Response:
            self._throttle()
            # 空的 params 不能傳給 httpx，否則會清掉 url 上原本的查詢字串
            resp = self.client.get(url, params=clean_params or None, headers=headers)
            if resp.status_code in RETRY_STATUS or (check and resp.is_error):
                resp.raise_for_status()
            return resp

        return retrying(_once)

    def map(self, fn, items):
        """以 concurrency 個執行緒平行執行 fn，結果順序與輸入相同。"""
        items = list(items)
        if self.concurrency <= 1 or len(items) <= 1:
            return [fn(x) for x in items]
        with ThreadPoolExecutor(self.concurrency) as ex:
            return list(ex.map(fn, items))

    def close(self) -> None:
        self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()
