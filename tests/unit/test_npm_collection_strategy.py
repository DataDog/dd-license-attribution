# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2025-present Datadog, Inc.

import json
import logging
from typing import Any
from unittest import mock

import pytest
import pytest_mock
from pytest import LogCaptureFixture

from dd_license_attribution.artifact_management.artifact_manager import (
    SourceCodeReference,
)
from dd_license_attribution.metadata_collector.metadata import Metadata
from dd_license_attribution.metadata_collector.project_scope import ProjectScope
from dd_license_attribution.metadata_collector.strategies.npm_collection_strategy import (
    NpmMetadataCollectionStrategy,
)


def create_source_code_manager_mock() -> mock.Mock:
    """Create a mock source code manager with standard return values."""
    source_code_manager_mock = mock.Mock()
    source_code_manager_mock.get_canonical_urls.return_value = ("package1", None)
    source_code_manager_mock.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/package1",
        branch="main",
        local_root_path="cache_dir/org_package1",
        local_full_path="cache_dir/org_package1",
    )
    return source_code_manager_mock


def setup_npm_strategy_mocks(
    mocker: pytest_mock.MockFixture,
    package_lock: dict[str, Any],
    package_json: dict[str, Any],
    requests_responses: list[mock.Mock],
) -> tuple[mock.Mock, mock.Mock, mock.Mock, mock.Mock, mock.Mock, mock.Mock]:
    """Setup common mocks for npm collection strategy tests."""

    def fake_exists(path: str) -> bool:
        # Return False for yarn.lock to ensure npm path is taken
        if "yarn.lock" in path:
            return False
        return True

    def fake_open(path: str, *args: Any, **kwargs: Any) -> Any:
        if "package-lock.json" in path:
            return json.dumps(package_lock)
        elif "package.json" in path:
            return json.dumps(package_json)
        raise FileNotFoundError

    def fake_path_join(*args: Any) -> str:
        result = "/".join(args)
        return result

    def fake_run_command(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> tuple[int, str, str]:
        if "list" in args and "npm" in args:
            # Convert package_lock structure to npm list format
            npm_list_output: dict[str, Any] = {
                "version": "1.0.0",
                "name": "test-project",
                "dependencies": {},
            }

            # Extract dependencies from package_lock
            packages = package_lock.get("packages", {})
            for key, pkg_data in packages.items():
                if key.startswith("node_modules/") and isinstance(pkg_data, dict):
                    pkg_name = key.rsplit("node_modules/", 1)[-1]
                    if "version" in pkg_data and not pkg_data.get("dev", False):
                        npm_list_output["dependencies"][pkg_name] = {
                            "version": pkg_data["version"]
                        }

            return (0, json.dumps(npm_list_output), "")

        # npm install
        return (0, "npm install completed", "")

    # Mock all the required functions
    mock_exists = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mock_path_join = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mock_open = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )
    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.output_from_command",
    )
    mock_run_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        side_effect=fake_run_command,
    )
    mock_requests = mocker.patch("requests.get", side_effect=requests_responses)

    return (
        mock_exists,
        mock_path_join,
        mock_open,
        mock_output_from_command,
        mock_run_command,
        mock_requests,
    )


def test_npm_collection_strategy_no_package_lock(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager_mock = create_source_code_manager_mock()
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        return_value=False,
    )
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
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
    ]
    result = strategy.augment_metadata(initial_metadata)
    assert result == initial_metadata


def test_npm_collection_strategy_is_bypassed_if_only_root_project(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager_mock = create_source_code_manager_mock()
    package_json: dict[str, Any] = {}
    package_lock: dict[str, Any] = {
        "packages": {
            "": {"dependencies": {}},
        }
    }
    requests_responses: list[mock.Mock] = []
    (
        mock_exists,
        mock_path_join,
        mock_open,
        mock_output_from_command,
        mock_run_command,
        mock_requests,
    ) = setup_npm_strategy_mocks(mocker, package_lock, package_json, requests_responses)

    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ONLY_ROOT_PROJECT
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
    ]
    result = strategy.augment_metadata(initial_metadata)
    assert result == initial_metadata
    mock_output_from_command.assert_not_called()
    assert mock_exists.call_count == 1
    assert mock_path_join.call_count == 1
    assert mock_open.call_count == 1
    mock_requests.assert_not_called()


def test_npm_collection_strategy_adds_npm_metadata(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager_mock = create_source_code_manager_mock()
    package_json: dict[str, Any] = {}
    package_lock: dict[str, Any] = {
        "packages": {
            "": {"dependencies": {"dep1": "^1.0.0", "dep2": "~2.0.0"}},
            "node_modules/dep1": {"version": "1.0.5", "dependencies": {}},
            "node_modules/dep2": {"version": "2.0.3", "dependencies": {}},
        }
    }

    requests_responses: list[mock.Mock] = [
        mock.Mock(status_code=200, json=lambda: {"license": "MIT", "author": "Alice"}),
        mock.Mock(
            status_code=200, json=lambda: {"license": "Apache-2.0", "author": "Bob"}
        ),
    ]

    (
        mock_exists,
        mock_path_join,
        mock_open,
        mock_output_from_command,
        mock_run_command,
        mock_requests,
    ) = setup_npm_strategy_mocks(mocker, package_lock, package_json, requests_responses)

    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )
    initial_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]
    result = strategy.augment_metadata(initial_metadata)
    expected_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
        Metadata(
            name="dep1",
            version="1.0.5",
            origin="npm:dep1",
            local_src_path=None,
            license=["MIT"],
            copyright=["Alice"],
        ),
        Metadata(
            name="dep2",
            version="2.0.3",
            origin="npm:dep2",
            local_src_path=None,
            license=["Apache-2.0"],
            copyright=["Bob"],
        ),
    ]
    assert result == expected_metadata
    # Verify npm install (via run_command_with_check) and npm list were called
    assert mock_run_command.call_count == 2
    mock_run_command.assert_any_call(
        ["npm", "install", "--omit=dev", "--ignore-scripts"],
        cwd="cache_dir/org_package1",
    )
    mock_run_command.assert_any_call(
        ["npm", "list", "--json", "--long", "--omit=dev", "--all"],
        cwd="cache_dir/org_package1",
    )
    mock_output_from_command.assert_not_called()
    assert mock_exists.call_count == 2  # package.json, yarn.lock
    assert mock_path_join.call_count == 2  # package.json, yarn.lock
    assert mock_open.call_count == 1  # package.json
    assert mock_requests.call_count == 2


def test_npm_collection_strategy_extracts_transitive_dependencies(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager_mock = create_source_code_manager_mock()
    package_json: dict[str, Any] = {}
    package_lock: dict[str, Any] = {
        "packages": {
            "": {"dependencies": {"dep1": "^1.0.0"}},
            "node_modules/dep1": {
                "version": "1.0.8",
                "dependencies": {"transitive1": ">=1.1.0", "transitive2": "~1.2.0"},
            },
            "node_modules/transitive1": {
                "version": "1.1.3",
                "dependencies": {"deep1": "^2.0.0"},
            },
            "node_modules/transitive2": {"version": "1.2.5", "dependencies": {}},
            "node_modules/deep1": {"version": "2.0.1", "dependencies": {}},
        }
    }

    requests_responses: list[mock.Mock] = [
        mock.Mock(status_code=200, json=lambda: {"license": "MIT", "author": "Alice"}),
        mock.Mock(
            status_code=200, json=lambda: {"license": "Apache-2.0", "author": "Bob"}
        ),
        mock.Mock(
            status_code=200,
            json=lambda: {"license": "BSD-3-Clause", "author": "Charlie"},
        ),
        mock.Mock(
            status_code=200, json=lambda: {"license": "GPL-3.0", "author": "David"}
        ),
    ]

    (
        mock_exists,
        mock_path_join,
        mock_open,
        mock_output_from_command,
        mock_run_command,
        mock_requests,
    ) = setup_npm_strategy_mocks(mocker, package_lock, package_json, requests_responses)

    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )
    initial_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]
    result = strategy.augment_metadata(initial_metadata)

    expected_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
        Metadata(
            name="dep1",
            version="1.0.8",
            origin="npm:dep1",
            local_src_path=None,
            license=["MIT"],
            copyright=["Alice"],
        ),
        Metadata(
            name="transitive1",
            version="1.1.3",
            origin="npm:transitive1",
            local_src_path=None,
            license=["Apache-2.0"],
            copyright=["Bob"],
        ),
        Metadata(
            name="transitive2",
            version="1.2.5",
            origin="npm:transitive2",
            local_src_path=None,
            license=["BSD-3-Clause"],
            copyright=["Charlie"],
        ),
        Metadata(
            name="deep1",
            version="2.0.1",
            origin="npm:deep1",
            local_src_path=None,
            license=["GPL-3.0"],
            copyright=["David"],
        ),
    ]
    assert result == expected_metadata
    # Verify npm install (via run_command_with_check) and npm list were called
    assert mock_run_command.call_count == 2
    mock_run_command.assert_any_call(
        ["npm", "install", "--omit=dev", "--ignore-scripts"],
        cwd="cache_dir/org_package1",
    )
    mock_run_command.assert_any_call(
        ["npm", "list", "--json", "--long", "--omit=dev", "--all"],
        cwd="cache_dir/org_package1",
    )
    mock_output_from_command.assert_not_called()
    assert mock_exists.call_count == 2  # package.json, yarn.lock
    assert mock_path_join.call_count == 2  # package.json, yarn.lock
    assert mock_open.call_count == 1  # package.json
    assert mock_requests.call_count == 4


def test_npm_collection_strategy_avoids_duplicates_and_respects_only_transitive(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager_mock = create_source_code_manager_mock()
    package_json: dict[str, Any] = {}
    package_lock = {
        "packages": {
            "": {"dependencies": {"dep1": "^1.0.0"}},
            "node_modules/dep1": {"version": "1.0.2", "dependencies": {}},
        }
    }

    requests_responses = [
        mock.Mock(status_code=200, json=lambda: {"license": "MIT", "author": "Alice"})
    ]

    (
        mock_exists,
        mock_path_join,
        mock_open,
        mock_output_from_command,
        mock_run_command,
        mock_requests,
    ) = setup_npm_strategy_mocks(mocker, package_lock, package_json, requests_responses)

    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ONLY_TRANSITIVE_DEPENDENCIES
    )
    initial_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
        Metadata(
            name="dep1",
            version="1.0.2",
            origin="npm:dep1",
            local_src_path=None,
            license=["MIT"],
            copyright=["Alice"],
        ),
    ]
    result = strategy.augment_metadata(initial_metadata)
    expected_metadata = [
        Metadata(
            name="dep1",
            version="1.0.2",
            origin="npm:dep1",
            local_src_path=None,
            license=["MIT"],
            copyright=["Alice"],
        ),
    ]
    assert result == expected_metadata
    # Verify npm install (via run_command_with_check) and npm list were called
    assert mock_run_command.call_count == 2
    mock_run_command.assert_any_call(
        ["npm", "install", "--omit=dev", "--ignore-scripts"],
        cwd="cache_dir/org_package1",
    )
    mock_run_command.assert_any_call(
        ["npm", "list", "--json", "--long", "--omit=dev", "--all"],
        cwd="cache_dir/org_package1",
    )
    mock_output_from_command.assert_not_called()
    assert mock_exists.call_count == 2  # package.json, yarn.lock
    assert mock_path_join.call_count == 2  # package.json, yarn.lock
    assert mock_open.call_count == 1  # package.json
    assert mock_requests.call_count == 1


def test_npm_collection_strategy_handles_missing_packages_key(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager_mock = create_source_code_manager_mock()
    package_json: dict[str, Any] = {}
    package_lock: dict[str, Any] = {
        "dependencies": {
            "dep1": {"version": "1.0.0", "resolved": "https://npmjs.com/dep1"},
        }
    }

    requests_responses: list[mock.Mock] = []

    (
        mock_exists,
        mock_path_join,
        mock_open,
        mock_output_from_command,
        mock_run_command,
        mock_requests,
    ) = setup_npm_strategy_mocks(mocker, package_lock, package_json, requests_responses)

    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )
    initial_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]
    result = strategy.augment_metadata(initial_metadata)
    # Should return original metadata when packages key is missing (npm list returns no deps)
    # Verify npm install (via run_command_with_check) and npm list were called
    assert mock_run_command.call_count == 2
    mock_run_command.assert_any_call(
        ["npm", "install", "--omit=dev", "--ignore-scripts"],
        cwd="cache_dir/org_package1",
    )
    mock_run_command.assert_any_call(
        ["npm", "list", "--json", "--long", "--omit=dev", "--all"],
        cwd="cache_dir/org_package1",
    )
    mock_output_from_command.assert_not_called()
    assert mock_exists.call_count == 2  # package.json, yarn.lock
    assert mock_path_join.call_count == 2  # package.json, yarn.lock
    assert mock_open.call_count == 1  # package.json
    mock_requests.assert_not_called()
    assert result == initial_metadata


def test_npm_collection_strategy_handles_missing_root_package(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager_mock = create_source_code_manager_mock()
    package_json: dict[str, Any] = {}
    package_lock: dict[str, Any] = {
        "packages": {"node_modules/dep1": {"version": "1.0.0", "dependencies": {}}}
    }

    requests_responses: list[mock.Mock] = [
        mock.Mock(status_code=200, json=lambda: {"license": "MIT", "author": "Alice"}),
    ]

    (
        mock_exists,
        mock_path_join,
        mock_open,
        mock_output_from_command,
        mock_run_command,
        mock_requests,
    ) = setup_npm_strategy_mocks(mocker, package_lock, package_json, requests_responses)

    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )
    initial_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]
    result = strategy.augment_metadata(initial_metadata)
    # Flat iteration discovers dep1 even without a root package key
    expected_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
        Metadata(
            name="dep1",
            version="1.0.0",
            origin="npm:dep1",
            local_src_path=None,
            license=["MIT"],
            copyright=["Alice"],
        ),
    ]
    assert result == expected_metadata
    # Verify npm install (via run_command_with_check) and npm list were called
    assert mock_run_command.call_count == 2
    mock_run_command.assert_any_call(
        ["npm", "install", "--omit=dev", "--ignore-scripts"],
        cwd="cache_dir/org_package1",
    )
    mock_run_command.assert_any_call(
        ["npm", "list", "--json", "--long", "--omit=dev", "--all"],
        cwd="cache_dir/org_package1",
    )
    mock_output_from_command.assert_not_called()
    assert mock_exists.call_count == 2  # package.json, yarn.lock
    assert mock_path_join.call_count == 2  # package.json, yarn.lock
    assert mock_open.call_count == 1  # package.json
    assert mock_requests.call_count == 1


def test_npm_collection_strategy_handles_registry_api_failures(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager_mock = create_source_code_manager_mock()
    package_json: dict[str, Any] = {}
    package_lock = {
        "packages": {
            "": {"dependencies": {"dep1": "1.0.0", "dep2": "2.0.0"}},
            "node_modules/dep1": {"version": "1.0.0", "dependencies": {}},
            "node_modules/dep2": {"version": "2.0.0", "dependencies": {}},
        }
    }

    requests_responses = [
        mock.Mock(status_code=404),  # dep1 not found
        mock.Mock(
            status_code=200, json=lambda: {"license": "Apache-2.0", "author": "Bob"}
        ),
    ]

    (
        mock_exists,
        mock_path_join,
        mock_open,
        mock_output_from_command,
        mock_run_command,
        mock_requests,
    ) = setup_npm_strategy_mocks(mocker, package_lock, package_json, requests_responses)

    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )
    initial_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]
    result = strategy.augment_metadata(initial_metadata)

    assert len(result) == 3

    dep1_meta = next((m for m in result if m.name == "dep1"), None)
    dep2_meta = next((m for m in result if m.name == "dep2"), None)

    assert dep1_meta is not None
    assert dep2_meta is not None
    assert dep1_meta.license == []  # Should be empty due to 404
    assert dep2_meta.license == ["Apache-2.0"]  # Should have license
    # Verify npm install (via run_command_with_check) and npm list were called
    assert mock_run_command.call_count == 2
    mock_run_command.assert_any_call(
        ["npm", "install", "--omit=dev", "--ignore-scripts"],
        cwd="cache_dir/org_package1",
    )
    mock_run_command.assert_any_call(
        ["npm", "list", "--json", "--long", "--omit=dev", "--all"],
        cwd="cache_dir/org_package1",
    )
    mock_output_from_command.assert_not_called()
    assert mock_exists.call_count == 2  # package.json, yarn.lock
    assert mock_path_join.call_count == 2  # package.json, yarn.lock
    assert mock_open.call_count == 1  # package.json
    assert mock_requests.call_count == 2


def test_npm_collection_strategy_logs_warning_on_non_200_response(
    mocker: pytest_mock.MockFixture,
    caplog: LogCaptureFixture,
) -> None:
    source_code_manager_mock = create_source_code_manager_mock()
    package_json: dict[str, Any] = {}
    package_lock = {
        "packages": {
            "": {"dependencies": {"dep1": "1.0.0"}},
            "node_modules/dep1": {"version": "1.0.0", "dependencies": {}},
        }
    }
    requests_responses = [mock.Mock(status_code=404, text="Not Found")]

    (
        mock_exists,
        mock_path_join,
        mock_open,
        mock_output_from_command,
        mock_run_command,
        mock_requests,
    ) = setup_npm_strategy_mocks(mocker, package_lock, package_json, requests_responses)

    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )
    initial_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    with caplog.at_level(logging.WARNING):
        result = strategy.augment_metadata(initial_metadata)

    expected_warning = (
        "Failed to fetch npm registry metadata for dep1@1.0.0: 404, Not Found"
    )
    assert any(expected_warning in record.message for record in caplog.records)

    assert len(result) == 2
    dep_meta = next((m for m in result if m.name == "dep1"), None)
    assert dep_meta is not None
    assert dep_meta.version == "1.0.0"
    assert dep_meta.license == []
    assert dep_meta.copyright == []
    # Verify npm install (via run_command_with_check) and npm list were called
    assert mock_run_command.call_count == 2
    mock_run_command.assert_any_call(
        ["npm", "install", "--omit=dev", "--ignore-scripts"],
        cwd="cache_dir/org_package1",
    )
    mock_run_command.assert_any_call(
        ["npm", "list", "--json", "--long", "--omit=dev", "--all"],
        cwd="cache_dir/org_package1",
    )
    mock_output_from_command.assert_not_called()
    assert mock_exists.call_count == 2  # package.json, yarn.lock
    assert mock_path_join.call_count == 2  # package.json, yarn.lock
    assert mock_open.call_count == 1  # package.json
    assert mock_requests.call_count == 1


def test_npm_collection_strategy_handles_npm_install_failure(
    mocker: pytest_mock.MockFixture,
    caplog: LogCaptureFixture,
) -> None:
    source_code_manager_mock = create_source_code_manager_mock()
    package_json: dict[str, Any] = {"name": "test-project", "version": "1.0.0"}
    package_lock: dict[str, Any] = {}
    requests_responses: list[mock.Mock] = []

    (
        mock_exists,
        mock_path_join,
        mock_open,
        mock_output_from_command,
        mock_run_command,
        mock_requests,
    ) = setup_npm_strategy_mocks(mocker, package_lock, package_json, requests_responses)

    # Override run_command_with_check to return non-zero exit code
    mock_run_command.side_effect = None
    mock_run_command.return_value = (1, "npm install stdout", "npm ERR! not found")

    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )
    initial_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    with caplog.at_level(logging.WARNING):
        result = strategy.augment_metadata(initial_metadata)

    expected_warning = (
        "npm install failed for package1: "
        "stdout:\nnpm install stdout\nstderr:\nnpm ERR! not found"
    )
    assert any(expected_warning in record.message for record in caplog.records)

    assert result == initial_metadata
    # Verify npm install was attempted via run_command_with_check
    mock_run_command.assert_called_once_with(
        ["npm", "install", "--omit=dev", "--ignore-scripts"],
        cwd="cache_dir/org_package1",
    )
    # npm list should NOT have been called (install failed)
    mock_output_from_command.assert_not_called()
    assert mock_exists.call_count == 2  # package.json, yarn.lock
    assert mock_path_join.call_count == 2  # package.json, yarn.lock
    mock_open.assert_called_once()  # Only package.json
    mock_requests.assert_not_called()


def test_npm_collection_strategy_no_package_json(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test that strategy returns original metadata when package.json is not found."""
    source_code_manager_mock = create_source_code_manager_mock()
    package_lock: dict[str, Any] = {}
    package_json: dict[str, Any] = {}
    requests_responses: list[mock.Mock] = []

    def fake_exists(path: str) -> bool:
        return False

    (
        mock_exists,
        mock_path_join,
        mock_open,
        mock_output_from_command,
        mock_run_command,
        mock_requests,
    ) = setup_npm_strategy_mocks(mocker, package_lock, package_json, requests_responses)

    mock_exists.side_effect = fake_exists

    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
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
    ]
    result = strategy.augment_metadata(initial_metadata)
    assert result == initial_metadata

    # Verify path_exists was called with package.json path
    mock_path_join.assert_called_once_with("cache_dir/org_package1", "package.json")
    mock_exists.assert_called_once()
    mock_output_from_command.assert_not_called()
    mock_open.assert_not_called()
    mock_requests.assert_not_called()


def test_npm_collection_strategy_handles_workspaces(
    mocker: pytest_mock.MockFixture,
    caplog: LogCaptureFixture,
) -> None:
    """Test strategy handles workspaces with warning and unchanged metadata."""
    source_code_manager_mock = create_source_code_manager_mock()

    package_json: dict[str, Any] = {
        "name": "test-workspace-project",
        "version": "1.0.0",
        "workspaces": ["packages/*", "apps/*"],
    }

    package_lock: dict[str, Any] = {}
    requests_responses: list[mock.Mock] = []

    (
        mock_exists,
        mock_path_join,
        mock_open,
        mock_output_from_command,
        mock_run_command,
        mock_requests,
    ) = setup_npm_strategy_mocks(mocker, package_lock, package_json, requests_responses)

    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )
    initial_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    with caplog.at_level(logging.WARNING):
        result = strategy.augment_metadata(initial_metadata)

    # Verify warning is logged
    expected_warning = "Node projects using workspaces are not supported yet by the NPM collection strategy."
    assert any(expected_warning in record.message for record in caplog.records)

    # Verify original metadata is returned unchanged
    assert result == initial_metadata

    # Verify early return - npm install should not be called
    mock_exists.assert_called_once()
    mock_path_join.assert_called_once_with("cache_dir/org_package1", "package.json")
    mock_open.assert_called_once()
    mock_output_from_command.assert_not_called()
    mock_requests.assert_not_called()


def test_npm_handles_complex_semver_ranges(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test that complex semver ranges in dependencies are ignored and resolved versions are used."""
    source_code_manager_mock = create_source_code_manager_mock()
    package_json: dict[str, Any] = {}
    package_lock: dict[str, Any] = {
        "packages": {
            "": {
                "dependencies": {
                    "dep1": ">=1.0.0 <2.0.0",  # Complex range
                    "dep2": "<1.5.0",  # Less than
                    "dep3": "1.0.0 - 2.0.0",  # Hyphen range
                }
            },
            "node_modules/dep1": {"version": "1.5.3", "dependencies": {}},
            "node_modules/dep2": {"version": "1.4.2", "dependencies": {}},
            "node_modules/dep3": {"version": "1.8.0", "dependencies": {}},
        }
    }

    requests_responses: list[mock.Mock] = [
        mock.Mock(status_code=200, json=lambda: {"license": "MIT", "author": "Alice"}),
        mock.Mock(
            status_code=200, json=lambda: {"license": "Apache-2.0", "author": "Bob"}
        ),
        mock.Mock(status_code=200, json=lambda: {"license": "ISC", "author": "Carol"}),
    ]

    (
        mock_exists,
        mock_path_join,
        mock_open,
        mock_output_from_command,
        mock_run_command,
        mock_requests,
    ) = setup_npm_strategy_mocks(mocker, package_lock, package_json, requests_responses)

    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )
    initial_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]
    result = strategy.augment_metadata(initial_metadata)

    # Verify that resolved versions from the version field are used, not the complex ranges
    expected_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
        Metadata(
            name="dep1",
            version="1.5.3",  # Resolved version, not the range
            origin="npm:dep1",
            local_src_path=None,
            license=["MIT"],
            copyright=["Alice"],
        ),
        Metadata(
            name="dep2",
            version="1.4.2",  # Resolved version, not the range
            origin="npm:dep2",
            local_src_path=None,
            license=["Apache-2.0"],
            copyright=["Bob"],
        ),
        Metadata(
            name="dep3",
            version="1.8.0",  # Resolved version, not the range
            origin="npm:dep3",
            local_src_path=None,
            license=["ISC"],
            copyright=["Carol"],
        ),
    ]
    assert result == expected_metadata
    assert mock_requests.call_count == 3


def test_npm_handles_missing_node_modules_entry(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test that packages without node_modules entries are silently skipped."""
    source_code_manager_mock = create_source_code_manager_mock()
    package_json: dict[str, Any] = {}
    package_lock: dict[str, Any] = {
        "packages": {
            "": {
                "dependencies": {
                    "dep1": "^1.0.0",
                    "dep2": "^2.0.0",  # This one is missing from node_modules
                    "dep3": "^3.0.0",
                }
            },
            "node_modules/dep1": {"version": "1.0.5", "dependencies": {}},
            # dep2 is intentionally missing
            "node_modules/dep3": {
                "version": "3.1.0",
                "dependencies": {
                    "transitive1": "^1.0.0"  # This transitive is also missing
                },
            },
        }
    }

    requests_responses: list[mock.Mock] = [
        mock.Mock(status_code=200, json=lambda: {"license": "MIT", "author": "Alice"}),
        mock.Mock(status_code=200, json=lambda: {"license": "ISC", "author": "Carol"}),
    ]

    (
        mock_exists,
        mock_path_join,
        mock_open,
        mock_output_from_command,
        mock_run_command,
        mock_requests,
    ) = setup_npm_strategy_mocks(mocker, package_lock, package_json, requests_responses)

    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )
    initial_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    # Verify that only dependencies with node_modules entries are added
    expected_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
        Metadata(
            name="dep1",
            version="1.0.5",
            origin="npm:dep1",
            local_src_path=None,
            license=["MIT"],
            copyright=["Alice"],
        ),
        Metadata(
            name="dep3",
            version="3.1.0",
            origin="npm:dep3",
            local_src_path=None,
            license=["ISC"],
            copyright=["Carol"],
        ),
    ]
    assert result == expected_metadata

    # Only 2 requests should be made (for dep1 and dep3)
    # dep2 and transitive1 are silently skipped since they have no node_modules entries
    assert mock_requests.call_count == 2


def test_extract_copyright_from_pkg_data() -> None:
    """Test _extract_copyright_from_pkg_data with various author formats."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    test_cases = {
        # Author as string
        '{"author": "John Doe"}': ["John Doe"],
        '{"author": "Jane Smith <jane@example.com>"}': [
            "Jane Smith <jane@example.com>"
        ],
        # Author as dict with name
        '{"author": {"name": "Alice Cooper"}}': ["Alice Cooper"],
        '{"author": {"name": "Bob Wilson", "email": "bob@example.com"}}': [
            "Bob Wilson"
        ],
        # Missing author key
        "{}": [],
        '{"license": "MIT"}': [],
        # Author is None or empty
        '{"author": null}': [],
        '{"author": ""}': [],
        # Author as dict without name
        '{"author": {"email": "test@example.com"}}': [],
        '{"author": {"url": "https://example.com"}}': [],
        # Author as other types
        '{"author": []}': [],
        '{"author": 123}': [],
        '{"author": true}': [],
    }

    for test_input, expected_output in test_cases.items():
        pkg_data = json.loads(test_input)
        result = strategy._extract_copyright_from_pkg_data(pkg_data)
        assert (
            result == expected_output
        ), f"Failed for '{test_input}': expected '{expected_output}', got '{result}'"


# ============================================================================
# Tests for Yarn support
# ============================================================================


def test_detect_package_manager_with_yarn_lock(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test _detect_package_manager returns 'yarn' when yarn.lock exists."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    def fake_exists(path: str) -> bool:
        return "yarn.lock" in path

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )

    result = strategy._detect_package_manager("/project/path")
    assert result == "yarn"


def test_detect_package_manager_without_yarn_lock(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test _detect_package_manager returns 'npm' when yarn.lock doesn't exist."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    def fake_exists(path: str) -> bool:
        return False

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )

    result = strategy._detect_package_manager("/project/path")
    assert result == "npm"


def test_extract_yarn_aliases_from_tree_with_aliases() -> None:
    """Test _extract_yarn_aliases_from_tree extracts aliases correctly."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    trees: list[dict[str, Any]] = [
        {
            "name": "dep1@1.0.0",
            "children": [
                {"name": "string-width-cjs@npm:string-width@^4.2.0"},
                {"name": "ansi-regex@^5.0.1"},
            ],
        },
        {
            "name": "dep2@2.0.0",
            "children": [
                {"name": "wrap-ansi-cjs@npm:wrap-ansi@^7.0.0"},
                {
                    "name": "nested@1.0.0",
                    "children": [
                        {"name": "strip-ansi-cjs@npm:strip-ansi@^6.0.1"},
                    ],
                },
            ],
        },
    ]

    result = strategy._extract_yarn_aliases_from_tree(trees)
    expected = {
        "string-width-cjs": "string-width",
        "wrap-ansi-cjs": "wrap-ansi",
        "strip-ansi-cjs": "strip-ansi",
    }
    assert result == expected


def test_extract_yarn_aliases_from_tree_no_aliases() -> None:
    """Test _extract_yarn_aliases_from_tree with no aliases."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    trees = [
        {
            "name": "dep1@1.0.0",
            "children": [
                {"name": "ansi-regex@^5.0.1"},
                {"name": "another-dep@^2.0.0"},
            ],
        },
    ]

    result = strategy._extract_yarn_aliases_from_tree(trees)
    assert result == {}


def test_extract_yarn_aliases_from_tree_empty_trees() -> None:
    """Test _extract_yarn_aliases_from_tree with empty trees."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    result = strategy._extract_yarn_aliases_from_tree([])
    assert result == {}


def test_extract_yarn_aliases_from_tree_malformed_children() -> None:
    """Test _extract_yarn_aliases_from_tree handles malformed children."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    trees = [
        {
            "name": "dep1@1.0.0",
            "children": [
                {"name": ""},  # Empty name
                "not-a-dict",  # Not a dict
                {"no-name-key": "value"},  # Missing name key
            ],
        },
    ]

    result = strategy._extract_yarn_aliases_from_tree(trees)
    assert result == {}


def test_get_yarn_dependencies_success(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test _get_yarn_dependencies successfully extracts dependencies."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    # Yarn output has multiple JSON objects on separate lines
    yarn_output = """{"type":"tree","data":{"type":"list","trees":[{"name":"lodash@4.17.21","children":[]},{"name":"react@18.2.0","children":[{"name":"loose-envify@1.4.0"}]},{"name":"loose-envify@1.4.0","children":[]}]}}"""

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=lambda *args: "/".join(args),
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        return_value="",  # Empty yarn.lock, no aliases
    )
    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.output_from_command",
        return_value=yarn_output,
    )

    result = strategy._get_yarn_dependencies("/project/path")
    expected = {
        "lodash": "4.17.21",
        "react": "18.2.0",
        "loose-envify": "1.4.0",
    }
    assert result == expected

    # Verify that the command includes --production flag to exclude dev dependencies
    mock_output_from_command.assert_called_once()
    called_args = mock_output_from_command.call_args[0][0]
    assert "--production" in called_args
    assert "yarn" in called_args
    assert "list" in called_args


def test_get_yarn_dependencies_with_scoped_packages(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test _get_yarn_dependencies handles scoped packages."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    yarn_output = """{"type":"tree","data":{"type":"list","trees":[{"name":"@datadog/browser-core@5.0.0","children":[]},{"name":"@babel/runtime@7.22.0","children":[]}]}}"""

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=lambda *args: "/".join(args),
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        return_value="",  # Empty yarn.lock, no aliases
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.output_from_command",
        return_value=yarn_output,
    )

    result = strategy._get_yarn_dependencies("/project/path")
    expected = {
        "@datadog/browser-core": "5.0.0",
        "@babel/runtime": "7.22.0",
    }
    assert result == expected


def test_get_yarn_dependencies_with_aliases(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test _get_yarn_dependencies resolves aliases correctly."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    yarn_output = """{"type":"tree","data":{"type":"list","trees":[{"name":"string-width@4.2.3","children":[]},{"name":"string-width-cjs@4.2.3","children":[{"name":"string-width-cjs@npm:string-width@^4.2.0"}]}]}}"""

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=lambda *args: "/".join(args),
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        return_value="",  # Empty yarn.lock, no aliases from lock file (aliases are in tree)
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.output_from_command",
        return_value=yarn_output,
    )

    result = strategy._get_yarn_dependencies("/project/path")
    # The alias should be resolved to the real package name
    assert "string-width" in result
    assert result["string-width"] == "4.2.3"


def test_get_yarn_dependencies_empty_output(
    mocker: pytest_mock.MockFixture,
    caplog: LogCaptureFixture,
) -> None:
    """Test _get_yarn_dependencies handles empty output."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=lambda *args: "/".join(args),
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        return_value="",  # Empty yarn.lock, no aliases
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.output_from_command",
        return_value="",
    )

    with caplog.at_level(logging.ERROR):
        result = strategy._get_yarn_dependencies("/project/path")

    assert result == {}
    assert any(
        "Yarn list produced no output" in record.message for record in caplog.records
    )


def test_get_yarn_dependencies_invalid_json(
    mocker: pytest_mock.MockFixture,
    caplog: LogCaptureFixture,
) -> None:
    """Test _get_yarn_dependencies handles invalid JSON output."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=lambda *args: "/".join(args),
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        return_value="",  # Empty yarn.lock, no aliases
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.output_from_command",
        return_value="not valid json\nanother line\n",
    )

    with caplog.at_level(logging.ERROR):
        result = strategy._get_yarn_dependencies("/project/path")

    assert result == {}
    assert any(
        "did not produce valid JSON output" in record.message
        for record in caplog.records
    )


def test_get_yarn_dependencies_command_failure(
    mocker: pytest_mock.MockFixture,
    caplog: LogCaptureFixture,
) -> None:
    """Test _get_yarn_dependencies handles command failure."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=lambda *args: "/".join(args),
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        return_value="",  # Empty yarn.lock, no aliases
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.output_from_command",
        side_effect=OSError("Yarn command failed"),
    )

    with caplog.at_level(logging.WARNING):
        result = strategy._get_yarn_dependencies("/project/path")

    assert result == {}
    assert any("Failed to run yarn list" in record.message for record in caplog.records)


def test_npm_collection_strategy_with_yarn_project(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test npm collection strategy handles Yarn projects."""
    source_code_manager_mock = create_source_code_manager_mock()
    package_json: dict[str, Any] = {"name": "test-package", "version": "1.0.0"}

    yarn_output = """{"type":"tree","data":{"type":"list","trees":[{"name":"lodash@4.17.21","children":[]},{"name":"react@18.2.0","children":[]}]}}"""

    requests_responses: list[mock.Mock] = [
        mock.Mock(status_code=200, json=lambda: {"license": "MIT", "author": "John"}),
        mock.Mock(status_code=200, json=lambda: {"license": "MIT", "author": "Meta"}),
    ]

    def fake_exists(path: str) -> bool:
        return True

    def fake_open(path: str, *args: Any, **kwargs: Any) -> Any:
        if "package.json" in path:
            return json.dumps(package_json)
        if "yarn.lock" in path:
            return ""  # Empty yarn.lock, no aliases
        raise FileNotFoundError

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_output_from_command(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> str:
        if args == ["yarn", "--version"]:
            return "1.22.19"
        elif "yarn" in args and "list" in args:
            return yarn_output
        return ""

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )
    mock_output_from_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.output_from_command",
        side_effect=fake_output_from_command,
    )
    mocker.patch("requests.get", side_effect=requests_responses)

    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )
    initial_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]
    result = strategy.augment_metadata(initial_metadata)

    # Should have root package + 2 dependencies
    assert len(result) == 3

    # Check root package metadata was enriched from package.json
    assert result[0].name == "test-package"  # Enriched from package.json
    assert result[0].version == "1.0.0"  # Enriched from package.json
    assert result[0].origin == "https://github.com/org/package1"

    # Check dependencies were added
    dep_names = {m.name for m in result[1:]}
    assert "lodash" in dep_names
    assert "react" in dep_names

    # Verify that the yarn list command includes --production flag
    yarn_list_calls = [
        call
        for call in mock_output_from_command.call_args_list
        if "list" in str(call) and "yarn" in str(call)
    ]
    assert len(yarn_list_calls) > 0
    yarn_command = str(yarn_list_calls[0])
    assert "--production" in yarn_command

    # Verify yarn list was called, not npm install
    yarn_list_called = any(
        "list" in str(call) and "yarn" in str(call)
        for call in mock_output_from_command.call_args_list
    )
    assert yarn_list_called


def test_npm_collection_strategy_yarn_not_installed(
    mocker: pytest_mock.MockFixture,
    caplog: LogCaptureFixture,
) -> None:
    """Test npm collection strategy handles yarn not being installed."""
    source_code_manager_mock = create_source_code_manager_mock()
    package_json: dict[str, Any] = {"name": "test-package", "version": "1.0.0"}

    def fake_exists(path: str) -> bool:
        return True

    def fake_open(path: str, *args: Any, **kwargs: Any) -> Any:
        if "package.json" in path:
            return json.dumps(package_json)
        raise FileNotFoundError

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_output_from_command(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> str:
        if args == ["yarn", "--version"]:
            raise OSError("yarn: command not found")
        return ""

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.output_from_command",
        side_effect=fake_output_from_command,
    )

    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )
    initial_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    with caplog.at_level(logging.ERROR):
        result = strategy.augment_metadata(initial_metadata)

    # Should return metadata with root enriched from package.json (no dependencies)
    assert len(result) == 1
    assert result[0].name == "test-package"  # Enriched from package.json
    assert result[0].version == "1.0.0"  # Enriched from package.json
    assert any("Yarn is not installed" in record.message for record in caplog.records)


# ============================================================================
# Tests for multi-location yarn.lock support
# ============================================================================


def test_collect_yarn_deps_from_location_with_existing_lock(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test _collect_yarn_deps_from_location finds and processes yarn.lock."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    yarn_output = """
{"type":"tree","data":{"trees":[{"name":"lodash@4.17.21"},{"name":"react@17.0.0"}]}}
"""

    def fake_exists(path: str) -> bool:
        return "yarn.lock" in path

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_output(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> str:
        if "yarn" in args and "list" in args:
            return yarn_output
        return "1.22.0"

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        return_value="",  # Empty yarn.lock, no aliases
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.output_from_command",
        side_effect=fake_output,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        return_value=(0, "npm install completed", ""),
    )

    result = strategy._collect_yarn_deps_from_location("/test/path", "test-location")

    assert len(result) == 2
    assert result["lodash"] == "4.17.21"
    assert result["react"] == "17.0.0"


def test_collect_yarn_deps_from_location_without_lock(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test _collect_yarn_deps_from_location returns empty dict when no yarn.lock."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    def fake_exists(path: str) -> bool:
        return False

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )

    result = strategy._collect_yarn_deps_from_location("/test/path", "test-location")

    assert len(result) == 0


def test_augment_metadata_with_single_subdirectory(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test augment_metadata collects from root and single subdirectory."""
    source_code_manager_mock = create_source_code_manager_mock()

    package_json = {
        "name": "test-package",
        "version": "1.0.0",
        "license": "MIT",
    }

    # Root has lodash and react
    root_yarn_output = """
{"type":"tree","data":{"trees":[{"name":"lodash@4.17.21"},{"name":"react@17.0.0"}]}}
"""

    # Subdir has axios and react (same version)
    subdir_yarn_output = """
{"type":"tree","data":{"trees":[{"name":"axios@1.0.0"},{"name":"react@17.0.0"}]}}
"""

    def fake_exists(path: str) -> bool:
        if "package.json" in path:
            return True
        if "yarn.lock" in path:
            return True
        if "cache_dir/org_package1/subdir" in path:
            return True
        return False

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_open(path: str) -> str:
        if "package.json" in path:
            return json.dumps(package_json)
        return ""

    def fake_output(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> str:
        if args == ["yarn", "--version"]:
            return "1.22.0"
        if "yarn" in args and "list" in args:
            if cwd and "/subdir" in cwd:
                return subdir_yarn_output
            return root_yarn_output
        return ""

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.output_from_command",
        side_effect=fake_output,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        return_value=(0, "npm install completed", ""),
    )

    # Mock requests for npm registry
    mock_get = mocker.patch("requests.get")
    mock_response = mock.Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"license": "MIT"}
    mock_get.return_value = mock_response

    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL, yarn_subdirs=["subdir"]
    )

    initial_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    # Should have root package + lodash + react + axios (react deduplicated)
    assert len(result) == 4
    names = {m.name for m in result}
    assert "lodash" in names
    assert "react" in names
    assert "axios" in names


def test_augment_metadata_with_multiple_subdirectories(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test augment_metadata collects from root and multiple subdirectories."""
    source_code_manager_mock = create_source_code_manager_mock()

    package_json = {
        "name": "test-package",
        "version": "1.0.0",
        "license": "MIT",
    }

    root_yarn_output = """
{"type":"tree","data":{"trees":[{"name":"lodash@4.17.21"}]}}
"""

    subdir1_yarn_output = """
{"type":"tree","data":{"trees":[{"name":"react@17.0.0"}]}}
"""

    subdir2_yarn_output = """
{"type":"tree","data":{"trees":[{"name":"axios@1.0.0"}]}}
"""

    def fake_exists(path: str) -> bool:
        if "package.json" in path:
            return True
        if "yarn.lock" in path:
            return True
        if any(sub in path for sub in ["subdir1", "subdir2"]):
            return True
        return False

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_open(path: str) -> str:
        if "package.json" in path:
            return json.dumps(package_json)
        return ""

    def fake_output(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> str:
        if args == ["yarn", "--version"]:
            return "1.22.0"
        if "yarn" in args and "list" in args:
            if cwd and "/subdir1" in cwd:
                return subdir1_yarn_output
            elif cwd and "/subdir2" in cwd:
                return subdir2_yarn_output
            return root_yarn_output
        return ""

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.output_from_command",
        side_effect=fake_output,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        return_value=(0, "npm install completed", ""),
    )

    # Mock requests for npm registry
    mock_get = mocker.patch("requests.get")
    mock_response = mock.Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"license": "MIT"}
    mock_get.return_value = mock_response

    strategy = NpmMetadataCollectionStrategy(
        "package1",
        source_code_manager_mock,
        ProjectScope.ALL,
        yarn_subdirs=["subdir1", "subdir2"],
    )

    initial_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    # Should have root package + lodash + react + axios
    assert len(result) == 4
    names = {m.name for m in result}
    assert "lodash" in names
    assert "react" in names
    assert "axios" in names


def test_augment_metadata_with_missing_subdirectory(
    mocker: pytest_mock.MockFixture,
    caplog: LogCaptureFixture,
) -> None:
    """Test augment_metadata handles missing subdirectory gracefully."""
    source_code_manager_mock = create_source_code_manager_mock()

    package_json = {
        "name": "test-package",
        "version": "1.0.0",
        "license": "MIT",
    }

    root_yarn_output = """
{"type":"tree","data":{"trees":[{"name":"lodash@4.17.21"}]}}
"""

    def fake_exists(path: str) -> bool:
        if "package.json" in path:
            return True
        if "yarn.lock" in path and "missing-subdir" not in path:
            return True
        if "missing-subdir" in path:
            return False
        return False

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_open(path: str) -> str:
        if "package.json" in path:
            return json.dumps(package_json)
        return ""

    def fake_output(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> str:
        if args == ["yarn", "--version"]:
            return "1.22.0"
        if "yarn" in args and "list" in args:
            return root_yarn_output
        return ""

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.output_from_command",
        side_effect=fake_output,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        return_value=(0, "npm install completed", ""),
    )

    # Mock requests for npm registry
    mock_get = mocker.patch("requests.get")
    mock_response = mock.Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"license": "MIT"}
    mock_get.return_value = mock_response

    strategy = NpmMetadataCollectionStrategy(
        "package1",
        source_code_manager_mock,
        ProjectScope.ALL,
        yarn_subdirs=["missing-subdir"],
    )

    initial_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    with caplog.at_level(logging.WARNING):
        result = strategy.augment_metadata(initial_metadata)

    # Should have root package + lodash (missing subdir skipped)
    assert len(result) == 2
    assert any("missing-subdir" in record.message for record in caplog.records)
    assert any("does not exist" in record.message for record in caplog.records)


def test_augment_metadata_with_version_conflicts(
    mocker: pytest_mock.MockFixture,
    caplog: LogCaptureFixture,
) -> None:
    """Test augment_metadata handles multiple versions of same package."""
    source_code_manager_mock = create_source_code_manager_mock()

    package_json = {
        "name": "test-package",
        "version": "1.0.0",
        "license": "MIT",
    }

    # Root has react@17.0.0
    root_yarn_output = """
{"type":"tree","data":{"trees":[{"name":"react@17.0.0"}]}}
"""

    # Subdir has react@18.0.0
    subdir_yarn_output = """
{"type":"tree","data":{"trees":[{"name":"react@18.0.0"}]}}
"""

    def fake_exists(path: str) -> bool:
        if "package.json" in path:
            return True
        if "yarn.lock" in path:
            return True
        if "subdir" in path:
            return True
        return False

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_open(path: str) -> str:
        if "package.json" in path:
            return json.dumps(package_json)
        return ""

    def fake_output(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> str:
        if args == ["yarn", "--version"]:
            return "1.22.0"
        if "yarn" in args and "list" in args:
            if cwd and "/subdir" in cwd:
                return subdir_yarn_output
            return root_yarn_output
        return ""

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.output_from_command",
        side_effect=fake_output,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        return_value=(0, "npm install completed", ""),
    )

    # Mock requests for npm registry
    mock_get = mocker.patch("requests.get")
    mock_response = mock.Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"license": "MIT"}
    mock_get.return_value = mock_response

    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL, yarn_subdirs=["subdir"]
    )

    initial_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    with caplog.at_level(logging.INFO):
        result = strategy.augment_metadata(initial_metadata)

    # Should have root package + react@17.0.0 + react@18.0.0
    assert len(result) == 3
    react_entries = [m for m in result if m.name == "react"]
    assert len(react_entries) == 2
    versions = {m.version for m in react_entries}
    assert "17.0.0" in versions
    assert "18.0.0" in versions

    # Should log that react has multiple versions
    assert any(
        "react" in record.message and "multiple versions" in record.message
        for record in caplog.records
    )


# ============================================================================
# Tests for Yarn alias support from yarn.lock
# ============================================================================


def test_extract_aliases_from_yarn_lock_with_aliases(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test _extract_aliases_from_yarn_lock extracts various alias formats."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    # Mock yarn.lock content with various alias formats
    yarn_lock_content = """
# Yarn lockfile v1

"@datadog/source-map@npm:source-map@^0.6.0":
  version "0.6.1"
  resolved "https://registry.yarnpkg.com/source-map/-/source-map-0.6.1.tgz"
  integrity sha512-UjgapumWlbMhkBgzT7Ykc5YXUT46F0iKu8SGXq0bcwP5dz/h0Plj6enJqjz1Zbq2l5WaqYnrVbwWOWMyF3F47g==

"@company/lib@npm:@other/real-lib@^1.0.0":
  version "1.2.3"
  resolved "https://registry.yarnpkg.com/@other/real-lib/-/real-lib-1.2.3.tgz"

"alias@npm:real-package@^2.0.0":
  version "2.1.0"
  resolved "https://registry.yarnpkg.com/real-package/-/real-package-2.1.0.tgz"

"regular-package@^1.0.0":
  version "1.0.5"
  resolved "https://registry.yarnpkg.com/regular-package/-/regular-package-1.0.5.tgz"
"""

    def fake_exists(path: str) -> bool:
        return "yarn.lock" in path

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_open(path: str) -> str:
        if "yarn.lock" in path:
            return yarn_lock_content
        raise FileNotFoundError

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )

    result = strategy._extract_aliases_from_yarn_lock("/test/path")

    assert len(result) == 3
    assert result["@datadog/source-map"] == "source-map"
    assert result["@company/lib"] == "@other/real-lib"
    assert result["alias"] == "real-package"
    # Regular packages should not be in aliases
    assert "regular-package" not in result


def test_extract_aliases_from_yarn_lock_no_aliases(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test _extract_aliases_from_yarn_lock with no aliases returns empty dict."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    yarn_lock_content = """
# Yarn lockfile v1

"lodash@^4.17.0":
  version "4.17.21"
  resolved "https://registry.yarnpkg.com/lodash/-/lodash-4.17.21.tgz"

"react@^18.0.0":
  version "18.2.0"
  resolved "https://registry.yarnpkg.com/react/-/react-18.2.0.tgz"
"""

    def fake_exists(path: str) -> bool:
        return "yarn.lock" in path

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_open(path: str) -> str:
        if "yarn.lock" in path:
            return yarn_lock_content
        raise FileNotFoundError

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )

    result = strategy._extract_aliases_from_yarn_lock("/test/path")

    assert len(result) == 0


def test_get_yarn_dependencies_resolves_aliases_from_lock(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test that _get_yarn_dependencies resolves aliases from yarn.lock."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    yarn_lock_content = """
"@datadog/source-map@npm:source-map@^0.6.0":
  version "0.6.1"
  resolved "https://registry.yarnpkg.com/source-map/-/source-map-0.6.1.tgz"
"""

    # Yarn list output shows the alias name
    yarn_output = """{"type":"tree","data":{"trees":[{"name":"@datadog/source-map@0.6.1","children":[]}]}}"""

    def fake_exists(path: str) -> bool:
        return True

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_open(path: str) -> str:
        if "yarn.lock" in path:
            return yarn_lock_content
        raise FileNotFoundError

    def fake_output(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> str:
        if "yarn" in args and "list" in args:
            return yarn_output
        return "1.22.0"

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.output_from_command",
        side_effect=fake_output,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        return_value=(0, "npm install completed", ""),
    )

    result = strategy._get_yarn_dependencies("/test/path")

    # Should resolve @datadog/source-map to source-map
    assert "source-map" in result
    assert result["source-map"] == "0.6.1"
    # Alias name should not be in result
    assert "@datadog/source-map" not in result


def test_augment_metadata_with_yarn_aliases_from_lock(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test end-to-end yarn alias resolution."""
    source_code_manager_mock = create_source_code_manager_mock()

    package_json = {"name": "test-package", "version": "1.0.0"}

    yarn_lock_content = """
"@datadog/source-map@npm:source-map@^0.6.0":
  version "0.6.1"
  resolved "https://registry.yarnpkg.com/source-map/-/source-map-0.6.1.tgz"
"""

    yarn_output = """{"type":"tree","data":{"trees":[{"name":"@datadog/source-map@0.6.1","children":[]}]}}"""

    def fake_exists(path: str) -> bool:
        return True

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_open(path: str) -> str:
        if "yarn.lock" in path:
            return yarn_lock_content
        elif "package.json" in path:
            return json.dumps(package_json)
        raise FileNotFoundError

    def fake_output(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> str:
        if args == ["yarn", "--version"]:
            return "1.22.0"
        elif "yarn" in args and "list" in args:
            return yarn_output
        return ""

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.output_from_command",
        side_effect=fake_output,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        return_value=(0, "npm install completed", ""),
    )

    # Mock npm registry response for the REAL package name
    mock_get = mocker.patch("requests.get")
    mock_response = mock.Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"license": "BSD-3-Clause", "author": "Mozilla"}
    mock_get.return_value = mock_response

    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    initial_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    # Should have metadata for real package name, not alias
    assert len(result) == 2
    dep_meta = next((m for m in result if m.name == "source-map"), None)
    assert dep_meta is not None
    assert dep_meta.version == "0.6.1"
    assert dep_meta.license == ["BSD-3-Clause"]

    # Verify npm registry was called with REAL package name, not alias
    mock_get.assert_called_once()
    call_url = mock_get.call_args[0][0]
    assert "source-map/0.6.1" in call_url
    assert "@datadog" not in call_url


def test_yarn_lock_aliases_precedence_over_tree_aliases(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test that yarn.lock aliases take precedence over tree-extracted aliases."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    # yarn.lock says alias1 -> real-package-a
    yarn_lock_content = """
"alias1@npm:real-package-a@^1.0.0":
  version "1.0.0"
  resolved "https://registry.yarnpkg.com/real-package-a/-/real-package-a-1.0.0.tgz"
"""

    # yarn list tree says alias1 -> real-package-b (different)
    yarn_output = """{"type":"tree","data":{"trees":[{"name":"alias1@1.0.0","children":[{"name":"alias1@npm:real-package-b@^1.0.0"}]}]}}"""

    def fake_exists(path: str) -> bool:
        return True

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_open(path: str) -> str:
        if "yarn.lock" in path:
            return yarn_lock_content
        raise FileNotFoundError

    def fake_output(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> str:
        if "yarn" in args and "list" in args:
            return yarn_output
        return "1.22.0"

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.output_from_command",
        side_effect=fake_output,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        return_value=(0, "npm install completed", ""),
    )

    result = strategy._get_yarn_dependencies("/test/path")

    # yarn.lock should take precedence, so alias1 -> real-package-a
    assert "real-package-a" in result
    assert "real-package-b" not in result
    assert "alias1" not in result


# ============================================================================
# Tests for npm alias support from package-lock.json
# ============================================================================


def test_extract_aliases_from_package_lock_with_aliases(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test _extract_aliases_from_package_lock extracts various alias formats."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    package_lock = {
        "packages": {
            "": {
                "dependencies": {
                    "@datadog/source-map": "npm:source-map@^0.6.0",
                    "@company/lib": "npm:@other/real-lib@^1.0.0",
                    "alias": "npm:real-package@^2.0.0",
                    "regular-dep": "^1.0.0",
                }
            },
            "node_modules/@datadog/source-map": {
                "version": "0.6.1",
                "resolved": "https://registry.npmjs.org/source-map/-/source-map-0.6.1.tgz",
                "name": "source-map",
            },
            "node_modules/@company/lib": {
                "version": "1.2.3",
                "resolved": "https://registry.npmjs.org/@other/real-lib/-/real-lib-1.2.3.tgz",
                "name": "@other/real-lib",
            },
            "node_modules/alias": {
                "version": "2.1.0",
                "resolved": "https://registry.npmjs.org/real-package/-/real-package-2.1.0.tgz",
                "name": "real-package",
            },
            "node_modules/regular-dep": {
                "version": "1.0.5",
            },
        }
    }

    def fake_exists(path: str) -> bool:
        return "package-lock.json" in path

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_open(path: str) -> str:
        if "package-lock.json" in path:
            return json.dumps(package_lock)
        raise FileNotFoundError

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )

    result = strategy._extract_aliases_from_package_lock("/test/path")

    # Should extract aliases from both root dependencies and node_modules entries
    assert len(result) >= 3
    assert result["@datadog/source-map"] == "source-map"
    assert result["@company/lib"] == "@other/real-lib"
    assert result["alias"] == "real-package"
    # Regular dependencies should not be in aliases
    assert "regular-dep" not in result or result.get("regular-dep") == "regular-dep"


def test_extract_aliases_from_package_lock_no_aliases(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test _extract_aliases_from_package_lock with no aliases returns empty dict."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    package_lock = {
        "packages": {
            "": {
                "dependencies": {
                    "lodash": "^4.17.0",
                    "react": "^18.0.0",
                }
            },
            "node_modules/lodash": {
                "version": "4.17.21",
            },
            "node_modules/react": {
                "version": "18.2.0",
            },
        }
    }

    def fake_exists(path: str) -> bool:
        return "package-lock.json" in path

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_open(path: str) -> str:
        if "package-lock.json" in path:
            return json.dumps(package_lock)
        raise FileNotFoundError

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )

    result = strategy._extract_aliases_from_package_lock("/test/path")

    assert len(result) == 0


def test_get_npm_dependencies_resolves_aliases_from_lock(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test that _get_npm_dependencies resolves aliases from package-lock.json."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    package_lock = {
        "packages": {
            "": {
                "dependencies": {
                    "@datadog/source-map": "npm:source-map@^0.6.0",
                }
            },
            "node_modules/@datadog/source-map": {
                "version": "0.6.1",
                "name": "source-map",
            },
        }
    }

    def fake_exists(path: str) -> bool:
        return "package-lock.json" in path

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_open(path: str) -> str:
        if "package-lock.json" in path:
            return json.dumps(package_lock)
        raise FileNotFoundError

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )

    result = strategy._get_npm_dependencies(package_lock, "/test/path")

    # Should resolve @datadog/source-map to source-map
    assert "source-map" in result
    assert result["source-map"] == "0.6.1"
    # Alias name should not be in result
    assert "@datadog/source-map" not in result


def test_augment_metadata_with_npm_aliases_from_lock(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test end-to-end npm alias resolution."""
    source_code_manager_mock = create_source_code_manager_mock()

    package_json: dict[str, Any] = {"name": "test-package", "version": "1.0.0"}

    package_lock: dict[str, Any] = {
        "packages": {
            "": {
                "dependencies": {
                    "@datadog/source-map": "npm:source-map@^0.6.0",
                }
            },
            "node_modules/@datadog/source-map": {
                "version": "0.6.1",
                "name": "source-map",
            },
        }
    }

    def fake_exists(path: str) -> bool:
        if "yarn.lock" in path:
            return False
        return True

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_open(path: str) -> str:
        if "package-lock.json" in path:
            return json.dumps(package_lock)
        elif "package.json" in path:
            return json.dumps(package_json)
        raise FileNotFoundError

    def fake_run_command(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> tuple[int, str, str]:
        if "list" in args and "npm" in args:
            npm_list_output = {
                "version": "1.0.0",
                "name": "test-package",
                "dependencies": {
                    "source-map": {"version": "0.6.1"}  # Real package name, not alias
                },
            }
            return (0, json.dumps(npm_list_output), "")
        return (0, "npm install completed", "")

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        side_effect=fake_run_command,
    )

    # Mock npm registry response for the REAL package name
    mock_get = mocker.patch("requests.get")
    mock_response = mock.Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"license": "BSD-3-Clause", "author": "Mozilla"}
    mock_get.return_value = mock_response

    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    initial_metadata = [
        Metadata(
            name="package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
    ]

    result = strategy.augment_metadata(initial_metadata)

    # Should have metadata for real package name, not alias
    assert len(result) == 2
    dep_meta = next((m for m in result if m.name == "source-map"), None)
    assert dep_meta is not None
    assert dep_meta.version == "0.6.1"
    assert dep_meta.license == ["BSD-3-Clause"]

    # Verify npm registry was called with REAL package name, not alias
    mock_get.assert_called_once()
    call_url = mock_get.call_args[0][0]
    assert "source-map/0.6.1" in call_url
    assert "@datadog" not in call_url


# ============================================================================
# Tests for flat iteration of node_modules entries
# ============================================================================


def test_npm_discovers_nested_node_modules(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test that packages at nested node_modules paths are discovered."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    lock_data: dict[str, Any] = {
        "packages": {
            "": {"dependencies": {"a": "^1.0.0"}},
            "node_modules/a": {
                "version": "1.0.0",
            },
            "node_modules/a/node_modules/semver": {
                "version": "6.3.1",
            },
        }
    }

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_open(path: str) -> str:
        if "package-lock.json" in path:
            return json.dumps(lock_data)
        raise FileNotFoundError

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        return_value=True,
    )
    mock_path_join = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mock_open = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )

    result = strategy._get_npm_dependencies(lock_data, "/test/path")

    assert "a" in result
    assert result["a"] == "1.0.0"
    # Nested semver at node_modules/a/node_modules/semver is discovered
    assert "semver" in result
    assert result["semver"] == "6.3.1"

    # Verify alias extraction was called
    mock_path_join.assert_called_once_with("/test/path", "package-lock.json")
    mock_open.assert_called_once()


def test_npm_excludes_dev_dependencies(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test that entries with 'dev': true are excluded from results."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    lock_data: dict[str, Any] = {
        "packages": {
            "": {
                "dependencies": {"prod-dep": "^1.0.0"},
                "devDependencies": {"dev-dep": "^2.0.0"},
            },
            "node_modules/prod-dep": {"version": "1.0.0"},
            "node_modules/dev-dep": {"version": "2.0.0", "dev": True},
        }
    }

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_open(path: str) -> str:
        if "package-lock.json" in path:
            return json.dumps(lock_data)
        raise FileNotFoundError

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        return_value=True,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )

    result = strategy._get_npm_dependencies(lock_data, "/test/path")

    assert "prod-dep" in result
    assert result["prod-dep"] == "1.0.0"
    assert "dev-dep" not in result


def test_npm_includes_optional_and_peer_dependencies(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Test that optional and peer deps (without dev flag) are included."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    lock_data: dict[str, Any] = {
        "packages": {
            "": {"dependencies": {"dep": "^1.0.0"}},
            "node_modules/dep": {"version": "1.0.0"},
            "node_modules/optional-dep": {"version": "2.0.0", "optional": True},
            "node_modules/peer-dep": {"version": "3.0.0", "peer": True},
            "node_modules/dev-optional": {
                "version": "4.0.0",
                "dev": True,
                "optional": True,
            },
        }
    }

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_open(path: str) -> str:
        if "package-lock.json" in path:
            return json.dumps(lock_data)
        raise FileNotFoundError

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        return_value=True,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )

    result = strategy._get_npm_dependencies(lock_data, "/test/path")

    assert "dep" in result
    assert "optional-dep" in result
    assert "peer-dep" in result
    # dev flag takes precedence — dev-optional should be excluded
    assert "dev-optional" not in result


# ===== Tests for local_project_path mode (npm-package ecosystem) =====


def test_npm_local_project_path_skips_get_code(
    mocker: pytest_mock.MockFixture,
) -> None:
    """When local_project_path is set, get_code() should NOT be called."""
    source_code_manager_mock = mock.Mock()

    package_lock: dict[str, Any] = {
        "packages": {
            "": {"dependencies": {"dep1": "^1.0.0"}},
            "node_modules/dep1": {"version": "1.0.5", "dependencies": {}},
        }
    }

    def fake_exists(path: str) -> bool:
        return True

    def fake_open(path: str, *args: Any, **kwargs: Any) -> Any:
        if "package-lock.json" in path:
            return json.dumps(package_lock)
        raise FileNotFoundError

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_run_command(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> tuple[int, str, str]:
        if "list" in args and "npm" in args:
            npm_list_output = {
                "version": "1.0.0",
                "name": "test-project",
                "dependencies": {
                    "dep1": {"version": "1.0.5"},
                },
            }
            return (0, json.dumps(npm_list_output), "")
        return (0, "npm install completed", "")

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        side_effect=fake_run_command,
    )
    mocker.patch(
        "requests.get",
        return_value=mock.Mock(
            status_code=200,
            json=lambda: {"license": "MIT", "author": "Alice"},
        ),
    )

    strategy = NpmMetadataCollectionStrategy(
        "express",
        source_code_manager_mock,
        ProjectScope.ALL,
        local_project_path="/tmp/npm_resolve/express",
    )

    result = strategy.augment_metadata([])

    # get_code should NOT be called
    source_code_manager_mock.get_code.assert_not_called()
    # get_canonical_urls should NOT be called
    source_code_manager_mock.get_canonical_urls.assert_not_called()
    # Should have the dependency
    assert len(result) == 1
    assert result[0].name == "dep1"
    assert result[0].version == "1.0.5"


def test_npm_local_project_path_only_root_project_fetches_from_registry(
    mocker: pytest_mock.MockFixture,
) -> None:
    """In ONLY_ROOT_PROJECT mode with local_project_path, fetch from npm registry."""
    source_code_manager_mock = mock.Mock()

    package_lock: dict[str, Any] = {
        "packages": {
            "": {"dependencies": {"express": "^4.18.0"}},
            "node_modules/express": {"version": "4.18.2", "dependencies": {}},
        }
    }

    def fake_exists(path: str) -> bool:
        return True

    def fake_open(path: str, *args: Any, **kwargs: Any) -> Any:
        if "package-lock.json" in path:
            return json.dumps(package_lock)
        raise FileNotFoundError

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )
    mock_requests = mocker.patch(
        "requests.get",
        return_value=mock.Mock(
            status_code=200,
            json=lambda: {
                "license": "MIT",
                "author": "TJ Holowaychuk",
                "repository": {"url": "https://github.com/expressjs/express"},
            },
        ),
    )

    strategy = NpmMetadataCollectionStrategy(
        "express",
        source_code_manager_mock,
        ProjectScope.ONLY_ROOT_PROJECT,
        local_project_path="/tmp/npm_resolve/express",
    )

    result = strategy.augment_metadata([])

    source_code_manager_mock.get_code.assert_not_called()
    assert len(result) == 1
    assert result[0].name == "express"
    assert result[0].version == "4.18.2"
    assert result[0].license == ["MIT"]
    assert result[0].copyright == ["TJ Holowaychuk"]
    assert result[0].origin == "https://github.com/expressjs/express"
    mock_requests.assert_called_once_with(
        "https://registry.npmjs.org/express/4.18.2", timeout=5
    )


def test_npm_local_project_path_all_mode_processes_lock_deps(
    mocker: pytest_mock.MockFixture,
) -> None:
    """In ALL mode with local_project_path, process package-lock.json deps normally."""
    source_code_manager_mock = mock.Mock()

    package_lock: dict[str, Any] = {
        "packages": {
            "": {"dependencies": {"express": "^4.18.0"}},
            "node_modules/express": {
                "version": "4.18.2",
                "dependencies": {"accepts": "~1.3.8"},
            },
            "node_modules/accepts": {"version": "1.3.8", "dependencies": {}},
        }
    }

    def fake_exists(path: str) -> bool:
        return True

    def fake_open(path: str, *args: Any, **kwargs: Any) -> Any:
        if "package-lock.json" in path:
            return json.dumps(package_lock)
        raise FileNotFoundError

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_run_command(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> tuple[int, str, str]:
        if "list" in args and "npm" in args:
            npm_list_output = {
                "version": "4.18.2",
                "name": "express",
                "dependencies": {
                    "express": {"version": "4.18.2"},
                    "accepts": {"version": "1.3.8"},
                },
            }
            return (0, json.dumps(npm_list_output), "")
        return (0, "npm install completed", "")

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        side_effect=fake_run_command,
    )
    mock_requests = mocker.patch(
        "requests.get",
        side_effect=[
            mock.Mock(
                status_code=200,
                json=lambda: {"license": "MIT", "author": "Express Team"},
            ),
            mock.Mock(
                status_code=200,
                json=lambda: {"license": "MIT", "author": "Accepts Author"},
            ),
        ],
    )

    strategy = NpmMetadataCollectionStrategy(
        "express",
        source_code_manager_mock,
        ProjectScope.ALL,
        local_project_path="/tmp/npm_resolve/express",
    )

    result = strategy.augment_metadata([])

    source_code_manager_mock.get_code.assert_not_called()
    assert len(result) == 2
    dep_names = {m.name for m in result}
    assert "express" in dep_names
    assert "accepts" in dep_names
    assert mock_requests.call_count == 2


def test_npm_local_project_path_no_lock_file_returns_unchanged(
    mocker: pytest_mock.MockFixture,
) -> None:
    """When lock file is missing in local_project_path mode, return metadata unchanged."""
    source_code_manager_mock = mock.Mock()

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        return_value=False,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )

    strategy = NpmMetadataCollectionStrategy(
        "express",
        source_code_manager_mock,
        ProjectScope.ALL,
        local_project_path="/tmp/npm_resolve/express",
    )

    initial = [
        Metadata(
            name="existing",
            origin=None,
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        )
    ]
    result = strategy.augment_metadata(initial)

    assert result == initial
    source_code_manager_mock.get_code.assert_not_called()


# ============================================================================
# Tests for npm list --json dependency discovery
# ============================================================================


def test_npm_list_discovers_dependencies(mocker: pytest_mock.MockFixture) -> None:
    """Test _get_npm_list_dependencies parses npm list output correctly."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    npm_list_output = {
        "version": "1.0.0",
        "name": "test-project",
        "dependencies": {
            "express": {
                "version": "4.22.1",
                "dependencies": {
                    "accepts": {
                        "version": "1.3.8",
                        "dependencies": {"mime-types": {"version": "2.1.35"}},
                    }
                },
            },
            "lodash": {"version": "4.17.21"},
        },
    }

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        return_value=(0, json.dumps(npm_list_output), ""),
    )

    result = strategy._get_npm_list_dependencies("/test/path")

    assert "express" in result
    assert result["express"] == "4.22.1"
    assert "accepts" in result
    assert result["accepts"] == "1.3.8"
    assert "mime-types" in result
    assert result["mime-types"] == "2.1.35"
    assert "lodash" in result
    assert result["lodash"] == "4.17.21"


def test_npm_list_ignores_stderr_warnings(
    mocker: pytest_mock.MockFixture,
    caplog: LogCaptureFixture,
) -> None:
    """Test npm list JSON parsing ignores warnings on stderr."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    npm_list_json = json.dumps(
        {
            "dependencies": {
                "dd-trace": {"version": "5.51.0"},
            }
        }
    )
    mock_run_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        return_value=(
            0,
            npm_list_json,
            "npm WARN config production Use `--omit=dev` instead.\n",
        ),
    )

    with caplog.at_level(logging.DEBUG, logger="dd_license_attribution"):
        result = strategy._get_npm_list_dependencies("/test/path")

    assert result == {"dd-trace": "5.51.0"}
    assert any(
        "npm list stderr for /test/path: npm WARN config production "
        "Use `--omit=dev` instead." in record.message
        for record in caplog.records
    )
    mock_run_command.assert_called_once_with(
        ["npm", "list", "--json", "--long", "--omit=dev", "--all"],
        cwd="/test/path",
    )


def test_npm_list_handles_missing_version(mocker: pytest_mock.MockFixture) -> None:
    """Test that packages without version field are skipped."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    npm_list_output = {
        "dependencies": {"pkg1": {"version": "1.0.0"}, "pkg2": {}}  # No version field
    }

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        return_value=(0, json.dumps(npm_list_output), ""),
    )

    result = strategy._get_npm_list_dependencies("/test/path")

    assert "pkg1" in result
    assert "pkg2" not in result


def test_npm_list_handles_nonzero_exit_code(
    mocker: pytest_mock.MockFixture, caplog: LogCaptureFixture
) -> None:
    """Test that npm list non-zero exit code returns empty dict."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    mock_run_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        return_value=(1, "npm list stdout", "npm ERR! missing dependencies"),
    )

    with caplog.at_level(logging.DEBUG, logger="dd_license_attribution"):
        result = strategy._get_npm_list_dependencies("/test/path")

    assert result == {}
    assert any(
        "npm list stdout for /test/path: npm list stdout" in record.message
        for record in caplog.records
    )
    expected_warning = (
        "npm list failed (exit 1) for /test/path: "
        "stdout:\nnpm list stdout\nstderr:\nnpm ERR! missing dependencies"
    )
    assert any(expected_warning in record.message for record in caplog.records)
    mock_run_command.assert_called_once_with(
        ["npm", "list", "--json", "--long", "--omit=dev", "--all"],
        cwd="/test/path",
    )


def test_npm_list_handles_command_exception(
    mocker: pytest_mock.MockFixture, caplog: LogCaptureFixture
) -> None:
    """Test that npm list command exceptions are handled gracefully."""
    source_code_manager_mock = create_source_code_manager_mock()
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager_mock, ProjectScope.ALL
    )

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        side_effect=OSError("npm not found"),
    )

    with caplog.at_level(logging.WARNING):
        result = strategy._get_npm_list_dependencies("/test/path")

    assert result == {}
    assert any("Failed to run npm list" in record.message for record in caplog.records)


# ============================================================================
# Tests for semver-aware version sorting
# ============================================================================


def test_semver_sort_key_orders_versions_correctly() -> None:
    """Test that _semver_sort_key produces correct semver ordering."""
    from dd_license_attribution.metadata_collector.strategies.npm_collection_strategy import (
        _semver_sort_key,
    )

    versions = ["10.0.0", "2.0.0", "1.0.0"]
    result = sorted(versions, key=_semver_sort_key)
    assert result == ["1.0.0", "2.0.0", "10.0.0"]


def test_semver_sort_key_prerelease_before_release() -> None:
    """Test that pre-release versions sort before their release."""
    from dd_license_attribution.metadata_collector.strategies.npm_collection_strategy import (
        _semver_sort_key,
    )

    versions = ["1.0.0", "1.0.0-beta.1", "1.0.0-alpha.1"]
    result = sorted(versions, key=_semver_sort_key)
    assert result == ["1.0.0-alpha.1", "1.0.0-beta.1", "1.0.0"]


def test_semver_sort_key_unparseable_sorts_first() -> None:
    """Test that non-semver strings don't crash and sort deterministically first."""
    from dd_license_attribution.metadata_collector.strategies.npm_collection_strategy import (
        _semver_sort_key,
    )

    versions = ["2.0.0", "latest", "1.0.0"]
    result = sorted(versions, key=_semver_sort_key)
    # "latest" maps to 0.0.0, so it sorts before 1.0.0
    assert result[0] == "latest"
    assert result[1] == "1.0.0"
    assert result[2] == "2.0.0"


# ============================================================================
# Tests for vendored dependencies scanning (--yarn-subdir with --ecosystem npm)
# ============================================================================


def test_scan_vendored_package_dirs_with_dist_subdir(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Scan vendor/dist/ for package directories including scoped packages."""
    source_code_manager_mock = mock.Mock()
    strategy = NpmMetadataCollectionStrategy(
        "pkg1",
        source_code_manager_mock,
        ProjectScope.ALL,
        local_project_path="/tmp/test",
    )

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_exists(path: str) -> bool:
        # dist/ subdirectory exists
        return path.endswith("/dist")

    def fake_list_dir(path: str) -> list[str]:
        if path.endswith("/dist"):
            return ["jest-docblock", "lodash.sortby", "@datadog", "@opentelemetry"]
        if path.endswith("/@datadog"):
            return ["sketches-js", "source-map"]
        if path.endswith("/@opentelemetry"):
            return ["core"]
        return []

    def fake_is_dir(path: str) -> bool:
        # All entries are directories except non-existent ones
        return True

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.list_dir",
        side_effect=fake_list_dir,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.is_dir",
        side_effect=fake_is_dir,
    )

    result = strategy._scan_vendored_package_dirs("/vendor")

    assert "jest-docblock" in result
    assert "lodash.sortby" in result
    assert "@datadog/sketches-js" in result
    assert "@datadog/source-map" in result
    assert "@opentelemetry/core" in result
    assert len(result) == 5


def test_scan_vendored_package_dirs_no_dist_falls_back_to_subdir(
    mocker: pytest_mock.MockFixture,
) -> None:
    """When no dist/ exists, scan the subdirectory itself."""
    source_code_manager_mock = mock.Mock()
    strategy = NpmMetadataCollectionStrategy(
        "pkg1",
        source_code_manager_mock,
        ProjectScope.ALL,
        local_project_path="/tmp/test",
    )

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_exists(path: str) -> bool:
        # dist/ does NOT exist
        return False

    def fake_list_dir(path: str) -> list[str]:
        if path.endswith("/vendor"):
            return ["pkg-a", "pkg-b"]
        return []

    def fake_is_dir(path: str) -> bool:
        return True

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.list_dir",
        side_effect=fake_list_dir,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.is_dir",
        side_effect=fake_is_dir,
    )

    result = strategy._scan_vendored_package_dirs("/vendor")

    assert result == ["pkg-a", "pkg-b"]


def test_scan_vendored_package_dirs_skips_non_directory_entries(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Files in the vendor directory should be skipped."""
    source_code_manager_mock = mock.Mock()
    strategy = NpmMetadataCollectionStrategy(
        "pkg1",
        source_code_manager_mock,
        ProjectScope.ALL,
        local_project_path="/tmp/test",
    )

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        return_value=False,  # no dist/
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.list_dir",
        return_value=["package-a", "README.md", "index.js"],
    )

    def fake_is_dir(path: str) -> bool:
        return path.endswith("/package-a")

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.is_dir",
        side_effect=fake_is_dir,
    )

    result = strategy._scan_vendored_package_dirs("/vendor")

    assert result == ["package-a"]


def test_collect_vendored_deps_no_yarn_subdirs(
    mocker: pytest_mock.MockFixture,
) -> None:
    """When yarn_subdirs is empty, return empty dict."""
    source_code_manager_mock = mock.Mock()
    strategy = NpmMetadataCollectionStrategy(
        "pkg1",
        source_code_manager_mock,
        ProjectScope.ALL,
        yarn_subdirs=[],
        local_project_path="/tmp/test",
    )

    result = strategy._collect_vendored_deps("/project", "pkg1")

    assert result == {}


def test_collect_vendored_deps_package_root_not_found(
    mocker: pytest_mock.MockFixture, caplog: LogCaptureFixture
) -> None:
    """When node_modules/package dir doesn't exist, log warning and return empty."""
    source_code_manager_mock = mock.Mock()
    strategy = NpmMetadataCollectionStrategy(
        "pkg1",
        source_code_manager_mock,
        ProjectScope.ALL,
        yarn_subdirs=["vendor"],
        local_project_path="/tmp/test",
    )

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        return_value=False,
    )

    with caplog.at_level(logging.WARNING):
        result = strategy._collect_vendored_deps("/project", "pkg1")

    assert result == {}
    assert any(
        "Target package directory not found" in record.message
        for record in caplog.records
    )


def test_collect_vendored_deps_subdir_not_found(
    mocker: pytest_mock.MockFixture, caplog: LogCaptureFixture
) -> None:
    """When vendor subdir doesn't exist inside package, log warning."""
    source_code_manager_mock = mock.Mock()
    strategy = NpmMetadataCollectionStrategy(
        "pkg1",
        source_code_manager_mock,
        ProjectScope.ALL,
        yarn_subdirs=["vendor"],
        local_project_path="/tmp/test",
    )

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_exists(path: str) -> bool:
        # Package root exists, but vendor subdir doesn't
        if path.endswith("/vendor"):
            return False
        return True

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )

    with caplog.at_level(logging.WARNING):
        result = strategy._collect_vendored_deps("/project", "pkg1")

    assert result == {}
    assert any(
        "Subdirectory vendor does not exist" in record.message
        for record in caplog.records
    )


def test_collect_vendored_deps_with_yarn_lock(
    mocker: pytest_mock.MockFixture,
) -> None:
    """When yarn.lock exists in subdir, use yarn to collect deps."""
    source_code_manager_mock = mock.Mock()
    strategy = NpmMetadataCollectionStrategy(
        "pkg1",
        source_code_manager_mock,
        ProjectScope.ALL,
        yarn_subdirs=["vendor"],
        local_project_path="/tmp/test",
    )

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_exists(path: str) -> bool:
        return True

    yarn_list_output = json.dumps(
        {
            "type": "tree",
            "data": {
                "trees": [
                    {"name": "dep-a@1.0.0", "children": []},
                    {"name": "dep-b@2.0.0", "children": []},
                ]
            },
        }
    )

    yarn_lock_content = (
        '# THIS IS AN AUTOGENERATED FILE\n\n"dep-a@^1.0.0":\n  version "1.0.0"\n'
    )

    def fake_open(path: str) -> str:
        if "yarn.lock" in path:
            return yarn_lock_content
        raise FileNotFoundError

    def fake_output(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> str:
        if args == ["yarn", "--version"]:
            return "1.22.19"
        if "yarn" in args and "list" in args:
            return yarn_list_output
        return ""

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.output_from_command",
        side_effect=fake_output,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        return_value=(0, "npm install completed", ""),
    )

    result = strategy._collect_vendored_deps("/project", "pkg1")

    assert "dep-a" in result
    assert "dep-b" in result
    assert result["dep-a"] == "1.0.0"
    assert result["dep-b"] == "2.0.0"


def test_collect_vendored_deps_without_yarn_lock_scans_dirs(
    mocker: pytest_mock.MockFixture, caplog: LogCaptureFixture
) -> None:
    """When no yarn.lock, scan for package directories."""
    source_code_manager_mock = mock.Mock()
    strategy = NpmMetadataCollectionStrategy(
        "pkg1",
        source_code_manager_mock,
        ProjectScope.ALL,
        yarn_subdirs=["vendor"],
        local_project_path="/tmp/test",
    )

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_exists(path: str) -> bool:
        # Package root and vendor exist, but no yarn.lock or package.json, and dist/ exists
        if "yarn.lock" in path:
            return False
        if "package.json" in path:
            return False
        if path.endswith("/dist"):
            return True
        return True

    def fake_list_dir(path: str) -> list[str]:
        if path.endswith("/dist"):
            return ["jest-docblock", "lodash.sortby", "@datadog"]
        if path.endswith("/@datadog"):
            return ["sketches-js"]
        return []

    def fake_is_dir(path: str) -> bool:
        return True

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.list_dir",
        side_effect=fake_list_dir,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.is_dir",
        side_effect=fake_is_dir,
    )

    with caplog.at_level(logging.INFO):
        result = strategy._collect_vendored_deps("/project", "pkg1")

    assert "jest-docblock" in result
    assert "lodash.sortby" in result
    assert "@datadog/sketches-js" in result
    assert len(result) == 3
    # All vendored packages get "latest" as version
    for ver in result.values():
        assert ver == "latest"
    assert any(
        "scanning for vendored package directories" in record.message
        for record in caplog.records
    )


def test_collect_vendored_deps_with_package_json(
    mocker: pytest_mock.MockFixture, caplog: LogCaptureFixture
) -> None:
    """When package.json exists (but no yarn.lock), use dependencies from package.json."""
    source_code_manager_mock = mock.Mock()
    strategy = NpmMetadataCollectionStrategy(
        "pkg1",
        source_code_manager_mock,
        ProjectScope.ALL,
        yarn_subdirs=["vendor"],
        local_project_path="/tmp/test",
    )

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_exists(path: str) -> bool:
        # Package root and vendor exist, yarn.lock doesn't, but package.json does
        if "yarn.lock" in path:
            return False
        if path.endswith("/package.json"):
            return True
        return True

    package_json_data = {
        "license": "(Apache-2.0 OR BSD-3-Clause)",
        "dependencies": {
            "@datadog/sketches-js": "2.1.1",
            "@opentelemetry/core": ">=1.14.0 <1.31.0",
            "jest-docblock": "^29.7.0",
            "retry": "^0.13.1",
        },
    }

    def fake_open(path: str) -> str:
        if "package.json" in path:
            return json.dumps(package_json_data)
        raise FileNotFoundError

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )

    with caplog.at_level(logging.INFO):
        result = strategy._collect_vendored_deps("/project", "pkg1")

    assert "@datadog/sketches-js" in result
    assert "@opentelemetry/core" in result
    assert "jest-docblock" in result
    assert "retry" in result
    assert len(result) == 4
    # Version specs should be preserved from package.json
    assert result["@datadog/sketches-js"] == "2.1.1"
    assert result["@opentelemetry/core"] == ">=1.14.0 <1.31.0"
    assert result["jest-docblock"] == "^29.7.0"
    assert result["retry"] == "^0.13.1"
    assert any(
        "Found package.json in vendor" in record.message for record in caplog.records
    )


def test_augment_metadata_from_local_path_with_yarn_subdirs(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Full integration: local_project_path + yarn_subdirs merges vendored deps."""
    source_code_manager_mock = mock.Mock()

    package_lock: dict[str, Any] = {
        "packages": {
            "": {"dependencies": {"dd-trace": "^5.0.0"}},
            "node_modules/dd-trace": {"version": "5.86.0", "dependencies": {}},
            "node_modules/dep-a": {"version": "1.0.0", "dependencies": {}},
        }
    }

    def fake_exists(path: str) -> bool:
        if "yarn.lock" in path:
            return False
        if path.endswith("/dist"):
            return True
        return True

    def fake_open(path: str, *args: Any, **kwargs: Any) -> Any:
        if "package-lock.json" in path:
            return json.dumps(package_lock)
        raise FileNotFoundError

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_run_command(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> tuple[int, str, str]:
        if "list" in args and "npm" in args:
            return (
                0,
                json.dumps(
                    {
                        "version": "1.0.0",
                        "name": "test-project",
                        "dependencies": {
                            "dd-trace": {"version": "5.86.0"},
                            "dep-a": {"version": "1.0.0"},
                        },
                    }
                ),
                "",
            )
        return (0, "npm install completed", "")

    def fake_list_dir(path: str) -> list[str]:
        if path.endswith("/dist"):
            return ["jest-docblock", "lodash.sortby"]
        return []

    def fake_is_dir(path: str) -> bool:
        return True

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        side_effect=fake_run_command,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.list_dir",
        side_effect=fake_list_dir,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.is_dir",
        side_effect=fake_is_dir,
    )
    mock_requests = mocker.patch(
        "requests.get",
        return_value=mock.Mock(
            status_code=200,
            json=lambda: {"license": "MIT", "author": "Test Author"},
        ),
    )

    strategy = NpmMetadataCollectionStrategy(
        "dd-trace",
        source_code_manager_mock,
        ProjectScope.ALL,
        yarn_subdirs=["vendor"],
        local_project_path="/tmp/npm_resolve/dd-trace",
    )

    result = strategy.augment_metadata([])

    dep_names = {m.name for m in result}
    # Should have npm deps + vendored deps
    assert "dd-trace" in dep_names
    assert "dep-a" in dep_names
    assert "jest-docblock" in dep_names
    assert "lodash.sortby" in dep_names
    assert len(result) == 4
    # npm registry should be called for all 4 deps
    assert mock_requests.call_count == 4


def test_augment_metadata_from_local_path_vendored_deps_dont_overwrite_npm_deps(
    mocker: pytest_mock.MockFixture,
) -> None:
    """Vendored deps should not overwrite deps already found by npm list."""
    source_code_manager_mock = mock.Mock()

    package_lock: dict[str, Any] = {
        "packages": {
            "": {"dependencies": {"dd-trace": "^5.0.0"}},
            "node_modules/dd-trace": {"version": "5.86.0", "dependencies": {}},
            "node_modules/retry": {"version": "0.13.1", "dependencies": {}},
        }
    }

    def fake_exists(path: str) -> bool:
        if "yarn.lock" in path:
            return False
        if path.endswith("/dist"):
            return True
        return True

    def fake_open(path: str, *args: Any, **kwargs: Any) -> Any:
        if "package-lock.json" in path:
            return json.dumps(package_lock)
        raise FileNotFoundError

    def fake_path_join(*args: Any) -> str:
        return "/".join(args)

    def fake_run_command(
        args: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> tuple[int, str, str]:
        if "list" in args and "npm" in args:
            return (
                0,
                json.dumps(
                    {
                        "version": "1.0.0",
                        "name": "test-project",
                        "dependencies": {
                            "dd-trace": {"version": "5.86.0"},
                            "retry": {"version": "0.13.1"},
                        },
                    }
                ),
                "",
            )
        return (0, "npm install completed", "")

    def fake_list_dir(path: str) -> list[str]:
        if path.endswith("/dist"):
            # "retry" appears both in npm list and in vendor dirs
            return ["retry", "jest-docblock"]
        return []

    def fake_is_dir(path: str) -> bool:
        return True

    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_exists",
        side_effect=fake_exists,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.path_join",
        side_effect=fake_path_join,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.open_file",
        side_effect=fake_open,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        side_effect=fake_run_command,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.list_dir",
        side_effect=fake_list_dir,
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.is_dir",
        side_effect=fake_is_dir,
    )
    mock_requests = mocker.patch(
        "requests.get",
        return_value=mock.Mock(
            status_code=200,
            json=lambda: {"license": "MIT", "author": "Test Author"},
        ),
    )

    strategy = NpmMetadataCollectionStrategy(
        "dd-trace",
        source_code_manager_mock,
        ProjectScope.ALL,
        yarn_subdirs=["vendor"],
        local_project_path="/tmp/npm_resolve/dd-trace",
    )

    result = strategy.augment_metadata([])

    dep_names = {m.name for m in result}
    assert "dd-trace" in dep_names
    assert "retry" in dep_names
    assert "jest-docblock" in dep_names
    # "retry" should appear only once (npm version, not overwritten by vendored)
    retry_entries = [m for m in result if m.name == "retry"]
    assert len(retry_entries) == 1
    assert retry_entries[0].version == "0.13.1"
    # npm registry called for: dd-trace, retry (from npm list) + jest-docblock (vendored)
    assert mock_requests.call_count == 3


def _assert_npm_project_scanned(
    npm_mocks: tuple[mock.Mock, mock.Mock, mock.Mock, mock.Mock, mock.Mock, mock.Mock],
    source_code_manager_mock: mock.Mock,
    passes: int,
    registry_urls: list[str],
) -> None:
    """Assert each pass scanned the root checkout and only the given rows hit the registry."""
    (
        mock_exists,
        mock_path_join,
        mock_open,
        mock_output_from_command,
        mock_run_command,
        mock_requests,
    ) = npm_mocks
    root = "cache_dir/org_package1"
    source_code_manager_mock.get_canonical_urls.assert_called_once_with(
        "https://github.com/org/package1"
    )
    assert (
        source_code_manager_mock.get_code.call_args_list
        == [mock.call("https://github.com/org/package1")] * passes
    )
    assert (
        mock_path_join.call_args_list
        == [
            mock.call(root, "package.json"),
            mock.call(root, "yarn.lock"),
        ]
        * passes
    )
    assert (
        mock_exists.call_args_list
        == [
            mock.call(f"{root}/package.json"),
            mock.call(f"{root}/yarn.lock"),
        ]
        * passes
    )
    assert mock_open.call_args_list == [mock.call(f"{root}/package.json")] * passes
    assert (
        mock_run_command.call_args_list
        == [
            mock.call(["npm", "install", "--omit=dev", "--ignore-scripts"], cwd=root),
            mock.call(
                [
                    "npm",
                    "list",
                    "--json",
                    "--long",
                    "--omit=dev",
                    "--all",
                    "--include-workspace-root=false",
                ],
                cwd=root,
            ),
        ]
        * passes
    )
    mock_output_from_command.assert_not_called()
    assert mock_requests.call_args_list == [
        mock.call(url, timeout=5) for url in registry_urls
    ]


@pytest.mark.parametrize(
    "project_scope, with_dependencies, expected_names",
    [
        # The root is renamed to its package.json name, so the transitive-only
        # filter must match that name, also when npm finds no dependencies.
        (ProjectScope.ONLY_TRANSITIVE_DEPENDENCIES, True, ["dep1"]),
        (ProjectScope.ONLY_TRANSITIVE_DEPENDENCIES, False, []),
        (ProjectScope.ALL, True, ["@org/package1", "dep1"]),
        (ProjectScope.ALL, False, ["@org/package1"]),
    ],
)
def test_npm_collection_strategy_drops_renamed_root_in_transitive_mode(
    mocker: pytest_mock.MockFixture,
    project_scope: ProjectScope,
    with_dependencies: bool,
    expected_names: list[str],
) -> None:
    source_code_manager_mock = create_source_code_manager_mock()
    source_code_manager_mock.get_canonical_urls.return_value = (
        "https://github.com/org/package1",
        "https://api.github.com/repos/org/package1",
    )
    package_json: dict[str, Any] = {"name": "@org/package1", "version": "2.0.0"}
    package_lock: dict[str, Any] = {"packages": {"": {}}}
    if with_dependencies:
        package_lock = {
            "packages": {
                "": {"dependencies": {"dep1": "^1.0.0"}},
                "node_modules/dep1": {"version": "1.0.2", "dependencies": {}},
            }
        }
    npm_mocks = setup_npm_strategy_mocks(
        mocker,
        package_lock,
        package_json,
        [mock.Mock(status_code=200, json=lambda: {"license": "MIT"})],
    )

    strategy = NpmMetadataCollectionStrategy(
        "https://github.com/org/package1", source_code_manager_mock, project_scope
    )
    result = strategy.augment_metadata(
        [
            Metadata(
                name="github.com/org/package1",
                origin="https://github.com/org/package1",
                local_src_path=None,
                license=[],
                version=None,
                copyright=[],
            )
        ]
    )

    assert [m.name for m in result] == expected_names
    # The root is never looked up in the registry, only its dependencies.
    _assert_npm_project_scanned(
        npm_mocks,
        source_code_manager_mock,
        passes=1,
        registry_urls=(
            ["https://registry.npmjs.org/dep1/1.0.2"] if with_dependencies else []
        ),
    )


def test_npm_collection_strategy_transitive_mode_keeps_dependency_sharing_root_name(
    mocker: pytest_mock.MockFixture,
) -> None:
    # A dependency may pull in another version of the analyzed package; only
    # the root entry itself must be dropped.
    source_code_manager_mock = create_source_code_manager_mock()
    source_code_manager_mock.get_canonical_urls.return_value = (
        "https://github.com/org/package1",
        "https://api.github.com/repos/org/package1",
    )
    package_json: dict[str, Any] = {"name": "@org/package1", "version": "2.0.0"}
    package_lock: dict[str, Any] = {
        "packages": {
            "": {"dependencies": {"wrapper": "^1.0.0"}},
            "node_modules/wrapper": {"version": "1.0.0"},
            "node_modules/wrapper/node_modules/@org/package1": {"version": "1.0.0"},
        }
    }
    npm_mocks = setup_npm_strategy_mocks(
        mocker,
        package_lock,
        package_json,
        [
            mock.Mock(status_code=200, json=lambda: {"license": "MIT"}),
            mock.Mock(status_code=200, json=lambda: {"license": "MIT"}),
        ],
    )

    strategy = NpmMetadataCollectionStrategy(
        "https://github.com/org/package1",
        source_code_manager_mock,
        ProjectScope.ONLY_TRANSITIVE_DEPENDENCIES,
    )
    result = strategy.augment_metadata(
        [
            Metadata(
                name="github.com/org/package1",
                origin="https://github.com/org/package1",
                local_src_path=None,
                license=[],
                version=None,
                copyright=[],
            )
        ]
    )

    assert sorted((m.name, m.version) for m in result) == [
        ("@org/package1", "1.0.0"),
        ("wrapper", "1.0.0"),
    ]
    # The older @org/package1 is enriched as a dependency, the 2.0.0 root is not.
    _assert_npm_project_scanned(
        npm_mocks,
        source_code_manager_mock,
        passes=1,
        registry_urls=[
            "https://registry.npmjs.org/wrapper/1.0.0",
            "https://registry.npmjs.org/@org/package1/1.0.0",
        ],
    )


@pytest.mark.parametrize(
    "project_scope, expected_names",
    [
        (ProjectScope.ONLY_TRANSITIVE_DEPENDENCIES, ["github.com/org/package1/v3"]),
        (
            ProjectScope.ALL,
            ["@org/package1", "github.com/org/package1/v3"],
        ),
    ],
)
def test_npm_collection_strategy_root_is_located_once_across_finder_passes(
    mocker: pytest_mock.MockFixture,
    project_scope: ProjectScope,
    expected_names: list[str],
) -> None:
    # The finder loop calls the strategy again; a row sharing the root's
    # origin (a Go submodule of a mixed npm/Go repository) is not the root.
    source_code_manager_mock = create_source_code_manager_mock()
    source_code_manager_mock.get_canonical_urls.return_value = (
        "https://github.com/org/package1",
        "https://api.github.com/repos/org/package1",
    )
    package_json: dict[str, Any] = {"name": "@org/package1", "version": "2.0.0"}
    npm_mocks = setup_npm_strategy_mocks(
        mocker, {"packages": {"": {}}}, package_json, []
    )

    strategy = NpmMetadataCollectionStrategy(
        "https://github.com/org/package1", source_code_manager_mock, project_scope
    )
    metadata = [
        Metadata(
            name="github.com/org/package1",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=[],
            version=None,
            copyright=[],
        ),
        Metadata(
            name="github.com/org/package1/v3",
            origin="https://github.com/org/package1",
            local_src_path=None,
            license=["Apache-2.0"],
            version="v3.0.0",
            copyright=[],
        ),
    ]
    for _ in range(3):
        metadata = strategy.augment_metadata(metadata)

    assert [m.name for m in metadata] == expected_names
    submodule = metadata[-1]
    assert (submodule.version, submodule.license) == ("v3.0.0", ["Apache-2.0"])
    # The root is resolved once; later passes reuse it instead of the submodule.
    _assert_npm_project_scanned(
        npm_mocks, source_code_manager_mock, passes=3, registry_urls=[]
    )


@pytest.mark.parametrize(
    "name, origin",
    [
        ("github.com/org/package1/v3", "https://github.com/org/package1"),
        ("github.com/org/package1-utils", "https://github.com/org/package1-utils"),
    ],
    ids=["go-submodule-sharing-origin", "dependency-extending-origin"],
)
def test_npm_collection_strategy_transitive_mode_without_root_seed_keeps_row(
    mocker: pytest_mock.MockFixture, name: str, origin: str
) -> None:
    # In transitive-only mode the GitHub SBOM removes the root seed, so rows
    # sharing or extending its origin must not be taken for the root.
    source_code_manager_mock = create_source_code_manager_mock()
    source_code_manager_mock.get_canonical_urls.return_value = (
        "https://github.com/org/package1",
        "https://api.github.com/repos/org/package1",
    )
    package_json: dict[str, Any] = {"name": "@org/package1", "version": "2.0.0"}
    npm_mocks = setup_npm_strategy_mocks(
        mocker, {"packages": {"": {}}}, package_json, []
    )

    strategy = NpmMetadataCollectionStrategy(
        "https://github.com/org/package1",
        source_code_manager_mock,
        ProjectScope.ONLY_TRANSITIVE_DEPENDENCIES,
    )
    metadata = [
        Metadata(
            name=name,
            origin=origin,
            local_src_path=None,
            license=["Apache-2.0"],
            version="v3.0.0",
            copyright=[],
        )
    ]
    for _ in range(3):
        metadata = strategy.augment_metadata(metadata)

    assert [(m.name, m.version, m.license) for m in metadata] == [
        (name, "v3.0.0", ["Apache-2.0"])
    ]
    # The row is never taken for the root, so it is not enriched from the registry.
    _assert_npm_project_scanned(
        npm_mocks, source_code_manager_mock, passes=3, registry_urls=[]
    )


def test_npm_collection_strategy_unwraps_selected_workspace_member_in_transitive_mode(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager_mock = mocker.Mock()
    source_code_manager_mock.get_canonical_urls.return_value = (
        "https://github.com/org/monorepo",
        "https://api.github.com/repos/org/monorepo",
    )
    source_code_manager_mock.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/monorepo",
        branch="main",
        local_root_path="cache_dir/org_monorepo",
        local_full_path="cache_dir/org_monorepo/packages/ui",
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.npm_collection_strategy.path_join",
        side_effect=lambda *args: "/".join(args),
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.npm_collection_strategy.path_exists",
        side_effect=lambda p: p == "cache_dir/org_monorepo/packages/ui/package.json",
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.npm_collection_strategy.open_file",
        return_value=json.dumps({"name": "@org/ui", "version": "1.0.0"}),
    )
    npm_list_output = json.dumps(
        {
            "name": "monorepo-root",
            "dependencies": {
                "@org/ui": {
                    "version": "1.0.0",
                    "resolved": "file:../../packages/ui",
                    "dependencies": {
                        "lodash": {"version": "4.17.21"},
                    },
                }
            },
        }
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.npm_collection_strategy.run_command_with_check",
        side_effect=[
            (0, "", ""),
            (0, npm_list_output, ""),
        ],
    )
    mock_get = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.npm_collection_strategy.requests.get",
        return_value=mock.Mock(status_code=200, json=lambda: {"license": "MIT"}),
    )

    strategy = NpmMetadataCollectionStrategy(
        "https://github.com/org/monorepo",
        source_code_manager_mock,
        ProjectScope.ONLY_TRANSITIVE_DEPENDENCIES,
    )
    result = strategy.augment_metadata(
        [
            Metadata(
                name="github.com/org/monorepo",
                origin="https://github.com/org/monorepo",
                local_src_path=None,
                license=[],
                version=None,
                copyright=[],
            )
        ]
    )

    assert [(m.name, m.version) for m in result] == [("lodash", "4.17.21")]
    mock_get.assert_called_once_with(
        "https://registry.npmjs.org/lodash/4.17.21", timeout=5
    )


@pytest.mark.parametrize(
    "npm_list_data, selected_name, selected_version, expected",
    [
        # Single-entry workspace wrapper without `resolved: file:` still unwraps
        # when root name differs and version matches.
        (
            {
                "name": "monorepo-root",
                "dependencies": {
                    "@org/ui": {
                        "version": "1.0.0",
                        "dependencies": {"chalk": {"version": "5.3.0"}},
                    }
                },
            },
            "@org/ui",
            "1.0.0",
            {"chalk": "5.3.0"},
        ),
        # Different version and no file: resolved -> genuine dependency, not unwrapped.
        (
            {
                "name": "monorepo-root",
                "dependencies": {
                    "@org/ui": {
                        "version": "0.9.0",
                        "dependencies": {"chalk": {"version": "5.3.0"}},
                    }
                },
            },
            "@org/ui",
            "1.0.0",
            {"@org/ui": "0.9.0", "chalk": "5.3.0"},
        ),
        # Same root name and no file: resolved -> not a workspace wrapper.
        (
            {
                "name": "@org/ui",
                "dependencies": {
                    "@org/ui": {
                        "version": "1.0.0",
                        "dependencies": {"chalk": {"version": "5.3.0"}},
                    }
                },
            },
            "@org/ui",
            "1.0.0",
            {"@org/ui": "1.0.0", "chalk": "5.3.0"},
        ),
        # Multiple top-level entries without file: resolved -> not unwrapped.
        (
            {
                "name": "monorepo-root",
                "dependencies": {
                    "@org/ui": {"version": "1.0.0"},
                    "lodash": {"version": "4.17.21"},
                },
            },
            "@org/ui",
            "1.0.0",
            {"@org/ui": "1.0.0", "lodash": "4.17.21"},
        ),
        # A genuine same-named local dependency is not a workspace wrapper.
        (
            {
                "name": "@org/ui",
                "dependencies": {
                    "@org/ui": {
                        "version": "0.9.0",
                        "resolved": "file:../older-ui",
                        "dependencies": {"chalk": {"version": "5.3.0"}},
                    }
                },
            },
            "@org/ui",
            "1.0.0",
            {"@org/ui": "0.9.0", "chalk": "5.3.0"},
        ),
        # A mismatched local version cannot identify the selected member.
        (
            {
                "name": "monorepo-root",
                "dependencies": {
                    "@org/ui": {
                        "version": "0.9.0",
                        "resolved": "file:../older-ui",
                        "dependencies": {"chalk": {"version": "5.3.0"}},
                    }
                },
            },
            "@org/ui",
            "1.0.0",
            {"@org/ui": "0.9.0", "chalk": "5.3.0"},
        ),
        # Root identity also protects a same-version local dependency.
        (
            {
                "name": "@org/ui",
                "dependencies": {
                    "@org/ui": {
                        "version": "1.0.0",
                        "resolved": "file:../local-ui",
                    }
                },
            },
            "@org/ui",
            "1.0.0",
            {"@org/ui": "1.0.0"},
        ),
        # file:-resolved workspace member with no nested dependencies returns empty dict.
        (
            {
                "name": "monorepo-root",
                "dependencies": {
                    "@org/ui": {
                        "version": "1.0.0",
                        "resolved": "file:../../packages/ui",
                    }
                },
            },
            "@org/ui",
            "1.0.0",
            {},
        ),
        # Non-dict top-level dependencies returns empty dict.
        (
            {"name": "monorepo-root", "dependencies": "invalid"},
            "@org/ui",
            "1.0.0",
            {},
        ),
    ],
)
def test_npm_get_npm_list_dependencies_workspace_unwrapping_cases(
    mocker: pytest_mock.MockFixture,
    npm_list_data: dict[str, Any],
    selected_name: str | None,
    selected_version: str | None,
    expected: dict[str, str],
) -> None:
    source_code_manager_mock = mocker.Mock()
    source_code_manager_mock.get_canonical_urls.return_value = (
        "https://github.com/org/monorepo",
        "https://api.github.com/repos/org/monorepo",
    )
    mocker.patch(
        "dd_license_attribution.metadata_collector.strategies.npm_collection_strategy.run_command_with_check",
        return_value=(0, json.dumps(npm_list_data), ""),
    )
    strategy = NpmMetadataCollectionStrategy(
        "https://github.com/org/monorepo",
        source_code_manager_mock,
        ProjectScope.ONLY_TRANSITIVE_DEPENDENCIES,
    )

    result = strategy._get_npm_list_dependencies(
        "/project",
        selected_package_name=selected_name,
        selected_package_version=selected_version,
    )

    assert result == expected


@pytest.mark.parametrize("selected_version", ["1.0.0", None])
def test_npm_list_preserves_shared_workspace_subtree(
    mocker: pytest_mock.MockFixture, selected_version: str | None
) -> None:
    source_code_manager = create_source_code_manager_mock()
    expanded_dependency = {
        "version": "3.0.1",
        "dependencies": {"is-number": {"version": "6.0.0"}},
    }
    selected_member = {
        "version": "1.0.0",
        "resolved": "file:../packages/member",
        "dependencies": {"is-odd": {"version": "3.0.1"}},
    }
    root_included: dict[str, Any] = {
        "name": "workspace-root",
        "dependencies": {
            "is-odd": expanded_dependency,
            "picocolors": {"version": "1.1.1"},
            "z-member": selected_member,
        },
    }
    member_only: dict[str, Any] = {
        "name": "workspace-root",
        "dependencies": {
            "z-member": {
                **selected_member,
                "dependencies": {"is-odd": expanded_dependency},
            }
        },
    }

    def npm_list(args: list[str], cwd: str | None = None) -> tuple[int, str, str]:
        # npm expands shared descendants only once when the root is included.
        data = (
            member_only if "--include-workspace-root=false" in args else root_included
        )
        return 0, json.dumps(data), ""

    run_command = mocker.patch(
        "dd_license_attribution.metadata_collector.strategies."
        "npm_collection_strategy.run_command_with_check",
        side_effect=npm_list,
    )
    strategy = NpmMetadataCollectionStrategy(
        "package1", source_code_manager, ProjectScope.ONLY_TRANSITIVE_DEPENDENCIES
    )

    result = strategy._get_npm_list_dependencies(
        "/workspace/packages/member",
        selected_package_name="z-member",
        selected_package_version=selected_version,
    )

    assert result == {"is-odd": "3.0.1", "is-number": "6.0.0"}
    run_command.assert_called_once_with(
        [
            "npm",
            "list",
            "--json",
            "--long",
            "--omit=dev",
            "--all",
            "--include-workspace-root=false",
        ],
        cwd="/workspace/packages/member",
    )
    source_code_manager.get_canonical_urls.assert_called_once_with("package1")
    source_code_manager.get_code.assert_not_called()


def test_npm_collection_strategy_keeps_subdirectory_of_canonical_top_package(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager_mock = mocker.Mock()
    source_code_manager_mock.get_canonical_urls.return_value = (
        "https://github.com/org/monorepo",
        "https://api.github.com/repos/org/monorepo",
    )

    strategy = NpmMetadataCollectionStrategy(
        "https://github.com/old-org/monorepo/tree/main/packages/core",
        source_code_manager_mock,
        ProjectScope.ALL,
    )

    assert (
        strategy.top_package
        == "https://github.com/org/monorepo/tree/main/packages/core"
    )
    source_code_manager_mock.get_canonical_urls.assert_called_once_with(
        "https://github.com/old-org/monorepo/tree/main/packages/core"
    )


def test_npm_collection_strategy_enriches_root_when_github_sbom_strips_tree_ref(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager_mock = mocker.Mock()
    source_code_manager_mock.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        "https://api.github.com/repos/org/repo",
    )
    source_code_manager_mock.get_subdirectory_path.return_value = ""
    strategy = NpmMetadataCollectionStrategy(
        "https://github.com/org/repo/tree/main",
        source_code_manager_mock,
        ProjectScope.ALL,
    )
    metadata = [
        Metadata(
            name="github.com/org/repo",
            version=None,
            origin="https://github.com/org/repo",
            local_src_path=None,
            license=[],
            copyright=[],
        )
    ]

    strategy._enrich_root_package_from_package_json(
        {"name": "my-pkg", "version": "1.2.3", "license": "MIT"}, metadata
    )

    assert metadata[0].name == "my-pkg"
    assert metadata[0].version == "1.2.3"
    assert metadata[0].license == ["MIT"]


def test_npm_collection_strategy_subdirectory_does_not_corrupt_parent_root_dependency(
    mocker: pytest_mock.MockFixture,
) -> None:
    source_code_manager_mock = mocker.Mock()
    source_code_manager_mock.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        "https://api.github.com/repos/org/repo",
    )
    source_code_manager_mock.get_subdirectory_path.return_value = "/packages/ui"
    strategy = NpmMetadataCollectionStrategy(
        "https://github.com/org/repo/tree/main/packages/ui",
        source_code_manager_mock,
        ProjectScope.ONLY_TRANSITIVE_DEPENDENCIES,
    )
    parent_dep = Metadata(
        name="github.com/org/repo",
        version="2.0.0",
        origin="https://github.com/org/repo",
        local_src_path=None,
        license=["Apache-2.0"],
        copyright=["Parent"],
    )

    strategy._enrich_root_package_from_package_json(
        {"name": "ui-pkg", "version": "1.0.0", "license": "MIT"}, [parent_dep]
    )

    assert parent_dep.name == "github.com/org/repo"
    assert parent_dep.version == "2.0.0"
    assert parent_dep.license == ["Apache-2.0"]


@pytest.mark.parametrize(
    "dependency_path,manifest,expected_license,expected_local_path",
    [
        (
            "/checkout/node_modules/@scope/shared",
            {
                "name": "@scope/shared",
                "version": "1.0.0",
                "license": "MIT",
                "author": "Local Maintainer",
            },
            ["MIT"],
            "/checkout/packages/shared",
        ),
        (
            "/checkout/node_modules/shared_archive",
            {
                "name": "@scope/shared",
                "version": "1.0.0",
                "license": "MIT",
                "author": "Local Maintainer",
                "repository": "https://github.com/upstream/shared",
            },
            ["MIT"],
            "/checkout/node_modules/shared_archive",
        ),
        (None, {}, [], None),
        ("/outside/shared", {}, [], None),
        ("/checkout/node_modules/@scope/shared", "not-json", [], None),
        (
            "/checkout/node_modules/@scope/shared",
            {"name": "@scope/shared", "version": "2.0.0", "license": "MIT"},
            [],
            None,
        ),
    ],
)
def test_scoped_workspace_dependency_uses_local_manifest_without_registry_fallback(
    mocker: pytest_mock.MockFixture,
    dependency_path: str | None,
    manifest: dict[str, Any] | str,
    expected_license: list[str],
    expected_local_path: str | None,
) -> None:
    url = "https://github.com/org/repo/tree/main/packages/member"
    scm = mocker.Mock()
    scm.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        "https://api.github.com/repos/org/repo",
    )
    scm.get_subdirectory_path.return_value = "/packages/member"
    scm.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/org/repo",
        branch="main",
        local_root_path="/checkout",
        local_full_path="/checkout/packages/member",
    )
    module = (
        "dd_license_attribution.metadata_collector.strategies.npm_collection_strategy."
    )
    exists = mocker.patch(
        module + "path_exists", side_effect=lambda path: path.endswith("/package.json")
    )
    resolve = mocker.patch(
        module + "real_path",
        side_effect=lambda path: (
            "/checkout/packages/shared"
            if path == "/checkout/node_modules/@scope/shared"
            else path
        ),
    )
    root_manifest = {"name": "@scope/member", "version": "1.0.0", "license": "MIT"}

    def read(path: str) -> str:
        if path == "/checkout/packages/member/package.json":
            return json.dumps(root_manifest)
        assert path == (
            "/checkout/node_modules/shared_archive/package.json"
            if dependency_path == "/checkout/node_modules/shared_archive"
            else "/checkout/packages/shared/package.json"
        )
        return manifest if isinstance(manifest, str) else json.dumps(manifest)

    read_file = mocker.patch(module + "open_file", side_effect=read)
    local_entry: dict[str, Any] = {
        "version": "1.0.0",
        "resolved": (
            "file:vendor/shared-1.0.0.tgz"
            if dependency_path == "/checkout/node_modules/shared_archive"
            else "file:../packages/shared"
        ),
    }
    if dependency_path is not None:
        local_entry["path"] = dependency_path
    response = {
        "name": "workspace",
        "dependencies": {
            "@scope/member": {
                "version": "1.0.0",
                "resolved": "file:../packages/member",
                "dependencies": {
                    "@scope/shared": local_entry,
                    "public-dep": {"version": "3.0.0"},
                },
            },
        },
    }
    run = mocker.patch(
        module + "run_command_with_check",
        side_effect=[
            (0, "", ""),
            (0, json.dumps(response), ""),
        ],
    )
    registry_response = mocker.Mock()
    registry_response.status_code = 200
    registry_response.json.return_value = {
        "license": "Apache-2.0",
        "author": "Registry Publisher",
        "repository": {"url": "https://github.com/public/dependency"},
    }
    registry = mocker.patch(module + "requests.get", return_value=registry_response)
    strategy = NpmMetadataCollectionStrategy(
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
    local = next(row for row in rows if row.name == "@scope/shared")
    assert local.license == expected_license
    assert local.local_src_path == expected_local_path
    if expected_local_path:
        assert local.copyright == ["Local Maintainer"]
        assert local.origin == (
            "https://github.com/upstream/shared"
            if dependency_path == "/checkout/node_modules/shared_archive"
            else "https://github.com/org/repo/tree/main/packages/shared"
        )
    registry.assert_called_once_with(
        "https://registry.npmjs.org/public-dep/3.0.0", timeout=5
    )
    scm.get_canonical_urls.assert_called_once_with(url)
    scm.get_code.assert_called_once_with(url)
    exists.assert_any_call("/checkout/packages/member/package.json")
    read_file.assert_any_call("/checkout/packages/member/package.json")
    if dependency_path and dependency_path.startswith("/checkout/"):
        read_file.assert_any_call(
            "/checkout/node_modules/shared_archive/package.json"
            if dependency_path == "/checkout/node_modules/shared_archive"
            else "/checkout/packages/shared/package.json"
        )
    else:
        read_file.assert_called_once_with("/checkout/packages/member/package.json")
    run.assert_has_calls(
        [
            mock.call(
                ["npm", "install", "--omit=dev", "--ignore-scripts"],
                cwd="/checkout/packages/member",
            ),
            mock.call(
                [
                    "npm",
                    "list",
                    "--json",
                    "--long",
                    "--omit=dev",
                    "--all",
                    "--include-workspace-root=false",
                ],
                cwd="/checkout/packages/member",
            ),
        ]
    )
    if resolve.called:
        resolve.assert_any_call("/checkout")
