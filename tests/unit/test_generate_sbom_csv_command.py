# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2024-present Datadog, Inc.

import os
from typing import Any
from unittest.mock import ANY, Mock, patch

import pytest
from typer.testing import CliRunner

from dd_license_attribution.adaptors.json import JSONDecodeError
from dd_license_attribution.artifact_management.artifact_manager import (
    SourceCodeReference,
)
from dd_license_attribution.cli.main_cli import app
from dd_license_attribution.metadata_collector.strategies.rust_collection_strategy import (
    RUST_LICENSE_TOOL_INSTALL_HINT,
    RustLicenseToolNotInstalledError,
)

runner = CliRunner()


def _all_collector_strategies(collector_mock: Mock) -> list[Any]:
    """All strategies ThreePhaseMetadataCollector receives, across its three phases."""
    kwargs = collector_mock.call_args.kwargs
    return [*kwargs["pre_finders"], *kwargs["finders"], *kwargs["enrichers"]]


def test_basic_run() -> None:
    result = runner.invoke(
        app,
        ["generate-sbom-csv", "test", "--no-gh-auth"],
        color=False,
    )
    assert result.exit_code == 0


def test_no_github_auth() -> None:
    # Save the original environment variable if it there
    original_github_token = os.environ.pop("GITHUB_TOKEN", None)

    try:
        result = runner.invoke(app, ["generate-sbom-csv", "test"], color=False)
        assert result.exit_code == 2
        assert "Invalid value for '--github-token'" in result.output_bytes.decode(
            "utf-8", "ignore"
        )
    finally:
        # Restore the original environment variable
        if original_github_token is not None:
            os.environ["GITHUB_TOKEN"] = original_github_token


def test_github_auth_param() -> None:
    result = runner.invoke(
        app,
        ["generate-sbom-csv", "test", "--github-token=12345"],
        color=False,
    )
    assert result.exit_code == 0


def test_github_auth_env() -> None:
    result = runner.invoke(
        app,
        ["generate-sbom-csv", "test"],
        env={"GITHUB_TOKEN": "12345"},
        color=False,
    )
    assert result.exit_code == 0


@pytest.mark.parametrize(
    "arg, strategy_name",
    [
        (["--no-pypi-strategy"], "PythonPipMetadataCollectionStrategy"),
        (["--no-gopkg-strategy"], "GoPkgsMetadataCollectionStrategy"),
        (["--no-github-sbom-strategy"], "GitHubSbomMetadataCollectionStrategy"),
        (["--no-rust-strategy"], "RustMetadataCollectionStrategy"),
        (["--no-scancode-strategy"], "ScanCodeToolkitMetadataCollectionStrategy"),
    ],
)
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_skip_strategies_options(
    mock_three_phase_collector: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    arg: list[str],
    strategy_name: str,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        None,
    )

    args = ["--no-gh-auth"] + arg
    result = runner.invoke(
        app,
        ["generate-sbom-csv", "https://github.com/org/repo"] + args,
    )
    assert result.exit_code == 0

    strategies = _all_collector_strategies(mock_three_phase_collector)

    strategy_classes = [strategy.__class__.__name__ for strategy in strategies]
    assert strategy_name not in strategy_classes


@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_skip_all_strategies(
    mock_three_phase_collector: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        None,
    )

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "https://github.com/org/repo",
            "--no-gh-auth",
            "--no-pypi-strategy",
            "--no-gopkg-strategy",
            "--no-github-sbom-strategy",
            "--no-rust-strategy",
            "--no-scancode-strategy",
        ],
    )
    assert result.exit_code == 0

    strategies = _all_collector_strategies(mock_three_phase_collector)
    strategy_classes = [strategy.__class__.__name__ for strategy in strategies]

    assert "PythonPipMetadataCollectionStrategy" not in strategy_classes
    assert "GoPkgsMetadataCollectionStrategy" not in strategy_classes
    assert "GitHubSbomMetadataCollectionStrategy" not in strategy_classes
    assert "RustMetadataCollectionStrategy" not in strategy_classes
    assert "ScanCodeToolkitMetadataCollectionStrategy" not in strategy_classes


@patch(
    "dd_license_attribution.cli.generate_sbom_command.ensure_rust_license_tool_installed"
)
@patch("dd_license_attribution.cli.generate_sbom_command.walk_directory")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_default_repository_rust_project_preflight_failure_exits_before_collection(
    mock_three_phase_collector: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_walk_directory: Mock,
    mock_ensure_rust_license_tool_installed: Mock,
) -> None:
    source_code_ref = SourceCodeReference(
        repo_url="https://github.com/org/rust-repo",
        branch="main",
        local_root_path="/cache/org-rust-repo",
        local_full_path="/cache/org-rust-repo",
    )
    mock_source_code_manager.return_value.get_code.return_value = source_code_ref
    mock_walk_directory.return_value = [
        ("/cache/org-rust-repo", [".git", "target"], ["Cargo.toml"])
    ]
    mock_ensure_rust_license_tool_installed.side_effect = (
        RustLicenseToolNotInstalledError(RUST_LICENSE_TOOL_INSTALL_HINT)
    )

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "https://github.com/org/rust-repo",
            "--no-gh-auth",
        ],
    )

    assert result.exit_code == 1
    assert RUST_LICENSE_TOOL_INSTALL_HINT in result.stderr
    mock_source_code_manager.return_value.get_code.assert_called_once_with(
        "https://github.com/org/rust-repo"
    )
    mock_walk_directory.assert_called_once_with("/cache/org-rust-repo")
    mock_ensure_rust_license_tool_installed.assert_called_once_with()
    mock_three_phase_collector.assert_not_called()
    mock_python_env_manager.assert_not_called()
    mock_github.assert_called_once_with()


@patch(
    "dd_license_attribution.cli.generate_sbom_command.ensure_rust_license_tool_installed"
)
@patch("dd_license_attribution.cli.generate_sbom_command.walk_directory")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_default_repository_without_cargo_skips_rust_tool_preflight(
    mock_three_phase_collector: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_walk_directory: Mock,
    mock_ensure_rust_license_tool_installed: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    source_code_ref = SourceCodeReference(
        repo_url="https://github.com/org/python-repo",
        branch="main",
        local_root_path="/cache/org-python-repo",
        local_full_path="/cache/org-python-repo",
    )
    mock_source_code_manager.return_value.get_code.return_value = source_code_ref
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/python-repo",
        None,
    )
    mock_walk_directory.return_value = [
        ("/cache/org-python-repo", [".git", "target"], ["pyproject.toml"])
    ]

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "https://github.com/org/python-repo",
            "--no-gh-auth",
        ],
    )

    assert result.exit_code == 0
    strategies = _all_collector_strategies(mock_three_phase_collector)
    strategy_classes = [strategy.__class__.__name__ for strategy in strategies]

    mock_source_code_manager.return_value.get_code.assert_called_once_with(
        "https://github.com/org/python-repo"
    )
    mock_walk_directory.assert_called_once_with("/cache/org-python-repo")
    mock_ensure_rust_license_tool_installed.assert_not_called()
    assert "RustMetadataCollectionStrategy" not in strategy_classes
    assert "RustCratesIoMetadataCollectionStrategy" not in strategy_classes
    mock_three_phase_collector.return_value.collect_metadata.assert_called_once_with(
        "https://github.com/org/python-repo"
    )
    mock_python_env_manager.assert_called_once_with(ANY, 86400)
    mock_github.assert_called_once_with()


@patch(
    "dd_license_attribution.cli.generate_sbom_command.ensure_rust_license_tool_installed"
)
@patch("dd_license_attribution.cli.generate_sbom_command.walk_directory")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_default_repository_ignores_cargo_files_in_test_fixtures(
    mock_three_phase_collector: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_walk_directory: Mock,
    mock_ensure_rust_license_tool_installed: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    source_code_ref = SourceCodeReference(
        repo_url="https://github.com/org/python-repo",
        branch="main",
        local_root_path="/cache/org-python-repo",
        local_full_path="/cache/org-python-repo",
    )
    mock_source_code_manager.return_value.get_code.return_value = source_code_ref
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/python-repo",
        None,
    )
    mock_walk_directory.return_value = [
        ("/cache/org-python-repo", ["tests"], ["pyproject.toml"]),
        (
            "/cache/org-python-repo/tests/fixtures/rust/sample_crate",
            [],
            ["Cargo.toml"],
        ),
    ]

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "https://github.com/org/python-repo",
            "--no-gh-auth",
        ],
    )

    assert result.exit_code == 0
    strategies = _all_collector_strategies(mock_three_phase_collector)
    strategy_classes = [strategy.__class__.__name__ for strategy in strategies]

    mock_source_code_manager.return_value.get_code.assert_called_once_with(
        "https://github.com/org/python-repo"
    )
    mock_walk_directory.assert_called_once_with("/cache/org-python-repo")
    mock_ensure_rust_license_tool_installed.assert_not_called()
    assert "RustMetadataCollectionStrategy" not in strategy_classes
    assert "RustCratesIoMetadataCollectionStrategy" not in strategy_classes
    mock_three_phase_collector.return_value.collect_metadata.assert_called_once_with(
        "https://github.com/org/python-repo"
    )
    mock_python_env_manager.assert_called_once_with(ANY, 86400)
    mock_github.assert_called_once_with()


def test_missing_package() -> None:
    result = runner.invoke(app, ["generate-sbom-csv"], color=False)
    assert result.exit_code == 2
    assert "Missing argument" in result.stderr
    assert "package" in result.stderr.lower()


@patch("dd_license_attribution.config.json_config_parser.decode_json")
@patch("dd_license_attribution.config.json_config_parser.open_file")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_use_mirrors_invalid_json(
    mock_three_phase_collector: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_open_file: Mock,
    mock_decoder: Mock,
) -> None:
    mock_open_file.return_value = "invalid document"
    mock_decoder.side_effect = JSONDecodeError("invalid document", "bad", 0)
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "--use-mirrors=test.json",
            "--no-gh-auth",
            "--log-level=DEBUG",
            "--",
            "https://github.com/DataDog/test",
        ],
        color=False,
    )
    assert result.exit_code == 1
    assert "Invalid JSON in mirror configuration file: test.json" in result.stderr
    mock_open_file.assert_called_once_with("test.json")
    mock_decoder.assert_called_once_with("invalid document")
    mock_github.assert_not_called()
    mock_source_code_manager.assert_not_called()
    mock_python_env_manager.assert_not_called()
    mock_three_phase_collector.assert_not_called()


@patch("dd_license_attribution.config.json_config_parser.decode_json")
@patch("dd_license_attribution.config.json_config_parser.open_file")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_use_mirrors_valid_config(
    mock_three_phase_collector: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_open_file: Mock,
    mock_decoder: Mock,
) -> None:
    mock_open_file.return_value = "mirrors document"
    mock_decoder.return_value = [
        {
            "original_url": "https://github.com/DataDog/test",
            "mirror_url": "https://github.com/mirror/test",
            "ref_mapping": {"branch:main": "branch:development"},
        }
    ]
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "test",
        None,
    )
    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "--use-mirrors=test.json",
            "--no-gh-auth",
            "--log-level=DEBUG",
            "--",
            "test",
        ],
        color=False,
    )
    assert result.exit_code == 0
    mock_open_file.assert_called_once_with("test.json")
    mock_decoder.assert_called_once_with("mirrors document")
    mock_github.assert_called_once_with()
    mock_source_code_manager.assert_called_once_with(
        ANY, mock_github.return_value, 86400, ANY
    )
    mock_python_env_manager.assert_called_once_with(ANY, 86400)
    mock_three_phase_collector.assert_called_once_with(
        pre_finders=ANY, finders=ANY, enrichers=ANY, override_strategy=ANY
    )
    mock_three_phase_collector.return_value.collect_metadata.assert_called_once_with(
        "test"
    )


@patch("dd_license_attribution.cli.generate_sbom_command.NpmPackageResolver")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_ecosystem_npm_builds_correct_strategy_pipeline(
    mock_three_phase_collector: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_npm_resolver: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_npm_resolver.return_value.resolve_package.return_value = (
        "/tmp/npm_resolve/express"
    )

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "express",
            "--ecosystem",
            "npm",
            "--no-gh-auth",
        ],
    )
    assert result.exit_code == 0

    strategies = _all_collector_strategies(mock_three_phase_collector)
    strategy_classes = [strategy.__class__.__name__ for strategy in strategies]

    # npm ecosystem pipeline should include these strategies
    assert "NpmMetadataCollectionStrategy" in strategy_classes
    assert "ScanCodeToolkitMetadataCollectionStrategy" in strategy_classes
    assert "GitHubRepositoryMetadataCollectionStrategy" in strategy_classes
    assert "CleanupCopyrightMetadataStrategy" in strategy_classes

    # npm ecosystem pipeline should NOT include these strategies
    assert "GitHubSbomMetadataCollectionStrategy" not in strategy_classes
    assert "GoPkgMetadataCollectionStrategy" not in strategy_classes
    assert "PypiMetadataCollectionStrategy" not in strategy_classes

    # Verify NpmPackageResolver was called
    mock_npm_resolver.assert_called_once()
    mock_npm_resolver.return_value.resolve_package.assert_called_once_with("express")


def test_ecosystem_invalid_value_rejected() -> None:
    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "some-package",
            "--ecosystem",
            "invalid",
            "--no-gh-auth",
        ],
        color=False,
    )
    assert result.exit_code != 0
    assert (
        "Unsupported ecosystem" in result.stderr
        or "Unsupported ecosystem" in result.output
    )


@patch("dd_license_attribution.cli.generate_sbom_command.NpmPackageResolver")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_ecosystem_npm_resolver_failure_exits(
    mock_three_phase_collector: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_npm_resolver: Mock,
) -> None:
    mock_npm_resolver.return_value.resolve_package.return_value = None

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "nonexistent-package",
            "--ecosystem",
            "npm",
            "--no-gh-auth",
        ],
    )
    assert result.exit_code == 1
    mock_npm_resolver.return_value.resolve_package.assert_called_once_with(
        "nonexistent-package"
    )


@patch("dd_license_attribution.cli.generate_sbom_command.NpmPackageResolver")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_ecosystem_npm_passes_local_project_path_to_strategy(
    mock_three_phase_collector: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_npm_resolver: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_npm_resolver.return_value.resolve_package.return_value = (
        "/tmp/npm_resolve/express"
    )

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "express",
            "--ecosystem",
            "npm",
            "--no-gh-auth",
        ],
    )
    assert result.exit_code == 0

    strategies = _all_collector_strategies(mock_three_phase_collector)
    npm_strategy = next(
        s for s in strategies if s.__class__.__name__ == "NpmMetadataCollectionStrategy"
    )
    assert npm_strategy.local_project_path == "/tmp/npm_resolve/express"


@patch("dd_license_attribution.cli.generate_sbom_command.PypiPackageResolver")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_ecosystem_python_builds_correct_strategy_pipeline(
    mock_three_phase_collector: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_python_env_manager: Mock,
    mock_pypi_resolver: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_pypi_resolver.return_value.resolve_package.return_value = (
        "/tmp/pypi_resolve/requests"
    )

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "requests",
            "--ecosystem",
            "python",
            "--no-gh-auth",
        ],
    )
    assert result.exit_code == 0

    strategies = _all_collector_strategies(mock_three_phase_collector)
    strategy_classes = [strategy.__class__.__name__ for strategy in strategies]

    # python ecosystem pipeline should include these strategies
    assert "PypiMetadataCollectionStrategy" in strategy_classes
    assert "ScanCodeToolkitMetadataCollectionStrategy" in strategy_classes
    assert "GitHubRepositoryMetadataCollectionStrategy" in strategy_classes
    assert "CleanupCopyrightMetadataStrategy" in strategy_classes

    # python ecosystem pipeline should NOT include these strategies
    assert "GitHubSbomMetadataCollectionStrategy" not in strategy_classes
    assert "GoPkgMetadataCollectionStrategy" not in strategy_classes
    assert "NpmMetadataCollectionStrategy" not in strategy_classes

    # Verify PypiPackageResolver was called
    mock_pypi_resolver.assert_called_once()
    mock_pypi_resolver.return_value.resolve_package.assert_called_once_with("requests")


@patch("dd_license_attribution.cli.generate_sbom_command.PypiPackageResolver")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_ecosystem_pypi_alias_builds_same_pipeline(
    mock_three_phase_collector: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_python_env_manager: Mock,
    mock_pypi_resolver: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_pypi_resolver.return_value.resolve_package.return_value = (
        "/tmp/pypi_resolve/requests"
    )

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "requests",
            "--ecosystem",
            "pypi",
            "--no-gh-auth",
        ],
    )
    assert result.exit_code == 0

    strategies = _all_collector_strategies(mock_three_phase_collector)
    strategy_classes = [strategy.__class__.__name__ for strategy in strategies]

    assert "PypiMetadataCollectionStrategy" in strategy_classes
    assert "ScanCodeToolkitMetadataCollectionStrategy" in strategy_classes
    assert "GitHubRepositoryMetadataCollectionStrategy" in strategy_classes
    assert "NpmMetadataCollectionStrategy" not in strategy_classes
    assert "GitHubSbomMetadataCollectionStrategy" not in strategy_classes

    mock_pypi_resolver.return_value.resolve_package.assert_called_once_with("requests")


@patch("dd_license_attribution.cli.generate_sbom_command.PypiPackageResolver")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_ecosystem_python_resolver_failure_exits(
    mock_three_phase_collector: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_python_env_manager: Mock,
    mock_pypi_resolver: Mock,
) -> None:
    mock_pypi_resolver.return_value.resolve_package.return_value = None

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "nonexistent-package",
            "--ecosystem",
            "python",
            "--no-gh-auth",
        ],
    )
    assert result.exit_code == 1
    mock_pypi_resolver.return_value.resolve_package.assert_called_once_with(
        "nonexistent-package"
    )


@patch("dd_license_attribution.cli.generate_sbom_command.PypiPackageResolver")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_ecosystem_python_passes_local_project_path_to_strategy(
    mock_three_phase_collector: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_python_env_manager: Mock,
    mock_pypi_resolver: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_pypi_resolver.return_value.resolve_package.return_value = (
        "/tmp/pypi_resolve/requests"
    )

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "requests",
            "--ecosystem",
            "python",
            "--no-gh-auth",
        ],
    )
    assert result.exit_code == 0

    strategies = _all_collector_strategies(mock_three_phase_collector)
    pypi_strategy = next(
        s
        for s in strategies
        if s.__class__.__name__ == "PypiMetadataCollectionStrategy"
    )
    assert pypi_strategy.local_project_path == "/tmp/pypi_resolve/requests"


@patch("dd_license_attribution.cli.generate_sbom_command.GoPackageResolver")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_ecosystem_go_builds_correct_strategy_pipeline(
    mock_three_phase_collector: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_go_resolver: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_go_resolver.return_value.resolve_package.return_value = (
        "/tmp/go_resolve/github_com_stretchr_testify"
    )

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "github.com/stretchr/testify@v1.9.0",
            "--ecosystem",
            "go",
            "--no-gh-auth",
        ],
    )
    assert result.exit_code == 0

    strategies = _all_collector_strategies(mock_three_phase_collector)
    strategy_classes = [strategy.__class__.__name__ for strategy in strategies]

    # go ecosystem pipeline should include these strategies
    assert "GoPkgMetadataCollectionStrategy" in strategy_classes
    assert "ScanCodeToolkitMetadataCollectionStrategy" in strategy_classes
    assert "GitHubRepositoryMetadataCollectionStrategy" in strategy_classes
    assert "CleanupCopyrightMetadataStrategy" in strategy_classes

    # go ecosystem pipeline should NOT include these strategies
    assert "GitHubSbomMetadataCollectionStrategy" not in strategy_classes
    assert "NpmMetadataCollectionStrategy" not in strategy_classes
    assert "PypiMetadataCollectionStrategy" not in strategy_classes

    # Verify GoPackageResolver was called
    mock_go_resolver.assert_called_once()
    mock_go_resolver.return_value.resolve_package.assert_called_once_with(
        "github.com/stretchr/testify@v1.9.0"
    )


@patch("dd_license_attribution.cli.generate_sbom_command.GoPackageResolver")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_ecosystem_go_resolver_failure_exits(
    mock_three_phase_collector: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_go_resolver: Mock,
) -> None:
    mock_go_resolver.return_value.resolve_package.return_value = None

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "github.com/nonexistent/pkg",
            "--ecosystem",
            "go",
            "--no-gh-auth",
        ],
    )
    assert result.exit_code == 1
    mock_go_resolver.return_value.resolve_package.assert_called_once_with(
        "github.com/nonexistent/pkg"
    )


@patch("dd_license_attribution.cli.generate_sbom_command.GoPackageResolver")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_ecosystem_go_passes_local_project_path_to_strategy(
    mock_three_phase_collector: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_go_resolver: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_go_resolver.return_value.resolve_package.return_value = (
        "/tmp/go_resolve/github_com_stretchr_testify"
    )

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "github.com/stretchr/testify@v1.9.0",
            "--ecosystem",
            "go",
            "--no-gh-auth",
        ],
    )
    assert result.exit_code == 0

    strategies = _all_collector_strategies(mock_three_phase_collector)
    gopkg_strategy = next(
        s
        for s in strategies
        if s.__class__.__name__ == "GoPkgMetadataCollectionStrategy"
    )
    assert (
        gopkg_strategy.local_project_path
        == "/tmp/go_resolve/github_com_stretchr_testify"
    )


@patch("dd_license_attribution.cli.generate_sbom_command.RustPackageResolver")
@patch(
    "dd_license_attribution.cli.generate_sbom_command.ensure_rust_license_tool_installed"
)
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_ecosystem_rust_builds_correct_strategy_pipeline(
    mock_three_phase_collector: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_ensure_rust_license_tool_installed: Mock,
    mock_rust_resolver: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_rust_resolver.return_value.resolve_package.return_value = (
        "/tmp/rust_resolve/serde"
    )

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "serde@1.0",
            "--ecosystem",
            "rust",
            "--no-gh-auth",
        ],
    )
    assert result.exit_code == 0

    strategies = _all_collector_strategies(mock_three_phase_collector)
    strategy_classes = [strategy.__class__.__name__ for strategy in strategies]

    assert "RustMetadataCollectionStrategy" in strategy_classes
    assert "RustCratesIoMetadataCollectionStrategy" in strategy_classes
    assert "ScanCodeToolkitMetadataCollectionStrategy" in strategy_classes
    assert "GitHubRepositoryMetadataCollectionStrategy" in strategy_classes
    assert "CleanupCopyrightMetadataStrategy" in strategy_classes

    assert "GitHubSbomMetadataCollectionStrategy" not in strategy_classes
    assert "GoPkgMetadataCollectionStrategy" not in strategy_classes
    assert "NpmMetadataCollectionStrategy" not in strategy_classes
    assert "PypiMetadataCollectionStrategy" not in strategy_classes

    mock_rust_resolver.assert_called_once_with(
        ANY,
        mock_source_code_manager.return_value,
    )
    mock_rust_resolver.return_value.resolve_package.assert_called_once_with("serde@1.0")
    mock_ensure_rust_license_tool_installed.assert_called_once_with()


@patch("dd_license_attribution.cli.generate_sbom_command.RustPackageResolver")
@patch(
    "dd_license_attribution.cli.generate_sbom_command.ensure_rust_license_tool_installed"
)
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_ecosystem_rust_resolver_failure_exits(
    mock_three_phase_collector: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_ensure_rust_license_tool_installed: Mock,
    mock_rust_resolver: Mock,
) -> None:
    mock_rust_resolver.return_value.resolve_package.return_value = None

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "missing-crate",
            "--ecosystem",
            "rust",
            "--no-gh-auth",
        ],
    )

    assert result.exit_code == 1
    mock_rust_resolver.return_value.resolve_package.assert_called_once_with(
        "missing-crate"
    )
    mock_ensure_rust_license_tool_installed.assert_called_once_with()
    mock_three_phase_collector.assert_not_called()


@patch("dd_license_attribution.cli.generate_sbom_command.RustPackageResolver")
@patch(
    "dd_license_attribution.cli.generate_sbom_command.ensure_rust_license_tool_installed"
)
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_ecosystem_rust_passes_local_project_path_to_strategy(
    mock_three_phase_collector: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_ensure_rust_license_tool_installed: Mock,
    mock_rust_resolver: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_rust_resolver.return_value.resolve_package.return_value = (
        "/tmp/rust_resolve/serde"
    )

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "serde@1.0",
            "--ecosystem",
            "rust",
            "--no-gh-auth",
        ],
    )
    assert result.exit_code == 0

    strategies = _all_collector_strategies(mock_three_phase_collector)
    rust_strategy = next(
        s
        for s in strategies
        if s.__class__.__name__ == "RustMetadataCollectionStrategy"
    )
    assert rust_strategy.local_project_path == "/tmp/rust_resolve/serde"
    crates_io_strategy = next(
        s
        for s in strategies
        if s.__class__.__name__ == "RustCratesIoMetadataCollectionStrategy"
    )
    assert crates_io_strategy.local_project_path == "/tmp/rust_resolve/serde"
    mock_ensure_rust_license_tool_installed.assert_called_once_with()


@patch("dd_license_attribution.cli.generate_sbom_command.RustPackageResolver")
@patch(
    "dd_license_attribution.cli.generate_sbom_command.ensure_rust_license_tool_installed"
)
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_ecosystem_rust_binary_fallback_passes_source_path_to_strategy(
    mock_three_phase_collector: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_ensure_rust_license_tool_installed: Mock,
    mock_rust_resolver: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_rust_resolver.return_value.resolve_package.return_value = (
        "/tmp/rust_resolve/dd-rust-license-tool/crate-source/dd-rust-license-tool-1.0.6"
    )

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "dd-rust-license-tool",
            "--ecosystem",
            "rust",
            "--no-gh-auth",
        ],
    )
    assert result.exit_code == 0

    strategies = _all_collector_strategies(mock_three_phase_collector)
    rust_strategy = next(
        s
        for s in strategies
        if s.__class__.__name__ == "RustMetadataCollectionStrategy"
    )
    assert (
        rust_strategy.local_project_path
        == "/tmp/rust_resolve/dd-rust-license-tool/crate-source/"
        "dd-rust-license-tool-1.0.6"
    )
    crates_io_strategy = next(
        s
        for s in strategies
        if s.__class__.__name__ == "RustCratesIoMetadataCollectionStrategy"
    )
    assert (
        crates_io_strategy.local_project_path
        == "/tmp/rust_resolve/dd-rust-license-tool/crate-source/"
        "dd-rust-license-tool-1.0.6"
    )
    mock_rust_resolver.return_value.resolve_package.assert_called_once_with(
        "dd-rust-license-tool"
    )
    mock_ensure_rust_license_tool_installed.assert_called_once_with()


@patch("dd_license_attribution.cli.generate_sbom_command.RustPackageResolver")
@patch(
    "dd_license_attribution.cli.generate_sbom_command.ensure_rust_license_tool_installed"
)
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_ecosystem_rust_no_rust_strategy_skips_tool_preflight(
    mock_three_phase_collector: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_ensure_rust_license_tool_installed: Mock,
    mock_rust_resolver: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_rust_resolver.return_value.resolve_package.return_value = (
        "/tmp/rust_resolve/serde"
    )

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "serde@1.0",
            "--ecosystem",
            "rust",
            "--no-rust-strategy",
            "--no-gh-auth",
        ],
    )
    assert result.exit_code == 0

    strategies = _all_collector_strategies(mock_three_phase_collector)
    strategy_classes = [strategy.__class__.__name__ for strategy in strategies]

    assert "RustMetadataCollectionStrategy" not in strategy_classes
    assert "RustCratesIoMetadataCollectionStrategy" not in strategy_classes
    assert "ScanCodeToolkitMetadataCollectionStrategy" in strategy_classes
    assert "GitHubRepositoryMetadataCollectionStrategy" in strategy_classes
    mock_rust_resolver.return_value.resolve_package.assert_called_once_with("serde@1.0")
    mock_ensure_rust_license_tool_installed.assert_not_called()


@patch("dd_license_attribution.cli.generate_sbom_command.RustPackageResolver")
@patch(
    "dd_license_attribution.cli.generate_sbom_command.ensure_rust_license_tool_installed"
)
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_ecosystem_rust_missing_tool_error_exits_cleanly(
    mock_three_phase_collector: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_ensure_rust_license_tool_installed: Mock,
    mock_rust_resolver: Mock,
) -> None:
    mock_rust_resolver.return_value.resolve_package.return_value = (
        "/tmp/rust_resolve/serde"
    )
    mock_three_phase_collector.return_value.collect_metadata.side_effect = (
        RustLicenseToolNotInstalledError(RUST_LICENSE_TOOL_INSTALL_HINT)
    )

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "serde@1.0",
            "--ecosystem",
            "rust",
            "--no-gh-auth",
        ],
    )

    assert result.exit_code == 1
    assert RUST_LICENSE_TOOL_INSTALL_HINT in result.stderr
    mock_rust_resolver.return_value.resolve_package.assert_called_once_with("serde@1.0")
    mock_three_phase_collector.return_value.collect_metadata.assert_called_once_with(
        "serde@1.0"
    )
    mock_ensure_rust_license_tool_installed.assert_called_once_with()


@patch("dd_license_attribution.cli.generate_sbom_command.RustPackageResolver")
@patch(
    "dd_license_attribution.cli.generate_sbom_command.ensure_rust_license_tool_installed"
)
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_ecosystem_rust_preflight_failure_exits_before_resolver(
    mock_three_phase_collector: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_ensure_rust_license_tool_installed: Mock,
    mock_rust_resolver: Mock,
) -> None:
    mock_ensure_rust_license_tool_installed.side_effect = (
        RustLicenseToolNotInstalledError(RUST_LICENSE_TOOL_INSTALL_HINT)
    )

    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "serde@1.0",
            "--ecosystem",
            "rust",
            "--no-gh-auth",
        ],
    )

    assert result.exit_code == 1
    assert RUST_LICENSE_TOOL_INSTALL_HINT in result.stderr
    mock_ensure_rust_license_tool_installed.assert_called_once_with()
    mock_rust_resolver.assert_not_called()
    mock_three_phase_collector.assert_not_called()


# NOTE: test_cache_ttl_without_cache_dir and test_transitive_root_same_time must
# come last because the cache_validation_callback closure retains mutable state
# across test invocations, which can corrupt subsequent tests.


def test_cache_ttl_without_cache_dir() -> None:
    result = runner.invoke(
        app,
        ["generate-sbom-csv", "test", "--cache-ttl=10"],
        color=False,
    )
    assert result.exit_code == 2
    assert "Invalid value for '--cache-ttl'" in result.stderr


def test_transitive_root_same_time() -> None:
    result = runner.invoke(
        app,
        [
            "generate-sbom-csv",
            "test",
            "--only-transitive-dependencies",
            "--only-root-project",
        ],
        color=False,
    )
    assert result.exit_code == 2
    assert "Invalid value for '--only-root-project'" in result.stderr
