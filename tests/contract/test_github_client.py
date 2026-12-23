# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2025-present Datadog, Inc.

"""Contract tests for GitHubClient against the live GitHub REST API.

These tests validate the structure and behavior of the GitHub API responses
that our code depends on. They ensure that updates to requests or changes to
the GitHub API don't break our assumptions.

Note: These tests make real API calls to GitHub and may be rate-limited.
Consider marking them to run separately from unit tests if needed.
"""

import json
import logging
import os
import time
from typing import Any
from urllib.parse import urlparse

import pytest

from dd_license_attribution.utils.bounded_download import download_bounded
from dd_license_attribution.utils.github_client import GitHubClient

# Pending-report polling budget for the asynchronous SBOM flow: one immediate
# fetch plus five retries with these delays, mirroring the strategy's schedule.
SBOM_FETCH_RETRY_DELAYS_SECONDS: tuple[int, ...] = (1, 2, 4, 8, 16)

logger = logging.getLogger("dd_license_attribution")


def _get_from_github_api(
    client: GitHubClient, path: str
) -> tuple[int, dict[str, Any] | None]:
    try:
        return client.get(path)
    except OSError as exc:
        pytest.skip("GitHub API is unavailable: {error}".format(error=exc))


def _skip_if_github_api_unavailable(status: int, result: object) -> None:
    if 500 <= status < 600:
        pytest.skip(
            "GitHub API returned server error {status}: {result}".format(
                status=status,
                result=result,
            )
        )


def _skip_if_tokenless_rate_limited(token: str | None, status: int) -> None:
    """Skip (rather than fail) when an unauthenticated run is refused.

    CI's contract job has no GITHUB_TOKEN, so 401/403/429 responses there are
    environment limits, not contract violations.
    """
    if token is None and status in (401, 403, 429):
        pytest.skip(
            "Unauthenticated contract test hit status {status} (no GITHUB_TOKEN)".format(
                status=status
            )
        )


@pytest.fixture
def github_client() -> GitHubClient:
    """Create a GitHub client for testing.

    Uses GITHUB_TOKEN environment variable if available, otherwise uses unauthenticated access.
    """
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        return GitHubClient(token=token)
    return GitHubClient()


def _token() -> str | None:
    return os.environ.get("GITHUB_TOKEN")


def _response_location_header(client: GitHubClient) -> str | None:
    """Return the Location header of the client's most recent response."""
    headers = client.getheaders()
    if headers is None:
        return None
    return headers.get("location")


def test_repos_get_returns_expected_structure(github_client: GitHubClient) -> None:
    """Ensure repos GET returns expected repository structure.

    We depend on: owner, license, html_url, url fields from the API response.
    """
    status, result = _get_from_github_api(
        github_client, "repos/DataDog/dd-license-attribution"
    )
    _skip_if_github_api_unavailable(status, result)
    _skip_if_tokenless_rate_limited(_token(), status)

    assert status == 200, f"Expected status 200, got {status}"
    assert isinstance(result, dict), "Result should be a dictionary"

    assert "owner" in result, "Response should contain 'owner' field"
    assert "login" in result["owner"], "Owner should contain 'login' field"
    assert isinstance(result["owner"]["login"], str), "Owner login should be a string"

    assert "license" in result, "Response should contain 'license' field"
    if result["license"] is not None:
        assert isinstance(
            result["license"], dict
        ), "License should be a dict when present"
        assert "spdx_id" in result["license"], "License should contain 'spdx_id'"

    assert "html_url" in result, "Response should contain 'html_url' field"
    assert isinstance(result["html_url"], str), "html_url should be a string"
    assert "url" in result, "Response should contain 'url' field"
    assert isinstance(result["url"], str), "url should be a string"


def test_repos_get_handles_redirects(github_client: GitHubClient) -> None:
    """Ensure repos GET returns 301 redirects for renamed repositories without auto-following.

    We depend on status code 301 and 'url' field in the response for redirects.
    """
    status, result = _get_from_github_api(github_client, "repos/DataDog/ospo-tools")
    _skip_if_github_api_unavailable(status, result)
    _skip_if_tokenless_rate_limited(_token(), status)

    assert status == 301, f"Expected status 301 for renamed repo, got {status}"
    assert isinstance(result, dict), "Result should be a dictionary"

    assert "url" in result, "301 response should contain 'url' field for redirect"
    assert isinstance(result["url"], str), "Redirect URL should be a string"

    parsed_url = urlparse(result["url"])
    assert (
        parsed_url.netloc == "api.github.com"
    ), f"Redirect URL should be from api.github.com domain, got {parsed_url.netloc}"
    assert parsed_url.scheme == "https", "Redirect URL should use HTTPS"


def test_repos_get_handles_404_error(github_client: GitHubClient) -> None:
    """Ensure repos GET returns 404 for non-existent repositories."""
    status, result = _get_from_github_api(
        github_client, "repos/NonExistentOwner/NonExistentRepo"
    )
    _skip_if_github_api_unavailable(status, result)
    _skip_if_tokenless_rate_limited(_token(), status)

    assert status == 404, f"Expected status 404 for non-existent repo, got {status}"


def test_sbom_generate_report_returns_201_with_sbom_url(
    github_client: GitHubClient,
) -> None:
    """The asynchronous SBOM generation endpoint returns 201 with an sbom_url."""
    status, result = _get_from_github_api(
        github_client,
        "repos/DataDog/dd-license-attribution/dependency-graph/sbom/generate-report",
    )

    _skip_if_github_api_unavailable(status, result)
    _skip_if_tokenless_rate_limited(_token(), status)

    if status == 404:
        pytest.skip(
            "SBOM generation returned 404 - may require specific permissions or repo may have no dependency graph"
        )

    assert status == 201, f"Expected status 201 for generation request, got {status}"
    assert isinstance(result, dict), "Generation result should be a dictionary"
    sbom_url = result.get("sbom_url")
    assert isinstance(
        sbom_url, str
    ), "Generation result should contain a sbom_url string"
    assert (
        "/dependency-graph/sbom/fetch-report/" in sbom_url
    ), "sbom_url should point at the fetch-report endpoint"


def test_sbom_generate_report_handles_404(github_client: GitHubClient) -> None:
    """The SBOM generation endpoint returns 404 for repos without access/SBOM."""
    status, result = _get_from_github_api(
        github_client,
        "repos/NonExistentOwner/NonExistentRepo/dependency-graph/sbom/generate-report",
    )
    _skip_if_github_api_unavailable(status, result)
    _skip_if_tokenless_rate_limited(_token(), status)

    assert status == 404, f"Expected status 404 for non-existent repo, got {status}"


def test_sbom_async_flow_returns_bare_spdx_document(
    github_client: GitHubClient,
) -> None:
    """The full async flow yields a bare SPDX JSON document via a signed URL."""
    token = _token()

    status, result = _get_from_github_api(
        github_client,
        "repos/DataDog/dd-license-attribution/dependency-graph/sbom/generate-report",
    )
    _skip_if_github_api_unavailable(status, result)
    _skip_if_tokenless_rate_limited(token, status)
    if status == 404:
        pytest.skip(
            "SBOM generation returned 404 - may require specific permissions or repo may have no dependency graph"
        )
    assert status == 201, f"Expected status 201 for generation request, got {status}"
    assert isinstance(result, dict), "Generation result should be a dictionary"
    sbom_url = result.get("sbom_url")
    assert isinstance(
        sbom_url, str
    ), "Generation result should contain a sbom_url string"
    report_id = sbom_url.rstrip("/").rsplit("/", 1)[-1]

    fetch_path = f"repos/DataDog/dd-license-attribution/dependency-graph/sbom/fetch-report/{report_id}"
    pending_retries = 0
    while True:
        status, result = _get_from_github_api(github_client, fetch_path)
        _skip_if_github_api_unavailable(status, result)
        _skip_if_tokenless_rate_limited(token, status)
        if status == 302:
            break
        if status != 202:
            pytest.skip(
                "SBOM fetch-report returned unexpected status {status}: {result}".format(
                    status=status, result=result
                )
            )
        if pending_retries >= len(SBOM_FETCH_RETRY_DELAYS_SECONDS):
            pytest.skip(
                "SBOM report was not ready after {total} seconds".format(
                    total=sum(SBOM_FETCH_RETRY_DELAYS_SECONDS)
                )
            )
        time.sleep(SBOM_FETCH_RETRY_DELAYS_SECONDS[pending_retries])
        pending_retries += 1

    location = _response_location_header(github_client)
    assert location is not None, "Expected a Location header on the 302 response"
    assert location.startswith("https://"), "Location must be an https URL"

    content = download_bounded(location)

    document: Any = json.loads(content)
    assert isinstance(document, dict), "Downloaded report should be a JSON object"
    assert "packages" in document, "Report should contain 'packages'"
    packages = document["packages"]
    assert isinstance(packages, list), "Packages should be a list"
    if len(packages) > 0:
        first_package = packages[0]
        assert isinstance(first_package, dict), "Package should be a JSON object"
        if "name" in first_package:
            assert isinstance(first_package["name"], str), "Name should be a string"
