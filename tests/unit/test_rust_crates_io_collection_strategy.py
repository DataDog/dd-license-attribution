# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2026-present Datadog, Inc.

import json
import logging
import posixpath
from unittest.mock import Mock, call

import pytest
import pytest_mock
from pytest import LogCaptureFixture

from dd_license_attribution.artifact_management.artifact_manager import (
    SourceCodeReference,
)
from dd_license_attribution.artifact_management.rust_archive import (
    MAX_CRATES_IO_ARCHIVE_MEMBERS,
)
from dd_license_attribution.metadata_collector.metadata import Metadata
from dd_license_attribution.metadata_collector.strategies.rust_collection_strategy import (
    mark_rust_metadata,
)
from dd_license_attribution.metadata_collector.strategies.rust_crates_io_collection_strategy import (
    CRATES_IO_API_BASE_URL,
    RustCratesIoMetadataCollectionStrategy,
)
from dd_license_attribution.utils.bounded_download import DDLA_USER_AGENT


def _metadata(
    name: str,
    version: str | None,
    origin: str | None = None,
    license: list[str] | None = None,
    copyright: list[str] | None = None,
) -> Metadata:
    return Metadata(
        name=name,
        version=version,
        origin=origin if origin is not None else name,
        local_src_path=None,
        license=license or [],
        copyright=copyright or [],
    )


def _crate_response(
    name: str,
    version: str,
    license_expression: str | None = "MIT OR Apache-2.0",
    repository: str | None = None,
    default_version: str | None = None,
) -> bytes:
    return json.dumps(
        {
            "crate": {
                "name": name,
                "default_version": default_version or version,
                "repository": repository,
            },
            "versions": [
                {
                    "num": version,
                    "license": license_expression,
                    "repository": repository,
                }
            ],
        }
    ).encode()


def _source_code_manager() -> Mock:
    source_code_manager = Mock()
    source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/project",
        branch="main",
        local_root_path="/cache/org-project",
        local_full_path="/cache/org-project",
    )
    return source_code_manager


def _mock_cargo_workspace(mocker: pytest_mock.MockFixture) -> tuple[Mock, Mock]:
    prefix = "dd_license_attribution.metadata_collector.strategies.rust_crates_io_collection_strategy."
    run = mocker.patch(
        prefix + "run_command_with_check",
        return_value=(0, "/cache/org-project/Cargo.toml\n", ""),
    )
    real = mocker.patch(prefix + "real_path", side_effect=posixpath.normpath)
    return run, real


def _assert_cargo_workspace(run: Mock, real: Mock, projects: list[str]) -> None:
    assert run.mock_calls == [
        call(
            ["cargo", "locate-project", "--workspace", "--message-format", "plain"],
            cwd=project,
            timeout=30,
        )
        for project in projects
    ]
    assert real.mock_calls == [
        item
        for project in projects
        for item in [
            call("/cache/org-project/Cargo.toml/.."),
            call("/cache/org-project"),
            call(project),
        ]
    ]


def test_enriches_locked_and_path_dependency_metadata_without_overwriting(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager = _source_code_manager()
    mock_path_join = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mock_normalize_path = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.normalize_path",
        side_effect=lambda path: path.replace("/./", "/").removesuffix("/."),
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=lambda path: path
        in {
            "/project/Cargo.lock",
            "/project/Cargo.toml",
            "/project/patches/helper/Cargo.toml",
        },
    )
    cargo_lock = """
version = 4

[[package]]
name = "regex"
version = "1.13.0"
source = "registry+https://github.com/rust-lang/crates.io-index"

[[package]]
name = "git-only"
version = "1.0.0"
source = "git+https://github.com/org/git-only"

[[package]]
version = "1.0.0"
"""
    root_manifest = """
[package]
name = "project"
version = "1.0.0"

[dependencies]
renamed = { package = "actual-crate", version = "2.0.0" }
simple = "1.0.0"
helper = { path = "patches/helper", version = "1.0.0" }
unversioned = { git = "https://github.com/org/unversioned" }
git-versioned = { git = "https://github.com/org/git-versioned", version = "1.0.0" }
alternate-registry = { version = "1.0.0", registry = "private" }
explicit-crates-io = { version = "=5.0.0", registry = "crates-io" }

[workspace.dependencies]
workspace-crate = "3.0.0"

[target]
invalid = "not-a-table"

[target.'cfg(unix)'.build-dependencies]
target-crate = "4.0.0"
"""
    helper_manifest = """
[package]
name = "helper"
version = "1.0.0"

[dev-dependencies]
tracing-subscriber = "=0.3.20"
helper = { path = "." }
"""

    def open_file(path: str) -> str:
        return {
            "/project/Cargo.lock": cargo_lock,
            "/project/Cargo.toml": root_manifest,
            "/project/patches/helper/Cargo.toml": helper_manifest,
        }[path]

    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        side_effect=open_file,
    )

    def download(url: str, user_agent: str) -> bytes:
        if url.endswith("/download"):
            return b"crate archive"
        if url.endswith("/regex"):
            return _crate_response(
                "regex",
                "1.13.0",
                repository="https://github.com/rust-lang/regex",
            )
        if url.endswith("/tracing-subscriber"):
            return _crate_response(
                "tracing-subscriber",
                "0.3.20",
                license_expression="MIT",
                repository="https://github.com/tokio-rs/tracing",
            )
        if url.endswith("/explicit-crates-io"):
            return _crate_response(
                "explicit-crates-io",
                "5.0.0",
                license_expression="Apache-2.0",
                repository="https://github.com/org/explicit-crates-io",
            )
        raise AssertionError(f"Unexpected URL: {url}")

    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded",
        side_effect=download,
    )
    mock_read_archive = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.read_tar_gz_text_file",
        side_effect=[
            '[package]\nname = "regex"\nauthors = ["The Rust Developers"]\n',
            '[package]\nname = "tracing-subscriber"\nauthors = ["Tokio Contributors", 1, ""]\n',
        ],
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "project",
        source_code_manager,
        local_project_path="/project",
    )
    complete = _metadata(
        "simple",
        "1.0.0",
        origin="https://example.com/simple",
        license=["BSD-3-Clause"],
        copyright=["Existing Author"],
    )
    unrelated = _metadata("npm-only", "1.0.0")

    result = strategy.augment_metadata(
        [
            _metadata("regex", ">= 1.12.3,< 2.0.0"),
            _metadata("tracing-subscriber", ">= 0.3.20,< 0.4.0"),
            _metadata(
                "explicit-crates-io",
                ">= 5.0.0,< 6.0.0",
                copyright=["Existing Explicit Author"],
            ),
            _metadata("helper", "1.0.0"),
            _metadata("git-versioned", "1.0.0"),
            _metadata("alternate-registry", "1.0.0"),
            complete,
            unrelated,
        ]
    )

    assert result == [
        _metadata(
            "regex",
            ">= 1.12.3,< 2.0.0",
            origin="https://github.com/rust-lang/regex",
            license=["MIT OR Apache-2.0"],
            copyright=["The Rust Developers"],
        ),
        _metadata(
            "tracing-subscriber",
            ">= 0.3.20,< 0.4.0",
            origin="https://github.com/tokio-rs/tracing",
            license=["MIT"],
            copyright=["Tokio Contributors"],
        ),
        _metadata(
            "explicit-crates-io",
            ">= 5.0.0,< 6.0.0",
            origin="https://github.com/org/explicit-crates-io",
            license=["Apache-2.0"],
            copyright=["Existing Explicit Author"],
        ),
        _metadata("helper", "1.0.0"),
        _metadata("git-versioned", "1.0.0"),
        _metadata("alternate-registry", "1.0.0"),
        complete,
        unrelated,
    ]
    source_code_manager.get_code.assert_not_called()
    mock_path_exists.assert_has_calls(
        [
            call("/project/Cargo.lock"),
            call("/project/Cargo.toml"),
            call("/project/patches/helper/Cargo.toml"),
        ]
    )
    assert mock_path_exists.call_count == 3
    mock_open_file.assert_has_calls(
        [
            call("/project/Cargo.lock"),
            call("/project/Cargo.toml"),
            call("/project/patches/helper/Cargo.toml"),
        ]
    )
    assert mock_open_file.call_count == 3
    mock_download.assert_has_calls(
        [
            call(
                f"{CRATES_IO_API_BASE_URL}/regex",
                user_agent=DDLA_USER_AGENT,
            ),
            call(
                f"{CRATES_IO_API_BASE_URL}/regex/1.13.0/download",
                user_agent=DDLA_USER_AGENT,
            ),
            call(
                f"{CRATES_IO_API_BASE_URL}/tracing-subscriber",
                user_agent=DDLA_USER_AGENT,
            ),
            call(
                f"{CRATES_IO_API_BASE_URL}/tracing-subscriber/0.3.20/download",
                user_agent=DDLA_USER_AGENT,
            ),
            call(
                f"{CRATES_IO_API_BASE_URL}/explicit-crates-io",
                user_agent=DDLA_USER_AGENT,
            ),
        ]
    )
    assert mock_download.call_count == 5
    mock_read_archive.assert_has_calls(
        [
            call(
                b"crate archive",
                "regex-1.13.0/Cargo.toml",
                max_members=MAX_CRATES_IO_ARCHIVE_MEMBERS,
            ),
            call(
                b"crate archive",
                "tracing-subscriber-0.3.20/Cargo.toml",
                max_members=MAX_CRATES_IO_ARCHIVE_MEMBERS,
            ),
        ]
    )
    assert mock_read_archive.call_count == 2
    assert mock_path_join.call_count == 5
    assert mock_normalize_path.call_count == 3


def test_complete_metadata_still_receives_locked_version_and_repository_origin(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager = _source_code_manager()
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=[True, False],
    )
    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        return_value=(
            '[[package]]\nname = "serde"\nversion = "1.0.0"\n'
            'source = "registry+https://github.com/rust-lang/crates.io-index"\n'
        ),
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded",
        return_value=_crate_response(
            "serde",
            "1.0.0",
            repository="https://github.com/serde-rs/serde",
        ),
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "serde",
        source_code_manager,
        local_project_path="/project",
    )

    result = strategy.augment_metadata(
        [
            _metadata(
                "serde",
                None,
                license=["MIT OR Apache-2.0"],
                copyright=["Serde Developers"],
            )
        ]
    )

    assert result == [
        _metadata(
            "serde",
            "1.0.0",
            origin="https://github.com/serde-rs/serde",
            license=["MIT OR Apache-2.0"],
            copyright=["Serde Developers"],
        )
    ]
    source_code_manager.get_code.assert_not_called()
    mock_path_exists.assert_has_calls(
        [call("/project/Cargo.lock"), call("/project/Cargo.toml")]
    )
    assert mock_path_exists.call_count == 2
    mock_open_file.assert_called_once_with("/project/Cargo.lock")
    mock_download.assert_called_once_with(
        f"{CRATES_IO_API_BASE_URL}/serde",
        user_agent=DDLA_USER_AGENT,
    )


def test_direct_root_package_is_enriched_from_manifest_version(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager = _source_code_manager()
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=[False, True],
    )
    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        return_value='[package]\nname = "serde"\nversion = "1.0.0"\n',
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded",
        side_effect=[
            _crate_response(
                "serde",
                "1.0.0",
                repository="https://github.com/serde-rs/serde",
            ),
            b"crate archive",
        ],
    )
    mock_read_archive = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.read_tar_gz_text_file",
        return_value='[package]\nname = "serde"\nauthors = ["Serde Developers"]\n',
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "serde",
        source_code_manager,
        local_project_path="/project",
    )

    result = strategy.augment_metadata([_metadata("serde", "1.0.0")])

    assert result == [
        _metadata(
            "serde",
            "1.0.0",
            origin="https://github.com/serde-rs/serde",
            license=["MIT OR Apache-2.0"],
            copyright=["Serde Developers"],
        )
    ]
    source_code_manager.get_code.assert_not_called()
    mock_path_exists.assert_has_calls(
        [call("/project/Cargo.lock"), call("/project/Cargo.toml")]
    )
    assert mock_path_exists.call_count == 2
    mock_open_file.assert_called_once_with("/project/Cargo.toml")
    mock_download.assert_has_calls(
        [
            call(
                f"{CRATES_IO_API_BASE_URL}/serde",
                user_agent=DDLA_USER_AGENT,
            ),
            call(
                f"{CRATES_IO_API_BASE_URL}/serde/1.0.0/download",
                user_agent=DDLA_USER_AGENT,
            ),
        ]
    )
    assert mock_download.call_count == 2
    mock_read_archive.assert_called_once_with(
        b"crate archive",
        "serde-1.0.0/Cargo.toml",
        max_members=MAX_CRATES_IO_ARCHIVE_MEMBERS,
    )


def test_crate_name_requiring_url_encoding_is_quoted(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager = _source_code_manager()
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=[False, True],
    )
    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        return_value=('[package]\nname = "crate name+special"\nversion = "1.0.0"\n'),
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded",
        side_effect=[
            _crate_response(
                "crate name+special",
                "1.0.0",
                repository="https://github.com/org/crate-name-special",
            ),
            b"crate archive",
        ],
    )
    mock_read_archive = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.read_tar_gz_text_file",
        return_value=(
            '[package]\nname = "crate name+special"\n'
            'authors = ["Special Crate Developers"]\n'
        ),
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "crate name+special",
        source_code_manager,
        local_project_path="/project",
    )

    result = strategy.augment_metadata([_metadata("crate name+special", "1.0.0")])

    assert result == [
        _metadata(
            "crate name+special",
            "1.0.0",
            origin="https://github.com/org/crate-name-special",
            license=["MIT OR Apache-2.0"],
            copyright=["Special Crate Developers"],
        )
    ]
    source_code_manager.get_code.assert_not_called()
    mock_path_exists.assert_has_calls(
        [call("/project/Cargo.lock"), call("/project/Cargo.toml")]
    )
    assert mock_path_exists.call_count == 2
    mock_open_file.assert_called_once_with("/project/Cargo.toml")
    mock_download.assert_has_calls(
        [
            call(
                f"{CRATES_IO_API_BASE_URL}/crate%20name%2Bspecial",
                user_agent=DDLA_USER_AGENT,
            ),
            call(
                f"{CRATES_IO_API_BASE_URL}/crate%20name%2Bspecial/1.0.0/download",
                user_agent=DDLA_USER_AGENT,
            ),
        ]
    )
    assert mock_download.call_count == 2
    mock_read_archive.assert_called_once_with(
        b"crate archive",
        "crate name+special-1.0.0/Cargo.toml",
        max_members=MAX_CRATES_IO_ARCHIVE_MEMBERS,
    )


def test_crate_authors_download_url_encodes_semver_build_metadata(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager = _source_code_manager()
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=[False, True],
    )
    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        return_value='[package]\nname = "serde"\nversion = "1.0.2+build.1"\n',
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded",
        side_effect=[
            _crate_response(
                "serde",
                "1.0.2+build.1",
                repository="https://github.com/serde-rs/serde",
            ),
            b"crate archive",
        ],
    )
    mock_read_archive = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.read_tar_gz_text_file",
        return_value='[package]\nname = "serde"\nauthors = ["Serde Developers"]\n',
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "serde",
        source_code_manager,
        local_project_path="/project",
    )

    result = strategy.augment_metadata([_metadata("serde", "1.0.2+build.1")])

    assert result == [
        _metadata(
            "serde",
            "1.0.2+build.1",
            origin="https://github.com/serde-rs/serde",
            license=["MIT OR Apache-2.0"],
            copyright=["Serde Developers"],
        )
    ]
    mock_download.assert_has_calls(
        [
            call(
                f"{CRATES_IO_API_BASE_URL}/serde",
                user_agent=DDLA_USER_AGENT,
            ),
            call(
                f"{CRATES_IO_API_BASE_URL}/serde/1.0.2%2Bbuild.1/download",
                user_agent=DDLA_USER_AGENT,
            ),
        ]
    )
    assert mock_download.call_count == 2
    mock_read_archive.assert_called_once_with(
        b"crate archive",
        "serde-1.0.2+build.1/Cargo.toml",
        max_members=MAX_CRATES_IO_ARCHIVE_MEMBERS,
    )


def test_repository_mode_ignores_manifest_ranges_without_lockfile(
    mocker: pytest_mock.MockFixture,
) -> None:
    run = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.rust_crates_io_collection_strategy.run_command_with_check",
        return_value=(1, "", "No lockfile"),
    )
    source_code_manager = _source_code_manager()
    mock_walk = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.walk_directory",
        return_value=[
            ("/cache/org-project", [".git", "target", "crate"], []),
            ("/cache/org-project/crate", ["nested"], ["Cargo.toml"]),
            ("/cache/org-project/crate/nested", [], ["Cargo.toml"]),
        ],
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=lambda path: path.endswith("Cargo.toml"),
    )
    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        return_value='[dependencies]\nzip = ">= 0.6.6"\n',
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded"
    )
    mock_read_archive = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.read_tar_gz_text_file",
        return_value='[package]\nname = "zip"\nauthors = ["The zip Authors"]\n',
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "https://github.com/org/project",
        source_code_manager,
    )

    result = strategy.augment_metadata([_metadata("zip", None)])

    assert result == [_metadata("zip", None)]
    source_code_manager.get_code.assert_called_once_with(
        "https://github.com/org/project"
    )
    mock_walk.assert_called_once_with("/cache/org-project")
    mock_path_exists.assert_has_calls(
        [
            call("/cache/org-project/crate/Cargo.toml"),
            call("/cache/org-project/crate/Cargo.toml"),
            call("/cache/org-project/crate/nested/Cargo.toml"),
            call("/cache/org-project/crate/nested/Cargo.toml"),
        ]
    )
    run.assert_has_calls(
        [
            call(
                ["cargo", "locate-project", "--workspace", "--message-format", "plain"],
                cwd=path,
                timeout=30,
            )
            for path in ["/cache/org-project/crate", "/cache/org-project/crate/nested"]
        ]
    )
    mock_open_file.assert_has_calls(
        [
            call("/cache/org-project/crate/Cargo.toml"),
            call("/cache/org-project/crate/nested/Cargo.toml"),
        ]
    )
    assert mock_open_file.call_count == 2
    mock_download.assert_not_called()
    mock_read_archive.assert_not_called()


def test_repository_mode_does_not_enrich_unmarked_same_name_metadata(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager = _source_code_manager()
    mock_walk = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.walk_directory",
        return_value=[("/cache/org-project", [], ["Cargo.toml"])],
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=lambda path: path.endswith("Cargo.lock"),
    )
    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        return_value=(
            '[[package]]\nname = "serde"\nversion = "1.0.228"\n'
            'source = "registry+https://github.com/rust-lang/crates.io-index"\n'
        ),
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded"
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "https://github.com/org/project",
        source_code_manager,
    )
    metadata = [
        _metadata(
            "serde",
            None,
            origin="https://pypi.org/project/serde",
        )
    ]

    result = strategy.augment_metadata(metadata)

    assert result == metadata
    source_code_manager.get_code.assert_called_once_with(
        "https://github.com/org/project"
    )
    mock_walk.assert_called_once_with("/cache/org-project")
    mock_path_exists.assert_has_calls(
        [
            call("/cache/org-project/Cargo.lock"),
            call("/cache/org-project/Cargo.toml"),
        ]
    )
    assert mock_path_exists.call_count == 2
    mock_open_file.assert_called_once_with("/cache/org-project/Cargo.lock")
    mock_download.assert_not_called()


def test_repository_mode_enriches_marked_rust_metadata(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager = _source_code_manager()
    mock_walk = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.walk_directory",
        return_value=[("/cache/org-project", [], ["Cargo.toml"])],
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=lambda path: path.endswith("Cargo.lock"),
    )
    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        return_value=(
            '[[package]]\nname = "serde"\nversion = "1.0.228"\n'
            'source = "registry+https://github.com/rust-lang/crates.io-index"\n'
        ),
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded",
        side_effect=[
            _crate_response(
                "serde",
                "1.0.228",
                repository="https://github.com/serde-rs/serde",
            ),
            b"crate archive",
        ],
    )
    mock_read_archive = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.read_tar_gz_text_file",
        return_value='[package]\nname = "serde"\nauthors = ["Serde Developers"]\n',
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "https://github.com/org/project",
        source_code_manager,
    )

    result = strategy.augment_metadata([mark_rust_metadata(_metadata("serde", None))])

    assert result == [
        _metadata(
            "serde",
            "1.0.228",
            origin="https://github.com/serde-rs/serde",
            license=["MIT OR Apache-2.0"],
            copyright=["Serde Developers"],
        )
    ]
    source_code_manager.get_code.assert_called_once_with(
        "https://github.com/org/project"
    )
    mock_walk.assert_called_once_with("/cache/org-project")
    mock_path_exists.assert_has_calls(
        [
            call("/cache/org-project/Cargo.lock"),
            call("/cache/org-project/Cargo.toml"),
        ]
    )
    assert mock_path_exists.call_count == 2
    mock_open_file.assert_called_once_with("/cache/org-project/Cargo.lock")
    mock_download.assert_has_calls(
        [
            call(
                f"{CRATES_IO_API_BASE_URL}/serde",
                user_agent=DDLA_USER_AGENT,
            ),
            call(
                f"{CRATES_IO_API_BASE_URL}/serde/1.0.228/download",
                user_agent=DDLA_USER_AGENT,
            ),
        ]
    )
    assert mock_download.call_count == 2
    mock_read_archive.assert_called_once_with(
        b"crate archive",
        "serde-1.0.228/Cargo.toml",
        max_members=MAX_CRATES_IO_ARCHIVE_MEMBERS,
    )


def test_unavailable_repository_returns_metadata_unchanged() -> None:
    source_code_manager = _source_code_manager()
    source_code_manager.get_code.return_value = None
    strategy = RustCratesIoMetadataCollectionStrategy(
        "https://github.com/org/project",
        source_code_manager,
    )
    metadata = [_metadata("regex", "1.12.3")]

    result = strategy.augment_metadata(metadata)

    assert result == metadata
    source_code_manager.get_code.assert_called_once_with(
        "https://github.com/org/project"
    )


def test_locked_crate_is_used_when_manifest_is_missing(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager = _source_code_manager()
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=[True, False],
    )
    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        return_value=(
            'package = ["invalid", '
            '{ name = "regex", version = "1.0.0", '
            'source = "registry+https://github.com/rust-lang/crates.io-index" }]\n'
        ),
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded",
        return_value=json.dumps(
            {
                "crate": {"default_version": "1.0.0", "repository": 1},
                "versions": [
                    {
                        "num": "1.0.0",
                        "license": 1,
                        "repository": 1,
                    }
                ],
            }
        ).encode(),
    )
    mock_read_archive = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.read_tar_gz_text_file"
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "regex",
        source_code_manager,
        local_project_path="/project",
    )
    metadata = _metadata(
        "regex",
        None,
        copyright=["Existing Author"],
    )

    result = strategy.augment_metadata([metadata])

    assert result == [metadata]
    mock_path_exists.assert_has_calls(
        [call("/project/Cargo.lock"), call("/project/Cargo.toml")]
    )
    assert mock_path_exists.call_count == 2
    mock_open_file.assert_called_once_with("/project/Cargo.lock")
    mock_download.assert_called_once_with(
        f"{CRATES_IO_API_BASE_URL}/regex",
        user_agent=DDLA_USER_AGENT,
    )
    mock_read_archive.assert_not_called()


def test_locked_crate_version_takes_precedence_over_manifest_exact_pin(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager = _source_code_manager()
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=[True, True],
    )
    cargo_lock = (
        '[[package]]\nname = "regex"\nversion = "1.13.0"\n'
        'source = "registry+https://github.com/rust-lang/crates.io-index"\n'
    )
    cargo_toml = '[dependencies]\nregex = "=1.12.0"\n'
    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        side_effect=[cargo_lock, cargo_toml],
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded",
        return_value=_crate_response(
            "regex",
            "1.13.0",
            repository="https://github.com/rust-lang/regex",
        ),
    )
    mock_read_archive = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.read_tar_gz_text_file"
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "regex",
        source_code_manager,
        local_project_path="/project",
    )

    result = strategy.augment_metadata(
        [_metadata("regex", None, copyright=["Existing Author"])]
    )

    assert result == [
        _metadata(
            "regex",
            "1.13.0",
            origin="https://github.com/rust-lang/regex",
            license=["MIT OR Apache-2.0"],
            copyright=["Existing Author"],
        )
    ]
    mock_path_exists.assert_has_calls(
        [call("/project/Cargo.lock"), call("/project/Cargo.toml")]
    )
    assert mock_path_exists.call_count == 2
    mock_open_file.assert_has_calls(
        [call("/project/Cargo.lock"), call("/project/Cargo.toml")]
    )
    assert mock_open_file.call_count == 2
    mock_download.assert_called_once_with(
        f"{CRATES_IO_API_BASE_URL}/regex",
        user_agent=DDLA_USER_AGENT,
    )
    mock_read_archive.assert_not_called()


def test_crates_io_cache_distinguishes_author_fetches(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager = _source_code_manager()
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=[True, False],
    )
    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        return_value=(
            '[[package]]\nname = "regex"\nversion = "1.13.0"\n'
            'source = "registry+https://github.com/rust-lang/crates.io-index"\n'
        ),
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded",
        side_effect=[
            _crate_response(
                "regex",
                "1.13.0",
                repository="https://github.com/rust-lang/regex",
            ),
            _crate_response(
                "regex",
                "1.13.0",
                repository="https://github.com/rust-lang/regex",
            ),
            b"crate archive",
        ],
    )
    mock_read_archive = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.read_tar_gz_text_file",
        return_value='[package]\nname = "regex"\nauthors = ["The Rust Developers"]\n',
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "regex",
        source_code_manager,
        local_project_path="/project",
    )

    result = strategy.augment_metadata(
        [
            _metadata(
                "regex",
                None,
                license=["MIT OR Apache-2.0"],
                copyright=["Existing Author"],
            ),
            _metadata("regex", None),
        ]
    )

    assert result == [
        _metadata(
            "regex",
            "1.13.0",
            origin="https://github.com/rust-lang/regex",
            license=["MIT OR Apache-2.0"],
            copyright=["Existing Author"],
        ),
        _metadata(
            "regex",
            "1.13.0",
            origin="https://github.com/rust-lang/regex",
            license=["MIT OR Apache-2.0"],
            copyright=["The Rust Developers"],
        ),
    ]
    mock_path_exists.assert_has_calls(
        [call("/project/Cargo.lock"), call("/project/Cargo.toml")]
    )
    assert mock_path_exists.call_count == 2
    mock_open_file.assert_called_once_with("/project/Cargo.lock")
    mock_download.assert_has_calls(
        [
            call(
                f"{CRATES_IO_API_BASE_URL}/regex",
                user_agent=DDLA_USER_AGENT,
            ),
            call(
                f"{CRATES_IO_API_BASE_URL}/regex",
                user_agent=DDLA_USER_AGENT,
            ),
            call(
                f"{CRATES_IO_API_BASE_URL}/regex/1.13.0/download",
                user_agent=DDLA_USER_AGENT,
            ),
        ]
    )
    assert mock_download.call_count == 3
    mock_read_archive.assert_called_once_with(
        b"crate archive",
        "regex-1.13.0/Cargo.toml",
        max_members=MAX_CRATES_IO_ARCHIVE_MEMBERS,
    )


@pytest.mark.parametrize(
    "metadata_version",
    [None, ">= 1.13.0,< 2.0.0"],
)
def test_unparseable_manifest_version_is_ignored(
    mocker: pytest_mock.MockFixture,
    metadata_version: str | None,
) -> None:
    source_code_manager = _source_code_manager()
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=[False, True],
    )
    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        return_value='[dependencies]\nregex = "not-semver"\n',
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded",
        side_effect=[
            _crate_response(
                "regex",
                "1.13.0",
                repository="https://github.com/rust-lang/regex",
            ),
            b"crate archive",
        ],
    )
    mock_read_archive = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.read_tar_gz_text_file",
        return_value='[package]\nname = "regex"\nauthors = ["The Rust Developers"]\n',
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "regex",
        source_code_manager,
        local_project_path="/project",
    )

    result = strategy.augment_metadata([_metadata("regex", metadata_version)])

    assert result == [_metadata("regex", metadata_version)]
    mock_path_exists.assert_has_calls(
        [call("/project/Cargo.lock"), call("/project/Cargo.toml")]
    )
    assert mock_path_exists.call_count == 2
    mock_open_file.assert_called_once_with("/project/Cargo.toml")
    mock_download.assert_not_called()
    mock_read_archive.assert_not_called()


def test_ambiguous_locked_versions_do_not_set_version_or_enrich(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager = _source_code_manager()
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=[True, False],
    )
    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        return_value=(
            '[[package]]\nname = "syn"\nversion = "1.0.109"\n'
            'source = "registry+https://github.com/rust-lang/crates.io-index"\n'
            "\n"
            '[[package]]\nname = "syn"\nversion = "2.0.104"\n'
            'source = "registry+https://github.com/rust-lang/crates.io-index"\n'
        ),
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded"
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "project",
        source_code_manager,
        local_project_path="/project",
    )

    result = strategy.augment_metadata([_metadata("syn", None)])

    assert result == [_metadata("syn", None)]
    mock_path_exists.assert_has_calls(
        [call("/project/Cargo.lock"), call("/project/Cargo.toml")]
    )
    assert mock_path_exists.call_count == 2
    mock_open_file.assert_called_once_with("/project/Cargo.lock")
    mock_download.assert_not_called()


@pytest.mark.parametrize(
    "manifest_requirement",
    ["2", "^1", "1.0.203", ">= 0.6.6", "=not-semver"],
)
def test_manifest_requirement_without_exact_version_is_not_enriched(
    mocker: pytest_mock.MockFixture,
    manifest_requirement: str,
) -> None:
    source_code_manager = _source_code_manager()
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=[False, True],
    )
    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        return_value=f'[dependencies]\nclap = "{manifest_requirement}"\n',
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded"
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "project",
        source_code_manager,
        local_project_path="/project",
    )

    result = strategy.augment_metadata([_metadata("clap", None)])

    assert result == [_metadata("clap", None)]
    mock_path_exists.assert_has_calls(
        [call("/project/Cargo.lock"), call("/project/Cargo.toml")]
    )
    assert mock_path_exists.call_count == 2
    mock_open_file.assert_called_once_with("/project/Cargo.toml")
    mock_download.assert_not_called()


@pytest.mark.parametrize(
    ("metadata_response", "expected_log"),
    [
        (OSError("network unavailable"), "Could not retrieve crates.io metadata"),
        (b"not-json", "Could not retrieve crates.io metadata"),
        (json.dumps([]).encode(), None),
        (json.dumps({"crate": {}, "versions": "invalid"}).encode(), None),
        (
            json.dumps(
                {
                    "crate": {"default_version": "2.0.0"},
                    "versions": [{"num": "3.0.0"}],
                }
            ).encode(),
            None,
        ),
    ],
)
def test_invalid_crates_io_metadata_is_ignored(
    mocker: pytest_mock.MockFixture,
    caplog: LogCaptureFixture,
    metadata_response: bytes | OSError,
    expected_log: str | None,
) -> None:
    source_code_manager = _source_code_manager()
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=[False, True],
    )
    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        return_value='[dependencies]\nregex = "=1.0.0"\n',
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded",
    )
    if isinstance(metadata_response, OSError):
        mock_download.side_effect = metadata_response
    else:
        mock_download.return_value = metadata_response
    mock_read_archive = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.read_tar_gz_text_file"
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "regex",
        source_code_manager,
        local_project_path="/project",
    )
    metadata = [_metadata("regex", "1.0.0")]

    with caplog.at_level(logging.WARNING):
        result = strategy.augment_metadata(metadata)

    assert result == metadata
    if expected_log is not None:
        assert expected_log in caplog.text
    mock_path_exists.assert_has_calls(
        [call("/project/Cargo.lock"), call("/project/Cargo.toml")]
    )
    assert mock_path_exists.call_count == 2
    mock_open_file.assert_called_once_with("/project/Cargo.toml")
    mock_download.assert_called_once_with(
        f"{CRATES_IO_API_BASE_URL}/regex",
        user_agent=DDLA_USER_AGENT,
    )
    mock_read_archive.assert_not_called()


@pytest.mark.parametrize(
    ("archive_result", "expected_copyright", "expected_log"),
    [
        (OSError("download failed"), [], "Could not retrieve crates.io authors"),
        (None, [], None),
        ("invalid toml =", [], "Could not retrieve crates.io authors"),
        ("[workspace]\nmembers = []\n", [], None),
        ('[package]\nname = "regex"\nauthors = "invalid"\n', [], None),
    ],
)
def test_author_metadata_failures_preserve_other_crate_metadata(
    mocker: pytest_mock.MockFixture,
    caplog: LogCaptureFixture,
    archive_result: str | OSError | None,
    expected_copyright: list[str],
    expected_log: str | None,
) -> None:
    source_code_manager = _source_code_manager()
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=[False, True],
    )
    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        return_value='[dependencies]\nregex = "=1.0.0"\n',
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded",
        side_effect=[
            _crate_response(
                "regex",
                "1.0.0",
                repository="https://github.com/rust-lang/regex",
            ),
            (
                OSError("download failed")
                if isinstance(archive_result, OSError)
                else b"crate archive"
            ),
        ],
    )
    mock_read_archive = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.read_tar_gz_text_file",
        return_value=archive_result if isinstance(archive_result, str) else None,
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "regex",
        source_code_manager,
        local_project_path="/project",
    )

    with caplog.at_level(logging.WARNING):
        result = strategy.augment_metadata([_metadata("regex", "1.0.0")])

    assert result == [
        _metadata(
            "regex",
            "1.0.0",
            origin="https://github.com/rust-lang/regex",
            license=["MIT OR Apache-2.0"],
            copyright=expected_copyright,
        )
    ]
    if expected_log is not None:
        assert expected_log in caplog.text
    mock_path_exists.assert_has_calls(
        [call("/project/Cargo.lock"), call("/project/Cargo.toml")]
    )
    assert mock_path_exists.call_count == 2
    mock_open_file.assert_called_once_with("/project/Cargo.toml")
    assert mock_download.call_count == 2
    if isinstance(archive_result, OSError):
        mock_read_archive.assert_not_called()
    else:
        mock_read_archive.assert_called_once_with(
            b"crate archive",
            "regex-1.0.0/Cargo.toml",
            max_members=MAX_CRATES_IO_ARCHIVE_MEMBERS,
        )


@pytest.mark.parametrize(
    ("filename", "content", "expected_log"),
    [
        ("Cargo.lock", "not valid =", "Failed to parse Cargo.lock"),
        ("Cargo.toml", "not valid =", "Failed to parse Cargo.toml"),
    ],
)
def test_invalid_cargo_file_is_ignored(
    mocker: pytest_mock.MockFixture,
    caplog: LogCaptureFixture,
    filename: str,
    content: str,
    expected_log: str,
) -> None:
    source_code_manager = _source_code_manager()
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        return_value=True,
    )

    def open_file(path: str) -> str:
        if path.endswith(filename):
            return content
        return "version = 4\n"

    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        side_effect=open_file,
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded"
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "project",
        source_code_manager,
        local_project_path="/project",
    )

    with caplog.at_level(logging.WARNING):
        result = strategy.augment_metadata([_metadata("regex", "1.0.0")])

    assert result == [_metadata("regex", "1.0.0")]
    assert expected_log in caplog.text
    mock_path_exists.assert_has_calls(
        [call("/project/Cargo.lock"), call("/project/Cargo.toml")]
    )
    assert mock_path_exists.call_count == 2
    mock_open_file.assert_has_calls(
        [call("/project/Cargo.lock"), call("/project/Cargo.toml")]
    )
    assert mock_open_file.call_count == 2
    mock_download.assert_not_called()


def test_ancestor_cargo_lock_scopes_to_selected_member_and_excludes_git_same_name(
    mocker: pytest_mock.MockFixture,
) -> None:
    cargo_run, cargo_real = _mock_cargo_workspace(mocker)
    source_code_manager = _source_code_manager()
    source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/project",
        branch="main",
        local_root_path="/cache/org-project",
        local_full_path="/cache/org-project/crates/member-a",
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.walk_directory",
        return_value=[("/cache/org-project/crates/member-a", [], ["Cargo.toml"])],
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=lambda path: path
        in {
            "/cache/org-project/Cargo.lock",
            "/cache/org-project/crates/member-a/Cargo.toml",
        },
    )
    workspace_cargo_lock = """
version = 4

[[package]]
name = "member-a"
version = "0.1.0"
dependencies = [
    "shared-crate 0.2.0 (git+https://github.com/org/shared-crate#abc123)",
    "serde 1.0.228 (registry+https://github.com/rust-lang/crates.io-index)",
]

[[package]]
name = "member-b"
version = "0.1.0"
dependencies = [
    "shared-crate 1.5.0 (registry+https://github.com/rust-lang/crates.io-index)",
    "other-only 2.0.0 (registry+https://github.com/rust-lang/crates.io-index)",
]

[[package]]
name = "shared-crate"
version = "0.2.0"
source = "git+https://github.com/org/shared-crate#abc123"

[[package]]
name = "shared-crate"
version = "1.5.0"
source = "registry+https://github.com/rust-lang/crates.io-index"

[[package]]
name = "serde"
version = "1.0.228"
source = "registry+https://github.com/rust-lang/crates.io-index"

[[package]]
name = "other-only"
version = "2.0.0"
source = "registry+https://github.com/rust-lang/crates.io-index"
"""
    member_a_manifest = """
[package]
name = "member-a"
version = "0.1.0"

[dependencies]
shared-crate = { git = "https://github.com/org/shared-crate" }
serde = "1.0"
"""
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        side_effect=lambda path: {
            "/cache/org-project/Cargo.lock": workspace_cargo_lock,
            "/cache/org-project/crates/member-a/Cargo.toml": member_a_manifest,
        }[path],
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded",
        side_effect=[
            _crate_response(
                "serde",
                "1.0.228",
                repository="https://github.com/serde-rs/serde",
            ),
            b"crate archive",
        ],
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.read_tar_gz_text_file",
        return_value='[package]\nname = "serde"\nauthors = ["Serde Developers"]\n',
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "https://github.com/org/project/tree/main/crates/member-a",
        source_code_manager,
    )

    result = strategy.augment_metadata(
        [
            mark_rust_metadata(_metadata("serde", None)),
            mark_rust_metadata(
                _metadata(
                    "shared-crate",
                    None,
                    origin="https://github.com/org/shared-crate",
                )
            ),
            mark_rust_metadata(_metadata("other-only", None)),
        ]
    )

    assert result == [
        _metadata(
            "serde",
            "1.0.228",
            origin="https://github.com/serde-rs/serde",
            license=["MIT OR Apache-2.0"],
            copyright=["Serde Developers"],
        ),
        _metadata(
            "shared-crate",
            None,
            origin="https://github.com/org/shared-crate",
        ),
        _metadata("other-only", None),
    ]
    assert mock_download.call_count == 2
    _assert_cargo_workspace(
        cargo_run, cargo_real, ["/cache/org-project/crates/member-a"]
    )


def test_ancestor_cargo_lock_ignores_unrelated_crates_when_member_unmatched(
    mocker: pytest_mock.MockFixture,
) -> None:
    cargo_run, cargo_real = _mock_cargo_workspace(mocker)
    source_code_manager = _source_code_manager()
    source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/project",
        branch="main",
        local_root_path="/cache/org-project",
        local_full_path="/cache/org-project/crates/orphan",
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.walk_directory",
        return_value=[("/cache/org-project/crates/orphan", [], ["Cargo.toml"])],
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=lambda path: path
        in {
            "/cache/org-project/Cargo.lock",
            "/cache/org-project/crates/orphan/Cargo.toml",
        },
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        side_effect=lambda path: {
            "/cache/org-project/Cargo.lock": (
                '[[package]]\nname = "serde"\nversion = "1.0.228"\n'
                'source = "registry+https://github.com/rust-lang/crates.io-index"\n'
            ),
            "/cache/org-project/crates/orphan/Cargo.toml": '[package]\nname = "orphan"\n',
        }[path],
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded"
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "https://github.com/org/project/tree/main/crates/orphan",
        source_code_manager,
    )

    result = strategy.augment_metadata([mark_rust_metadata(_metadata("serde", None))])

    assert result == [_metadata("serde", None)]
    mock_download.assert_not_called()
    _assert_cargo_workspace(cargo_run, cargo_real, ["/cache/org-project/crates/orphan"])


@pytest.mark.parametrize(
    "manifest_content",
    [
        None,
        "not valid toml =",
        "[workspace]\nmembers = []\n",
        "[package]\nversion = '0.1.0'\n",
    ],
)
def test_ancestor_cargo_lock_handles_missing_or_unusable_member_manifest(
    mocker: pytest_mock.MockFixture,
    manifest_content: str | None,
) -> None:
    cargo_run, cargo_real = _mock_cargo_workspace(mocker)
    source_code_manager = _source_code_manager()
    source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/project",
        branch="main",
        local_root_path="/cache/org-project",
        local_full_path="/cache/org-project/crates/sub",
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.walk_directory",
        return_value=[("/cache/org-project/crates/sub", [], ["Cargo.toml"])],
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=lambda path: path == "/cache/org-project/Cargo.lock"
        or (
            manifest_content is not None
            and path == "/cache/org-project/crates/sub/Cargo.toml"
        ),
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        side_effect=lambda path: (
            '[[package]]\nname = "serde"\nversion = "1.0.228"\n'
            'source = "registry+https://github.com/rust-lang/crates.io-index"\n'
            if path == "/cache/org-project/Cargo.lock"
            else (manifest_content or "")
        ),
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "https://github.com/org/project/tree/main/crates/sub",
        source_code_manager,
    )

    assert strategy.augment_metadata(
        [mark_rust_metadata(_metadata("serde", None))]
    ) == [_metadata("serde", None)]

    _assert_cargo_workspace(
        cargo_run,
        cargo_real,
        ["/cache/org-project/crates/sub"] if manifest_content is not None else [],
    )


def test_merging_multiple_workspace_members_preserves_non_crates_io_source(
    mocker: pytest_mock.MockFixture,
) -> None:
    cargo_run, cargo_real = _mock_cargo_workspace(mocker)
    source_code_manager = _source_code_manager()
    source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/project",
        branch="main",
        local_root_path="/cache/org-project",
        local_full_path="/cache/org-project/crates",
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.walk_directory",
        return_value=[
            ("/cache/org-project/crates/member-a", [], ["Cargo.toml"]),
            ("/cache/org-project/crates/member-b", [], ["Cargo.toml"]),
        ],
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=lambda path: path
        in {
            "/cache/org-project/Cargo.lock",
            "/cache/org-project/crates/member-a/Cargo.toml",
            "/cache/org-project/crates/member-b/Cargo.toml",
        },
    )
    workspace_lock = """
version = 4

[[package]]
name = "member-a"
version = "0.1.0"
dependencies = [
    "shared-crate 0.2.0 (git+https://github.com/org/shared-crate#abc123)",
]

[[package]]
name = "member-b"
version = "0.1.0"
dependencies = [
    "shared-crate 1.5.0 (registry+https://github.com/rust-lang/crates.io-index)",
    "serde 1.0.228 (registry+https://github.com/rust-lang/crates.io-index)",
]

[[package]]
name = "shared-crate"
version = "0.2.0"
source = "git+https://github.com/org/shared-crate#abc123"

[[package]]
name = "shared-crate"
version = "1.5.0"
source = "registry+https://github.com/rust-lang/crates.io-index"

[[package]]
name = "serde"
version = "1.0.228"
source = "registry+https://github.com/rust-lang/crates.io-index"
"""
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        side_effect=lambda path: {
            "/cache/org-project/Cargo.lock": workspace_lock,
            "/cache/org-project/crates/member-a/Cargo.toml": (
                '[package]\nname = "member-a"\nversion = "0.1.0"\n'
                '[dependencies]\nshared-crate = { git = "https://github.com/org/shared-crate" }\n'
            ),
            "/cache/org-project/crates/member-b/Cargo.toml": (
                '[package]\nname = "member-b"\nversion = "0.1.0"\n'
                '[dependencies]\nshared-crate = "=1.5.0"\nserde = "1.0"\n'
            ),
        }[path],
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded",
        side_effect=[
            _crate_response(
                "serde",
                "1.0.228",
                repository="https://github.com/serde-rs/serde",
            ),
            b"crate archive",
        ],
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.read_tar_gz_text_file",
        return_value='[package]\nname = "serde"\nauthors = ["Serde Developers"]\n',
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "https://github.com/org/project/tree/main/crates",
        source_code_manager,
    )

    result = strategy.augment_metadata(
        [
            mark_rust_metadata(_metadata("serde", None)),
            mark_rust_metadata(
                _metadata(
                    "shared-crate",
                    None,
                    origin="https://github.com/org/shared-crate",
                )
            ),
        ]
    )

    assert result == [
        _metadata(
            "serde",
            "1.0.228",
            origin="https://github.com/serde-rs/serde",
            license=["MIT OR Apache-2.0"],
            copyright=["Serde Developers"],
        ),
        _metadata(
            "shared-crate",
            None,
            origin="https://github.com/org/shared-crate",
        ),
    ]
    assert mock_download.call_count == 2
    _assert_cargo_workspace(
        cargo_run,
        cargo_real,
        ["/cache/org-project/crates/member-a", "/cache/org-project/crates/member-b"],
    )


def test_direct_ecosystem_rust_mode_preserves_root_crate_enrichment_with_lockfile(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager = _source_code_manager()
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=lambda path: path in {"/project/Cargo.lock", "/project/Cargo.toml"},
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        side_effect=lambda path: {
            "/project/Cargo.lock": (
                '[[package]]\nname = "serde"\nversion = "1.0.228"\n\n'
                '[[package]]\nname = "git-dep"\nversion = "0.1.0"\n'
                'source = "git+https://github.com/org/git-dep#abc"\n'
            ),
            "/project/Cargo.toml": (
                '[package]\nname = "serde"\nversion = "1.0.228"\n'
                '[dependencies]\ngit-dep = { git = "https://github.com/org/git-dep" }\n'
            ),
        }[path],
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded",
        side_effect=[
            _crate_response(
                "serde",
                "1.0.228",
                repository="https://github.com/serde-rs/serde",
            ),
            b"crate archive",
        ],
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.read_tar_gz_text_file",
        return_value='[package]\nname = "serde"\nauthors = ["Serde Developers"]\n',
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "serde",
        source_code_manager,
        local_project_path="/project",
    )

    result = strategy.augment_metadata(
        [
            _metadata("serde", "1.0.228"),
            _metadata("git-dep", "0.1.0", origin="https://github.com/org/git-dep"),
        ]
    )

    assert result == [
        _metadata(
            "serde",
            "1.0.228",
            origin="https://github.com/serde-rs/serde",
            license=["MIT OR Apache-2.0"],
            copyright=["Serde Developers"],
        ),
        _metadata("git-dep", "0.1.0", origin="https://github.com/org/git-dep"),
    ]
    assert mock_download.call_count == 2


@pytest.mark.parametrize(
    "unused_source",
    [
        'git = "https://github.com/serde-rs/serde"',
        'path = "unused-serde"',
    ],
    ids=["git", "path"],
)
@pytest.mark.parametrize("local_project", [False, True], ids=["repository", "local"])
def test_unused_workspace_alias_does_not_block_locked_registry_enrichment(
    mocker: pytest_mock.MockFixture,
    unused_source: str,
    local_project: bool,
) -> None:
    root = "/cache/org-project"
    prefix = (
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy."
    )
    source_code_manager = _source_code_manager()
    mock_walk = mocker.patch(
        prefix + "walk_directory",
        return_value=[(root, [], ["Cargo.toml", "Cargo.lock"])],
    )
    mock_join = mocker.patch(
        prefix + "path_join", side_effect=lambda *parts: "/".join(parts)
    )
    mock_normalize = mocker.patch(prefix + "normalize_path", side_effect=lambda p: p)
    files = {
        root
        + "/Cargo.lock": (
            '[[package]]\nname = "app"\nversion = "0.1.0"\n'
            'dependencies = ["serde"]\n\n'
            '[[package]]\nname = "serde"\nversion = "1.0.228"\n'
            'source = "registry+https://github.com/rust-lang/crates.io-index"\n'
        ),
        root
        + "/Cargo.toml": (
            '[package]\nname = "app"\nversion = "0.1.0"\n'
            '[dependencies]\nserde = "1"\n'
            "[workspace.dependencies]\n"
            f'unused-serde = {{ package = "serde", {unused_source} }}\n'
        ),
    }
    mock_exists = mocker.patch(prefix + "path_exists", side_effect=files.__contains__)
    mock_open = mocker.patch(prefix + "open_file", side_effect=files.__getitem__)
    mock_download = mocker.patch(
        prefix + "download_bounded",
        side_effect=[
            _crate_response(
                "serde", "1.0.228", repository="https://github.com/serde-rs/serde"
            ),
            b"crate archive",
        ],
    )
    mock_archive = mocker.patch(
        prefix + "read_tar_gz_text_file",
        return_value='[package]\nname = "serde"\nauthors = ["Serde Developers"]\n',
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "https://github.com/org/project",
        source_code_manager,
        local_project_path=root if local_project else None,
    )

    result = strategy.augment_metadata([mark_rust_metadata(_metadata("serde", None))])

    assert result == [
        _metadata(
            "serde",
            "1.0.228",
            origin="https://github.com/serde-rs/serde",
            license=["MIT OR Apache-2.0"],
            copyright=["Serde Developers"],
        )
    ]
    if local_project:
        source_code_manager.get_code.assert_not_called()
        mock_walk.assert_not_called()
    else:
        source_code_manager.get_code.assert_called_once_with(
            "https://github.com/org/project"
        )
        mock_walk.assert_called_once_with(root)
    join_calls = [call(root, "Cargo.lock"), call(root, "Cargo.toml")]
    exists_calls = [call(root + "/Cargo.lock"), call(root + "/Cargo.toml")]
    normalize_calls = [call(root)]
    if unused_source.startswith("path"):
        join_calls.extend(
            [call(root, "unused-serde"), call(root + "/unused-serde", "Cargo.toml")]
        )
        exists_calls.append(call(root + "/unused-serde/Cargo.toml"))
        normalize_calls.append(call(root + "/unused-serde"))
    for mocked, expected_calls in [
        (mock_join, join_calls),
        (mock_exists, exists_calls),
        (mock_open, [call(root + "/Cargo.lock"), call(root + "/Cargo.toml")]),
        (mock_normalize, normalize_calls),
        (
            mock_download,
            [
                call(f"{CRATES_IO_API_BASE_URL}/serde", user_agent=DDLA_USER_AGENT),
                call(
                    f"{CRATES_IO_API_BASE_URL}/serde/1.0.228/download",
                    user_agent=DDLA_USER_AGENT,
                ),
            ],
        ),
    ]:
        mocked.assert_has_calls(expected_calls)
        assert mocked.call_count == len(expected_calls)
    mock_archive.assert_called_once_with(
        b"crate archive",
        "serde-1.0.228/Cargo.toml",
        max_members=MAX_CRATES_IO_ARCHIVE_MEMBERS,
    )


@pytest.mark.parametrize(
    "non_registry_source",
    [
        'git = "https://github.com/serde-rs/serde"',
        'path = "local-serde"',
    ],
    ids=["git", "path"],
)
def test_manifest_source_conflicts_remain_blocked_without_a_lockfile(
    mocker: pytest_mock.MockFixture, non_registry_source: str
) -> None:
    root = "/project"
    prefix = (
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy."
    )
    source_code_manager = _source_code_manager()
    mock_join = mocker.patch(
        prefix + "path_join", side_effect=lambda *parts: "/".join(parts)
    )
    mock_normalize = mocker.patch(prefix + "normalize_path", side_effect=lambda p: p)
    mock_exists = mocker.patch(
        prefix + "path_exists", side_effect=lambda p: p == root + "/Cargo.toml"
    )
    mock_open = mocker.patch(
        prefix + "open_file",
        return_value=(
            '[package]\nname = "app"\nversion = "0.1.0"\n'
            "[dependencies]\n"
            'registry-serde = { package = "serde", version = "=1.0.228" }\n'
            f'other-serde = {{ package = "serde", {non_registry_source} }}\n'
        ),
    )
    mock_download = mocker.patch(prefix + "download_bounded")
    strategy = RustCratesIoMetadataCollectionStrategy(
        "app", source_code_manager, local_project_path=root
    )

    assert strategy.augment_metadata([_metadata("serde", None)]) == [
        _metadata("serde", None)
    ]

    source_code_manager.get_code.assert_not_called()
    mock_open.assert_called_once_with(root + "/Cargo.toml")
    mock_download.assert_not_called()
    join_calls = [call(root, "Cargo.lock"), call(root, "Cargo.toml")]
    exists_calls = [call(root + "/Cargo.lock"), call(root + "/Cargo.toml")]
    normalize_calls = [call(root)]
    if non_registry_source.startswith("path"):
        join_calls.extend(
            [call(root, "local-serde"), call(root + "/local-serde", "Cargo.toml")]
        )
        exists_calls.append(call(root + "/local-serde/Cargo.toml"))
        normalize_calls.append(call(root + "/local-serde"))
    for mocked, expected_calls in [
        (mock_join, join_calls),
        (mock_exists, exists_calls),
        (mock_normalize, normalize_calls),
    ]:
        mocked.assert_has_calls(expected_calls)
        assert mocked.call_count == len(expected_calls)


def test_rust_crates_io_preserves_registry_version_when_same_name_has_non_registry_entry(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager = _source_code_manager()
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=lambda path: path in {"/project/Cargo.lock", "/project/Cargo.toml"},
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        side_effect=lambda path: {
            "/project/Cargo.lock": (
                '[[package]]\nname = "mixed"\nversion = "1.0.0"\n'
                'source = "registry+https://github.com/rust-lang/crates.io-index"\n\n'
                '[[package]]\nname = "mixed"\nversion = "2.0.0"\n'
                'source = "git+https://github.com/org/mixed#abc"\n'
            ),
            "/project/Cargo.toml": '[package]\nname = "app"\nversion = "0.1.0"\n',
        }[path],
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded",
        side_effect=[
            _crate_response(
                "mixed",
                "1.0.0",
                repository="https://github.com/org/mixed",
            ),
            b"crate archive",
        ],
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.read_tar_gz_text_file",
        return_value='[package]\nname = "mixed"\nauthors = ["Mixed Authors"]\n',
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "app",
        source_code_manager,
        local_project_path="/project",
    )

    result = strategy.augment_metadata(
        [
            _metadata("mixed", "1.0.0"),
            _metadata("mixed", "2.0.0", origin="https://github.com/org/mixed"),
            _metadata("mixed", None),
        ]
    )

    assert result == [
        _metadata(
            "mixed",
            "1.0.0",
            origin="https://github.com/org/mixed",
            license=["MIT OR Apache-2.0"],
            copyright=["Mixed Authors"],
        ),
        _metadata("mixed", "2.0.0", origin="https://github.com/org/mixed"),
        _metadata("mixed", None),
    ]
    assert mock_download.call_count == 2


@pytest.mark.parametrize(
    "spec, expected",
    [
        ("serde", ("serde", None, None)),
        ("  serde 1.0.0  ", ("serde", "1.0.0", None)),
        (
            "serde 1.0.0 (registry+https://github.com/rust-lang/crates.io-index)",
            ("serde", "1.0.0", "registry+https://github.com/rust-lang/crates.io-index"),
        ),
        (
            "serde 1.0.0 (git+https://example.com/a b)",
            ("serde", "1.0.0", "git+https://example.com/a b"),
        ),
        ("serde 1.0.0 no-parens", ("serde", "1.0.0", None)),
        ("serde 1.0.0 (unclosed", ("serde", "1.0.0", None)),
        ("serde 1.0.0 unopened)", ("serde", "1.0.0", None)),
    ],
)
def test_parse_cargo_lock_dependency_spec_variants(
    spec: str,
    expected: tuple[str, str | None, str | None],
) -> None:
    strategy = RustCratesIoMetadataCollectionStrategy(
        "app", _source_code_manager(), local_project_path="/project"
    )
    assert strategy._parse_cargo_lock_dependency_spec(spec) == expected


@pytest.mark.parametrize(
    "exists, content, expected",
    [
        (False, "", None),
        (True, "not valid toml [[[", None),
        (True, 'package = "not-a-dict"\n', None),
        (True, "[package]\nversion = '1.0.0'\n", None),
        (
            True,
            '[package]\nname = "member"\nversion = { workspace = true }\n',
            ("member", None),
        ),
        (
            True,
            '[package]\nname = "member"\nversion = "0.2.0"\n',
            ("member", "0.2.0"),
        ),
    ],
)
def test_get_project_root_package_identity_variants(
    mocker: pytest_mock.MockFixture,
    exists: bool,
    content: str,
    expected: tuple[str, str | None] | None,
) -> None:
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        return_value=exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        return_value=content,
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "app", _source_code_manager(), local_project_path="/project"
    )
    assert strategy._get_project_root_package_identity("/project") == expected


def test_select_lockfile_packages_handles_versions_sources_and_cycles(
    mocker: pytest_mock.MockFixture,
) -> None:
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        return_value=True,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        return_value='[package]\nname = "member"\nversion = "0.2.0"\n',
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "app", _source_code_manager(), local_project_path="/project"
    )
    packages: list[dict[str, object]] = [
        {"name": "member", "version": "0.1.0", "dependencies": ["wrong-dep"]},
        {
            "name": "member",
            "version": "0.2.0",
            "dependencies": [
                123,  # non-str ignored
                "dep 1.0.0 (registry+https://github.com/rust-lang/crates.io-index)",
                "member 0.2.0",  # cycle back to root
            ],
        },
        {
            "name": "dep",
            "version": "1.0.0",
            "source": "registry+https://github.com/rust-lang/crates.io-index",
            "dependencies": "not-a-list",
        },
        {
            "name": "dep",
            "version": "2.0.0",
            "source": "registry+https://github.com/rust-lang/crates.io-index",
        },
        {
            "name": "dep",
            "version": "1.0.0",
            "source": "git+https://github.com/org/dep",
        },
        {"name": "wrong-dep", "version": "0.1.0"},
        {"name": 999, "version": "0.1.0"},
    ]

    selected = strategy._select_lockfile_packages(
        packages, "/project", is_ancestor_lock=True
    )

    assert [(p["name"], p["version"], p.get("source")) for p in selected] == [
        ("member", "0.2.0", None),
        ("dep", "1.0.0", "registry+https://github.com/rust-lang/crates.io-index"),
    ]


def test_rust_crates_io_skips_ambiguous_same_version_mixed_source_crate(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager = _source_code_manager()
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_join",
        side_effect=lambda *parts: "/".join(parts),
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.path_exists",
        side_effect=lambda path: path in {"/project/Cargo.lock", "/project/Cargo.toml"},
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.open_file",
        side_effect=lambda path: {
            "/project/Cargo.lock": (
                '[[package]]\nname = "dup"\nversion = "1.0.0"\n'
                'source = "registry+https://github.com/rust-lang/crates.io-index"\n\n'
                '[[package]]\nname = "dup"\nversion = "1.0.0"\n'
                'source = "git+https://github.com/org/dup#abc"\n'
            ),
            "/project/Cargo.toml": '[package]\nname = "app"\nversion = "0.1.0"\n',
        }[path],
    )
    mock_download = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy.download_bounded",
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "app",
        source_code_manager,
        local_project_path="/project",
    )

    result = strategy.augment_metadata([_metadata("dup", "1.0.0")])

    assert result == [_metadata("dup", "1.0.0")]
    mock_download.assert_not_called()


def _assert_ancestor_dependency_enrichment(
    mocker: pytest_mock.MockFixture,
    lockfile: str,
    member_manifest: str = '[package]\nname = "member"\nversion = "0.1.0"\n',
) -> None:
    cargo_run, cargo_real = _mock_cargo_workspace(mocker)
    member_path = "/cache/org-project/member"
    top_package = "https://github.com/org/project/tree/main/member"
    source_code_manager = _source_code_manager()
    source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/project",
        branch="main",
        local_root_path="/cache/org-project",
        local_full_path=member_path,
    )
    prefix = (
        "dd_license_attribution.metadata_collector.strategies."
        "rust_crates_io_collection_strategy."
    )
    mock_walk = mocker.patch(
        prefix + "walk_directory",
        return_value=[(member_path, [], ["Cargo.toml"])],
    )
    mock_exists = mocker.patch(
        prefix + "path_exists",
        side_effect=lambda path: path
        in {"/cache/org-project/Cargo.lock", member_path + "/Cargo.toml"},
    )
    mock_open = mocker.patch(
        prefix + "open_file",
        side_effect={
            "/cache/org-project/Cargo.lock": lockfile,
            member_path + "/Cargo.toml": member_manifest,
        }.__getitem__,
    )
    mock_download = mocker.patch(
        prefix + "download_bounded",
        return_value=_crate_response(
            "leaf", "1.0.0", repository="https://github.com/org/leaf"
        ),
    )
    strategy = RustCratesIoMetadataCollectionStrategy(top_package, source_code_manager)

    result = strategy.augment_metadata(
        [
            mark_rust_metadata(_metadata("leaf", None, copyright=["Existing authors"])),
            mark_rust_metadata(_metadata("unrelated-only", None)),
        ]
    )

    assert result == [
        _metadata(
            "leaf",
            "1.0.0",
            origin="https://github.com/org/leaf",
            license=["MIT OR Apache-2.0"],
            copyright=["Existing authors"],
        ),
        _metadata("unrelated-only", None),
    ]
    source_code_manager.get_code.assert_called_once_with(top_package)
    mock_walk.assert_called_once_with(member_path)
    mock_exists.assert_has_calls(
        [
            call(member_path + "/Cargo.toml"),
            call("/cache/org-project/Cargo.lock"),
            call(member_path + "/Cargo.toml"),
            call(member_path + "/Cargo.toml"),
        ]
    )
    assert mock_exists.call_count == 4
    mock_open.assert_has_calls(
        [
            call("/cache/org-project/Cargo.lock"),
            call(member_path + "/Cargo.toml"),
            call(member_path + "/Cargo.toml"),
        ]
    )
    assert mock_open.call_count == 3
    mock_download.assert_called_once_with(
        f"{CRATES_IO_API_BASE_URL}/leaf", user_agent=DDLA_USER_AGENT
    )
    _assert_cargo_workspace(cargo_run, cargo_real, ["/cache/org-project/member"])


@pytest.mark.parametrize(
    "version_declaration, duplicate_root",
    [
        ("version.workspace = true", True),
        ('version = "0.1.0"', True),
        ("version.workspace = true", False),
    ],
    ids=["inherited-ambiguous", "explicit-version", "inherited-unambiguous"],
)
@pytest.mark.parametrize("reverse_roots", [False, True], ids=["forward", "reverse"])
def test_ancestor_lockfile_root_identity_does_not_merge_unrelated_graphs(
    mocker: pytest_mock.MockFixture,
    version_declaration: str,
    duplicate_root: bool,
    reverse_roots: bool,
) -> None:
    roots = [
        '[[package]]\nname = "member"\nversion = "0.1.0"\n'
        'dependencies = ["leaf 1.0.0"]\n'
    ]
    if duplicate_root:
        roots.append(
            '[[package]]\nname = "member"\nversion = "0.2.0"\n'
            'dependencies = ["leaf 2.0.0", "unrelated-only"]\n'
        )
    if reverse_roots:
        roots.reverse()
    lockfile = "version = 4\n\n" + "\n".join(roots) + """
[[package]]
name = "leaf"
version = "1.0.0"
source = "registry+https://github.com/rust-lang/crates.io-index"

[[package]]
name = "leaf"
version = "2.0.0"
source = "registry+https://github.com/rust-lang/crates.io-index"

[[package]]
name = "unrelated-only"
version = "1.0.0"
source = "registry+https://github.com/rust-lang/crates.io-index"
"""
    requirement = (
        "=1.0.0"
        if duplicate_root and version_declaration == "version.workspace = true"
        else "1"
    )
    _assert_ancestor_dependency_enrichment(
        mocker,
        lockfile,
        member_manifest=(
            f'[package]\nname = "member"\n{version_declaration}\n'
            f'[dependencies]\nleaf = "{requirement}"\n'
        ),
    )


@pytest.mark.parametrize("git_query", ["", "?branch=release", "?rev=abc123"])
@pytest.mark.parametrize("edge_fragment", ["", "#abc123"])
def test_ancestor_git_dependency_enriches_transitive_registry_crate(
    mocker: pytest_mock.MockFixture,
    git_query: str,
    edge_fragment: str,
) -> None:
    _assert_ancestor_dependency_enrichment(
        mocker,
        f"""
version = 4

[[package]]
name = "member"
version = "0.1.0"
dependencies = ["shared 1.0.0 (git+https://github.com/org/shared{git_query}{edge_fragment})"]

[[package]]
name = "shared"
version = "1.0.0"
source = "git+https://github.com/org/shared{git_query}#abc123"
dependencies = ["leaf 1.0.0"]

[[package]]
name = "shared"
version = "1.0.0"
source = "git+https://github.com/org/shared?branch=other#def456"
dependencies = ["leaf 2.0.0", "unrelated-only"]

[[package]]
name = "shared"
version = "1.0.0"

[[package]]
name = "leaf"
version = "1.0.0"
source = "registry+https://github.com/rust-lang/crates.io-index"

[[package]]
name = "leaf"
version = "2.0.0"
source = "registry+https://github.com/rust-lang/crates.io-index"

[[package]]
name = "unrelated-only"
version = "1.0.0"
source = "registry+https://github.com/rust-lang/crates.io-index"
""",
    )


@pytest.mark.parametrize(
    "unrelated_source",
    [
        "registry+https://github.com/rust-lang/crates.io-index",
        "git+https://github.com/org/shared#abc123",
    ],
)
def test_ancestor_path_dependency_excludes_same_version_other_sources(
    mocker: pytest_mock.MockFixture,
    unrelated_source: str,
) -> None:
    _assert_ancestor_dependency_enrichment(
        mocker,
        f"""
version = 4

[[package]]
name = "member"
version = "0.1.0"
dependencies = ["left", "right"]

[[package]]
name = "left"
version = "0.1.0"
dependencies = ["shared 1.0.0"]

[[package]]
name = "right"
version = "0.1.0"
dependencies = ["shared 1.0.0"]

[[package]]
name = "shared"
version = "1.0.0"
dependencies = ["leaf 1.0.0"]

[[package]]
name = "shared"
version = "1.0.0"
source = "{unrelated_source}"
dependencies = ["leaf 2.0.0", "unrelated-only"]

[[package]]
name = "leaf"
version = "1.0.0"
source = "registry+https://github.com/rust-lang/crates.io-index"

[[package]]
name = "leaf"
version = "2.0.0"
source = "registry+https://github.com/rust-lang/crates.io-index"

[[package]]
name = "unrelated-only"
version = "1.0.0"
source = "registry+https://github.com/rust-lang/crates.io-index"
""",
    )


@pytest.mark.parametrize("dependency_spec", ["shared", "shared 1.0.0"])
def test_ancestor_source_less_registry_dependency_still_enriches(
    mocker: pytest_mock.MockFixture,
    dependency_spec: str,
) -> None:
    _assert_ancestor_dependency_enrichment(
        mocker,
        f"""
version = 4

[[package]]
name = "member"
version = "0.1.0"
dependencies = ["{dependency_spec}"]

[[package]]
name = "shared"
version = "1.0.0"
source = "registry+https://github.com/rust-lang/crates.io-index"
dependencies = ["leaf"]

[[package]]
name = "leaf"
version = "1.0.0"
source = "registry+https://github.com/rust-lang/crates.io-index"

[[package]]
name = "unrelated-only"
version = "1.0.0"
source = "registry+https://github.com/rust-lang/crates.io-index"
""",
    )


@pytest.mark.parametrize(
    "cargo_case", ["ok", "failed", "empty", "unavailable", "outside", "no-lock"]
)
@pytest.mark.parametrize(
    "stale_directory", ["/checkout/crates", "/checkout/crates/member"]
)
def test_scoped_member_uses_cargo_workspace_lock_instead_of_nearer_stale_lock(
    mocker: pytest_mock.MockFixture, stale_directory: str, cargo_case: str
) -> None:
    module = "dd_license_attribution.metadata_collector.strategies.rust_crates_io_collection_strategy."
    project = "/checkout/crates/member"
    scm = _source_code_manager()
    scm.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/project",
        branch="main",
        local_root_path="/checkout",
        local_full_path=project,
    )
    walk = mocker.patch(
        module + "walk_directory", return_value=[(project, [], ["Cargo.toml"])]
    )
    join = mocker.patch(module + "path_join", side_effect=posixpath.join)
    normalize = mocker.patch(module + "normalize_path", side_effect=posixpath.normpath)
    real = mocker.patch(module + "real_path", side_effect=posixpath.normpath)
    files = {
        "/checkout/Cargo.toml": '[workspace]\nmembers=["crates/member"]\n',
        project
        + "/Cargo.toml": '[package]\nname="member"\nversion="1.0.0"\n[dependencies]\nserde="1"\n',
        "/checkout/Cargo.lock": """[[package]]
name = "member"
version = "1.0.0"
dependencies = ["serde 1.0.228"]
[[package]]
name = "serde"
version = "1.0.228"
source = "registry+https://github.com/rust-lang/crates.io-index"
""",
        stale_directory
        + "/Cargo.lock": '[[package]]\nname="unrelated"\nversion="0.1.0"\n',
    }
    if cargo_case == "no-lock":
        files.pop("/checkout/Cargo.lock")
    exists = mocker.patch(
        module + "path_exists", side_effect=lambda path: path in files
    )
    read = mocker.patch(module + "open_file", side_effect=files.__getitem__)
    run = mocker.patch(
        module + "run_command_with_check",
        return_value=(
            1 if cargo_case == "failed" else 0,
            (
                ""
                if cargo_case == "empty"
                else (
                    "/outside/Cargo.toml\n"
                    if cargo_case == "outside"
                    else "/checkout/Cargo.toml\n"
                )
            ),
            "",
        ),
        side_effect=(
            OSError("Cargo unavailable") if cargo_case == "unavailable" else None
        ),
    )
    download = mocker.patch(
        module + "download_bounded",
        return_value=_crate_response(
            "serde", "1.0.228", repository="https://github.com/serde-rs/serde"
        ),
    )
    strategy = RustCratesIoMetadataCollectionStrategy(
        "https://github.com/org/project/tree/main/crates/member", scm
    )

    rows = strategy.augment_metadata(
        [mark_rust_metadata(_metadata("serde", None, copyright=["Serde Developers"]))]
    )

    if cargo_case == "ok":
        assert rows == [
            _metadata(
                "serde",
                "1.0.228",
                origin="https://github.com/serde-rs/serde",
                license=["MIT OR Apache-2.0"],
                copyright=["Serde Developers"],
            )
        ]
    else:
        assert rows == [_metadata("serde", None, copyright=["Serde Developers"])]
    run.assert_called_once_with(
        ["cargo", "locate-project", "--workspace", "--message-format", "plain"],
        cwd=project,
        timeout=30,
    )
    if cargo_case == "ok":
        read.assert_any_call("/checkout/Cargo.lock")
        download.assert_called_once_with(
            "https://crates.io/api/v1/crates/serde", user_agent=DDLA_USER_AGENT
        )
    else:
        assert mocker.call("/checkout/Cargo.lock") not in read.call_args_list
        download.assert_not_called()
    assert mocker.call(stale_directory + "/Cargo.lock") not in read.call_args_list
    scm.get_code.assert_called_once_with(
        "https://github.com/org/project/tree/main/crates/member"
    )
    walk.assert_called_once_with(project)
    exists.assert_any_call(project + "/Cargo.toml")
    join.assert_any_call(project, "Cargo.toml")
    normalize.assert_any_call(project)
    if cargo_case in {"ok", "no-lock", "outside"}:
        real.assert_any_call(
            "/outside/Cargo.toml/.."
            if cargo_case == "outside"
            else "/checkout/Cargo.toml/.."
        )
    else:
        real.assert_not_called()
