# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2026-present Datadog, Inc.

from typing import Any

import requests

GITHUB_API_BASE_URL = "https://api.github.com"
GITHUB_API_TIMEOUT_SECONDS = 30
GITHUB_API_USER_AGENT = "dd-license-attribution"
GITHUB_API_ACCEPT_HEADER = "application/vnd.github+json"


class GitHubClient:
    """Minimal GitHub REST API client backed by ``requests.Session``."""

    def __init__(
        self,
        token: str | None = None,
        session: requests.Session | None = None,
        timeout: float = GITHUB_API_TIMEOUT_SECONDS,
        base_url: str = GITHUB_API_BASE_URL,
    ) -> None:
        self._session = session if session is not None else requests.Session()
        self._session.headers.update(
            {
                "Accept": GITHUB_API_ACCEPT_HEADER,
                "User-Agent": GITHUB_API_USER_AGENT,
            }
        )
        if token:
            self._session.headers["Authorization"] = f"Bearer {token}"
        self._timeout = timeout
        self._base_url = base_url.rstrip("/")
        self._last_headers: dict[str, str] | None = None

    def get(self, path: str) -> tuple[int, dict[str, Any] | None]:
        """Perform a GET request against the GitHub API without following redirects.

        Args:
            path: API path relative to ``base_url`` (e.g. ``repos/owner/repo``).

        Returns:
            ``(status_code, body)`` where ``body`` is the parsed JSON object, or
            ``None`` when the response body is empty, non-JSON, or not a JSON
            object. Response headers are stored for ``getheaders()``.
        """
        self._last_headers = None
        url = f"{self._base_url}/{path.lstrip('/')}"
        response = self._session.get(
            url,
            allow_redirects=False,
            timeout=self._timeout,
        )
        self._last_headers = {
            str(key).lower(): str(value) for key, value in response.headers.items()
        }
        body: dict[str, Any] | None = None
        if response.content:
            try:
                parsed = response.json()
            except ValueError:
                parsed = None
            if isinstance(parsed, dict):
                body = parsed
        return response.status_code, body

    def getheaders(self) -> dict[str, str] | None:
        """Return the lowercased response headers of the most recent request."""
        return self._last_headers
