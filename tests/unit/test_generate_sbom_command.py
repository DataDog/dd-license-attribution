# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2026-present Datadog, Inc.

from unittest.mock import ANY, Mock, call, patch

import pytest
import typer
from typer.testing import CliRunner

from dd_license_attribution.cli.generate_sbom_command import _flag_hint
from dd_license_attribution.cli.main_cli import app
from dd_license_attribution.metadata_collector.metadata import Metadata

runner = CliRunner()

_SKIP_DEPENDENCY_STRATEGIES = [
    "--no-pypi-strategy",
    "--no-gopkg-strategy",
    "--no-github-sbom-strategy",
    "--no-npm-strategy",
    "--no-rust-strategy",
    "--no-scancode-strategy",
]


@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
def test_experimental_strategy_uses_three_phase_collector(
    mock_csv: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_three_phase_collector: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        None,
    )
    mock_csv.return_value.write.return_value = ""

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "https://github.com/org/repo",
            "--no-gh-auth",
            "--experimental-strategy",
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0, result.output
    mock_three_phase_collector.assert_called_once()


@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
def test_experimental_github_repo_puts_github_sbom_in_pre_finders_not_finders(
    mock_csv: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_three_phase_collector: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        None,
    )
    mock_csv.return_value.write.return_value = ""

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "https://github.com/org/repo",
            "--no-gh-auth",
            "--experimental-strategy",
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0, result.output
    _, kwargs = mock_three_phase_collector.call_args
    pre_finder_classes = [f.__class__.__name__ for f in kwargs["pre_finders"]]
    finder_classes = [f.__class__.__name__ for f in kwargs["finders"]]
    assert "GitHubSbomMetadataCollectionStrategy" in pre_finder_classes
    assert "GitHubSbomMetadataCollectionStrategy" not in finder_classes


@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
def test_without_experimental_strategy_still_uses_three_phase_collector(
    mock_csv: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_three_phase_collector: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        None,
    )
    mock_csv.return_value.write.return_value = ""

    result = runner.invoke(
        app,
        ["generate-sbom", "https://github.com/org/repo", "--no-gh-auth"],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0, result.output
    mock_three_phase_collector.assert_called_once()


@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
def test_experimental_strategy_no_scancode_excludes_it_from_enrichers(
    mock_csv: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_three_phase_collector: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        None,
    )
    mock_csv.return_value.write.return_value = ""

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "https://github.com/org/repo",
            "--no-gh-auth",
            "--experimental-strategy",
            "--no-scancode-strategy",
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0, result.output
    _, kwargs = mock_three_phase_collector.call_args
    enricher_classes = [e.__class__.__name__ for e in kwargs["enrichers"]]
    assert "ScanCodeToolkitMetadataCollectionStrategy" not in enricher_classes


@patch("dd_license_attribution.cli.generate_sbom_command.PypiPackageResolver")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
def test_experimental_ecosystem_python_puts_pypi_in_finders(
    mock_csv: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_three_phase_collector: Mock,
    mock_pypi_resolver: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "pypi:requests",
        None,
    )
    mock_pypi_resolver.return_value.resolve_package.return_value = "/tmp/fake-pypi"
    mock_csv.return_value.write.return_value = ""

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "requests",
            "--no-gh-auth",
            "--experimental-strategy",
            "--ecosystem",
            "python",
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0, result.output
    mock_three_phase_collector.assert_called_once()
    _, kwargs = mock_three_phase_collector.call_args
    finder_classes = [f.__class__.__name__ for f in kwargs["finders"]]
    assert "PypiMetadataCollectionStrategy" in finder_classes
    assert "GoPkgMetadataCollectionStrategy" not in finder_classes
    assert "GitHubSbomMetadataCollectionStrategy" not in finder_classes
    assert "NpmMetadataCollectionStrategy" not in finder_classes


@patch("dd_license_attribution.cli.generate_sbom_command.GoPackageResolver")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
def test_experimental_ecosystem_go_puts_gopkg_in_finders(
    mock_csv: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_three_phase_collector: Mock,
    mock_go_resolver: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "go:github.com/foo/bar",
        None,
    )
    mock_go_resolver.return_value.resolve_package.return_value = "/tmp/fake-go"
    mock_csv.return_value.write.return_value = ""

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "github.com/foo/bar",
            "--no-gh-auth",
            "--experimental-strategy",
            "--ecosystem",
            "go",
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0, result.output
    mock_three_phase_collector.assert_called_once()
    _, kwargs = mock_three_phase_collector.call_args
    finder_classes = [f.__class__.__name__ for f in kwargs["finders"]]
    assert "GoPkgMetadataCollectionStrategy" in finder_classes
    assert "PypiMetadataCollectionStrategy" not in finder_classes
    assert "GitHubSbomMetadataCollectionStrategy" not in finder_classes
    assert "NpmMetadataCollectionStrategy" not in finder_classes


@patch("dd_license_attribution.cli.generate_sbom_command.NpmPackageResolver")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
def test_experimental_ecosystem_npm_puts_npm_in_finders(
    mock_csv: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_three_phase_collector: Mock,
    mock_npm_resolver: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "npm:lodash",
        None,
    )
    mock_npm_resolver.return_value.resolve_package.return_value = "/tmp/fake-npm"
    mock_csv.return_value.write.return_value = ""

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "lodash",
            "--no-gh-auth",
            "--experimental-strategy",
            "--ecosystem",
            "npm",
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0, result.output
    mock_three_phase_collector.assert_called_once()
    _, kwargs = mock_three_phase_collector.call_args
    finder_classes = [f.__class__.__name__ for f in kwargs["finders"]]
    assert "NpmMetadataCollectionStrategy" in finder_classes
    assert "PypiMetadataCollectionStrategy" not in finder_classes
    assert "GoPkgMetadataCollectionStrategy" not in finder_classes
    assert "GitHubSbomMetadataCollectionStrategy" not in finder_classes


@patch("dd_license_attribution.cli.generate_sbom_command.PypiPackageResolver")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
def test_experimental_ecosystem_python_no_pypi_strategy_yields_empty_finders(
    mock_csv: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_three_phase_collector: Mock,
    mock_pypi_resolver: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "pypi:requests",
        None,
    )
    mock_pypi_resolver.return_value.resolve_package.return_value = "/tmp/fake-pypi"
    mock_csv.return_value.write.return_value = ""

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "requests",
            "--no-gh-auth",
            "--experimental-strategy",
            "--ecosystem",
            "python",
            "--no-pypi-strategy",
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0, result.output
    mock_three_phase_collector.assert_called_once()
    _, kwargs = mock_three_phase_collector.call_args
    finder_classes = [f.__class__.__name__ for f in kwargs["finders"]]
    assert finder_classes == []


def test_root_help_hides_deprecated_generate_sbom_csv_alias() -> None:
    result = runner.invoke(app, [], color=False)

    assert result.exit_code == 2
    assert "generate-sbom" in result.stdout
    assert "Generate an SBOM report" in result.stdout
    assert "generate-sbom-csv" not in result.stdout


@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.SPDXReportingWritter")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_generate_sbom_defaults_to_csv(
    mock_three_phase_collector: Mock,
    mock_csv_reporting_writter: Mock,
    mock_spdx_reporting_writter: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        None,
    )
    mock_csv_reporting_writter.return_value.write.return_value = "csv-output"

    result = runner.invoke(
        app,
        ["generate-sbom", "https://github.com/org/repo", "--no-gh-auth"],
        env={"GITHUB_TOKEN": "stale-token"},
    )

    assert result.exit_code == 0
    assert result.stdout == "csv-output"
    mock_github.assert_called_once_with()
    mock_source_code_manager.assert_called_once_with(
        ANY, mock_github.return_value, 86400, None
    )
    mock_source_code_manager.return_value.get_canonical_urls.assert_has_calls(
        [
            call("https://github.com/org/repo"),
            call("https://github.com/org/repo"),
            call("https://github.com/org/repo"),
        ]
    )
    mock_python_env_manager.assert_called_once_with(ANY, 86400)
    mock_three_phase_collector.assert_called_once()
    mock_three_phase_collector.return_value.collect_metadata.assert_called_once_with(
        "https://github.com/org/repo"
    )
    mock_csv_reporting_writter.assert_called_once_with()
    mock_csv_reporting_writter.return_value.write.assert_called_once_with([])
    mock_spdx_reporting_writter.assert_not_called()


@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.SPDXReportingWritter")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_generate_sbom_supports_spdx_format(
    mock_three_phase_collector: Mock,
    mock_csv_reporting_writter: Mock,
    mock_spdx_reporting_writter: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        None,
    )
    mock_spdx_reporting_writter.return_value.write.return_value = "spdx-output"

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "https://github.com/org/repo",
            "--no-gh-auth",
            "--format",
            "spdx",
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0
    assert result.stdout == "spdx-output"
    mock_github.assert_called_once_with()
    mock_source_code_manager.assert_called_once_with(
        ANY, mock_github.return_value, 86400, None
    )
    mock_source_code_manager.return_value.get_canonical_urls.assert_has_calls(
        [
            call("https://github.com/org/repo"),
            call("https://github.com/org/repo"),
            call("https://github.com/org/repo"),
        ]
    )
    mock_python_env_manager.assert_called_once_with(ANY, 86400)
    mock_three_phase_collector.assert_called_once()
    mock_three_phase_collector.return_value.collect_metadata.assert_called_once_with(
        "https://github.com/org/repo"
    )
    mock_spdx_reporting_writter.assert_called_once_with(
        document_name="github.com/org/repo"
    )
    mock_spdx_reporting_writter.return_value.write.assert_called_once_with([])
    mock_csv_reporting_writter.assert_not_called()


@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_generate_sbom_supports_markdown_format_stdout(
    mock_three_phase_collector: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = [
        Metadata(
            name="repo",
            version="1.0.0",
            origin="https://github.com/org/repo",
            local_src_path=None,
            license=["MIT"],
            copyright=["Copyright org"],
        )
    ]

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "https://github.com/org/repo",
            "--no-gh-auth",
            "--format",
            "markdown",
            *_SKIP_DEPENDENCY_STRATEGIES,
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0
    assert result.stdout.startswith("# License Compliance Report: github.com/org/repo")
    assert "## Third-Party Dependencies" in result.stdout
    mock_github.assert_called_once_with()
    mock_source_code_manager.assert_called_once_with(
        ANY, mock_github.return_value, 86400, None
    )
    mock_python_env_manager.assert_called_once_with(ANY, 86400)
    mock_three_phase_collector.assert_called_once()
    mock_three_phase_collector.return_value.collect_metadata.assert_called_once_with(
        "https://github.com/org/repo"
    )


@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PypiPackageResolver")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.MarkdownReportingWritter")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_generate_sbom_canonicalizes_python_ecosystem_for_markdown_writer(
    mock_three_phase_collector: Mock,
    mock_markdown_reporting_writter: Mock,
    mock_python_env_manager: Mock,
    mock_pypi_resolver: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
) -> None:
    mock_pypi_resolver.return_value.resolve_package.return_value = (
        "/tmp/pypi_resolve/requests"
    )
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_markdown_reporting_writter.return_value.write.return_value = "markdown-output"

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "requests==2.31.0",
            "--ecosystem",
            "python",
            "--no-gh-auth",
            "--format",
            "markdown",
            "--no-scancode-strategy",
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0
    assert result.stdout == "markdown-output"
    mock_github.assert_called_once_with()
    mock_source_code_manager.assert_called_once_with(
        ANY, mock_github.return_value, 86400, None
    )
    mock_pypi_resolver.assert_called_once_with(ANY)
    mock_pypi_resolver.return_value.resolve_package.assert_called_once_with(
        "requests==2.31.0"
    )
    mock_python_env_manager.assert_called_once_with(ANY, 86400)
    mock_three_phase_collector.assert_called_once()
    mock_three_phase_collector.return_value.collect_metadata.assert_called_once_with(
        "requests==2.31.0"
    )
    mock_markdown_reporting_writter.assert_called_once_with(
        document_name="requests==2.31.0", ecosystem="pypi"
    )
    mock_markdown_reporting_writter.return_value.write.assert_called_once_with([])


def test_generate_sbom_rejects_multiple_formats_without_output_dir() -> None:
    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "https://github.com/org/repo",
            "--no-gh-auth",
            "--format",
            "csv",
            "--format",
            "markdown",
        ],
        color=False,
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code != 0
    assert "Multiple --format values require --output-dir." in result.stderr


@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_generate_sbom_deduplicates_repeated_stdout_format(
    mock_three_phase_collector: Mock,
    mock_csv_reporting_writter: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        None,
    )
    mock_csv_reporting_writter.return_value.write.return_value = "csv-output"

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "https://github.com/org/repo",
            "--no-gh-auth",
            "--format",
            "csv",
            "--format",
            "csv",
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0
    assert result.stdout == "csv-output"
    mock_github.assert_called_once_with()
    mock_source_code_manager.assert_called_once_with(
        ANY, mock_github.return_value, 86400, None
    )
    mock_python_env_manager.assert_called_once_with(ANY, 86400)
    mock_three_phase_collector.assert_called_once()
    mock_three_phase_collector.return_value.collect_metadata.assert_called_once_with(
        "https://github.com/org/repo"
    )
    mock_csv_reporting_writter.assert_called_once_with()
    mock_csv_reporting_writter.return_value.write.assert_called_once_with([])


@patch("dd_license_attribution.cli.generate_sbom_command.write_file")
@patch("dd_license_attribution.cli.generate_sbom_command.create_dirs")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_generate_sbom_writes_multiple_output_formats_to_directory(
    mock_three_phase_collector: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_create_dirs: Mock,
    mock_write_file: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = [
        Metadata(
            name="repo",
            version="1.0.0",
            origin="https://github.com/org/repo",
            local_src_path=None,
            license=["MIT"],
            copyright=["Copyright org"],
        )
    ]

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "git@github.com:org/repo",
            "--no-gh-auth",
            "--format",
            "csv",
            "--format",
            "markdown",
            "--format",
            "markdown",
            "--format",
            "spdx",
            "--format",
            "csv",
            "--output-dir",
            "/tmp/ddla-out",
            *_SKIP_DEPENDENCY_STRATEGIES,
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0
    assert result.stdout == ""
    mock_github.assert_called_once_with()
    mock_source_code_manager.assert_called_once_with(
        ANY, mock_github.return_value, 86400, None
    )
    mock_python_env_manager.assert_called_once_with(ANY, 86400)
    mock_three_phase_collector.assert_called_once()
    mock_three_phase_collector.return_value.collect_metadata.assert_called_once_with(
        "git@github.com:org/repo"
    )
    mock_create_dirs.assert_called_once_with("/tmp/ddla-out")
    mock_write_file.assert_has_calls(
        [
            call("/tmp/ddla-out/git@github.com_org_repo.csv", ANY),
            call("/tmp/ddla-out/git@github.com_org_repo.md", ANY),
            call("/tmp/ddla-out/git@github.com_org_repo.json", ANY),
        ]
    )
    assert len(mock_write_file.call_args_list) == 3


def test_generate_sbom_rejects_unknown_format() -> None:
    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "https://github.com/org/repo",
            "--no-gh-auth",
            "--format",
            "yaml",
        ],
        color=False,
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code != 0
    assert "Unsupported output format: 'yaml'" in result.stderr


def test_generate_sbom_missing_package_with_option_shows_usage_error() -> None:
    result = runner.invoke(
        app,
        ["generate-sbom", "--no-gh-auth"],
        color=False,
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 2
    assert "Missing argument" in result.stderr
    assert "package" in result.stderr.lower()
    assert "Traceback" not in result.stderr


@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.SPDXReportingWritter")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_generate_sbom_csv_deprecated_alias_uses_csv(
    mock_three_phase_collector: Mock,
    mock_csv_reporting_writter: Mock,
    mock_spdx_reporting_writter: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        None,
    )
    mock_csv_reporting_writter.return_value.write.return_value = "csv-output"

    result = runner.invoke(
        app,
        ["generate-sbom-csv", "https://github.com/org/repo", "--no-gh-auth"],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0
    assert result.stdout == "csv-output"
    assert "generate-sbom-csv is deprecated" in result.stderr
    mock_github.assert_called_once_with()
    mock_source_code_manager.assert_called_once_with(
        ANY, mock_github.return_value, 86400, None
    )
    mock_source_code_manager.return_value.get_canonical_urls.assert_has_calls(
        [
            call("https://github.com/org/repo"),
            call("https://github.com/org/repo"),
            call("https://github.com/org/repo"),
        ]
    )
    mock_python_env_manager.assert_called_once_with(ANY, 86400)
    mock_three_phase_collector.assert_called_once()
    mock_three_phase_collector.return_value.collect_metadata.assert_called_once_with(
        "https://github.com/org/repo"
    )
    mock_csv_reporting_writter.assert_called_once_with()
    mock_csv_reporting_writter.return_value.write.assert_called_once_with([])
    mock_spdx_reporting_writter.assert_not_called()


def _metadata(name: str) -> Metadata:
    return Metadata(
        name=name,
        version=None,
        origin=f"https://{name}",
        local_src_path=None,
        license=[],
        copyright=[],
    )


@pytest.mark.parametrize(
    "extra_args, expected_names, expected_canonical_url_calls",
    [
        # The repository itself is dropped, whatever the case of its name;
        # its nested modules are separate packages and stay. The filter
        # canonicalizes the analyzed package once more.
        (
            ["--only-transitive-dependencies"],
            ["github.com/Org/Repo/submodule", "github.com/other/dependency"],
            4,
        ),
        (
            [],
            [
                "github.com/Org/Repo",
                "github.com/org/repo",
                "github.com/Org/Repo/submodule",
                "github.com/other/dependency",
            ],
            3,
        ),
    ],
)
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
def test_only_transitive_dependencies_drops_the_analyzed_repository(
    mock_csv: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_three_phase_collector: Mock,
    extra_args: list[str],
    expected_names: list[str],
    expected_canonical_url_calls: int,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = [
        _metadata("github.com/Org/Repo"),
        _metadata("github.com/org/repo"),
        _metadata("github.com/Org/Repo/submodule"),
        _metadata("github.com/other/dependency"),
    ]
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/Org/Repo",
        "https://api.github.com/repos/Org/Repo",
    )
    mock_csv.return_value.write.return_value = ""

    result = runner.invoke(
        app,
        ["generate-sbom", "https://github.com/org/repo", "--no-gh-auth", *extra_args],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0, result.output
    mock_github.assert_called_once_with()
    mock_source_code_manager.assert_called_once_with(
        ANY, mock_github.return_value, 86400, None
    )
    assert mock_source_code_manager.return_value.get_canonical_urls.call_args_list == (
        [call("https://github.com/org/repo")] * expected_canonical_url_calls
    )
    mock_source_code_manager.return_value.get_code.assert_called_once_with(
        "https://github.com/org/repo"
    )
    mock_python_env_manager.assert_called_once_with(ANY, 86400)
    mock_three_phase_collector.assert_called_once()
    mock_three_phase_collector.return_value.collect_metadata.assert_called_once_with(
        "https://github.com/org/repo"
    )
    mock_csv.assert_called_once_with()
    mock_csv.return_value.write.assert_called_once()
    (written,), _ = mock_csv.return_value.write.call_args
    assert [m.name for m in written] == expected_names


@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
@pytest.mark.parametrize(
    "go_single_module, skip_github_sbom",
    [(True, False), (False, False), (True, True)],
)
def test_go_single_module_scopes_gopkg_and_skips_github_sbom(
    mock_csv: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_three_phase_collector: Mock,
    go_single_module: bool,
    skip_github_sbom: bool,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = []
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        None,
    )
    mock_csv.return_value.write.return_value = ""

    result = runner.invoke(
        app,
        ["generate-sbom", "https://github.com/org/repo", "--no-gh-auth"]
        + (["--go-single-module"] if go_single_module else [])
        + (["--no-github-sbom-strategy"] if skip_github_sbom else []),
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0, result.output
    mock_three_phase_collector.assert_called_once()
    _, kwargs = mock_three_phase_collector.call_args
    pre_finder_classes = [f.__class__.__name__ for f in kwargs["pre_finders"]]
    gopkg_finders = [
        f
        for f in kwargs["finders"]
        if f.__class__.__name__ == "GoPkgMetadataCollectionStrategy"
    ]
    assert len(gopkg_finders) == 1
    assert gopkg_finders[0].single_module is go_single_module
    assert ("GitHubSbomMetadataCollectionStrategy" in pre_finder_classes) is not (
        go_single_module or skip_github_sbom
    )


def test_go_single_module_is_rejected_with_ecosystem() -> None:
    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "github.com/foo/bar",
            "--no-gh-auth",
            "--ecosystem",
            "go",
            "--go-single-module",
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code != 0
    assert "--go-single-module only applies to GitHub repository scans" in (
        result.output
    )


@pytest.mark.parametrize(
    "repository_url, seed_name",
    [
        ("https://github.com/org/repo.git", "github.com/org/repo.git"),
        ("https://github.com/old-org/old-repo", "github.com/old-org/old-repo"),
    ],
)
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
def test_only_transitive_dependencies_drops_a_non_canonical_seed_without_github_sbom(
    mock_csv: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_three_phase_collector: Mock,
    repository_url: str,
    seed_name: str,
) -> None:
    # Without the GitHub SBOM strategy nothing renames the seed to the
    # canonical github.com/<owner>/<repo>, so it keeps the passed URL's name.
    mock_three_phase_collector.return_value.collect_metadata.return_value = [
        _metadata(seed_name),
        _metadata("github.com/other/dependency"),
    ]
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        "https://api.github.com/repos/org/repo",
    )
    mock_csv.return_value.write.return_value = ""

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            repository_url,
            "--no-gh-auth",
            "--only-transitive-dependencies",
            "--go-single-module",
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0, result.output
    _, kwargs = mock_three_phase_collector.call_args
    assert "GitHubSbomMetadataCollectionStrategy" not in [
        f.__class__.__name__ for f in kwargs["pre_finders"]
    ]
    mock_three_phase_collector.return_value.collect_metadata.assert_called_once_with(
        repository_url
    )
    assert mock_source_code_manager.return_value.get_canonical_urls.call_args_list == (
        [call(repository_url)] * 4
    )
    mock_csv.return_value.write.assert_called_once()
    (written,), _ = mock_csv.return_value.write.call_args
    assert [m.name for m in written] == ["github.com/other/dependency"]


def _subdirectory_metadata() -> list[Metadata]:
    return [
        Metadata(
            name="github.com/org/repo/tree/main/apis",
            version=None,
            origin="https://github.com/org/repo",
            local_src_path=None,
            license=["Apache-2.0"],
            copyright=[],
        ),
        Metadata(
            name="github.com/org/repo",
            version="v1.2.3",
            origin="https://github.com/org/repo",
            local_src_path=None,
            license=["Apache-2.0"],
            copyright=[],
        ),
        Metadata(
            name="github.com/org/dep",
            version="v1.0.0",
            origin="https://github.com/org/dep",
            local_src_path=None,
            license=["MIT"],
            copyright=[],
        ),
    ]


@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_generate_sbom_only_transitive_drops_subdirectory_seed(
    mock_three_phase_collector: Mock,
    mock_csv_reporting_writter: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
) -> None:
    metadata = _subdirectory_metadata()
    mock_three_phase_collector.return_value.collect_metadata.return_value = metadata
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        None,
    )
    mock_source_code_manager.return_value.get_subdirectory_path.return_value = "/apis"
    mock_csv_reporting_writter.return_value.write.return_value = "csv-output"

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "https://github.com/org/repo/tree/main/apis",
            "--only-transitive-dependencies",
            "--no-gh-auth",
            *_SKIP_DEPENDENCY_STRATEGIES,
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0, result.output
    mock_source_code_manager.return_value.get_subdirectory_path.assert_called_once_with(
        "https://github.com/org/repo/tree/main/apis"
    )
    mock_csv_reporting_writter.return_value.write.assert_called_once_with(
        [metadata[1], metadata[2]]
    )


@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_generate_sbom_keeps_subdirectory_seed_when_root_is_in_scope(
    mock_three_phase_collector: Mock,
    mock_csv_reporting_writter: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
) -> None:
    metadata = _subdirectory_metadata()
    mock_three_phase_collector.return_value.collect_metadata.return_value = metadata
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        None,
    )
    mock_source_code_manager.return_value.get_subdirectory_path.return_value = "/apis"
    mock_csv_reporting_writter.return_value.write.return_value = "csv-output"

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "https://github.com/org/repo/tree/main/apis",
            "--no-gh-auth",
            *_SKIP_DEPENDENCY_STRATEGIES,
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0, result.output
    mock_source_code_manager.return_value.get_subdirectory_path.assert_not_called()
    mock_csv_reporting_writter.return_value.write.assert_called_once_with(metadata)


@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_generate_sbom_exits_with_error_when_repository_path_unresolved(
    mock_three_phase_collector: Mock,
    mock_csv_reporting_writter: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = [
        Metadata(
            name="github.com/org/repo/tree/0123456789abcdef/apis",
            version=None,
            origin="https://github.com/org/repo/tree/0123456789abcdef/apis",
            local_src_path=None,
            license=[],
            copyright=[],
        ),
        # An ADD override row must not mask failed source collection.
        Metadata(
            name="manual-dep",
            version="1.0.0",
            origin="https://example.com/manual-dep",
            local_src_path=None,
            license=["MIT"],
            copyright=["Manual"],
        ),
    ]
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        "https://api.github.com/repos/org/repo",
    )
    mock_source_code_manager.return_value.has_unresolved_path.return_value = True
    mock_source_code_manager.return_value.has_successful_checkout.return_value = False

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "https://github.com/org/repo/tree/0123456789abcdef/apis",
            "--only-transitive-dependencies",
            "--no-gh-auth",
            *_SKIP_DEPENDENCY_STRATEGIES,
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 1
    mock_csv_reporting_writter.return_value.write.assert_not_called()


@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_generate_sbom_succeeds_when_checkout_succeeded_without_row_local_path(
    mock_three_phase_collector: Mock,
    mock_csv_reporting_writter: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
) -> None:
    root_only_seed = Metadata(
        name="github.com/org/repo/tree/main/apis",
        version="1.0.0",
        origin="https://github.com/org/repo/tree/main/apis",
        local_src_path=None,
        license=["Apache-2.0"],
        copyright=["Org"],
    )
    mock_three_phase_collector.return_value.collect_metadata.return_value = [
        root_only_seed
    ]
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        "https://api.github.com/repos/org/repo",
    )
    # Even if an earlier or later scope lookup failed, a successful checkout
    # for the target preserves the valid scan result.
    mock_source_code_manager.return_value.has_unresolved_path.return_value = True
    mock_source_code_manager.return_value.has_successful_checkout.return_value = True
    mock_csv_reporting_writter.return_value.write.return_value = "csv-output"

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "https://github.com/org/repo/tree/main/apis",
            "--only-root-project",
            "--no-gh-auth",
            *_SKIP_DEPENDENCY_STRATEGIES,
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 0, result.output
    mock_csv_reporting_writter.return_value.write.assert_called_once_with(
        [root_only_seed]
    )


@patch("dd_license_attribution.config.json_config_parser.open_file")
@patch("dd_license_attribution.config.json_config_parser.decode_json")
@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_generate_sbom_metadata_only_replace_override_does_not_mask_failed_dependency_scan(
    mock_three_phase_collector: Mock,
    mock_csv_reporting_writter: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
    mock_decoder: Mock,
    mock_open_file: Mock,
) -> None:
    override_file = "overrides.json"
    mock_open_file.return_value = "overrides document"
    mock_decoder.return_value = [
        {
            "override_type": "replace",
            "target": {"origin": "https://github.com/org/repo/tree/missing-ref/apis"},
            "replacement": {
                "name": "github.com/org/repo/tree/missing-ref/apis",
                "origin": "https://github.com/org/repo/tree/missing-ref/apis",
                "license": ["Apache-2.0"],
                "copyright": ["Org"],
            },
        }
    ]

    def _collect(package: str) -> list[Metadata]:
        override_strategy = mock_three_phase_collector.call_args.kwargs[
            "override_strategy"
        ]
        # Mark the override rule as used (as OverrideCollectionStrategy would).
        override_strategy.unused_rules = []
        return [
            Metadata(
                name="github.com/org/repo/tree/missing-ref/apis",
                version=None,
                origin="https://github.com/org/repo/tree/missing-ref/apis",
                local_src_path=None,
                license=["Apache-2.0"],
                copyright=["Org"],
            )
        ]

    mock_three_phase_collector.return_value.collect_metadata.side_effect = _collect
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        "https://api.github.com/repos/org/repo",
    )
    mock_source_code_manager.return_value.has_unresolved_path.return_value = True
    mock_source_code_manager.return_value.has_successful_checkout.return_value = False
    mock_csv_reporting_writter.return_value.write.return_value = "csv-output"

    # Under --only-transitive-dependencies, a metadata-only REPLACE override must
    # not bypass the checkout check and emit a header-only CSV.
    transitive_result = runner.invoke(
        app,
        [
            "generate-sbom",
            "https://github.com/org/repo/tree/missing-ref/apis",
            "--only-transitive-dependencies",
            "--override-spec",
            str(override_file),
            "--no-gh-auth",
            *_SKIP_DEPENDENCY_STRATEGIES,
        ],
        env={"GITHUB_TOKEN": ""},
    )
    assert transitive_result.exit_code == 1
    mock_csv_reporting_writter.return_value.write.assert_not_called()

    # Under --only-root-project, a metadata-only REPLACE override satisfies the scan.
    root_only_result = runner.invoke(
        app,
        [
            "generate-sbom",
            "https://github.com/org/repo/tree/missing-ref/apis",
            "--only-root-project",
            "--override-spec",
            str(override_file),
            "--no-gh-auth",
            *_SKIP_DEPENDENCY_STRATEGIES,
        ],
        env={"GITHUB_TOKEN": ""},
    )
    assert root_only_result.exit_code == 0, root_only_result.output
    mock_csv_reporting_writter.return_value.write.assert_called_once()
    assert mock_open_file.call_args_list == [call("overrides.json")] * 2
    mock_open_file.assert_has_calls([call("overrides.json")] * 2)
    assert mock_decoder.call_args_list == [call("overrides document")] * 2
    mock_decoder.assert_has_calls([call("overrides document")] * 2)


@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_generate_sbom_validates_scoped_url_when_no_collector_attempted_lookup(
    mock_three_phase_collector: Mock,
    mock_csv_reporting_writter: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
) -> None:
    mock_three_phase_collector.return_value.collect_metadata.return_value = [
        Metadata(
            name="github.com/org/repo/tree/nonexistent/apis",
            version=None,
            origin="https://github.com/org/repo/tree/nonexistent/apis",
            local_src_path=None,
            license=["Apache-2.0"],
            copyright=["Org"],
        )
    ]
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        "https://api.github.com/repos/org/repo",
    )
    # Neither checkout nor path lookup ran during collection.
    mock_source_code_manager.return_value.has_successful_checkout.return_value = False
    mock_source_code_manager.return_value.has_unresolved_path.return_value = False
    mock_source_code_manager.return_value.has_resolved_path.return_value = False
    mock_source_code_manager.return_value.get_subdirectory_path.return_value = None

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            "https://github.com/org/repo/tree/nonexistent/apis",
            "--no-gh-auth",
            *_SKIP_DEPENDENCY_STRATEGIES,
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 1
    mock_source_code_manager.return_value.get_subdirectory_path.assert_called_once_with(
        "https://github.com/org/repo/tree/nonexistent/apis"
    )
    mock_csv_reporting_writter.return_value.write.assert_not_called()


@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_generate_sbom_verifies_provisional_sha_via_get_code_when_no_checkout_ran(
    mock_three_phase_collector: Mock,
    mock_csv_reporting_writter: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
) -> None:
    sha = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"
    url = f"https://github.com/org/repo/tree/{sha}/apis"
    mock_three_phase_collector.return_value.collect_metadata.return_value = [
        Metadata(
            name=f"github.com/org/repo/tree/{sha}/apis",
            version=None,
            origin=url,
            local_src_path=None,
            license=["Apache-2.0"],
            copyright=["Org"],
        )
    ]
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        "https://api.github.com/repos/org/repo",
    )
    mock_source_code_manager.return_value.has_successful_checkout.return_value = False
    mock_source_code_manager.return_value.has_unresolved_path.return_value = False
    # Format-only SHA stays unverified after get_subdirectory_path; get_code fails.
    mock_source_code_manager.return_value.has_resolved_path.return_value = False
    mock_source_code_manager.return_value.get_subdirectory_path.return_value = "/apis"
    mock_source_code_manager.return_value.get_code.return_value = None

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            url,
            "--no-gh-auth",
            *_SKIP_DEPENDENCY_STRATEGIES,
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 1
    mock_source_code_manager.return_value.get_subdirectory_path.assert_called_once_with(
        url
    )
    mock_source_code_manager.return_value.get_code.assert_called_once_with(url)
    mock_csv_reporting_writter.return_value.write.assert_not_called()


@patch("dd_license_attribution.cli.generate_sbom_command.GitHubClient")
@patch("dd_license_attribution.cli.generate_sbom_command.SourceCodeManager")
@patch("dd_license_attribution.cli.generate_sbom_command.PythonEnvManager")
@patch("dd_license_attribution.cli.generate_sbom_command.CSVReportingWritter")
@patch("dd_license_attribution.cli.generate_sbom_command.ThreePhaseMetadataCollector")
def test_generate_sbom_verifies_nonempty_subdirectory_via_get_code_when_no_checkout_ran(
    mock_three_phase_collector: Mock,
    mock_csv_reporting_writter: Mock,
    mock_python_env_manager: Mock,
    mock_source_code_manager: Mock,
    mock_github: Mock,
) -> None:
    url = "https://github.com/org/repo/tree/main/missing"
    mock_three_phase_collector.return_value.collect_metadata.return_value = [
        Metadata(
            name="github.com/org/repo/tree/main/missing",
            version=None,
            origin=url,
            local_src_path=None,
            license=["Apache-2.0"],
            copyright=["Org"],
        )
    ]
    mock_source_code_manager.return_value.get_canonical_urls.return_value = (
        "https://github.com/org/repo",
        "https://api.github.com/repos/org/repo",
    )
    mock_source_code_manager.return_value.has_successful_checkout.return_value = False
    mock_source_code_manager.return_value.has_unresolved_path.return_value = False
    # ls-remote confirmed `main`, so has_resolved_path is True, but the
    # subdirectory itself was never checked out and does not exist.
    mock_source_code_manager.return_value.has_resolved_path.return_value = True
    mock_source_code_manager.return_value.get_subdirectory_path.return_value = (
        "/missing"
    )
    mock_source_code_manager.return_value.get_code.return_value = None

    result = runner.invoke(
        app,
        [
            "generate-sbom",
            url,
            "--no-gh-auth",
            *_SKIP_DEPENDENCY_STRATEGIES,
        ],
        env={"GITHUB_TOKEN": ""},
    )

    assert result.exit_code == 1
    mock_source_code_manager.return_value.get_code.assert_called_once_with(url)
    mock_csv_reporting_writter.return_value.write.assert_not_called()


def test_flag_hint_renders_single_opt_quoted() -> None:
    param = Mock(spec=typer.CallbackParam)
    param.opts = ["--cache-dir"]

    hint = _flag_hint(param)

    assert hint == "'--cache-dir'"


def test_flag_hint_renders_multiple_opts_space_slash_joined() -> None:
    param = Mock(spec=typer.CallbackParam)
    param.opts = ["--dir", "--directory"]

    hint = _flag_hint(param)

    assert hint == "'--dir' / '--directory'"
