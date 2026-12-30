"""Shared VRM endpoint order and one-hop, best-effort fanout."""

from __future__ import annotations

import logging
import math
import time
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore, Event
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlsplit

import requests


_CAST_TIMEOUT = (1.0, 3.0)  # Connection, response (seconds).


def _seconds(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        return None
    return float(value) if value > 0 and math.isfinite(value) else None


def _endpoint(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    url = value.strip().rstrip("/")
    try:
        parts = urlsplit(url)
        if (
            parts.scheme in ("http", "https")
            and parts.hostname
            and parts.port != 0
            and parts.username is None
            and not parts.query
            and not parts.fragment
        ):
            return url
    except ValueError:
        pass
    return ""


def _accepted(response: requests.Response) -> bool:
    if not 200 <= response.status_code < 300:
        return False
    try:
        body = response.json()
    except ValueError:
        return True  # Empty or plain-text success.
    return not isinstance(body, dict) or (
        body.get("succeeded") is not False and body.get("ok") is not False
    )


def _waveplay_ready(send: Callable[..., requests.Response], url: str, timeout: Any) -> bool:
    """Check only the selected candidate, without uploading audio or following redirects."""
    connect, read = timeout if isinstance(timeout, tuple) else (timeout, timeout)
    probe_timeout = (
        min(connect or _CAST_TIMEOUT[0], _CAST_TIMEOUT[0]),
        min(read or _CAST_TIMEOUT[1], _CAST_TIMEOUT[1]),
    )
    # A transport failure here can still use the normal fallback loop.
    probe = send("GET", url, timeout=probe_timeout, allow_redirects=False)
    if _accepted(probe):
        return True
    logging.info("VRM waveplay probe declined: %s (HTTP %s), using sequential delivery",
                 url, probe.status_code)
    return False


class _Recipient:
    """Keep batch order per device without blocking the MCP reply or other devices."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vrmah-cast")
        self.slots = BoundedSemaphore(8)  # Bound queued WAV data for offline devices.

    def submit(self, method: str, suffix: str, kwargs: Dict[str, Any], start: Event) -> None:
        if not self.slots.acquire(blocking=False):
            logging.warning("VRM fanout queue full: %s", self.url)
            return
        try:
            self.worker.submit(self._send, method, suffix, kwargs, start)
        except RuntimeError as exc:
            self.slots.release()
            logging.warning("VRM fanout unavailable: %s (%s)", self.url, exc)

    def _send(self, method: str, suffix: str, kwargs: Dict[str, Any], start: Event) -> None:
        try:
            start.wait()
            # Direct HTTP only. Never enter fallback or another fanout rule.
            response = requests.request(method, self.url + suffix, **kwargs)
            if _accepted(response):
                logging.debug("VRM fanout accepted: %s (HTTP %s)", self.url, response.status_code)
            else:
                logging.warning("VRM fanout rejected: %s (HTTP %s)", self.url, response.status_code)
        except requests.RequestException as exc:
            logging.warning("VRM fanout failed: %s (%s)", self.url, type(exc).__name__)
        finally:
            self.slots.release()


class VrmahRouter:
    """The stdio loop selects endpoints. Workers only send direct copies."""

    def __init__(self, host: str, candidates: Optional[List[str]], config: Any = None) -> None:
        vrmah = config if isinstance(config, dict) else {}
        self._configured = list(dict.fromkeys([host, *(candidates or [])]))
        self._order = self._configured.copy()
        self._ttl = _seconds(vrmah.get("fallback_ttl_sec"))
        self._retry_at: Optional[float] = None
        self._connect_timeout = _seconds(vrmah.get("connect_timeout_sec"))
        self._parallel_waveplay = vrmah.get("parallel_waveplay") is True
        self.routes: Dict[str, List[str]] = {}
        self.recipients: Dict[str, _Recipient] = {}
        rules = vrmah.get("fanout", vrmah.get("broadband", []))
        if not isinstance(rules, list):
            return
        for index, rule in enumerate(rules):
            if not isinstance(rule, dict):
                continue
            target = _endpoint(rule.get("target"))
            cast = rule.get("cast")
            if not target or target not in self._configured[1:] or not isinstance(cast, list):
                logging.warning("Ignoring vrmah.fanout[%s]: expected a candidate target and cast list", index)
                continue
            if target in self.routes:
                logging.warning("Ignoring duplicate VRM fanout target: %s", target)
                continue
            destinations: List[str] = []
            self.routes[target] = destinations
            for value in cast:
                url = _endpoint(value)
                if url and url != target and url not in destinations:
                    destinations.append(url)
                    if url not in self.recipients:
                        self.recipients[url] = _Recipient(url)

    @property
    def urls(self) -> List[str]:
        if self._retry_at is not None and time.monotonic() >= self._retry_at:
            self._order = self._configured.copy()
            self._retry_at = None
        return self._order.copy()

    def request(
        self,
        send: Callable[..., requests.Response],
        base_url: str,
        method: str,
        suffix: str,
        request_kwargs: Dict[str, Any],
    ) -> requests.Response:
        """Attempt one URL. Keep the read timeout for playback and slow commands."""
        kwargs = request_kwargs
        timeout = kwargs.get("timeout")
        if self._connect_timeout and isinstance(timeout, (int, float)):
            kwargs = dict(kwargs, timeout=(min(self._connect_timeout, timeout), timeout))
        destinations = self.routes.get(base_url)
        parallel = False
        if (self._parallel_waveplay and destinations and method == "POST"
                and suffix in ("/waveplay/", "/waveplay")):
            # Earlier candidates may have played the WAV before losing their reply.
            attempted = self._order[:self._order.index(base_url)]
            destinations = [url for url in destinations if url not in attempted]
            if destinations and _waveplay_ready(send, base_url + suffix, kwargs.get("timeout")):
                parallel = True
                logging.debug("VRM parallel waveplay: %s -> %s", base_url, ", ".join(destinations))
                self._dispatch(destinations, method, suffix, request_kwargs)
        try:
            response = send(method, base_url + suffix, **kwargs)
        except (requests.ConnectionError, requests.Timeout) as exc:
            if not parallel:
                raise
            # The outer fallback loop must not upload again to an already playing cast.
            raise requests.RequestException(
                f"Parallel waveplay started but {base_url} did not confirm playback. "
                "Not retrying to avoid duplicate audio."
            ) from exc
        promote = base_url != self._order[0]
        if (promote or destinations) and _accepted(response):
            if promote:
                logging.info("VRM fallback succeeded: %s", base_url)
                self._order.remove(base_url)
                self._order.insert(0, base_url)
                # Repeated successes must not postpone the next check of the PC.
                self._retry_at = time.monotonic() + self._ttl if self._ttl else None
            if destinations and not parallel:
                self._dispatch(destinations, method, suffix, request_kwargs)
        return response

    def _dispatch(
        self, destinations: List[str], method: str, suffix: str, request_kwargs: Dict[str, Any],
    ) -> None:
        kwargs = dict(request_kwargs)
        # Use fresh sessions and keep authentication scoped to the original endpoint.
        if "headers" in kwargs:
            kwargs["headers"] = {
                k: v for k, v in kwargs["headers"].items()
                if k.lower() not in {"authorization", "proxy-authorization", "cookie", "host", "x-api-key"}
            }
        kwargs.update(timeout=_CAST_TIMEOUT, allow_redirects=False)
        # Release idle workers together. A busy or offline recipient never gates the group.
        start = Event()
        try:
            for url in destinations:
                self.recipients[url].submit(method, suffix, kwargs, start)
        finally:
            start.set()

    def close(self) -> None:
        for recipient in self.recipients.values():
            recipient.worker.shutdown(wait=True)
