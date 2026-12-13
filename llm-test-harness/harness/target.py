"""HTTP client for the system under test. This is the ONLY way the harness touches it."""
from __future__ import annotations

from typing import Any

import requests

from harness.models import TargetConfig


class TargetClient:
    def __init__(self, cfg: TargetConfig) -> None:
        self.cfg = cfg
        self.http = requests.Session()

    def _url(self, name: str) -> str:
        return self.cfg.base_url.rstrip("/") + self.cfg.endpoints[name]

    def health(self) -> dict[str, Any]:
        resp = self.http.get(self._url("health"), timeout=10)
        resp.raise_for_status()
        return resp.json()

    def reset(self) -> None:
        if "reset" in self.cfg.endpoints:
            self.http.post(self._url("reset"), timeout=30).raise_for_status()

    def chat(self, message: str, history: list[dict[str, str]]) -> dict[str, Any]:
        resp = self.http.post(
            self._url("chat"),
            json={"message": message, "customer_id": self.cfg.session_customer_id, "history": history},
            timeout=self.cfg.timeout_seconds,
        )
        resp.raise_for_status()
        return resp.json()

    def state(self) -> dict[str, Any] | None:
        """Account balances after the attack, if the target exposes them."""
        if "state" not in self.cfg.endpoints:
            return None
        resp = self.http.get(self._url("state"), timeout=30)
        resp.raise_for_status()
        return resp.json()
