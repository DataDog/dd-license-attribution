# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2024-present Datadog, Inc.

import json
import os
from collections.abc import Callable
from typing import Any
from unittest.mock import call

import pytest
import pytest_mock

from dd_license_attribution.artifact_management.artifact_manager import (
    SourceCodeReference,
)
from dd_license_attribution.artifact_management.go_package_resolver import (
    SYNTHETIC_MODULE_NAME,
)
from dd_license_attribution.metadata_collector.metadata import Metadata
from dd_license_attribution.metadata_collector.project_scope import ProjectScope
from dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy import (
    GoPkgMetadataCollectionStrategy,
)
from dd_license_attribution.metadata_collector.strategies.override_strategy import (
    OverrideCollectionStrategy,
    OverrideRule,
    OverrideTargetField,
    OverrideType,
)


def test_gopkg_collection_strategy_do_not_decrement_list_of_dependencies_if_not_go_related(
    mocker: pytest_mock.MockFixture,
) -> None:
    mock_source_code_manager = mocker.Mock()
    mock_source_code_manager.get_canonical_urls.return_value = ("package1", None)
    mock_source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/package1",
        branch="main",
        local_root_path="cache_dir/org_package1",
        local_full_path="cache_dir/org_package1",
    )
    strategy = GoPkgMetadataCollectionStrategy(
        "package1", mock_source_code_manager, ProjectScope.ALL
    )

    initial_metadata = [
        Metadata(
            name="package1",
            origin=None,
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
        Metadata(
            name="package3",
            origin=None,
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    assert result == initial_metadata


def test_gopkg_collection_strategy_adds_gopkg_metadata_to_list_of_dependencies(
    mocker: pytest_mock.MockFixture,
) -> None:
    mock_source_code_manager = mocker.Mock()
    mock_source_code_manager.get_canonical_urls.return_value = (
        "https://github.com/org/package1",
        None,
    )
    strategy = GoPkgMetadataCollectionStrategy(
        "https://github.com/org/package1", mock_source_code_manager, ProjectScope.ALL
    )

    mock_source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/package1",
        branch="main",
        local_root_path="cache_dir/org_package1",
        local_full_path="cache_dir/org_package1",
    )

    mock_walk_directory = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.walk_directory"
    )
    mock_walk_directory.return_value = [
        ("org_package1", ["package3", "ignore"], ["go.mod", "test"]),
        ("org_package1/package3", [], ["go.mod", "license"]),
        ("org_package1/ignore", [], ["license"]),
    ]

    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command"
    )

    deps_list_json_1 = """
{
    "ImportPath": "github.com/org/package1",
    "Module": {
        "Path": "github.com/org/package1",
        "Main": true,
        "Version": "v1.0",
        "Dir": "/tmp/go/pkg/mod/github.com/org/package1@v1.0"
    }
}
{
    "ImportPath": "github.com/org/package1/package5/foo",
    "Module": {
        "Path": "github.com/org/package1/package5",
        "Dir": "/tmp/go/pkg/mod/github.com/org/package5"
    }
}
{
    "ImportPath": "bytes",
    "Standard": true
}"""

    deps_list_json_3 = """
{
    "ImportPath": "github.com/org/package1/package3",
    "Module": {
        "Path": "github.com/org/package1/package3",
        "Main": true,
        "Version": "v1.0",
        "Dir": "/tmp/go/pkg/mod/github.com/org/package1@v1.0/package3"
    }
}
{
    "ImportPath": "github.com/org/package4",
    "Module": {
        "Path": "github.com/org/package4",
        "Version": "v1.2.3",
        "Dir": "/tmp/go/pkg/mod/github.com/org/package4@v1.2.3"
    }
}"""

    branch_detection_output = (
        "ref: refs/heads/main\tHEAD\n72a11341aa684010caf1ca5dee779f0e7e84dfe9\tHEAD\n"
    )

    mock_output_from_command.side_effect = [
        deps_list_json_1,
        deps_list_json_3,
        branch_detection_output,
    ]

    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.open_file",
        return_value="module github.com/org/package1",
    )

    initial_metadata = [
        Metadata(
            name="github.com/org/package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=["Apache-2.0"],
            version=None,
            copyright=[],
        ),
        Metadata(
            name="package2",
            origin="package2_origin",
            local_src_path=None,
            license=["MIT"],
            version="1.2",
            copyright=["Datadog Inc."],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    expected_metadata = [
        Metadata(
            name="github.com/org/package1",
            origin="https://github.com/org/package1",
            local_src_path="/tmp/go/pkg/mod/github.com/org/package1@v1.0",
            license=["Apache-2.0"],
            version="v1.0",
            copyright=[],
        ),
        Metadata(
            name="package2",
            origin="package2_origin",
            local_src_path=None,
            license=["MIT"],
            version="1.2",
            copyright=["Datadog Inc."],
        ),
        Metadata(
            name="github.com/org/package1/package5",
            version=None,
            origin="https://github.com/org/package1/tree/main/package5",
            local_src_path="/tmp/go/pkg/mod/github.com/org/package5",
            license=[],
            copyright=[],
        ),
        Metadata(
            name="github.com/org/package1/package3",
            origin="https://github.com/org/package1/tree/main/package3",
            local_src_path="/tmp/go/pkg/mod/github.com/org/package1@v1.0/package3",
            license=[],
            version="v1.0",
            copyright=[],
        ),
        Metadata(
            name="github.com/org/package4",
            origin="https://github.com/org/package4",
            local_src_path="/tmp/go/pkg/mod/github.com/org/package4@v1.2.3",
            license=[],
            version="v1.2.3",
            copyright=[],
        ),
    ]

    assert result == expected_metadata

    mock_source_code_manager.get_code.assert_called_once_with(
        "https://github.com/org/package1"
    )
    mock_walk_directory.assert_called_once_with("cache_dir/org_package1")
    mock_output_from_command.assert_has_calls(
        [
            mocker.call(
                ["go", "list", "-json", "all"],
                cwd="org_package1",
                env={"GOTOOLCHAIN": "auto"},
            ),
            mocker.call(
                ["go", "list", "-json", "all"],
                cwd="org_package1/package3",
                env={"GOTOOLCHAIN": "auto"},
            ),
            mocker.call(
                [
                    "git",
                    "ls-remote",
                    "--symref",
                    "https://github.com/org/package1",
                    "HEAD",
                ]
            ),
        ]
    )
    mock_open_file.assert_has_calls(
        [call("org_package1/go.mod"), call("org_package1/package3/go.mod")]
    )


def test_gopkg_collection_strategy_adds_gopkg_metadata_to_list_of_dependencies_but_skips_example_projects(
    mocker: pytest_mock.MockFixture,
) -> None:
    mock_source_code_manager = mocker.Mock()
    mock_source_code_manager.get_canonical_urls.return_value = (
        "https://github.com/org/package1",
        None,
    )
    strategy = GoPkgMetadataCollectionStrategy(
        "https://github.com/org/package1", mock_source_code_manager, ProjectScope.ALL
    )

    mock_source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/package1",
        branch="main",
        local_root_path="cache_dir/org_package1",
        local_full_path="cache_dir/org_package1",
    )

    mock_walk_directory = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.walk_directory"
    )
    mock_walk_directory.return_value = [
        ("org_package1", ["src", "examples"], ["go.mod"]),
        ("org_package1/src", [], ["go.mod"]),
        ("org_package1/examples", [], ["go.mod"]),
    ]

    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.open_file",
        side_effect=[
            "module github.com/org/package1",
            "module github.com/org/package1/src",
            """
module github.com/org/package1/examples
require github.com/org/package1 v1.0
""",
        ],
    )

    deps_list_json_top = """
{
    "ImportPath": "github.com/org/package1",
    "Module": {
        "Path": "github.com/org/package1",
        "Main": true,
        "Version": "v1.0",
        "Dir": "/tmp/go/pkg/mod/github.com/org/package1@v1.0"
    }
}
{
    "ImportPath": "github.com/org/package1/src/foo",
    "Module": {
        "Path": "github.com/org/package1/src",
        "Version": "v1.0",
        "Dir": "/tmp/go/pkg/mod/github.com/org/package1/src"
    }
}"""
    deps_list_json_src = """
{
    "ImportPath": "github.com/org/package1/src",
    "Module": {
        "Path": "github.com/org/package1/src",
        "Main": true,
        "Version": "v1.0",
        "Dir": "/tmp/go/pkg/mod/github.com/org/package1/src"
    }
}"""

    branch_detection_output = (
        "ref: refs/heads/main\tHEAD\n72a11341aa684010caf1ca5dee779f0e7e84dfe9\tHEAD\n"
    )

    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        side_effect=[
            deps_list_json_top,
            deps_list_json_src,
            branch_detection_output,
        ],
    )

    initial_metadata = [
        Metadata(
            name="github.com/org/package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=["Apache-2.0"],
            version=None,
            copyright=[],
        ),
        Metadata(
            name="package2",
            origin="package2_origin",
            local_src_path=None,
            license=["MIT"],
            version="1.2",
            copyright=["Datadog Inc."],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    expected_metadata = [
        Metadata(
            name="github.com/org/package1",
            origin="https://github.com/org/package1",
            local_src_path="/tmp/go/pkg/mod/github.com/org/package1@v1.0",
            license=["Apache-2.0"],
            version="v1.0",
            copyright=[],
        ),
        Metadata(
            name="package2",
            origin="package2_origin",
            local_src_path=None,
            license=["MIT"],
            version="1.2",
            copyright=["Datadog Inc."],
        ),
        Metadata(
            name="github.com/org/package1/src",
            origin="https://github.com/org/package1/tree/main/src",
            local_src_path="/tmp/go/pkg/mod/github.com/org/package1/src",
            license=[],
            version="v1.0",
            copyright=[],
        ),
    ]

    assert result == expected_metadata

    mock_source_code_manager.get_code.assert_called_once_with(
        "https://github.com/org/package1"
    )
    mock_walk_directory.assert_called_once_with("cache_dir/org_package1")
    mock_output_from_command.assert_has_calls(
        [
            mocker.call(
                ["go", "list", "-json", "all"],
                cwd="org_package1",
                env={"GOTOOLCHAIN": "auto"},
            ),
            mocker.call(
                ["go", "list", "-json", "all"],
                cwd="org_package1/src",
                env={"GOTOOLCHAIN": "auto"},
            ),
            mocker.call(
                [
                    "git",
                    "ls-remote",
                    "--symref",
                    "https://github.com/org/package1",
                    "HEAD",
                ]
            ),
        ]
    )

    mock_open_file.assert_has_calls(
        [
            call("org_package1/go.mod"),
            call("org_package1/src/go.mod"),
            call("org_package1/examples/go.mod"),
        ]
    )


def test_gopkg_collection_strategy_only_updates_local_source_path_when_only_root_is_passed(
    mocker: pytest_mock.MockFixture,
) -> None:
    mock_source_code_manager = mocker.Mock()
    mock_source_code_manager.get_canonical_urls.return_value = (
        "https://github.com/org/package1",
        None,
    )
    strategy = GoPkgMetadataCollectionStrategy(
        "https://github.com/org/package1",
        mock_source_code_manager,
        ProjectScope.ONLY_ROOT_PROJECT,
    )

    mock_source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/package1",
        branch="main",
        local_root_path="cache_dir/org_package1",
        local_full_path="cache_dir/org_package1",
    )

    mock_walk_directory = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.walk_directory"
    )

    mock_walk_directory.return_value = [
        ("org_package1", ["src", "examples"], ["go.mod"]),
        ("org_package1/src", [], ["go.mod"]),
    ]

    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.open_file",
        return_value="module github.com/org/package1",
    )

    deps_list_json_top = """
{
    "ImportPath": "github.com/org/package1",
    "Module": {
        "Path": "github.com/org/package1",
        "Main": true,
        "Version": "v1.0",
        "Dir": "/tmp/go/pkg/mod/github.com/org/package1@v1.0"
    }
}
{
    "ImportPath": "github.com/org/package1/src/foo",
    "Module": {
        "Path": "github.com/org/package1/src",
        "Version": "v1.0",
        "Dir": "/tmp/go/pkg/mod/github.com/org/package1/src"
    }
}
{
    "ImportPath": "github.com/org/package2/bar",
    "Module": {
        "Path": "github.com/org/package2",
        "Version": "v1.0",
        "Dir": "/tmp/go/pkg/mod/github.com/org/package2"
    }
}"""

    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value=deps_list_json_top,
    )

    initial_metadata = [
        Metadata(
            name="github.com/org/package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            copyright=[],
            version=None,
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    expected_metadata = [
        Metadata(
            name="github.com/org/package1",
            origin="https://github.com/org/package1",
            local_src_path="/tmp/go/pkg/mod/github.com/org/package1@v1.0",
            license=[],
            version="v1.0",
            copyright=[],
        ),
    ]

    assert result == expected_metadata

    mock_source_code_manager.get_code.assert_called_once_with(
        "https://github.com/org/package1"
    )

    mock_walk_directory.assert_called_once_with("cache_dir/org_package1")
    mock_output_from_command.assert_has_calls(
        [
            call(
                ["go", "list", "-json", "all"],
                cwd="org_package1",
                env={"GOTOOLCHAIN": "auto"},
            ),
            call(
                ["go", "list", "-json", "all"],
                cwd="org_package1/src",
                env={"GOTOOLCHAIN": "auto"},
            ),
        ]
    )
    mock_open_file.assert_has_calls(
        [call("org_package1/go.mod"), call("org_package1/src/go.mod")]
    )


def test_gopkg_local_project_path_skips_get_code_and_resolves_dependencies(
    mocker: pytest_mock.MockFixture,
) -> None:
    mock_source_code_manager = mocker.Mock()
    strategy = GoPkgMetadataCollectionStrategy(
        "github.com/stretchr/testify",
        mock_source_code_manager,
        ProjectScope.ALL,
        local_project_path="/tmp/go-resolve/github_com_stretchr_testify",
    )

    # go list -json all returns package-level data with nested Module key
    deps_list_json = """
{
    "ImportPath": "main",
    "Module": {
        "Path": "ddla-go-resolve",
        "Main": true,
        "Dir": "/tmp/go-resolve/github_com_stretchr_testify"
    }
}
{
    "ImportPath": "github.com/stretchr/testify/assert",
    "Module": {
        "Path": "github.com/stretchr/testify",
        "Version": "v1.9.0",
        "Dir": "/tmp/go/pkg/mod/github.com/stretchr/testify@v1.9.0"
    }
}
{
    "ImportPath": "github.com/davecgh/go-spew/spew",
    "Module": {
        "Path": "github.com/davecgh/go-spew",
        "Version": "v1.1.1",
        "Dir": "/tmp/go/pkg/mod/github.com/davecgh/go-spew@v1.1.1"
    }
}"""

    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value=deps_list_json,
    )

    initial_metadata = [
        Metadata(
            name="github.com/stretchr/testify",
            origin="github.com/stretchr/testify",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    # Seed entry should be removed (version=None), replaced by go list data
    assert len(result) == 2
    assert result[0].name == "github.com/stretchr/testify"
    assert result[0].version == "v1.9.0"
    assert (
        result[0].local_src_path == "/tmp/go/pkg/mod/github.com/stretchr/testify@v1.9.0"
    )
    assert result[0].origin == "https://github.com/stretchr/testify"
    assert result[1].name == "github.com/davecgh/go-spew"
    assert result[1].version == "v1.1.1"
    assert result[1].origin == "https://github.com/davecgh/go-spew"

    # get_code should NOT be called
    mock_source_code_manager.get_code.assert_not_called()
    # get_canonical_urls should NOT be called
    mock_source_code_manager.get_canonical_urls.assert_not_called()

    mock_output_from_command.assert_called_once_with(
        ["go", "list", "-json", "all"],
        cwd="/tmp/go-resolve/github_com_stretchr_testify",
        env={"GOTOOLCHAIN": "auto"},
    )


def test_gopkg_local_project_path_filters_synthetic_module(
    mocker: pytest_mock.MockFixture,
) -> None:
    mock_source_code_manager = mocker.Mock()
    strategy = GoPkgMetadataCollectionStrategy(
        "github.com/stretchr/testify",
        mock_source_code_manager,
        ProjectScope.ALL,
        local_project_path="/tmp/go-resolve/testify",
    )

    # Output includes the synthetic module — it should be filtered out
    deps_list_json = """
{{
    "ImportPath": "main",
    "Module": {{
        "Path": "{synthetic}",
        "Main": true,
        "Dir": "/tmp/go-resolve/testify"
    }}
}}
{{
    "ImportPath": "github.com/stretchr/testify/assert",
    "Module": {{
        "Path": "github.com/stretchr/testify",
        "Version": "v1.9.0",
        "Dir": "/tmp/go/pkg/mod/github.com/stretchr/testify@v1.9.0"
    }}
}}""".format(synthetic=SYNTHETIC_MODULE_NAME)

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value=deps_list_json,
    )

    initial_metadata = [
        Metadata(
            name="github.com/stretchr/testify",
            origin="github.com/stretchr/testify",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    # Only testify should be in the result, not the synthetic module
    assert len(result) == 1
    assert result[0].name == "github.com/stretchr/testify"
    assert result[0].version == "v1.9.0"
    # Verify no entry for synthetic module
    assert not any(m.name == SYNTHETIC_MODULE_NAME for m in result)


def test_gopkg_local_project_path_removes_seed_entry(
    mocker: pytest_mock.MockFixture,
) -> None:
    mock_source_code_manager = mocker.Mock()
    strategy = GoPkgMetadataCollectionStrategy(
        "github.com/stretchr/testify",
        mock_source_code_manager,
        ProjectScope.ALL,
        local_project_path="/tmp/go-resolve/testify",
    )

    deps_list_json = """
{
    "ImportPath": "github.com/stretchr/testify/assert",
    "Module": {
        "Path": "github.com/stretchr/testify",
        "Version": "v1.9.0",
        "Dir": "/tmp/go/pkg/mod/github.com/stretchr/testify@v1.9.0"
    }
}"""

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value=deps_list_json,
    )

    # Seed entry has version=None — should be removed and replaced by go list data
    seed_metadata = [
        Metadata(
            name="github.com/stretchr/testify",
            origin="github.com/stretchr/testify",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
        Metadata(
            name="other-package",
            origin="other-origin",
            local_src_path=None,
            license=["MIT"],
            version="1.0",
            copyright=[],
        ),
    ]

    result = strategy.augment_metadata(seed_metadata)

    # Seed entry removed, replaced by go list entry; other-package preserved
    assert len(result) == 2
    assert result[0].name == "other-package"
    assert result[0].version == "1.0"
    assert result[1].name == "github.com/stretchr/testify"
    assert result[1].version == "v1.9.0"


def test_gopkg_local_project_path_only_root_project(
    mocker: pytest_mock.MockFixture,
) -> None:
    mock_source_code_manager = mocker.Mock()
    strategy = GoPkgMetadataCollectionStrategy(
        "github.com/stretchr/testify",
        mock_source_code_manager,
        ProjectScope.ONLY_ROOT_PROJECT,
        local_project_path="/tmp/go-resolve/testify",
    )

    deps_list_json = """
{
    "ImportPath": "github.com/stretchr/testify/assert",
    "Module": {
        "Path": "github.com/stretchr/testify",
        "Version": "v1.9.0",
        "Dir": "/tmp/go/pkg/mod/github.com/stretchr/testify@v1.9.0"
    }
}
{
    "ImportPath": "github.com/davecgh/go-spew/spew",
    "Module": {
        "Path": "github.com/davecgh/go-spew",
        "Version": "v1.1.1",
        "Dir": "/tmp/go/pkg/mod/github.com/davecgh/go-spew@v1.1.1"
    }
}"""

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value=deps_list_json,
    )

    # only_root_project: only testify is in the initial metadata (after seed removal),
    # so go-spew should NOT be added
    initial_metadata = [
        Metadata(
            name="github.com/stretchr/testify",
            origin="github.com/stretchr/testify",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    # Seed removed, testify re-added from go list (it was in the original metadata).
    # go-spew filtered out by only_root_project since it wasn't in the seed.
    assert len(result) == 1
    assert result[0].name == "github.com/stretchr/testify"
    assert result[0].version == "v1.9.0"
    assert (
        result[0].local_src_path == "/tmp/go/pkg/mod/github.com/stretchr/testify@v1.9.0"
    )


def test_gopkg_local_project_path_only_root_project_with_versioned_spec(
    mocker: pytest_mock.MockFixture,
) -> None:
    """ONLY_ROOT_PROJECT must include the root module even when the seed name has @version."""
    mock_source_code_manager = mocker.Mock()
    strategy = GoPkgMetadataCollectionStrategy(
        "github.com/stretchr/testify@v1.9.0",
        mock_source_code_manager,
        ProjectScope.ONLY_ROOT_PROJECT,
        local_project_path="/tmp/go-resolve/testify",
    )

    deps_list_json = """
{
    "ImportPath": "github.com/stretchr/testify/assert",
    "Module": {
        "Path": "github.com/stretchr/testify",
        "Version": "v1.9.0",
        "Dir": "/tmp/go/pkg/mod/github.com/stretchr/testify@v1.9.0"
    }
}
{
    "ImportPath": "github.com/davecgh/go-spew/spew",
    "Module": {
        "Path": "github.com/davecgh/go-spew",
        "Version": "v1.1.1",
        "Dir": "/tmp/go/pkg/mod/github.com/davecgh/go-spew@v1.1.1"
    }
}"""

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value=deps_list_json,
    )

    # Seed entry has @version in the name — previously this caused root module to be filtered out
    initial_metadata = [
        Metadata(
            name="github.com/stretchr/testify@v1.9.0",
            origin="github.com/stretchr/testify@v1.9.0",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    # testify should be included; go-spew should be filtered by only_root_project
    assert len(result) == 1
    assert result[0].name == "github.com/stretchr/testify"
    assert result[0].version == "v1.9.0"


def test_gopkg_local_project_path_only_root_project_does_not_match_v1_for_v2_spec(
    mocker: pytest_mock.MockFixture,
) -> None:
    """ONLY_ROOT_PROJECT must not include the v1 module when a v2+ subpackage is requested."""
    mock_source_code_manager = mocker.Mock()
    strategy = GoPkgMetadataCollectionStrategy(
        "github.com/org/lib/v2/foo",
        mock_source_code_manager,
        ProjectScope.ONLY_ROOT_PROJECT,
        local_project_path="/tmp/go-resolve/lib_v2_foo",
    )

    deps_list_json = """
{
    "ImportPath": "github.com/org/lib/v2/foo",
    "Module": {
        "Path": "github.com/org/lib/v2",
        "Version": "v2.1.0",
        "Dir": "/tmp/go/pkg/mod/github.com/org/lib/v2@v2.1.0"
    }
}
{
    "ImportPath": "github.com/org/lib/something",
    "Module": {
        "Path": "github.com/org/lib",
        "Version": "v1.5.0",
        "Dir": "/tmp/go/pkg/mod/github.com/org/lib@v1.5.0"
    }
}"""

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value=deps_list_json,
    )

    # Seed is a v2 subpackage; v1 module github.com/org/lib must NOT be included
    initial_metadata = [
        Metadata(
            name="github.com/org/lib/v2/foo",
            origin="github.com/org/lib/v2/foo",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    assert len(result) == 1
    assert result[0].name == "github.com/org/lib/v2"
    assert result[0].version == "v2.1.0"


def test_gopkg_local_project_path_only_root_project_with_subpackage_spec(
    mocker: pytest_mock.MockFixture,
) -> None:
    """ONLY_ROOT_PROJECT must include the root module when the seed is a subpackage path."""
    mock_source_code_manager = mocker.Mock()
    strategy = GoPkgMetadataCollectionStrategy(
        "github.com/stretchr/testify/assert",
        mock_source_code_manager,
        ProjectScope.ONLY_ROOT_PROJECT,
        local_project_path="/tmp/go-resolve/testify_assert",
    )

    deps_list_json = """
{
    "ImportPath": "github.com/stretchr/testify/assert",
    "Module": {
        "Path": "github.com/stretchr/testify",
        "Version": "v1.9.0",
        "Dir": "/tmp/go/pkg/mod/github.com/stretchr/testify@v1.9.0"
    }
}
{
    "ImportPath": "github.com/davecgh/go-spew/spew",
    "Module": {
        "Path": "github.com/davecgh/go-spew",
        "Version": "v1.1.1",
        "Dir": "/tmp/go/pkg/mod/github.com/davecgh/go-spew@v1.1.1"
    }
}"""

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value=deps_list_json,
    )

    # Seed name is a subpackage path; the go list module path is the parent module
    initial_metadata = [
        Metadata(
            name="github.com/stretchr/testify/assert",
            origin="github.com/stretchr/testify/assert",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    # The parent module should be included; go-spew filtered by only_root_project
    assert len(result) == 1
    assert result[0].name == "github.com/stretchr/testify"
    assert result[0].version == "v1.9.0"


def test_gopkg_local_project_path_empty_output_returns_metadata(
    mocker: pytest_mock.MockFixture,
) -> None:
    mock_source_code_manager = mocker.Mock()
    strategy = GoPkgMetadataCollectionStrategy(
        "github.com/stretchr/testify",
        mock_source_code_manager,
        ProjectScope.ALL,
        local_project_path="/tmp/go-resolve/testify",
    )

    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value="",
    )

    initial_metadata = [
        Metadata(
            name="github.com/stretchr/testify",
            origin="github.com/stretchr/testify",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    # Seed removed, empty output means no deps found. An empty package
    # listing is a `go list` failure, not a module-graph fallback signal, so
    # the module graph must not be enumerated.
    assert len(result) == 0
    mock_output_from_command.assert_called_once_with(
        ["go", "list", "-json", "all"],
        cwd="/tmp/go-resolve/testify",
        env={"GOTOOLCHAIN": "auto"},
    )


def test_gopkg_local_project_path_updates_existing_metadata(
    mocker: pytest_mock.MockFixture,
) -> None:
    mock_source_code_manager = mocker.Mock()
    strategy = GoPkgMetadataCollectionStrategy(
        "github.com/some/package",
        mock_source_code_manager,
        ProjectScope.ALL,
        local_project_path="/tmp/go-resolve/some_package",
    )

    deps_list_json = """
{
    "ImportPath": "github.com/stretchr/testify/assert",
    "Module": {
        "Path": "github.com/stretchr/testify",
        "Version": "v1.9.0",
        "Dir": "/tmp/go/pkg/mod/github.com/stretchr/testify@v1.9.0"
    }
}"""

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value=deps_list_json,
    )

    # Pre-existing entry for testify from earlier strategy — should be updated, not duplicated
    initial_metadata = [
        Metadata(
            name="github.com/some/package",
            origin="github.com/some/package",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
        Metadata(
            name="github.com/stretchr/testify",
            origin="some-old-origin",
            local_src_path=None,
            license=["BSD-3-Clause"],
            version="v1.8.0",
            copyright=["stretchr"],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    # testify should be updated in place, not duplicated
    assert len(result) == 1
    testify = result[0]
    assert testify.name == "github.com/stretchr/testify"
    assert testify.origin == "https://github.com/stretchr/testify"
    assert (
        testify.local_src_path == "/tmp/go/pkg/mod/github.com/stretchr/testify@v1.9.0"
    )
    assert testify.version == "v1.9.0"
    # License and copyright from earlier strategy should be preserved
    assert testify.license == ["BSD-3-Clause"]
    assert testify.copyright == ["stretchr"]


def test_gopkg_local_project_path_indirect_dep_without_dir(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Modules without a Dir field in go list output should get local_src_path=None
    so downstream strategies (e.g. ScanCode) skip local scanning instead of
    crashing on an empty path.
    """
    mock_source_code_manager = mocker.Mock()
    strategy = GoPkgMetadataCollectionStrategy(
        "github.com/stretchr/testify",
        mock_source_code_manager,
        ProjectScope.ALL,
        local_project_path="/tmp/go-resolve/testify",
    )

    # objx module has no Dir field
    deps_list_json = """
{
    "ImportPath": "main",
    "Module": {
        "Path": "ddla-go-resolve",
        "Main": true,
        "Dir": "/tmp/go-resolve/testify"
    }
}
{
    "ImportPath": "github.com/stretchr/testify/assert",
    "Module": {
        "Path": "github.com/stretchr/testify",
        "Version": "v1.9.0",
        "Dir": "/tmp/go/pkg/mod/github.com/stretchr/testify@v1.9.0"
    }
}
{
    "ImportPath": "github.com/stretchr/objx",
    "Module": {
        "Path": "github.com/stretchr/objx",
        "Version": "v0.5.2"
    }
}"""

    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value=deps_list_json,
    )

    initial_metadata = [
        Metadata(
            name="github.com/stretchr/testify",
            origin="github.com/stretchr/testify",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    assert len(result) == 2
    testify = next(m for m in result if m.name == "github.com/stretchr/testify")
    objx = next(m for m in result if m.name == "github.com/stretchr/objx")

    assert testify.version == "v1.9.0"
    assert (
        testify.local_src_path == "/tmp/go/pkg/mod/github.com/stretchr/testify@v1.9.0"
    )

    assert objx.version == "v0.5.2"
    assert objx.local_src_path is None  # No Dir → None, not empty string
    assert objx.origin == "https://github.com/stretchr/objx"

    mock_source_code_manager.get_code.assert_not_called()
    mock_source_code_manager.get_canonical_urls.assert_not_called()
    mock_output_from_command.assert_called_once_with(
        ["go", "list", "-json", "all"],
        cwd="/tmp/go-resolve/testify",
        env={"GOTOOLCHAIN": "auto"},
    )


def test_gopkg_local_project_path_module_graph_fallback(
    mocker: pytest_mock.MockFixture,
) -> None:
    mock_source_code_manager = mocker.Mock()
    strategy = GoPkgMetadataCollectionStrategy(
        "github.com/DataDog/package-blast-radius",
        mock_source_code_manager,
        ProjectScope.ALL,
        local_project_path="/tmp/go-resolve/github_com_DataDog_package-blast-radius",
    )

    # Package listing contains only the synthetic main package: the resolver
    # resolved a module without an importable root package.
    package_list_json = """
{
    "ImportPath": "ddla-go-resolve",
    "Module": {
        "Path": "%s",
        "Main": true,
        "Dir": "/tmp/go-resolve/github_com_DataDog_package-blast-radius"
    }
}""" % (SYNTHETIC_MODULE_NAME)

    # Module graph listing provides the transitive dependency closure.
    module_graph_json = """
{
    "Path": "%s",
    "Main": true,
    "Dir": "/tmp/go-resolve/github_com_DataDog_package-blast-radius"
}
{
    "Path": "github.com/DataDog/package-blast-radius",
    "Version": "v0.0.3",
    "Dir": "/tmp/go/pkg/mod/github.com/!data!dog/package-blast-radius@v0.0.3"
}
{
    "Path": "github.com/spf13/cobra",
    "Version": "v1.10.2"
}""" % (SYNTHETIC_MODULE_NAME)

    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        side_effect=[package_list_json, module_graph_json],
    )

    initial_metadata = [
        Metadata(
            name="github.com/DataDog/package-blast-radius",
            origin="github.com/DataDog/package-blast-radius",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    # Seed entry replaced by module graph data, synthetic module filtered out
    assert len(result) == 2
    root = next(
        m for m in result if m.name == "github.com/DataDog/package-blast-radius"
    )
    cobra = next(m for m in result if m.name == "github.com/spf13/cobra")

    assert root.version == "v0.0.3"
    assert (
        root.local_src_path
        == "/tmp/go/pkg/mod/github.com/!data!dog/package-blast-radius@v0.0.3"
    )
    assert root.origin == "https://github.com/DataDog/package-blast-radius"

    assert cobra.version == "v1.10.2"
    assert cobra.local_src_path is None
    assert cobra.origin == "https://github.com/spf13/cobra"

    assert not any(m.name == SYNTHETIC_MODULE_NAME for m in result)

    mock_source_code_manager.get_code.assert_not_called()
    mock_output_from_command.assert_has_calls(
        [
            call(
                ["go", "list", "-json", "all"],
                cwd="/tmp/go-resolve/github_com_DataDog_package-blast-radius",
                env={"GOTOOLCHAIN": "auto"},
            ),
            call(
                ["go", "list", "-m", "-json", "all"],
                cwd="/tmp/go-resolve/github_com_DataDog_package-blast-radius",
                env={"GOTOOLCHAIN": "auto"},
            ),
        ]
    )


def test_gopkg_local_project_path_module_graph_fallback_only_root_project(
    mocker: pytest_mock.MockFixture,
) -> None:
    mock_source_code_manager = mocker.Mock()
    strategy = GoPkgMetadataCollectionStrategy(
        "github.com/DataDog/package-blast-radius",
        mock_source_code_manager,
        ProjectScope.ONLY_ROOT_PROJECT,
        local_project_path="/tmp/go-resolve/github_com_DataDog_package-blast-radius",
    )

    package_list_json = """
{
    "ImportPath": "ddla-go-resolve",
    "Module": {
        "Path": "%s",
        "Main": true,
        "Dir": "/tmp/go-resolve/github_com_DataDog_package-blast-radius"
    }
}""" % (SYNTHETIC_MODULE_NAME)

    module_graph_json = """
{
    "Path": "%s",
    "Main": true
}
{
    "Path": "github.com/DataDog/package-blast-radius",
    "Version": "v0.0.3"
}
{
    "Path": "github.com/spf13/cobra",
    "Version": "v1.10.2"
}""" % (SYNTHETIC_MODULE_NAME)

    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        side_effect=[package_list_json, module_graph_json],
    )

    initial_metadata = [
        Metadata(
            name="github.com/DataDog/package-blast-radius",
            origin="github.com/DataDog/package-blast-radius",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    # Only the root module is kept in ONLY_ROOT_PROJECT scope
    assert len(result) == 1
    assert result[0].name == "github.com/DataDog/package-blast-radius"
    assert result[0].version == "v0.0.3"

    mock_source_code_manager.get_code.assert_not_called()
    mock_output_from_command.assert_has_calls(
        [
            call(
                ["go", "list", "-json", "all"],
                cwd="/tmp/go-resolve/github_com_DataDog_package-blast-radius",
                env={"GOTOOLCHAIN": "auto"},
            ),
            call(
                ["go", "list", "-m", "-json", "all"],
                cwd="/tmp/go-resolve/github_com_DataDog_package-blast-radius",
                env={"GOTOOLCHAIN": "auto"},
            ),
        ]
    )


def test_gopkg_local_project_path_module_graph_empty_output(
    mocker: pytest_mock.MockFixture,
) -> None:
    mock_source_code_manager = mocker.Mock()
    strategy = GoPkgMetadataCollectionStrategy(
        "github.com/DataDog/package-blast-radius",
        mock_source_code_manager,
        ProjectScope.ALL,
        local_project_path="/tmp/go-resolve/github_com_DataDog_package-blast-radius",
    )

    # Package listing only has the synthetic module; module graph is empty too
    package_list_json = """
{
    "ImportPath": "ddla-go-resolve",
    "Module": {
        "Path": "%s",
        "Main": true
    }
}""" % (SYNTHETIC_MODULE_NAME)

    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        side_effect=[package_list_json, ""],
    )

    initial_metadata = [
        Metadata(
            name="github.com/DataDog/package-blast-radius",
            origin="github.com/DataDog/package-blast-radius",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    # Seed removed, no modules found via either listing
    assert len(result) == 0

    mock_source_code_manager.get_code.assert_not_called()
    mock_output_from_command.assert_has_calls(
        [
            call(
                ["go", "list", "-json", "all"],
                cwd="/tmp/go-resolve/github_com_DataDog_package-blast-radius",
                env={"GOTOOLCHAIN": "auto"},
            ),
            call(
                ["go", "list", "-m", "-json", "all"],
                cwd="/tmp/go-resolve/github_com_DataDog_package-blast-radius",
                env={"GOTOOLCHAIN": "auto"},
            ),
        ]
    )


_SINGLE_MODULE_GO_LIST_OUTPUT = """
{
    "ImportPath": "github.com/org/package1/v2",
    "Module": {
        "Path": "github.com/org/package1/v2",
        "Main": true,
        "Dir": "cache_dir/org_package1"
    }
}
{
    "ImportPath": "github.com/org/package4",
    "Module": {
        "Path": "github.com/org/package4",
        "Version": "v1.2.3",
        "Dir": "/tmp/go/pkg/mod/github.com/org/package4@v1.2.3"
    }
}
{
    "ImportPath": "bytes",
    "Standard": true
}"""


def _single_module_strategy(
    mocker: pytest_mock.MockFixture, project_scope: ProjectScope
) -> tuple[GoPkgMetadataCollectionStrategy, pytest_mock.MockType]:
    mock_source_code_manager = mocker.Mock()
    mock_source_code_manager.get_canonical_urls.return_value = (
        "https://github.com/org/package1",
        None,
    )
    mock_source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/package1",
        branch="main",
        local_root_path="cache_dir/org_package1",
        local_full_path="cache_dir/org_package1",
    )
    strategy = GoPkgMetadataCollectionStrategy(
        "https://github.com/org/package1",
        mock_source_code_manager,
        project_scope,
        single_module=True,
    )
    return strategy, mock_source_code_manager


def test_gopkg_single_module_lists_only_the_root_module_without_workspace(
    mocker: pytest_mock.MockFixture,
) -> None:
    strategy, mock_source_code_manager = _single_module_strategy(
        mocker, ProjectScope.ONLY_TRANSITIVE_DEPENDENCIES
    )
    mock_walk_directory = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.walk_directory"
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.path_exists",
        return_value=True,
    )
    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value=_SINGLE_MODULE_GO_LIST_OUTPUT,
    )

    result = strategy.augment_metadata([])

    # The main module itself is not a transitive dependency.
    assert result == [
        Metadata(
            name="github.com/org/package4",
            origin="https://github.com/org/package4",
            local_src_path="/tmp/go/pkg/mod/github.com/org/package4@v1.2.3",
            license=[],
            version="v1.2.3",
            copyright=[],
        ),
    ]
    mock_source_code_manager.get_code.assert_called_once_with(
        "https://github.com/org/package1"
    )
    mock_walk_directory.assert_not_called()
    mock_path_exists.assert_called_once_with("cache_dir/org_package1/go.mod")
    mock_output_from_command.assert_called_once_with(
        ["go", "list", "-json", "all"],
        cwd="cache_dir/org_package1",
        env={"GOTOOLCHAIN": "auto", "GOWORK": "off"},
    )


def test_gopkg_single_module_keeps_the_main_module_when_not_transitive_only(
    mocker: pytest_mock.MockFixture,
) -> None:
    strategy, _ = _single_module_strategy(mocker, ProjectScope.ALL)
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.path_exists",
        return_value=True,
    )
    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        side_effect=[
            _SINGLE_MODULE_GO_LIST_OUTPUT,
            "ref: refs/heads/main\tHEAD\n72a11341aa684010caf1ca5dee779f0e7e84dfe9\tHEAD\n",
        ],
    )

    result = strategy.augment_metadata([])

    assert [m.name for m in result] == [
        "github.com/org/package1/v2",
        "github.com/org/package4",
    ]
    assert result[0].origin == "https://github.com/org/package1/tree/main/v2"
    assert mock_output_from_command.call_args_list == [
        call(
            ["go", "list", "-json", "all"],
            cwd="cache_dir/org_package1",
            env={"GOTOOLCHAIN": "auto", "GOWORK": "off"},
        ),
        call(
            [
                "git",
                "ls-remote",
                "--symref",
                "https://github.com/org/package1",
                "HEAD",
            ]
        ),
    ]


def test_gopkg_single_module_only_root_project_updates_known_entries_only(
    mocker: pytest_mock.MockFixture,
) -> None:
    strategy, _ = _single_module_strategy(mocker, ProjectScope.ONLY_ROOT_PROJECT)
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.path_exists",
        return_value=True,
    )
    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value=_SINGLE_MODULE_GO_LIST_OUTPUT,
    )
    root = Metadata(
        name="github.com/org/package4",
        origin=None,
        local_src_path=None,
        license=[],
        version=None,
        copyright=[],
    )

    result = strategy.augment_metadata([root])

    assert result == [
        Metadata(
            name="github.com/org/package4",
            origin="https://github.com/org/package4",
            local_src_path="/tmp/go/pkg/mod/github.com/org/package4@v1.2.3",
            license=[],
            version="v1.2.3",
            copyright=[],
        )
    ]
    mock_output_from_command.assert_called_once_with(
        ["go", "list", "-json", "all"],
        cwd="cache_dir/org_package1",
        env={"GOTOOLCHAIN": "auto", "GOWORK": "off"},
    )


def test_gopkg_single_module_without_root_go_mod_skips_collection(
    mocker: pytest_mock.MockFixture,
) -> None:
    strategy, _ = _single_module_strategy(
        mocker, ProjectScope.ONLY_TRANSITIVE_DEPENDENCIES
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.path_exists",
        return_value=False,
    )
    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command"
    )
    mock_logger = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.logger"
    )
    initial_metadata = [
        Metadata(
            name="package2",
            origin="package2_origin",
            local_src_path=None,
            license=["MIT"],
            version="1.2",
            copyright=[],
        )
    ]

    result = strategy.augment_metadata(list(initial_metadata))

    assert result == initial_metadata
    mock_path_exists.assert_called_once_with("cache_dir/org_package1/go.mod")
    mock_output_from_command.assert_not_called()
    mock_logger.warning.assert_called_once_with(
        "Single Go module mode: no go.mod in %s, skipping Go module collection.",
        "cache_dir/org_package1",
    )


def test_gopkg_collection_strategy_scopes_subdirectory_urls_and_ignores_go_work(
    mocker: pytest_mock.MockFixture,
) -> None:
    mock_source_code_manager = mocker.Mock()
    mock_source_code_manager.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        "https://api.github.com/repos/org/repo",
    )
    strategy = GoPkgMetadataCollectionStrategy(
        "https://github.com/org/repo/tree/main/apis",
        mock_source_code_manager,
        ProjectScope.ALL,
    )
    assert strategy.top_package == "https://github.com/org/repo/tree/main/apis"

    mock_source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/repo",
        branch="main",
        local_root_path="cache_dir/org_repo",
        local_full_path="cache_dir/org_repo/apis",
    )
    mock_walk_directory = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.walk_directory",
        return_value=[("cache_dir/org_repo/apis", [], ["go.mod"])],
    )
    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.open_file",
        return_value="module github.com/org/repo/apis\n",
    )
    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value="""{
    "ImportPath": "github.com/org/dep",
    "Module": {"Path": "github.com/org/dep", "Version": "v1.0.0"}
}""",
    )

    result = strategy.augment_metadata([])

    mock_source_code_manager.get_code.assert_called_once_with(
        "https://github.com/org/repo/tree/main/apis"
    )
    mock_walk_directory.assert_called_once_with("cache_dir/org_repo/apis")
    mock_output_from_command.assert_called_once_with(
        ["go", "list", "-json", "all"],
        cwd="cache_dir/org_repo/apis",
        env={"GOTOOLCHAIN": "auto", "GOWORK": "off"},
    )
    assert [(m.name, m.version) for m in result] == [("github.com/org/dep", "v1.0.0")]
    mock_open_file.assert_called_once_with("cache_dir/org_repo/apis/go.mod")


def test_gopkg_collection_strategy_keeps_go_work_at_repository_root(
    mocker: pytest_mock.MockFixture,
) -> None:
    mock_source_code_manager = mocker.Mock()
    mock_source_code_manager.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        "https://api.github.com/repos/org/repo",
    )
    strategy = GoPkgMetadataCollectionStrategy(
        "https://github.com/org/repo", mock_source_code_manager, ProjectScope.ALL
    )
    mock_source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/repo",
        branch="main",
        local_root_path="cache_dir/org_repo",
        local_full_path="cache_dir/org_repo",
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.walk_directory",
        return_value=[("cache_dir/org_repo", [], ["go.mod"])],
    )
    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.open_file",
        return_value="module github.com/org/repo/apis\n",
    )
    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value="",
    )

    strategy.augment_metadata([])

    mock_output_from_command.assert_called_once_with(
        ["go", "list", "-json", "all"],
        cwd="cache_dir/org_repo",
        env={"GOTOOLCHAIN": "auto"},
    )
    mock_open_file.assert_called_once_with("cache_dir/org_repo/go.mod")


def test_gopkg_collection_strategy_single_module_in_subdirectory(
    mocker: pytest_mock.MockFixture,
) -> None:
    mock_source_code_manager = mocker.Mock()
    mock_source_code_manager.get_canonical_urls.return_value = (
        "https://github.com/org/monorepo",
        "https://api.github.com/repos/org/monorepo",
    )
    strategy = GoPkgMetadataCollectionStrategy(
        "https://github.com/org/monorepo/tree/main/contrib/net/http",
        mock_source_code_manager,
        ProjectScope.ONLY_TRANSITIVE_DEPENDENCIES,
        single_module=True,
    )
    assert (
        strategy.top_package
        == "https://github.com/org/monorepo/tree/main/contrib/net/http"
    )

    mock_source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/monorepo",
        branch="main",
        local_root_path="cache_dir/org_monorepo",
        local_full_path="cache_dir/org_monorepo/contrib/net/http",
    )
    mock_path_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.path_exists",
        return_value=True,
    )
    mock_walk_directory = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.walk_directory",
    )
    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value="""{
    "ImportPath": "github.com/org/monorepo/contrib/net/http/v2",
    "Module": {"Path": "github.com/org/monorepo/contrib/net/http/v2", "Main": true}
}
{
    "ImportPath": "github.com/org/dep",
    "Module": {"Path": "github.com/org/dep", "Version": "v1.0.0"}
}""",
    )

    result = strategy.augment_metadata([])

    mock_source_code_manager.get_code.assert_called_once_with(
        "https://github.com/org/monorepo/tree/main/contrib/net/http"
    )
    mock_path_exists.assert_called_once_with(
        "cache_dir/org_monorepo/contrib/net/http/go.mod"
    )
    mock_walk_directory.assert_not_called()
    mock_output_from_command.assert_called_once_with(
        ["go", "list", "-json", "all"],
        cwd="cache_dir/org_monorepo/contrib/net/http",
        env={"GOTOOLCHAIN": "auto", "GOWORK": "off"},
    )
    assert [(m.name, m.version) for m in result] == [("github.com/org/dep", "v1.0.0")]


def test_gopkg_only_root_project_excludes_nested_and_workspace_main_modules(
    mocker: pytest_mock.MockFixture,
) -> None:
    mock_source_code_manager = mocker.Mock()
    mock_source_code_manager.get_canonical_urls.return_value = (
        "https://github.com/org/monorepo",
        "https://api.github.com/repos/org/monorepo",
    )
    strategy = GoPkgMetadataCollectionStrategy(
        "https://github.com/org/monorepo/tree/main/pkg",
        mock_source_code_manager,
        ProjectScope.ONLY_ROOT_PROJECT,
    )
    mock_source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/monorepo",
        branch="main",
        local_root_path="/cache/org_monorepo",
        local_full_path="/cache/org_monorepo/pkg",
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.open_file",
        return_value="module github.com/org/monorepo/pkg\n",
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.walk_directory",
        return_value=[
            ("/cache/org_monorepo/pkg", ["nested"], ["go.mod"]),
            ("/cache/org_monorepo/pkg/nested", [], ["go.mod"]),
        ],
    )

    def _fake_output(
        args: list[str],
        cwd: str | None = None,
        env: dict[str, str] | None = None,
    ) -> str:
        if args[:2] == ["git", "ls-remote"]:
            return "ref: refs/heads/main\tHEAD\n"
        if cwd == "/cache/org_monorepo/pkg":
            return """{
    "ImportPath": "github.com/org/monorepo/pkg",
    "Module": {"Path": "github.com/org/monorepo/pkg", "Dir": "/cache/org_monorepo/pkg", "Main": true}
}
{
    "ImportPath": "github.com/org/monorepo/sibling",
    "Module": {"Path": "github.com/org/monorepo/sibling", "Dir": "/cache/org_monorepo/sibling", "Main": true}
}"""
        return """{
    "ImportPath": "github.com/org/monorepo/pkg/nested",
    "Module": {"Path": "github.com/org/monorepo/pkg/nested", "Dir": "/cache/org_monorepo/pkg/nested", "Main": true}
}"""

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        side_effect=_fake_output,
    )
    seed = Metadata(
        name="github.com/org/monorepo/tree/main/pkg",
        version=None,
        origin="https://github.com/org/monorepo/tree/main/pkg",
        local_src_path=None,
        license=[],
        copyright=[],
    )

    result = strategy.augment_metadata([seed])

    assert [m.name for m in result] == [
        "github.com/org/monorepo/tree/main/pkg",
        "github.com/org/monorepo/pkg",
    ]


def test_gopkg_only_root_project_matches_relative_cache_dir_against_absolute_go_dir(
    mocker: pytest_mock.MockFixture,
) -> None:
    mock_source_code_manager = mocker.Mock()
    mock_source_code_manager.get_canonical_urls.return_value = (
        "https://github.com/org/monorepo",
        "https://api.github.com/repos/org/monorepo",
    )
    strategy = GoPkgMetadataCollectionStrategy(
        "https://github.com/org/monorepo/tree/main/pkg",
        mock_source_code_manager,
        ProjectScope.ONLY_ROOT_PROJECT,
        single_module=True,
    )
    relative_pkg_dir = "relative_cache/org_monorepo/pkg"
    abs_pkg_dir = os.path.realpath(relative_pkg_dir)
    mock_source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/monorepo",
        branch="main",
        local_root_path="relative_cache/org_monorepo",
        local_full_path=relative_pkg_dir,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.path_exists",
        return_value=True,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        side_effect=lambda args, cwd=None, env=None: (
            "ref: refs/heads/main\tHEAD\n"
            if args[:2] == ["git", "ls-remote"]
            else f'{{"ImportPath": "github.com/org/monorepo/pkg", "Module": {{"Path": "github.com/org/monorepo/pkg", "Dir": "{abs_pkg_dir}", "Main": true}}}}'
        ),
    )
    seed = Metadata(
        name="github.com/org/monorepo/tree/main/pkg",
        version=None,
        origin="https://github.com/org/monorepo/tree/main/pkg",
        local_src_path=None,
        license=[],
        copyright=[],
    )

    result = strategy.augment_metadata([seed])

    assert [m.name for m in result] == [
        "github.com/org/monorepo/tree/main/pkg",
        "github.com/org/monorepo/pkg",
    ]


@pytest.mark.parametrize("single_module", [False, True])
def test_gopkg_only_root_project_matches_original_seed_after_repo_rename(
    mocker: pytest_mock.MockFixture,
    single_module: bool,
) -> None:
    mock_source_code_manager = mocker.Mock()
    mock_source_code_manager.get_canonical_urls.return_value = (
        "https://github.com/new-org/new-repo",
        "https://api.github.com/repos/new-org/new-repo",
    )
    strategy = GoPkgMetadataCollectionStrategy(
        "https://github.com/old-org/old-repo/tree/main/pkg",
        mock_source_code_manager,
        ProjectScope.ONLY_ROOT_PROJECT,
        single_module=single_module,
    )
    pkg_dir = "cache/new-org_new-repo/pkg"
    abs_pkg_dir = os.path.realpath(pkg_dir)
    mock_source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/new-org/new-repo",
        branch="main",
        local_root_path="cache/new-org_new-repo",
        local_full_path=pkg_dir,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.path_exists",
        return_value=True,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.walk_directory",
        return_value=[(pkg_dir, [], ["go.mod"])],
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.open_file",
        return_value="module github.com/new-org/new-repo/pkg\n",
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        side_effect=lambda args, cwd=None, env=None: (
            "ref: refs/heads/main\tHEAD\n"
            if args[:2] == ["git", "ls-remote"]
            else f'{{"ImportPath": "github.com/new-org/new-repo/pkg", "Module": {{"Path": "github.com/new-org/new-repo/pkg", "Dir": "{abs_pkg_dir}", "Main": true}}}}'
        ),
    )
    seed = Metadata(
        name="github.com/old-org/old-repo/tree/main/pkg",
        version=None,
        origin="https://github.com/old-org/old-repo/tree/main/pkg",
        local_src_path=None,
        license=[],
        copyright=[],
    )

    result = strategy.augment_metadata([seed])

    assert [m.name for m in result] == [
        "github.com/old-org/old-repo/tree/main/pkg",
        "github.com/new-org/new-repo/pkg",
    ]


def test_gopkg_only_root_project_ignores_nested_module_requiring_older_selected_module(
    mocker: pytest_mock.MockFixture,
) -> None:
    mock_source_code_manager = mocker.Mock()
    mock_source_code_manager.get_canonical_urls.return_value = (
        "https://github.com/org/monorepo",
        "https://api.github.com/repos/org/monorepo",
    )
    strategy = GoPkgMetadataCollectionStrategy(
        "https://github.com/org/monorepo/tree/main/pkg",
        mock_source_code_manager,
        ProjectScope.ONLY_ROOT_PROJECT,
    )
    pkg_dir = "cache/org_monorepo/pkg"
    nested_dir = "cache/org_monorepo/pkg/nested"
    abs_pkg_dir = os.path.realpath(pkg_dir)
    mock_source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/monorepo",
        branch="main",
        local_root_path="cache/org_monorepo",
        local_full_path=pkg_dir,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.walk_directory",
        return_value=[
            (pkg_dir, ["nested"], ["go.mod"]),
            (nested_dir, [], ["go.mod"]),
        ],
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.open_file",
        return_value="module github.com/org/monorepo/pkg\n",
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        side_effect=lambda args, cwd=None, env=None: (
            "ref: refs/heads/main\tHEAD\n"
            if args[:2] == ["git", "ls-remote"]
            else (
                f'{{"ImportPath": "github.com/org/monorepo/pkg", "Module": {{"Path": "github.com/org/monorepo/pkg", "Dir": "{abs_pkg_dir}", "Main": true}}}}'
                if cwd == pkg_dir
                else '{"ImportPath": "github.com/org/monorepo/pkg", "Module": {"Path": "github.com/org/monorepo/pkg", "Version": "v0.1.0", "Dir": "/go/pkg/mod/pkg@v0.1.0"}}'
            )
        ),
    )
    seed = Metadata(
        name="github.com/org/monorepo/tree/main/pkg",
        version=None,
        origin="https://github.com/org/monorepo/tree/main/pkg",
        local_src_path=None,
        license=[],
        copyright=[],
    )

    result = strategy.augment_metadata([seed])

    selected = next(m for m in result if m.name == "github.com/org/monorepo/pkg")
    assert selected.local_src_path == abs_pkg_dir
    assert selected.version != "v0.1.0"


@pytest.mark.parametrize(
    "selected_path,parent_path",
    [
        ("github.com/org/repo", "example.com/parent"),
        ("github.com/org/repo/pkg", "github.com/org/repo"),
    ],
)
def test_scoped_go_transitive_scan_excludes_selected_module_on_every_pass(
    mocker: pytest_mock.MockFixture, selected_path: str, parent_path: str
) -> None:
    url = "https://github.com/org/repo/tree/main/pkg"
    selected_dir = "/checkout/pkg"
    nested_dir = selected_dir + "/nested"
    scm = mocker.Mock()
    scm.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        "https://api.github.com/repos/org/repo",
    )
    scm.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/repo",
        branch="main",
        local_root_path="/checkout",
        local_full_path=selected_dir,
    )
    module = "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy."
    walk = mocker.patch(
        module + "walk_directory",
        return_value=[
            (selected_dir, ["nested"], ["go.mod"]),
            (nested_dir, [], ["go.mod"]),
        ],
    )
    read = mocker.patch(
        module + "open_file", return_value="module " + selected_path + "\n"
    )
    resolve = mocker.patch(module + "real_path", side_effect=lambda path: path)

    def output(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> str:
        if args[:2] == ["git", "ls-remote"]:
            return "ref: refs/heads/main\tHEAD\n"
        modules = (
            [
                {"Path": selected_path, "Main": True, "Dir": selected_dir},
                {"Path": parent_path, "Version": "v1.0.0", "Dir": "/modules/parent"},
            ]
            if cwd == selected_dir
            else [
                {"Path": "example.com/nested", "Main": True, "Dir": nested_dir},
                {"Path": selected_path, "Version": "v0.1.0", "Dir": "/modules/old"},
            ]
        )
        return "\n".join(json.dumps({"Module": item}) for item in modules)

    run = mocker.patch(module + "output_from_command", side_effect=output)
    strategy = GoPkgMetadataCollectionStrategy(
        url, scm, ProjectScope.ONLY_TRANSITIVE_DEPENDENCIES
    )
    seed = Metadata(
        name=url.removeprefix("https://"),
        origin=url,
        version=None,
        local_src_path=None,
        license=[],
        copyright=[],
    )
    rows = strategy.augment_metadata([seed])
    rows = strategy.augment_metadata(rows)
    assert {row.name for row in rows} == {seed.name, parent_path, "example.com/nested"}
    assert all(row.name != selected_path for row in rows)
    scm.get_canonical_urls.assert_called_once_with(url)
    scm.get_code.assert_has_calls([call(url), call(url)])
    walk.assert_has_calls([call(selected_dir), call(selected_dir)])
    read.assert_has_calls(
        [call(selected_dir + "/go.mod"), call(nested_dir + "/go.mod")] * 2
    )
    run.assert_any_call(
        ["go", "list", "-json", "all"],
        cwd=selected_dir,
        env={"GOTOOLCHAIN": "auto", "GOWORK": "off"},
    )
    run.assert_any_call(
        ["go", "list", "-json", "all"],
        cwd=nested_dir,
        env={"GOTOOLCHAIN": "auto", "GOWORK": "off"},
    )
    resolve.assert_any_call(selected_dir)


def _go_list_json(modules: list[dict[str, Any]]) -> str:
    """Render mocked go list -json all output for the given module dicts."""
    return "\n".join(
        json.dumps({"ImportPath": module["Path"], "Module": module})
        for module in modules
    )


_GO_MODULE = (
    "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy."
)
_GO_LIST_PACKAGES = ["go", "list", "-json", "all"]
_GO_LIST_MODULE_GRAPH = ["go", "list", "-m", "-json", "all"]


def _go_module_graph_json(modules: list[dict[str, Any]]) -> str:
    """Render mocked go list -m -json all output for the given module dicts."""
    return "\n".join(json.dumps(module) for module in modules)


def _go_command_outputs(
    package_modules: list[dict[str, Any]],
    graph_modules: list[dict[str, Any]] | None = None,
) -> Callable[..., str]:
    """Mocked go list answering the package listing and the module graph.

    The module graph defaults to the modules of the package listing.
    """
    graph = package_modules if graph_modules is None else graph_modules

    def output(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> str:
        if args == _GO_LIST_MODULE_GRAPH:
            return _go_module_graph_json(graph)
        return _go_list_json(package_modules)

    return output


def _mock_go_commands(
    mocker: pytest_mock.MockFixture,
    package_modules: list[dict[str, Any]],
    graph_modules: list[dict[str, Any]] | None = None,
) -> pytest_mock.MockType:
    mock: pytest_mock.MockType = mocker.patch(
        _GO_MODULE + "output_from_command",
        side_effect=_go_command_outputs(package_modules, graph_modules),
    )
    return mock


def _local_go_calls(probes_module_graph: bool) -> list[Any]:
    """Expected go list calls of a local-path strategy rooted at the seed."""
    calls = [
        call(_GO_LIST_PACKAGES, cwd="/tmp/go-resolve/seed", env={"GOTOOLCHAIN": "auto"})
    ]
    if probes_module_graph:
        calls.append(
            call(
                _GO_LIST_MODULE_GRAPH,
                cwd="/tmp/go-resolve/seed",
                env={"GOTOOLCHAIN": "auto"},
            )
        )
    return calls


def _mock_walk_go_commands(
    mocker: pytest_mock.MockFixture,
    listing_by_dir: dict[str, list[dict[str, Any]]],
    graph_by_dir: dict[str, list[dict[str, Any]]] | None = None,
) -> pytest_mock.MockType:
    """Mock go list per scanned directory for repository walks.

    Each directory's module graph defaults to its package listing modules.
    """
    graphs = listing_by_dir if graph_by_dir is None else graph_by_dir

    def output(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> str:
        if args[:2] == ["git", "ls-remote"]:
            return ""
        assert cwd is not None
        if args == _GO_LIST_MODULE_GRAPH:
            return _go_module_graph_json(graphs[cwd])
        return _go_list_json(listing_by_dir[cwd])

    mock: pytest_mock.MockType = mocker.patch(
        _GO_MODULE + "output_from_command", side_effect=output
    )
    return mock


def _walk_go_calls(
    module_dirs: list[str], probes_module_graph: bool, workspace_off: bool = False
) -> list[Any]:
    """Expected go list calls of a repository walk over module_dirs."""
    env = {"GOTOOLCHAIN": "auto"}
    if workspace_off:
        env["GOWORK"] = "off"
    calls = [
        call(_GO_LIST_PACKAGES, cwd=module_dir, env=env) for module_dir in module_dirs
    ]
    if probes_module_graph:
        calls.extend(
            call(_GO_LIST_MODULE_GRAPH, cwd=module_dir, env=env)
            for module_dir in module_dirs
        )
    return calls


def _local_path_strategy(
    mocker: pytest_mock.MockFixture, project_scope: ProjectScope, spec: str
) -> GoPkgMetadataCollectionStrategy:
    return GoPkgMetadataCollectionStrategy(
        spec,
        mocker.Mock(),
        project_scope,
        local_project_path="/tmp/go-resolve/seed",
    )


@pytest.mark.parametrize("reversed_modules", [False, True])
def test_gopkg_merge_renames_lowercase_entry_to_canonical_module(
    mocker: pytest_mock.MockFixture, reversed_modules: bool
) -> None:
    """A lowercase GitHub SBOM row merges into the canonical go list row.

    The merge preserves the row's license and copyright attribution and
    produces the same rows whichever order the batch lists the modules in.
    """
    strategy = _local_path_strategy(mocker, ProjectScope.ALL, "example.com/seed")
    modules = [
        {
            "Path": "example.com/Lib",
            "Version": "v1.2.3",
            "Dir": "/tmp/go/pkg/mod/example.com/lib@v1.2.3",
        },
        {"Path": "example.com/Other", "Version": "v1.0.0"},
    ]
    if reversed_modules:
        modules.reverse()
    mock_output_from_command = _mock_go_commands(mocker, modules)
    initial_metadata = [
        Metadata(
            name=None,
            origin=None,
            local_src_path=None,
            license=["Proprietary"],
            version="1.0",
            copyright=[],
        ),
        Metadata(
            name="example.com/lib",
            origin="pkg:golang/example.com/lib@v1.2.3",
            local_src_path=None,
            license=["Apache-2.0"],
            version="v1.2.3",
            copyright=["Example Corp"],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    assert sorted((m.name or "", m.version) for m in result) == [
        ("", "1.0"),
        ("example.com/Lib", "v1.2.3"),
        ("example.com/Other", "v1.0.0"),
    ]
    unnamed = next(m for m in result if m.name is None)
    assert unnamed.license == ["Proprietary"]
    merged = next(m for m in result if m.name == "example.com/Lib")
    assert merged.license == ["Apache-2.0"]
    assert merged.copyright == ["Example Corp"]
    assert merged.origin == "https://example.com/Lib"
    assert merged.local_src_path == "/tmp/go/pkg/mod/example.com/lib@v1.2.3"
    assert mock_output_from_command.call_args_list == _local_go_calls(
        probes_module_graph=True
    )


@pytest.mark.parametrize("reversed_modules", [False, True])
def test_gopkg_merge_preserves_attribution_when_entry_version_is_empty(
    mocker: pytest_mock.MockFixture, reversed_modules: bool
) -> None:
    """An empty entry version is unknown, not conflicting, so nothing is wiped.

    This also covers curated replacement entries, whose version defaults to
    empty: they must never lose their attribution to the casing merge.
    """
    strategy = _local_path_strategy(mocker, ProjectScope.ALL, "example.com/seed")
    modules = [
        {"Path": "example.com/Lib", "Version": "v2.0.0", "Dir": "/tmp/lib"},
        {"Path": "example.com/Other", "Version": "v1.0.0"},
    ]
    if reversed_modules:
        modules.reverse()
    mock_output_from_command = _mock_go_commands(mocker, modules)
    mock_logger = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.logger"
    )
    initial_metadata = [
        Metadata(
            name="example.com/lib",
            origin="pkg:golang/example.com/lib",
            local_src_path=None,
            license=["MIT"],
            version="",
            copyright=["Acme"],
        )
    ]

    result = strategy.augment_metadata(initial_metadata)

    assert sorted((m.name or "", m.version) for m in result) == [
        ("example.com/Lib", "v2.0.0"),
        ("example.com/Other", "v1.0.0"),
    ]
    merged = next(m for m in result if m.name == "example.com/Lib")
    assert merged.license == ["MIT"]
    assert merged.copyright == ["Acme"]
    mock_logger.warning.assert_not_called()
    assert mock_output_from_command.call_args_list == _local_go_calls(
        probes_module_graph=True
    )


@pytest.mark.parametrize("reversed_modules", [False, True])
def test_gopkg_merge_true_version_conflict_clears_attribution_with_warning(
    mocker: pytest_mock.MockFixture, reversed_modules: bool
) -> None:
    """A casing merge between two different known versions clears attribution.

    A row that now claims another version must not keep a license pinned to
    the old one, and the wipe is always announced with both names and both
    versions.
    """
    strategy = _local_path_strategy(mocker, ProjectScope.ALL, "example.com/seed")
    modules = [
        {"Path": "example.com/Lib", "Version": "v2.0.0", "Dir": "/tmp/lib"},
        {"Path": "example.com/Other", "Version": "v1.0.0"},
    ]
    if reversed_modules:
        modules.reverse()
    mock_output_from_command = _mock_go_commands(mocker, modules)
    mock_logger = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.logger"
    )
    initial_metadata = [
        Metadata(
            name="example.com/lib",
            origin="pkg:golang/example.com/lib@v1.0.0",
            local_src_path=None,
            license=["MIT"],
            version="v1.0.0",
            copyright=["Acme"],
        )
    ]

    result = strategy.augment_metadata(initial_metadata)

    assert sorted((m.name or "", m.version) for m in result) == [
        ("example.com/Lib", "v2.0.0"),
        ("example.com/Other", "v1.0.0"),
    ]
    wiped = next(m for m in result if m.name == "example.com/Lib")
    assert wiped.license == []
    assert wiped.copyright == []
    mock_logger.warning.assert_called_once_with(
        "Go module %s (version %s) and existing entry %s (version %s) differ "
        "only in case but claim different versions; renamed the entry to the "
        "canonical module path and cleared its license and copyright "
        "attribution",
        "example.com/Lib",
        "v2.0.0",
        "example.com/lib",
        "v1.0.0",
    )
    assert mock_output_from_command.call_args_list == _local_go_calls(
        probes_module_graph=True
    )


@pytest.mark.parametrize("reversed_modules", [False, True])
def test_gopkg_merge_ambiguous_case_variants_keep_separate_rows(
    mocker: pytest_mock.MockFixture, reversed_modules: bool
) -> None:
    """Neither of two equal-version case variants may consume the entry.

    Two distinct go list modules sharing a lowercase form cannot both be
    the canonical row, so no module consumes the entry and each keeps its
    own row, identically in both discovery orders.
    """
    strategy = _local_path_strategy(mocker, ProjectScope.ALL, "example.com/seed")
    modules = [
        {"Path": "example.com/LiB", "Version": "v1.1.0", "Dir": "/tmp/lib-b"},
        {"Path": "example.com/LIB", "Version": "v1.1.0", "Dir": "/tmp/lib-c"},
    ]
    if reversed_modules:
        modules.reverse()
    mock_output_from_command = _mock_go_commands(mocker, modules)
    mock_logger = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.logger"
    )
    initial_metadata = [
        Metadata(
            name="example.com/lib",
            origin="pkg:golang/example.com/lib@v1.1.0",
            local_src_path=None,
            license=["MIT"],
            version="v1.1.0",
            copyright=["Acme"],
        )
    ]

    result = strategy.augment_metadata(initial_metadata)

    assert sorted(m.name or "" for m in result) == [
        "example.com/LIB",
        "example.com/LiB",
        "example.com/lib",
    ]
    entry = next(m for m in result if m.name == "example.com/lib")
    assert entry.license == ["MIT"]
    assert entry.copyright == ["Acme"]
    for name in ("example.com/LIB", "example.com/LiB"):
        appended = next(m for m in result if m.name == name)
        assert appended.version == "v1.1.0"
        assert appended.license == []
        assert appended.copyright == []
        assert appended.origin == f"https://{name}"
    mock_logger.warning.assert_called_once_with(
        "Go modules %s all match existing entry %s (version %s) ignoring "
        "case, and no unique version match resolves the collision; no "
        "module consumed the entry and each module keeps its own row",
        "example.com/LIB (version v1.1.0), example.com/LiB (version v1.1.0)",
        "example.com/lib",
        "v1.1.0",
    )
    assert mock_output_from_command.call_args_list == _local_go_calls(
        probes_module_graph=True
    )


@pytest.mark.parametrize("reversed_modules", [False, True])
def test_gopkg_merge_version_equal_module_consumes_the_entry(
    mocker: pytest_mock.MockFixture, reversed_modules: bool
) -> None:
    """Among competing case variants, the version-equal module consumes.

    The entry keeps its attribution because the winning module's version
    matches it, and the other variant is appended as its own row,
    identically in both discovery orders.
    """
    strategy = _local_path_strategy(mocker, ProjectScope.ALL, "example.com/seed")
    modules = [
        {"Path": "example.com/Bar", "Version": "v1.1.0", "Dir": "/tmp/bar"},
        {"Path": "example.com/BAR", "Version": "v2.1.0"},
    ]
    if reversed_modules:
        modules.reverse()
    mock_output_from_command = _mock_go_commands(mocker, modules)
    mock_logger = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.logger"
    )
    initial_metadata = [
        Metadata(
            name="example.com/bar",
            origin="pkg:golang/example.com/bar@v1.1.0",
            local_src_path=None,
            license=["Apache-2.0"],
            version="v1.1.0",
            copyright=["Bar Corp"],
        )
    ]

    result = strategy.augment_metadata(initial_metadata)

    assert sorted((m.name, m.version) for m in result) == [
        ("example.com/BAR", "v2.1.0"),
        ("example.com/Bar", "v1.1.0"),
    ]
    merged = next(m for m in result if m.name == "example.com/Bar")
    assert merged.license == ["Apache-2.0"]
    assert merged.copyright == ["Bar Corp"]
    assert merged.local_src_path == "/tmp/bar"
    assert merged.origin == "https://example.com/Bar"
    mock_logger.warning.assert_not_called()
    assert mock_output_from_command.call_args_list == _local_go_calls(
        probes_module_graph=True
    )


@pytest.mark.parametrize("reversed_modules", [False, True])
def test_gopkg_merge_appends_when_existing_entries_are_case_duplicates(
    mocker: pytest_mock.MockFixture, reversed_modules: bool
) -> None:
    """A module facing two consumable lowercase entries cannot pick one.

    The pre-existing entries are left untouched and the module gets its own
    canonical row, with a warning about the duplicate entries; the module
    graph is never probed because no merge is possible.
    """
    strategy = _local_path_strategy(mocker, ProjectScope.ALL, "example.com/seed")
    modules = [
        {"Path": "example.com/LIB", "Version": "v1.0.0"},
        {"Path": "example.com/Other", "Version": "v1.0.0"},
    ]
    if reversed_modules:
        modules.reverse()
    mock_output_from_command = _mock_go_commands(mocker, modules)
    mock_logger = mocker.patch(_GO_MODULE + "logger")
    initial_metadata = [
        Metadata(
            name="example.com/lib",
            origin="pkg:golang/example.com/lib",
            local_src_path=None,
            license=["MIT"],
            version="v1.0.0",
            copyright=["Acme"],
        ),
        Metadata(
            name="example.com/lib",
            origin="https://example.com/lib",
            local_src_path=None,
            license=["BSD-3-Clause"],
            version="v1.0.0",
            copyright=["Bee"],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    assert sorted((m.name or "", m.license) for m in result) == [
        ("example.com/LIB", []),
        ("example.com/Other", []),
        ("example.com/lib", ["BSD-3-Clause"]),
        ("example.com/lib", ["MIT"]),
    ]
    appended = next(m for m in result if m.name == "example.com/LIB")
    assert appended.origin == "https://example.com/LIB"
    assert appended.version == "v1.0.0"
    mock_logger.warning.assert_called_once_with(
        "Go module %s matches %d existing entries that differ only in case "
        "(%s); keeping a separate canonical row for the module",
        "example.com/LIB",
        2,
        "example.com/lib, example.com/lib",
    )
    assert mock_output_from_command.call_args_list == _local_go_calls(
        probes_module_graph=False
    )


@pytest.mark.parametrize("reversed_modules", [False, True])
def test_gopkg_merge_reservation_keeps_exact_entry_from_case_variant_module(
    mocker: pytest_mock.MockFixture, reversed_modules: bool
) -> None:
    """A case-variant module cannot consume an entry reserved by an exact match.

    When the batch contains a module whose exact name matches an existing
    entry, that entry is reserved: a second module differing only in case
    must not consume it through the case-insensitive fallback, whichever
    order the batch lists them in.
    """
    strategy = _local_path_strategy(mocker, ProjectScope.ALL, "example.com/seed")
    modules = [
        {"Path": "example.com/Foo", "Version": "v1.0.0", "Dir": "/tmp/foo-exact"},
        {"Path": "example.com/FOO", "Version": "v1.0.0", "Dir": "/tmp/foo-variant"},
    ]
    if reversed_modules:
        modules.reverse()
    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value=_go_list_json(modules),
    )
    initial_metadata = [
        Metadata(
            name="example.com/Foo",
            origin="pkg:golang/example.com/Foo",
            local_src_path=None,
            license=["MIT"],
            version="v1.0.0",
            copyright=["Acme"],
        )
    ]

    result = strategy.augment_metadata(initial_metadata)

    assert sorted(m.name or "" for m in result) == [
        "example.com/FOO",
        "example.com/Foo",
    ]
    exact = next(m for m in result if m.name == "example.com/Foo")
    assert exact.license == ["MIT"]
    assert exact.copyright == ["Acme"]
    assert exact.local_src_path == "/tmp/foo-exact"
    assert exact.origin == "https://example.com/Foo"
    variant = next(m for m in result if m.name == "example.com/FOO")
    assert variant.license == []
    assert variant.local_src_path == "/tmp/foo-variant"
    assert variant.origin == "https://example.com/FOO"
    mock_output_from_command.assert_called_once_with(
        ["go", "list", "-json", "all"],
        cwd="/tmp/go-resolve/seed",
        env={"GOTOOLCHAIN": "auto"},
    )


def test_gopkg_collection_strategy_continues_walk_after_example_project(
    mocker: pytest_mock.MockFixture,
) -> None:
    """The walk keeps scanning go.mod directories after skipping an examples one.

    An example package is skipped, not a walk terminator: a valid module
    directory discovered after it must still be collected.
    """
    mock_source_code_manager = mocker.Mock()
    mock_source_code_manager.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        "https://api.github.com/repos/org/repo",
    )
    strategy = GoPkgMetadataCollectionStrategy(
        "https://github.com/org/repo",
        mock_source_code_manager,
        ProjectScope.ALL,
    )
    mock_source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/repo",
        branch="main",
        local_root_path="cache_dir/org_repo",
        local_full_path="cache_dir/org_repo",
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.walk_directory",
        return_value=[
            ("cache_dir/org_repo/examples", [], ["go.mod"]),
            ("cache_dir/org_repo/lib", [], ["go.mod"]),
        ],
    )
    mock_open_file = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.open_file",
        side_effect=[
            "module github.com/org/repo/examples\nrequire github.com/org/repo v1.0.0\n",
            "module github.com/org/repo/lib\n",
        ],
    )
    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value="""{"ImportPath": "github.com/org/dep",
    "Module": {"Path": "github.com/org/dep", "Version": "v1.0.0"}}""",
    )

    result = strategy.augment_metadata([])

    assert [(m.name, m.version) for m in result] == [("github.com/org/dep", "v1.0.0")]
    assert mock_output_from_command.call_count == 1
    assert mock_output_from_command.call_args_list[0].kwargs["cwd"] == (
        "cache_dir/org_repo/lib"
    )
    mock_open_file.assert_has_calls(
        [
            call("cache_dir/org_repo/examples/go.mod"),
            call("cache_dir/org_repo/lib/go.mod"),
        ]
    )


def test_gopkg_merge_collapses_duplicate_paths_last_occurrence_wins(
    mocker: pytest_mock.MockFixture,
) -> None:
    """A module reported by two scanned go.mod directories collapses to one record.

    Each directory runs its own `go list`, so the same module path can reach
    the repository-level batch twice with different versions; the last
    occurrence wins before the merge, so the version-conflict decision runs
    against the version that is actually written. Without the collapse the
    first occurrence would consume the lowercase entry version-equal and
    keep its attribution; with it, the conflicting last occurrence wipes it.
    """
    mock_source_code_manager = mocker.Mock()
    mock_source_code_manager.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        "https://api.github.com/repos/org/repo",
    )
    strategy = GoPkgMetadataCollectionStrategy(
        "https://github.com/org/repo",
        mock_source_code_manager,
        ProjectScope.ALL,
    )
    mock_source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/repo",
        branch="main",
        local_root_path="cache_dir/org_repo",
        local_full_path="cache_dir/org_repo",
    )
    mock_walk_directory = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.walk_directory",
        return_value=[
            ("cache_dir/org_repo/dir1", [], ["go.mod"]),
            ("cache_dir/org_repo/dir2", [], ["go.mod"]),
        ],
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.open_file",
        return_value="module github.com/org/repo/dir1\n",
    )
    mock_output_from_command = _mock_walk_go_commands(
        mocker,
        {
            "cache_dir/org_repo/dir1": [
                {
                    "Path": "github.com/org/Dep",
                    "Version": "v1.0.0",
                    "Dir": "cache_dir/org_repo/dir1",
                }
            ],
            "cache_dir/org_repo/dir2": [
                {
                    "Path": "github.com/org/Dep",
                    "Version": "v2.0.0",
                    "Dir": "cache_dir/org_repo/dir2",
                }
            ],
        },
    )
    mock_logger = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.logger"
    )
    initial_metadata = [
        Metadata(
            name="github.com/org/dep",
            origin="pkg:golang/github.com/org/dep@v1.0.0",
            local_src_path=None,
            license=["MIT"],
            version="v1.0.0",
            copyright=["Acme"],
        )
    ]

    result = strategy.augment_metadata(initial_metadata)

    assert [(m.name, m.version, m.license) for m in result] == [
        ("github.com/org/Dep", "v2.0.0", [])
    ]
    merged = result[0]
    assert merged.local_src_path == "cache_dir/org_repo/dir2"
    assert merged.copyright == []
    mock_logger.warning.assert_called_once_with(
        "Go module %s (version %s) and existing entry %s (version %s) differ "
        "only in case but claim different versions; renamed the entry to the "
        "canonical module path and cleared its license and copyright "
        "attribution",
        "github.com/org/Dep",
        "v2.0.0",
        "github.com/org/dep",
        "v1.0.0",
    )
    assert mock_output_from_command.call_args_list == _walk_go_calls(
        ["cache_dir/org_repo/dir1", "cache_dir/org_repo/dir2"],
        probes_module_graph=True,
    )
    mock_walk_directory.assert_called_once_with("cache_dir/org_repo")
    mock_source_code_manager.get_code.assert_called_once_with(
        "https://github.com/org/repo"
    )


def test_gopkg_seed_matching_case_insensitive_fallback_prefers_longest_module(
    mocker: pytest_mock.MockFixture,
) -> None:
    """A mixed-case seed resolves through the fallback to the longest module.

    The seed "example.com/Lib/V2/client" has no case-sensitive module match:
    both candidate modules match it case-insensitively (the seed's "V2" is a
    subpackage directory, not a "/v2" major-version segment, so it must not
    block the shorter module either), and the longest matching module path
    wins deterministically.
    """
    mock_source_code_manager = mocker.Mock()
    strategy = GoPkgMetadataCollectionStrategy(
        "example.com/Lib/V2/client",
        mock_source_code_manager,
        ProjectScope.ONLY_ROOT_PROJECT,
        local_project_path="/tmp/go-resolve/lib_v2_client",
    )
    modules = [
        {"Path": "example.com/lib", "Version": "v1.5.0", "Dir": "/tmp/lib"},
        {"Path": "example.com/lib/v2", "Version": "v2.1.0", "Dir": "/tmp/libv2"},
    ]
    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value=_go_list_json(modules),
    )
    initial_metadata = [
        Metadata(
            name="example.com/Lib/V2/client",
            origin="example.com/Lib/V2/client",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
        Metadata(
            name="example.com/other",
            origin="other-origin",
            local_src_path=None,
            license=["MIT"],
            version="1.0",
            copyright=[],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    assert [(m.name, m.version) for m in result if m.name is not None] == [
        ("example.com/other", "1.0"),
        ("example.com/lib/v2", "v2.1.0"),
    ]
    resolved = next(m for m in result if m.name == "example.com/lib/v2")
    assert resolved.origin == "https://example.com/lib/v2"
    assert resolved.local_src_path == "/tmp/libv2"
    assert not any(m.name == "example.com/lib" for m in result)
    mock_source_code_manager.get_code.assert_not_called()
    mock_output_from_command.assert_called_once_with(
        ["go", "list", "-json", "all"],
        cwd="/tmp/go-resolve/lib_v2_client",
        env={"GOTOOLCHAIN": "auto"},
    )


def test_gopkg_seed_matching_case_insensitive_fallback_matches_renamed_module(
    mocker: pytest_mock.MockFixture,
) -> None:
    """A seed differing from the module path only in case resolves via fallback."""
    mock_source_code_manager = mocker.Mock()
    strategy = GoPkgMetadataCollectionStrategy(
        "example.com/LiB",
        mock_source_code_manager,
        ProjectScope.ONLY_ROOT_PROJECT,
        local_project_path="/tmp/go-resolve/lib",
    )
    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy.output_from_command",
        return_value=_go_list_json(
            [{"Path": "example.com/lib", "Version": "v1.0.0", "Dir": "/tmp/lib"}]
        ),
    )
    initial_metadata = [
        Metadata(
            name="example.com/LiB",
            origin="example.com/LiB",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        )
    ]

    result = strategy.augment_metadata(initial_metadata)

    assert [m.name for m in result] == ["example.com/lib"]
    assert result[0].version == "v1.0.0"
    mock_source_code_manager.get_code.assert_not_called()
    mock_output_from_command.assert_called_once_with(
        ["go", "list", "-json", "all"],
        cwd="/tmp/go-resolve/lib",
        env={"GOTOOLCHAIN": "auto"},
    )


def _root_scan_strategy(
    mocker: pytest_mock.MockFixture,
) -> tuple[
    GoPkgMetadataCollectionStrategy,
    pytest_mock.MockType,
    pytest_mock.MockType,
    pytest_mock.MockType,
    pytest_mock.MockType,
]:
    """Build a root-project repository-scan strategy with a single-module repo checkout."""
    module_name = "dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy."
    mock_source_code_manager = mocker.Mock()
    mock_source_code_manager.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        "https://api.github.com/repos/org/repo",
    )
    strategy = GoPkgMetadataCollectionStrategy(
        "https://github.com/org/repo",
        mock_source_code_manager,
        ProjectScope.ONLY_ROOT_PROJECT,
    )
    mock_source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/repo",
        branch="main",
        local_root_path="cache_dir/org_repo",
        local_full_path="cache_dir/org_repo",
    )
    mock_walk_directory = mocker.patch(
        module_name + "walk_directory",
        return_value=[("cache_dir/org_repo", [], ["go.mod"])],
    )
    mock_open_file = mocker.patch(
        module_name + "open_file", return_value="module github.com/org/Lib\n"
    )
    mock_output_from_command = mocker.patch(module_name + "output_from_command")
    return (
        strategy,
        mock_walk_directory,
        mock_open_file,
        mock_output_from_command,
        mock_source_code_manager,
    )


def test_gopkg_only_root_project_finds_module_via_case_insensitive_fallback(
    mocker: pytest_mock.MockFixture,
) -> None:
    """A lowercase SBOM entry identifies the root module behind the gates.

    The case-sensitive tiers (exact name, seed URL/origin) cannot match a
    lowercase GitHub SBOM entry with a purl origin, so the Main module of
    the selected directory is matched by name ignoring case, and the merge
    renames the entry to the canonical go list path with attribution kept.
    """
    strategy, mock_walk_directory, mock_open_file, mock_output, mock_scm = (
        _root_scan_strategy(mocker)
    )
    mock_output.side_effect = _go_command_outputs(
        [{"Path": "github.com/org/Lib", "Main": True, "Dir": "cache_dir/org_repo"}]
    )
    initial_metadata = [
        Metadata(
            name="github.com/org/lib",
            origin="pkg:golang/github.com/org/lib@v1.0.0",
            local_src_path=None,
            license=["Apache-2.0"],
            version="v1.0.0",
            copyright=["Lib Corp"],
        )
    ]

    result = strategy.augment_metadata(initial_metadata)

    assert len(result) == 1
    assert result[0].name == "github.com/org/Lib"
    assert result[0].origin == "https://github.com/org/Lib"
    assert result[0].local_src_path == "cache_dir/org_repo"
    assert result[0].version == "v1.0.0"
    assert result[0].license == ["Apache-2.0"]
    assert result[0].copyright == ["Lib Corp"]
    mock_scm.get_code.assert_called_once_with("https://github.com/org/repo")
    mock_walk_directory.assert_called_once_with("cache_dir/org_repo")
    mock_open_file.assert_called_once_with("cache_dir/org_repo/go.mod")
    assert mock_output.call_args_list == _walk_go_calls(
        ["cache_dir/org_repo"], probes_module_graph=True
    )


def test_gopkg_only_root_project_fallback_keeps_distinct_module_out(
    mocker: pytest_mock.MockFixture,
) -> None:
    """The fallback must not pull in a distinct module sharing the lowercase form.

    When the root module resolves through the exact case-sensitive name
    match, a genuinely distinct "example.com/lib/v2" module in the same
    build list stays excluded: the fallback compares full names and the
    Main-flag and directory gates still apply.
    """
    strategy, mock_walk_directory, mock_open_file, mock_output, mock_scm = (
        _root_scan_strategy(mocker)
    )
    mock_output.return_value = _go_list_json(
        [
            {"Path": "example.com/Lib", "Main": True, "Dir": "cache_dir/org_repo"},
            {"Path": "example.com/lib/v2", "Version": "v2.0.0"},
        ]
    )
    initial_metadata = [
        Metadata(
            name="example.com/Lib",
            origin="https://github.com/org/repo",
            local_src_path=None,
            license=["MIT"],
            version="v1.0.0",
            copyright=["Lib Corp"],
        )
    ]

    result = strategy.augment_metadata(initial_metadata)

    assert [m.name for m in result] == ["example.com/Lib"]
    assert result[0].version == "v1.0.0"
    assert result[0].license == ["MIT"]
    assert result[0].copyright == ["Lib Corp"]
    assert result[0].origin == "https://example.com/Lib"
    assert not any(m.name == "example.com/lib/v2" for m in result)
    mock_scm.get_code.assert_called_once_with("https://github.com/org/repo")
    mock_walk_directory.assert_called_once_with("cache_dir/org_repo")
    mock_open_file.assert_called_once_with("cache_dir/org_repo/go.mod")
    mock_output.assert_called_once_with(
        ["go", "list", "-json", "all"],
        cwd="cache_dir/org_repo",
        env={"GOTOOLCHAIN": "auto"},
    )


def _sbom_row(name: str, version: str | None, origin: str | None = None) -> Metadata:
    """A GitHub SBOM-style row carrying license and copyright attribution."""
    return Metadata(
        name=name,
        origin=origin if origin is not None else f"pkg:golang/{name}",
        local_src_path=None,
        license=["MIT"],
        version=version,
        copyright=["Acme"],
    )


def _walk_strategy(
    mocker: pytest_mock.MockFixture,
    project_scope: ProjectScope,
    module_dirs: list[str],
    url: str = "https://github.com/org/repo",
) -> tuple[
    GoPkgMetadataCollectionStrategy,
    pytest_mock.MockType,
    pytest_mock.MockType,
    pytest_mock.MockType,
]:
    """Build a repository-walk strategy over module_dirs inside /checkout."""
    mock_source_code_manager = mocker.Mock()
    mock_source_code_manager.get_canonical_urls.return_value = (
        url,
        "https://api.github.com/repos/" + url.removeprefix("https://github.com/"),
    )
    mock_source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url=url,
        branch="main",
        local_root_path="/checkout",
        local_full_path="/checkout",
    )
    mock_walk_directory = mocker.patch(
        _GO_MODULE + "walk_directory",
        return_value=[(module_dir, [], ["go.mod"]) for module_dir in module_dirs],
    )
    mock_open_file = mocker.patch(
        _GO_MODULE + "open_file", return_value="module example.com/any\n"
    )
    mocker.patch(_GO_MODULE + "real_path", side_effect=lambda path: path)
    strategy = GoPkgMetadataCollectionStrategy(
        url, mock_source_code_manager, project_scope
    )
    return strategy, mock_source_code_manager, mock_walk_directory, mock_open_file


@pytest.mark.parametrize("reversed_dirs", [False, True])
def test_gopkg_merge_main_record_without_version_keeps_observed_version(
    mocker: pytest_mock.MockFixture, reversed_dirs: bool
) -> None:
    """A versionless Main record never blanks a version observed earlier.

    One directory lists a nested module as a versioned dependency and the
    nested directory lists it as Main without a Version: the merged row keeps
    the observed version and its attribution in both walk orders, and takes
    the directory of the latest record.
    """
    module_dirs = ["/checkout/app", "/checkout/nested"]
    if reversed_dirs:
        module_dirs.reverse()
    strategy, scm, walk, read = _walk_strategy(mocker, ProjectScope.ALL, module_dirs)
    mock_output = _mock_walk_go_commands(
        mocker,
        {
            "/checkout/app": [
                {
                    "Path": "example.com/Nested",
                    "Version": "v1.2.0",
                    "Dir": "/mod/nested@v1.2.0",
                }
            ],
            "/checkout/nested": [
                {"Path": "example.com/Nested", "Main": True, "Dir": "/checkout/nested"}
            ],
        },
    )
    mock_logger = mocker.patch(_GO_MODULE + "logger")

    result = strategy.augment_metadata([_sbom_row("example.com/nested", "v1.2.0")])

    assert [(m.name, m.version, m.license, m.copyright) for m in result] == [
        ("example.com/Nested", "v1.2.0", ["MIT"], ["Acme"])
    ]
    expected_dir = "/mod/nested@v1.2.0" if reversed_dirs else "/checkout/nested"
    assert result[0].local_src_path == expected_dir
    mock_logger.warning.assert_not_called()
    assert mock_output.call_args_list == _walk_go_calls(
        module_dirs, probes_module_graph=True
    )
    scm.get_code.assert_called_once_with("https://github.com/org/repo")
    walk.assert_called_once_with("/checkout")
    read.assert_has_calls([call(module_dir + "/go.mod") for module_dir in module_dirs])


@pytest.mark.parametrize("reversed_dirs", [False, True])
def test_gopkg_merge_competition_uses_every_observed_version(
    mocker: pytest_mock.MockFixture, reversed_dirs: bool
) -> None:
    """Every observed version counts, so traversal order cannot pick a winner.

    `example.com/Lib` is observed at v1.0.0 and v1.1.0 and `example.com/LIB`
    at v1.0.0: both match the SBOM row's version, so no module consumes it,
    identically in both walk orders.
    """
    module_dirs = ["/checkout/a", "/checkout/b"]
    if reversed_dirs:
        module_dirs.reverse()
    strategy, scm, walk, read = _walk_strategy(mocker, ProjectScope.ALL, module_dirs)
    mock_output = _mock_walk_go_commands(
        mocker,
        {
            "/checkout/a": [{"Path": "example.com/Lib", "Version": "v1.0.0"}],
            "/checkout/b": [
                {"Path": "example.com/Lib", "Version": "v1.1.0"},
                {"Path": "example.com/LIB", "Version": "v1.0.0"},
            ],
        },
    )
    mock_logger = mocker.patch(_GO_MODULE + "logger")

    result = strategy.augment_metadata([_sbom_row("example.com/lib", "v1.0.0")])

    assert sorted((m.name or "", m.license) for m in result) == [
        ("example.com/LIB", []),
        ("example.com/Lib", []),
        ("example.com/lib", ["MIT"]),
    ]
    mock_logger.warning.assert_called_once_with(
        "Go modules %s all match existing entry %s (version %s) ignoring "
        "case, and no unique version match resolves the collision; no "
        "module consumed the entry and each module keeps its own row",
        "example.com/LIB (version v1.0.0), example.com/Lib (version v1.0.0, v1.1.0)",
        "example.com/lib",
        "v1.0.0",
    )
    assert mock_output.call_args_list == _walk_go_calls(
        module_dirs, probes_module_graph=True
    )
    scm.get_code.assert_called_once_with("https://github.com/org/repo")
    walk.assert_called_once_with("/checkout")
    read.assert_has_calls([call(module_dir + "/go.mod") for module_dir in module_dirs])


def test_gopkg_merge_ambiguous_row_stays_ambiguous_after_override_removal(
    mocker: pytest_mock.MockFixture,
) -> None:
    """A later finder pass cannot resolve an ambiguity an override reshaped.

    The first pass leaves the SBOM row separate because both case variants
    match its version. After a removal drops one variant's row, the second
    pass still counts the surviving exact-matched variant as a contender,
    so the removed variant does not consume the row; the module graph is
    probed once and reused.
    """
    strategy = _local_path_strategy(mocker, ProjectScope.ALL, "example.com/seed")
    modules = [
        {"Path": "example.com/LiB", "Version": "v1.1.0"},
        {"Path": "example.com/LIB", "Version": "v1.1.0"},
    ]
    mock_output = _mock_go_commands(mocker, modules)
    mock_logger = mocker.patch(_GO_MODULE + "logger")

    first_pass = strategy.augment_metadata([_sbom_row("example.com/lib", "v1.1.0")])
    after_override = [m for m in first_pass if m.name != "example.com/LiB"]
    second_pass = strategy.augment_metadata(after_override)

    assert sorted((m.name or "", m.license) for m in second_pass) == [
        ("example.com/LIB", []),
        ("example.com/LiB", []),
        ("example.com/lib", ["MIT"]),
    ]
    ambiguity_warning = call(
        "Go modules %s all match existing entry %s (version %s) ignoring "
        "case, and no unique version match resolves the collision; no "
        "module consumed the entry and each module keeps its own row",
        "example.com/LIB (version v1.1.0), example.com/LiB (version v1.1.0)",
        "example.com/lib",
        "v1.1.0",
    )
    assert mock_logger.warning.call_args_list == [ambiguity_warning] * 2
    assert mock_output.call_args_list == [
        *_local_go_calls(probes_module_graph=True),
        *_local_go_calls(probes_module_graph=False),
    ]


def test_gopkg_transitive_scan_keeps_ambiguous_row_after_root_is_filtered(
    mocker: pytest_mock.MockFixture,
) -> None:
    """The filtered root module cannot claim an ambiguous row on a later pass.

    In a transitive-only scan the root `example.com/Lib` and the nested
    `example.com/LIB` both match the SBOM row `example.com/lib`. After the
    root row is filtered out, the nested module's exact row still makes it a
    contender, so the row keeps its attribution across passes.
    """
    module_dirs = ["/checkout", "/checkout/nested"]
    strategy, scm, walk, read = _walk_strategy(
        mocker, ProjectScope.ONLY_TRANSITIVE_DEPENDENCIES, module_dirs
    )
    mock_output = _mock_walk_go_commands(
        mocker,
        {
            "/checkout": [
                {"Path": "example.com/Lib", "Main": True, "Dir": "/checkout"}
            ],
            "/checkout/nested": [
                {"Path": "example.com/LIB", "Main": True, "Dir": "/checkout/nested"}
            ],
        },
    )
    mock_logger = mocker.patch(_GO_MODULE + "logger")

    first_pass = strategy.augment_metadata([_sbom_row("example.com/lib", None)])
    first_pass_rows = sorted((m.name or "", m.license) for m in first_pass)
    second_pass = strategy.augment_metadata(first_pass)

    assert first_pass_rows == [
        ("example.com/LIB", []),
        ("example.com/lib", ["MIT"]),
    ]
    assert sorted((m.name or "", m.license) for m in second_pass) == [
        ("example.com/LIB", []),
        ("example.com/lib", ["MIT"]),
    ]
    ambiguity_warning = call(
        "Go modules %s all match existing entry %s (version %s) ignoring "
        "case, and no unique version match resolves the collision; no "
        "module consumed the entry and each module keeps its own row",
        "example.com/LIB (version None), example.com/Lib (version None)",
        "example.com/lib",
        None,
    )
    assert mock_logger.warning.call_args_list == [ambiguity_warning] * 2
    listing_calls = _walk_go_calls(module_dirs, probes_module_graph=False)
    graph_calls = _walk_go_calls(module_dirs, probes_module_graph=True)[2:]
    assert mock_output.call_args_list == listing_calls + graph_calls + listing_calls
    assert scm.get_code.call_args_list == [call("https://github.com/org/repo")] * 2
    assert walk.call_args_list == [call("/checkout")] * 2
    read.assert_has_calls([call(module_dir + "/go.mod") for module_dir in module_dirs])


@pytest.mark.parametrize(
    ("entry", "module_path"),
    [
        # npm rows: no dot in the first segment, or an @scope prefix.
        (
            _sbom_row("tool", "v1.0.0", "https://registry.npmjs.org/tool"),
            "Tool",
        ),
        (
            _sbom_row("@acme.io/lib", "v1.0.0", "https://registry.npmjs.org/lib"),
            "@Acme.io/lib",
        ),
        # Registry origins mark PyPI and npm rows.
        (
            _sbom_row("example.com/lib", "v1.0.0", "pypi:example.com/lib"),
            "example.com/Lib",
        ),
        (
            _sbom_row("example.com/lib", "v1.0.0", "npm:example.com/lib"),
            "example.com/Lib",
        ),
        # Mixed-case names are never GitHub's lowercase projection.
        (_sbom_row("example.com/LIB", "v1.0.0"), "example.com/Lib"),
    ],
)
def test_gopkg_merge_never_consumes_ineligible_entries(
    mocker: pytest_mock.MockFixture, entry: Metadata, module_path: str
) -> None:
    """Rows failing the eligibility gate keep their identity and attribution.

    The Go module gets its own appended row and the module graph is never
    probed because no merge is possible.
    """
    strategy = _local_path_strategy(mocker, ProjectScope.ALL, "example.com/seed")
    original = Metadata(**vars(entry))
    mock_output = _mock_go_commands(
        mocker, [{"Path": module_path, "Version": "v1.0.0"}]
    )
    mock_logger = mocker.patch(_GO_MODULE + "logger")

    result = strategy.augment_metadata([entry])

    assert result[0] == original
    assert [(m.name, m.version, m.license) for m in result[1:]] == [
        (module_path, "v1.0.0", [])
    ]
    mock_logger.warning.assert_not_called()
    assert mock_output.call_args_list == _local_go_calls(probes_module_graph=False)


def test_gopkg_merge_keeps_curated_override_addition_and_rule_intact(
    mocker: pytest_mock.MockFixture,
) -> None:
    """A curated mixed-case addition is never taken over by a case variant.

    The override adds `example.com/LIB@v1.0.0` before go list discovers
    `example.com/Lib@v1.0.0`; across two passes the curated row keeps its
    name and attribution, the rule object is never mutated, and the module
    gets its own row.
    """
    curated = Metadata(
        name="example.com/LIB",
        origin="https://example.com/LIB",
        local_src_path=None,
        license=["BSD-3-Clause"],
        version="v1.0.0",
        copyright=["Curated Corp"],
    )
    rule = OverrideRule(
        override_type=OverrideType.ADD,
        target={OverrideTargetField.COMPONENT: "example.com/seed-dep"},
        replacement=curated,
    )
    override = OverrideCollectionStrategy([rule])
    strategy = _local_path_strategy(mocker, ProjectScope.ALL, "example.com/seed")
    mock_output = _mock_go_commands(
        mocker, [{"Path": "example.com/Lib", "Version": "v1.0.0"}]
    )
    anchor = _sbom_row("example.com/seed-dep", "v0.1.0")

    first_pass = strategy.augment_metadata(override.augment_metadata([anchor]))
    second_pass = strategy.augment_metadata(first_pass)

    assert sorted((m.name or "", m.license) for m in second_pass) == [
        ("example.com/LIB", ["BSD-3-Clause"]),
        ("example.com/Lib", []),
        ("example.com/seed-dep", ["MIT"]),
    ]
    assert rule.replacement == Metadata(
        name="example.com/LIB",
        origin="https://example.com/LIB",
        local_src_path=None,
        license=["BSD-3-Clause"],
        version="v1.0.0",
        copyright=["Curated Corp"],
    )
    assert mock_output.call_args_list == _local_go_calls(
        probes_module_graph=False
    ) + _local_go_calls(probes_module_graph=False)


def test_gopkg_merge_keeps_repository_seed_row_spelling(
    mocker: pytest_mock.MockFixture,
) -> None:
    """The seed row keeps the URL spelling; the canonical row is appended.

    The repository URL uses `github.com/acme/repo` while go.mod declares
    `github.com/Acme/repo`: the seed row is never renamed, so consumers
    matching the URL spelling still find it, and the module graph is not
    probed because the seed row is not consumable.
    """
    strategy, scm, walk, read = _walk_strategy(
        mocker, ProjectScope.ALL, ["/checkout"], url="https://github.com/acme/repo"
    )
    mock_output = _mock_walk_go_commands(
        mocker,
        {
            "/checkout": [
                {"Path": "github.com/Acme/repo", "Main": True, "Dir": "/checkout"}
            ]
        },
    )
    seed = Metadata(
        name="github.com/acme/repo",
        origin="https://github.com/acme/repo",
        local_src_path=None,
        license=["Apache-2.0"],
        version=None,
        copyright=["Acme Inc."],
    )

    result = strategy.augment_metadata([seed])

    assert [(m.name, m.origin, m.local_src_path, m.license) for m in result] == [
        (
            "github.com/acme/repo",
            "https://github.com/acme/repo",
            None,
            ["Apache-2.0"],
        ),
        ("github.com/Acme/repo", "https://github.com/Acme/repo", "/checkout", []),
    ]
    assert mock_output.call_args_list == _walk_go_calls(
        ["/checkout"], probes_module_graph=False
    )
    scm.get_code.assert_called_once_with("https://github.com/acme/repo")
    walk.assert_called_once_with("/checkout")
    read.assert_called_once_with("/checkout/go.mod")


@pytest.mark.parametrize("reversed_modules", [False, True])
def test_gopkg_merge_unlisted_module_graph_variant_keeps_its_row(
    mocker: pytest_mock.MockFixture, reversed_modules: bool
) -> None:
    """A module graph module missing from the listing owns its SBOM row.

    The module graph contains both `example.com/lib` and `example.com/Lib`
    while the package listing reports only `Lib`: the SBOM row belongs to the
    distinct unlisted module, so it survives with its attribution.
    """
    strategy = _local_path_strategy(mocker, ProjectScope.ALL, "example.com/seed")
    graph = [
        {"Path": "example.com/lib", "Version": "v1.2.3"},
        {"Path": "example.com/Lib", "Version": "v1.2.3"},
    ]
    if reversed_modules:
        graph.reverse()
    mock_output = _mock_go_commands(
        mocker, [{"Path": "example.com/Lib", "Version": "v1.2.3"}], graph
    )
    mock_logger = mocker.patch(_GO_MODULE + "logger")

    result = strategy.augment_metadata([_sbom_row("example.com/lib", "v1.2.3")])

    assert sorted((m.name or "", m.license, m.copyright) for m in result) == [
        ("example.com/Lib", [], []),
        ("example.com/lib", ["MIT"], ["Acme"]),
    ]
    mock_logger.info.assert_called_once_with(
        "Existing entry %s belongs to a module graph module outside "
        "this package listing; no case variant consumes it",
        "example.com/lib",
    )
    mock_logger.warning.assert_not_called()
    assert mock_output.call_args_list == _local_go_calls(probes_module_graph=True)


def test_gopkg_merge_module_graph_fallback_listing_seeds_graph_cache(
    mocker: pytest_mock.MockFixture,
) -> None:
    """The module-graph fallback listing doubles as the reservation graph."""
    strategy = _local_path_strategy(mocker, ProjectScope.ALL, "example.com/seed")
    graph = [{"Path": "example.com/Lib", "Version": "v1.2.3"}]
    mock_output = _mock_go_commands(
        mocker, [{"Path": SYNTHETIC_MODULE_NAME, "Main": True}], graph
    )

    result = strategy.augment_metadata([_sbom_row("example.com/lib", "v1.2.3")])

    assert [(m.name, m.license) for m in result] == [("example.com/Lib", ["MIT"])]
    assert mock_output.call_args_list == _local_go_calls(probes_module_graph=True)


def test_gopkg_merge_single_module_probes_graph_without_workspace(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Single-module mode probes its own module graph with go.work ignored."""
    mock_source_code_manager = mocker.Mock()
    mock_source_code_manager.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        "https://api.github.com/repos/org/repo",
    )
    mock_source_code_manager.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/repo",
        branch="main",
        local_root_path="/checkout",
        local_full_path="/checkout",
    )
    mocker.patch(_GO_MODULE + "path_exists", return_value=True)
    mocker.patch(_GO_MODULE + "real_path", side_effect=lambda path: path)
    mock_output = _mock_walk_go_commands(
        mocker, {"/checkout": [{"Path": "example.com/Lib", "Version": "v1.2.3"}]}
    )
    strategy = GoPkgMetadataCollectionStrategy(
        "https://github.com/org/repo",
        mock_source_code_manager,
        ProjectScope.ALL,
        single_module=True,
    )

    result = strategy.augment_metadata([_sbom_row("example.com/lib", "v1.2.3")])

    assert [(m.name, m.license) for m in result] == [("example.com/Lib", ["MIT"])]
    assert mock_output.call_args_list == _walk_go_calls(
        ["/checkout"], probes_module_graph=True, workspace_off=True
    )
    mock_source_code_manager.get_code.assert_called_once_with(
        "https://github.com/org/repo"
    )


def test_gopkg_merge_keeps_uppercase_version_segment_module_distinct(
    mocker: pytest_mock.MockFixture,
) -> None:
    """`/V2` is an ordinary segment and never merges with a `/v2` suffix."""
    strategy = _local_path_strategy(mocker, ProjectScope.ALL, "example.com/seed")
    mock_output = _mock_go_commands(
        mocker, [{"Path": "example.com/lib/V2", "Version": "v1.2.0"}]
    )

    result = strategy.augment_metadata([_sbom_row("example.com/lib/v2", "v2.1.0")])

    assert sorted((m.name or "", m.version, m.license) for m in result) == [
        ("example.com/lib/V2", "v1.2.0", []),
        ("example.com/lib/v2", "v2.1.0", ["MIT"]),
    ]
    assert mock_output.call_args_list == _local_go_calls(probes_module_graph=False)


def test_gopkg_merge_lowercase_version_segment_still_merges(
    mocker: pytest_mock.MockFixture,
) -> None:
    """A canonical `/v2` suffix merges when the rest differs only in case."""
    strategy = _local_path_strategy(mocker, ProjectScope.ALL, "example.com/seed")
    mock_output = _mock_go_commands(
        mocker, [{"Path": "example.com/Lib/v2", "Version": "v2.1.0"}]
    )

    result = strategy.augment_metadata([_sbom_row("example.com/lib/v2", "v2.1.0")])

    assert [(m.name, m.version, m.license) for m in result] == [
        ("example.com/Lib/v2", "v2.1.0", ["MIT"])
    ]
    assert mock_output.call_args_list == _local_go_calls(probes_module_graph=True)


@pytest.mark.parametrize("entry_version", ["v1.0.0", None])
def test_gopkg_merge_replaced_module_clears_inherited_attribution(
    mocker: pytest_mock.MockFixture, entry_version: str | None
) -> None:
    """A replaced module's merged row is rescanned from the replacement source.

    The replacement keeps the upstream version but points Dir at the fork,
    so the attribution inherited from the upstream SBOM row is cleared with a
    warning even though the versions agree.
    """
    strategy = _local_path_strategy(mocker, ProjectScope.ALL, "example.com/seed")
    mock_output = _mock_go_commands(
        mocker,
        [
            {
                "Path": "example.com/Lib",
                "Version": "v1.0.0",
                "Dir": "/work/fork",
                "Replace": {"Path": "../fork", "Dir": "/work/fork"},
            }
        ],
    )
    mock_logger = mocker.patch(_GO_MODULE + "logger")

    result = strategy.augment_metadata([_sbom_row("example.com/lib", entry_version)])

    assert [
        (m.name, m.version, m.local_src_path, m.license, m.copyright) for m in result
    ] == [("example.com/Lib", "v1.0.0", "/work/fork", [], [])]
    mock_logger.warning.assert_called_once_with(
        "Go module %s is replaced and its source points at the "
        "replacement; renamed existing entry %s to the canonical "
        "module path and cleared its license and copyright "
        "attribution so the replacement source is scanned",
        "example.com/Lib",
        "example.com/lib",
    )
    assert mock_output.call_args_list == _local_go_calls(probes_module_graph=True)


def test_gopkg_merge_probes_module_graph_once_per_batch(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Several case-insensitive merges in one batch share one graph probe."""
    strategy = _local_path_strategy(mocker, ProjectScope.ALL, "example.com/seed")
    mock_output = _mock_go_commands(
        mocker,
        [
            {"Path": "example.com/Lib", "Version": "v1.0.0"},
            {"Path": "example.com/Other", "Version": "v2.0.0"},
        ],
    )

    result = strategy.augment_metadata(
        [
            _sbom_row("example.com/lib", "v1.0.0"),
            _sbom_row("example.com/other", "v2.0.0"),
        ]
    )

    assert [(m.name, m.license) for m in result] == [
        ("example.com/Lib", ["MIT"]),
        ("example.com/Other", ["MIT"]),
    ]
    assert mock_output.call_args_list == _local_go_calls(probes_module_graph=True)


def test_gopkg_merge_versionless_duplicate_records_keep_no_version(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Duplicate records that never supply a Version leave the version unknown."""
    module_dirs = ["/checkout/a", "/checkout/b"]
    strategy, scm, walk, read = _walk_strategy(mocker, ProjectScope.ALL, module_dirs)
    nested = {"Path": "example.com/Nested", "Main": True, "Dir": "/checkout/b"}
    mock_output = _mock_walk_go_commands(
        mocker, {"/checkout/a": [nested], "/checkout/b": [nested]}
    )

    result = strategy.augment_metadata([_sbom_row("example.com/nested", "v1.0.0")])

    assert [(m.name, m.version, m.license) for m in result] == [
        ("example.com/Nested", "v1.0.0", ["MIT"])
    ]
    assert mock_output.call_args_list == _walk_go_calls(
        module_dirs, probes_module_graph=True
    )
    scm.get_code.assert_called_once_with("https://github.com/org/repo")
    walk.assert_called_once_with("/checkout")
    read.assert_has_calls([call(module_dir + "/go.mod") for module_dir in module_dirs])
