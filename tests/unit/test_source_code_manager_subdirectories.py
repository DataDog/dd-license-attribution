# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2026-present Datadog, Inc.

from typing import Any
from unittest.mock import MagicMock, Mock, call, patch

import pytest
from pytest_mock import MockFixture

from dd_license_attribution.artifact_management.source_code_manager import (
    NONINTERACTIVE_GIT_ENV,
    MirrorSpec,
    RefType,
    SourceCodeManager,
    has_repository_path,
    keep_tree_path,
)


def _github_client_with_default_branch(status: int, default_branch: str) -> Any:
    github_client_mock = MagicMock()
    repo_mock = MagicMock()
    repo_mock.get.return_value = (
        status,
        (
            {
                "html_url": "https://github.com/test_owner/test_repo",
                "url": "https://api.github.com/repos/test_owner/test_repo",
                "default_branch": default_branch,
            }
            if status == 200
            else None
        ),
    )
    github_client_mock.repos.__getitem__.return_value.__getitem__.return_value = (
        repo_mock
    )
    return github_client_mock


@pytest.mark.parametrize(
    "canonical_url, original_url, expected",
    [
        (
            "https://github.com/DataDog/new-name",
            "https://github.com/DataDog/old-name/tree/main/apis",
            "https://github.com/DataDog/new-name/tree/main/apis",
        ),
        (
            "https://github.com/DataDog/repo",
            "https://github.com/DataDog/repo",
            "https://github.com/DataDog/repo",
        ),
        (
            "https://github.com/DataDog/repo",
            "https://github.com/DataDog/repo/blob/main/apis/go.mod",
            "https://github.com/DataDog/repo/blob/main/apis/go.mod",
        ),
        (
            "https://github.com/DataDog/repo",
            "https://github.com/DataDog/repo/tree/main/apis?tab=readme-ov-file#top",
            "https://github.com/DataDog/repo/tree/main/apis",
        ),
        (
            # get_canonical_urls returns non-GitHub URLs unchanged
            "https://gitlab.com/org/repo/tree/main/apis",
            "https://gitlab.com/org/repo/tree/main/apis",
            "https://gitlab.com/org/repo/tree/main/apis",
        ),
        (
            "",
            "https://github.com/DataDog/repo/tree/main/apis",
            "https://github.com/DataDog/repo/tree/main/apis",
        ),
    ],
)
def test_keep_tree_path(canonical_url: str, original_url: str, expected: str) -> None:
    assert keep_tree_path(canonical_url, original_url) == expected


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://github.com/DataDog/repo/tree/main/apis", True),
        ("https://github.com/DataDog/repo/tree/main", True),
        ("https://github.com/DataDog/repo/blob/main/apis/go.mod", True),
        ("https://github.com/DataDog/repo", False),
        ("https://gitlab.com/org/repo/tree/main/apis", False),
        ("not a url", False),
    ],
)
def test_has_repository_path(url: str, expected: bool) -> None:
    assert has_repository_path(url) is expected


@pytest.mark.parametrize(
    "url, expected_path",
    [
        ("https://github.com/DataDog/repo/tree/main/apis", "/apis"),
        ("https://github.com/DataDog/repo/tree/main/apis/", "/apis"),
        ("https://github.com/DataDog/repo/tree/main/a/b", "/a/b"),
        ("https://github.com/DataDog/repo/tree/main", ""),
        ("https://github.com/DataDog/repo/blob/main/apis/go.mod", "/apis"),
    ],
)
@patch("dd_license_attribution.artifact_management.source_code_manager.extract_ref")
@patch("dd_license_attribution.artifact_management.artifact_manager.list_dir")
@patch("dd_license_attribution.artifact_management.artifact_manager.path_exists")
def test_get_subdirectory_path_strips_the_ref(
    mock_path_exists: Mock,
    mock_list_dir: Mock,
    mock_extract_ref: Mock,
    url: str,
    expected_path: str,
) -> None:
    mock_path_exists.return_value = True
    mock_list_dir.return_value = []
    mock_extract_ref.return_value = "main"
    source_code_manager = SourceCodeManager("cache_dir", Mock())
    with patch.object(
        source_code_manager,
        "get_canonical_urls",
        return_value=(
            "https://github.com/DataDog/repo",
            "https://api.github.com/repos/DataDog/repo",
        ),
    ) as mock_get_canonical_urls:
        assert source_code_manager.get_subdirectory_path(url) == expected_path
        # Second call hits the cache and avoids repeating canonical / git lookups.
        assert source_code_manager.get_subdirectory_path(url) == expected_path
    mock_get_canonical_urls.assert_called_once_with(url)
    mock_extract_ref.assert_called_once()
    assert mock_extract_ref.call_args.args[1] == "https://github.com/DataDog/repo"
    assert mock_extract_ref.call_args.kwargs == {"git_env": NONINTERACTIVE_GIT_ENV}


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/DataDog/repo/tree/nonexistent",
        "https://github.com/DataDog/repo/tree/nonexistent/apis",
        "https://github.com/DataDog/repo/blob/nonexistent/file.py",
    ],
)
@patch("dd_license_attribution.artifact_management.source_code_manager.extract_ref")
@patch("dd_license_attribution.artifact_management.artifact_manager.list_dir")
@patch("dd_license_attribution.artifact_management.artifact_manager.path_exists")
def test_get_subdirectory_path_returns_none_when_ref_unvalidated(
    mock_path_exists: Mock,
    mock_list_dir: Mock,
    mock_extract_ref: Mock,
    url: str,
) -> None:
    mock_path_exists.return_value = True
    mock_list_dir.return_value = []
    mock_extract_ref.return_value = ""
    source_code_manager = SourceCodeManager("cache_dir", Mock())
    with patch.object(
        source_code_manager,
        "get_canonical_urls",
        return_value=(
            "https://github.com/DataDog/repo",
            "https://api.github.com/repos/DataDog/repo",
        ),
    ) as mock_get_canonical_urls:
        assert source_code_manager.get_subdirectory_path(url) is None
        assert source_code_manager.get_code(url) is None
    assert mock_get_canonical_urls.call_count == 2
    assert mock_extract_ref.call_count == 2


@patch("dd_license_attribution.artifact_management.source_code_manager.extract_ref")
@patch("dd_license_attribution.artifact_management.artifact_manager.list_dir")
@patch("dd_license_attribution.artifact_management.artifact_manager.path_exists")
def test_get_subdirectory_path_returns_none_when_canonical_lookup_fails(
    mock_path_exists: Mock,
    mock_list_dir: Mock,
    mock_extract_ref: Mock,
) -> None:
    mock_path_exists.return_value = True
    mock_list_dir.return_value = []
    source_code_manager = SourceCodeManager("cache_dir", Mock())
    url = "https://github.com/DataDog/repo/tree/main/apis"
    with patch.object(
        source_code_manager,
        "get_canonical_urls",
        return_value=("", None),
    ) as mock_get_canonical_urls:
        assert source_code_manager.get_subdirectory_path(url) is None
    mock_get_canonical_urls.assert_called_once_with(url)
    mock_extract_ref.assert_not_called()


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/DataDog/repo/tree/main/../../../../tmp/outside",
        "https://github.com/DataDog/repo/tree/main/apis/..",
        "https://github.com/DataDog/repo/blob/main/../../etc/passwd",
    ],
)
@patch("dd_license_attribution.artifact_management.source_code_manager.extract_ref")
@patch("dd_license_attribution.artifact_management.artifact_manager.list_dir")
@patch("dd_license_attribution.artifact_management.artifact_manager.path_exists")
def test_path_traversal_rejected_in_get_subdirectory_path_and_get_code(
    mock_path_exists: Mock,
    mock_list_dir: Mock,
    mock_extract_ref: Mock,
    url: str,
) -> None:
    mock_path_exists.return_value = True
    mock_list_dir.return_value = []
    mock_extract_ref.return_value = "main"
    source_code_manager = SourceCodeManager("cache_dir", Mock())
    with patch.object(
        source_code_manager,
        "get_canonical_urls",
        return_value=(
            "https://github.com/DataDog/repo",
            "https://api.github.com/repos/DataDog/repo",
        ),
    ):
        assert source_code_manager.get_subdirectory_path(url) is None
        assert source_code_manager.get_code(url) is None


@patch("dd_license_attribution.artifact_management.source_code_manager.extract_ref")
@patch("dd_license_attribution.artifact_management.artifact_manager.list_dir")
@patch("dd_license_attribution.artifact_management.artifact_manager.path_exists")
def test_get_subdirectory_path_falls_back_to_mirror_for_ref_validation(
    mock_path_exists: Mock,
    mock_list_dir: Mock,
    mock_extract_ref: Mock,
) -> None:
    mock_path_exists.return_value = True
    mock_list_dir.return_value = []
    # Original repo fails auth (returns ""), mirror succeeds.
    mock_extract_ref.side_effect = ["", "main"]
    mirror = MirrorSpec(
        original_url="https://github.com/DataDog/private-repo",
        mirror_url="https://x-access-token:tok@github.com/DataDog/private-repo",
    )
    source_code_manager = SourceCodeManager("cache_dir", Mock(), mirrors=[mirror])
    url = "https://github.com/DataDog/private-repo/tree/main/apis"
    with patch.object(
        source_code_manager,
        "get_canonical_urls",
        return_value=(
            "https://github.com/DataDog/private-repo",
            "https://api.github.com/repos/DataDog/private-repo",
        ),
    ):
        assert source_code_manager.get_subdirectory_path(url) == "/apis"
    assert mock_extract_ref.call_args_list == [
        call(
            "main/apis",
            "https://github.com/DataDog/private-repo",
            git_env=NONINTERACTIVE_GIT_ENV,
        ),
        call(
            "main/apis",
            "https://x-access-token:tok@github.com/DataDog/private-repo",
            git_env=NONINTERACTIVE_GIT_ENV,
        ),
    ]


@patch("dd_license_attribution.artifact_management.source_code_manager.extract_ref")
@patch("dd_license_attribution.artifact_management.artifact_manager.list_dir")
@patch("dd_license_attribution.artifact_management.artifact_manager.path_exists")
def test_get_subdirectory_path_does_not_cache_transient_failures_or_os_error(
    mock_path_exists: Mock,
    mock_list_dir: Mock,
    mock_extract_ref: Mock,
) -> None:
    mock_path_exists.return_value = True
    mock_list_dir.return_value = []
    source_code_manager = SourceCodeManager("cache_dir", Mock())
    url = "https://github.com/DataDog/repo/tree/main/apis"

    # Transient canonical lookup failure (not in _canonical_urls_cache) must not poison cache.
    with patch.object(
        source_code_manager,
        "get_canonical_urls",
        side_effect=[
            ("", None),
            (
                "https://github.com/DataDog/repo",
                "https://api.github.com/repos/DataDog/repo",
            ),
            (
                "https://github.com/DataDog/repo",
                "https://api.github.com/repos/DataDog/repo",
            ),
        ],
    ):
        assert source_code_manager.get_subdirectory_path(url) is None
        # Timeout OSError returns None without caching either.
        mock_extract_ref.side_effect = [OSError("git timed out"), "main"]
        assert source_code_manager.get_subdirectory_path(url) is None
        # Subsequent call recovers and returns "/apis".
        assert source_code_manager.get_subdirectory_path(url) == "/apis"


@pytest.mark.parametrize(
    "url",
    ["https://github.com/DataDog/repo", "https://gitlab.com/org/repo/tree/main/x"],
)
@patch("dd_license_attribution.artifact_management.source_code_manager.extract_ref")
@patch("dd_license_attribution.artifact_management.artifact_manager.list_dir")
@patch("dd_license_attribution.artifact_management.artifact_manager.path_exists")
def test_get_subdirectory_path_is_empty_without_a_repository_path(
    mock_path_exists: Mock,
    mock_list_dir: Mock,
    mock_extract_ref: Mock,
    url: str,
) -> None:
    mock_path_exists.return_value = True
    mock_list_dir.return_value = []
    source_code_manager = SourceCodeManager("cache_dir", Mock())
    with patch.object(
        source_code_manager, "get_canonical_urls"
    ) as mock_get_canonical_urls:
        assert source_code_manager.get_subdirectory_path(url) == ""
    mock_get_canonical_urls.assert_not_called()
    mock_extract_ref.assert_not_called()


@pytest.mark.parametrize(
    "url,expected_branch,default_branch,expected",
    [
        ("https://github.com/DataDog/repo/tree/main", "main", "main", True),
        ("https://github.com/DataDog/repo/tree/v1.0.0", "v1.0.0", "main", False),
        ("https://github.com/DataDog/repo/tree/main/apis", "main", "main", False),
        ("https://github.com/DataDog/repo/tree/missing", "", "main", False),
    ],
)
@patch("dd_license_attribution.artifact_management.source_code_manager.extract_ref")
@patch("dd_license_attribution.artifact_management.artifact_manager.list_dir")
@patch("dd_license_attribution.artifact_management.artifact_manager.path_exists")
def test_is_default_branch_root(
    mock_path_exists: Mock,
    mock_list_dir: Mock,
    mock_extract_ref: Mock,
    url: str,
    expected_branch: str,
    default_branch: str,
    expected: bool,
) -> None:
    mock_path_exists.return_value = True
    mock_list_dir.return_value = []
    mock_extract_ref.return_value = expected_branch
    source_code_manager = SourceCodeManager(
        "cache_dir", _github_client_with_default_branch(200, default_branch)
    )
    with patch.object(
        source_code_manager,
        "get_canonical_urls",
        return_value=(
            "https://github.com/DataDog/repo",
            "https://api.github.com/repos/DataDog/repo",
        ),
    ):
        assert source_code_manager.is_default_branch_root(url) is expected


@patch(
    "dd_license_attribution.artifact_management.source_code_manager.output_from_command"
)
@patch("dd_license_attribution.artifact_management.source_code_manager.extract_ref")
@patch("dd_license_attribution.artifact_management.artifact_manager.list_dir")
@patch("dd_license_attribution.artifact_management.artifact_manager.path_exists")
def test_get_subdirectory_path_handles_repeated_slashes_and_mirror_ref_mapping(
    mock_path_exists: Mock,
    mock_list_dir: Mock,
    mock_extract_ref: Mock,
    mock_output_from_command: Mock,
) -> None:
    mock_path_exists.return_value = True
    mock_list_dir.return_value = []
    # Original fails, first mirror has no match, second mirror maps main -> mirror-main.
    mock_extract_ref.side_effect = ["", "", ""]
    mock_output_from_command.return_value = (
        "1234567890abcdef1234567890abcdef12345678\trefs/heads/mirror-main\n"
    )
    mirrors = [
        MirrorSpec(
            original_url="https://github.com/DataDog/repo",
            mirror_url="https://mirror1.example/DataDog/repo",
        ),
        MirrorSpec(
            original_url="https://github.com/DataDog/repo",
            mirror_url="https://mirror2.example/DataDog/repo",
            ref_mapping={(RefType.BRANCH, "main"): (RefType.BRANCH, "mirror-main")},
        ),
    ]
    source_code_manager = SourceCodeManager("cache_dir", Mock(), mirrors=mirrors)
    url = "https://github.com/DataDog/repo/tree//main/apis"
    with patch.object(
        source_code_manager,
        "get_canonical_urls",
        return_value=(
            "https://github.com/DataDog/repo",
            "https://api.github.com/repos/DataDog/repo",
        ),
    ):
        assert source_code_manager.get_subdirectory_path(url) == "/apis"


def test_has_repository_path_detects_bare_tree_and_blob() -> None:
    assert has_repository_path("https://github.com/DataDog/repo/tree/") is True
    assert has_repository_path("https://github.com/DataDog/repo/blob/") is True


@patch("dd_license_attribution.artifact_management.source_code_manager.extract_ref")
@patch("dd_license_attribution.artifact_management.artifact_manager.list_dir")
@patch("dd_license_attribution.artifact_management.artifact_manager.path_exists")
def test_is_default_branch_root_plain_url_and_invalid_and_api_failure(
    mock_path_exists: Mock,
    mock_list_dir: Mock,
    mock_extract_ref: Mock,
) -> None:
    mock_path_exists.return_value = True
    mock_list_dir.return_value = []
    mock_extract_ref.return_value = "main"
    source_code_manager = SourceCodeManager(
        "cache_dir", _github_client_with_default_branch(404, "main")
    )
    assert (
        source_code_manager.is_default_branch_root("https://github.com/DataDog/repo")
        is True
    )
    assert (
        source_code_manager.get_subdirectory_path(
            "https://github.com/DataDog/repo/tree/"
        )
        is None
    )
    with patch.object(
        source_code_manager,
        "get_canonical_urls",
        return_value=(
            "https://github.com/DataDog/repo",
            "https://api.github.com/repos/DataDog/repo",
        ),
    ):
        assert (
            source_code_manager.is_default_branch_root(
                "https://github.com/DataDog/repo/tree/main"
            )
            is False
        )


@patch("dd_license_attribution.artifact_management.source_code_manager.extract_ref")
@patch("dd_license_attribution.artifact_management.artifact_manager.list_dir")
@patch("dd_license_attribution.artifact_management.artifact_manager.path_exists")
def test_has_resolved_path_tracks_successful_ref_lookups(
    mock_path_exists: Mock,
    mock_list_dir: Mock,
    mock_extract_ref: Mock,
) -> None:
    mock_path_exists.return_value = True
    mock_list_dir.return_value = []
    mock_extract_ref.return_value = "main"
    scm = SourceCodeManager("cache_dir", Mock())
    url = "https://github.com/DataDog/repo/tree/main/apis"

    assert scm.has_resolved_path(url) is False
    with patch.object(
        scm,
        "get_canonical_urls",
        return_value=(
            "https://github.com/DataDog/repo",
            "https://api.github.com/repos/DataDog/repo",
        ),
    ):
        assert scm.get_subdirectory_path(url) == "/apis"
    assert scm.has_resolved_path(url) is True


@patch(
    "dd_license_attribution.artifact_management.source_code_manager.output_from_command"
)
@patch("dd_license_attribution.artifact_management.artifact_manager.list_dir")
@patch("dd_license_attribution.artifact_management.artifact_manager.path_exists")
def test_unadvertised_full_sha_stays_provisional_until_checkout(
    mock_path_exists: Mock,
    mock_list_dir: Mock,
    mock_output_from_command: Mock,
) -> None:
    mock_path_exists.return_value = True
    mock_list_dir.return_value = []
    mock_output_from_command.return_value = ""
    scm = SourceCodeManager("cache_dir", Mock())
    sha = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"
    url = f"https://github.com/DataDog/repo/tree/{sha}/apis"

    with patch.object(
        scm,
        "get_canonical_urls",
        return_value=(
            "https://github.com/DataDog/repo",
            "https://api.github.com/repos/DataDog/repo",
        ),
    ):
        assert scm.get_subdirectory_path(url) == "/apis"

    # Format-only SHA resolution is provisional and must not mark the path verified.
    assert scm.has_resolved_path(url) is False
