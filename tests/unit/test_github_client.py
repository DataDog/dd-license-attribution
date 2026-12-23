# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2026-present Datadog, Inc.

from unittest.mock import Mock, call

import pytest
import requests

from dd_license_attribution.utils.github_client import (
    GITHUB_API_ACCEPT_HEADER,
    GITHUB_API_TIMEOUT_SECONDS,
    GITHUB_API_USER_AGENT,
    GitHubClient,
)


def _make_response(
    status_code: int,
    *,
    content: bytes = b"{}",
    json_value: object = None,
    json_error: Exception | None = None,
    headers: dict[str, str] | None = None,
) -> Mock:
    response = Mock()
    response.status_code = status_code
    response.content = content
    response.headers = headers if headers is not None else {}
    if json_error is not None:
        response.json.side_effect = json_error
    else:
        response.json.return_value = json_value
    return response


def test_github_client_sets_default_headers_without_token() -> None:
    session = requests.Session()
    GitHubClient(session=session)

    assert session.headers["Accept"] == GITHUB_API_ACCEPT_HEADER
    assert session.headers["User-Agent"] == GITHUB_API_USER_AGENT
    assert "Authorization" not in session.headers


def test_github_client_sets_bearer_authorization_with_token() -> None:
    session = requests.Session()
    GitHubClient(token="ghp_test_token", session=session)

    assert session.headers["Accept"] == GITHUB_API_ACCEPT_HEADER
    assert session.headers["User-Agent"] == GITHUB_API_USER_AGENT
    assert session.headers["Authorization"] == "Bearer ghp_test_token"


def test_github_client_creates_default_session_when_none_provided() -> None:
    client = GitHubClient()
    assert client.getheaders() is None


def test_github_client_get_returns_status_body_and_lowercased_headers() -> None:
    session_mock = Mock(spec=requests.Session)
    session_mock.headers = {}
    response = _make_response(
        200,
        content=b'{"html_url": "https://github.com/DataDog/repo"}',
        json_value={"html_url": "https://github.com/DataDog/repo"},
        headers={"X-RateLimit-Remaining": "4999", "Location": "https://example.com"},
    )
    session_mock.get.return_value = response

    client = GitHubClient(session=session_mock)
    status, body = client.get("/repos/DataDog/repo")

    assert status == 200
    assert body == {"html_url": "https://github.com/DataDog/repo"}
    assert client.getheaders() == {
        "x-ratelimit-remaining": "4999",
        "location": "https://example.com",
    }
    session_mock.get.assert_called_once_with(
        "https://api.github.com/repos/DataDog/repo",
        allow_redirects=False,
        timeout=GITHUB_API_TIMEOUT_SECONDS,
    )
    response.json.assert_called_once_with()


def test_github_client_get_handles_302_empty_body_and_preserves_location() -> None:
    session_mock = Mock(spec=requests.Session)
    session_mock.headers = {}
    response = _make_response(
        302,
        content=b"",
        headers={"Location": "https://storage.invalid/report"},
    )
    session_mock.get.return_value = response

    client = GitHubClient(session=session_mock, timeout=15)
    status, body = client.get(
        "repos/DataDog/repo/dependency-graph/sbom/fetch-report/abc"
    )

    assert status == 302
    assert body is None
    assert client.getheaders() == {"location": "https://storage.invalid/report"}
    session_mock.get.assert_called_once_with(
        "https://api.github.com/repos/DataDog/repo/dependency-graph/sbom/fetch-report/abc",
        allow_redirects=False,
        timeout=15,
    )
    response.json.assert_not_called()


def test_github_client_get_returns_none_body_for_non_json_response() -> None:
    session_mock = Mock(spec=requests.Session)
    session_mock.headers = {}
    response = _make_response(
        502,
        content=b"<html>Bad Gateway</html>",
        json_error=ValueError("invalid json"),
        headers={"Retry-After": "10"},
    )
    session_mock.get.return_value = response

    client = GitHubClient(session=session_mock)
    status, body = client.get("repos/DataDog/repo")

    assert status == 502
    assert body is None
    assert client.getheaders() == {"retry-after": "10"}
    session_mock.get.assert_called_once_with(
        "https://api.github.com/repos/DataDog/repo",
        allow_redirects=False,
        timeout=GITHUB_API_TIMEOUT_SECONDS,
    )
    response.json.assert_called_once_with()


def test_github_client_get_returns_none_body_for_non_dict_json_response() -> None:
    session_mock = Mock(spec=requests.Session)
    session_mock.headers = {}
    response = _make_response(
        200,
        content=b'["unexpected", "list"]',
        json_value=["unexpected", "list"],
    )
    session_mock.get.return_value = response

    client = GitHubClient(session=session_mock)
    status, body = client.get("repos/DataDog/repo")

    assert status == 200
    assert body is None
    assert client.getheaders() == {}
    session_mock.get.assert_called_once_with(
        "https://api.github.com/repos/DataDog/repo",
        allow_redirects=False,
        timeout=GITHUB_API_TIMEOUT_SECONDS,
    )
    response.json.assert_called_once_with()


def test_github_client_clears_last_headers_when_request_raises() -> None:
    session_mock = Mock(spec=requests.Session)
    session_mock.headers = {}
    ok_response = _make_response(
        200,
        content=b'{"id": 1}',
        json_value={"id": 1},
        headers={"X-RateLimit-Remaining": "10"},
    )
    session_mock.get.side_effect = [
        ok_response,
        requests.ConnectionError("network error"),
    ]

    client = GitHubClient(session=session_mock)
    client.get("repos/DataDog/repo")
    assert client.getheaders() == {"x-ratelimit-remaining": "10"}

    with pytest.raises(requests.ConnectionError):
        client.get("repos/DataDog/repo")

    assert client.getheaders() is None
    session_mock.get.assert_has_calls(
        [
            call(
                "https://api.github.com/repos/DataDog/repo",
                allow_redirects=False,
                timeout=GITHUB_API_TIMEOUT_SECONDS,
            ),
            call(
                "https://api.github.com/repos/DataDog/repo",
                allow_redirects=False,
                timeout=GITHUB_API_TIMEOUT_SECONDS,
            ),
        ]
    )
    ok_response.json.assert_called_once_with()
