"""Small synchronous Python client for the Elliot Studio HTTP API.

Uses the same explicit create -> approve -> advance lifecycle as the interface.
No automatic approvals, hidden retries, or provider credential management.
"""
from __future__ import annotations

import httpx


class ElliotClient:
    def __init__(self, base_url: str, api_key: str, *, timeout: float = 45,
                 transport: httpx.BaseTransport | None = None):
        if not api_key or len(api_key) < 24:
            raise ValueError("Use the configured operator credential (24+ characters)")
        self._http = httpx.Client(
            base_url=base_url.rstrip("/") + "/",
            headers={"Authorization": "Bearer " + api_key},
            timeout=timeout, follow_redirects=False, trust_env=False,
            transport=transport,
        )

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        self._http.close()

    def _request(self, method: str, path: str, **kwargs):
        response = self._http.request(method, path, **kwargs)
        response.raise_for_status()
        return response.json()

    def status(self):
        return self._request("GET", "api/status")

    def use_cases(self):
        return self._request("GET", "api/use-cases")

    def create_use_case(self, use_case: str, **inputs):
        if not use_case or any(c not in "abcdefghijklmnopqrstuvwxyz-" for c in use_case):
            raise ValueError("Use a catalog identifier")
        return self._request("POST", f"api/use-cases/{use_case}/missions", json=inputs)

    def create(self, **mission):
        return self._request("POST", "api/missions", json=mission)

    @staticmethod
    def _mission_path(mission_id: str):
        if not mission_id or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for c in mission_id):
            raise ValueError("Invalid mission identifier")
        return "api/missions/" + mission_id

    def get(self, mission_id: str):
        return self._request("GET", self._mission_path(mission_id))

    def approve(self, mission_id: str, spec_sha256: str):
        return self._request("POST", self._mission_path(mission_id) + "/approve",
                             json={"spec_sha256": spec_sha256})

    def advance(self, mission_id: str):
        return self._request("POST", self._mission_path(mission_id) + "/advance")

    def run_approved(self, mission_id: str, *, max_steps: int = 16):
        """Drive an already approved mission; stop on interruption or failure.

        An HTTP error is surfaced without retry. Get the mission again to inspect
        durable state before deciding whether to resume after a transport error.
        """
        if not 1 <= max_steps <= 32:
            raise ValueError("max_steps must be between 1 and 32")
        mission = self.get(mission_id)
        for _ in range(max_steps):
            if mission["state"] != "ready":
                return mission
            mission = self.advance(mission_id)
        if mission["state"] == "ready":
            raise RuntimeError("Client step bound reached; inspect the durable mission")
        return mission

    def proof(self, mission_id: str):
        return self._request("GET", self._mission_path(mission_id) + "/proof")

    def public_key(self):
        return self._request("GET", "api/proof/key")
