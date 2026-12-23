# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2026-present Datadog, Inc.

import contextlib
import inspect
from collections.abc import Iterator
from unittest.mock import ANY, MagicMock, call, patch

import pytest
from typer.testing import CliRunner

from dd_license_attribution.adaptors.json import JSONDecodeError
from dd_license_attribution.artifact_management.source_code_manager import MirrorSpec
from dd_license_attribution.cli.generate_sbom_command import generate_sbom
from dd_license_attribution.cli.main_cli import app
from dd_license_attribution.config.tool_config import resolve_tool_config
from dd_license_attribution.metadata_collector.metadata import Metadata
from dd_license_attribution.metadata_collector.strategies.override_strategy import (
    OverrideCollectionStrategy,
)

MODULE = "dd_license_attribution.cli.generate_sbom_command"
TARGET = "https://github.com/org/repo"
RUNNER = CliRunner()
SETTINGS = {
    "schema_version": 1,
    "preset_license_file_locations": ["CUSTOM-LICENSE"],
    "preset_copyright_file_locations": ["CUSTOM-AUTHORS"],
    "preset_cautionary_licenses": ["BUSL"],
    "recognized_licenses": ["BUSL-1.1"],
    "preset_company_suffixes": ["CORP"],
}
RESOLVERS = {
    "go": "GoPackageResolver",
    "npm": "NpmPackageResolver",
    "pypi": "PypiPackageResolver",
    "python": "PypiPackageResolver",
    "rust": "RustPackageResolver",
}


@contextlib.contextmanager
def settings_document(data: object) -> Iterator[MagicMock]:
    with (
        patch(
            "dd_license_attribution.config.tool_config.open_file",
            return_value="settings document",
        ) as read,
        patch(
            "dd_license_attribution.config.tool_config.decode_json", return_value=data
        ) as decoder,
    ):
        try:
            yield read
        finally:
            if read.called:
                read.assert_called_once_with("settings.json")
                decoder.assert_called_once_with(
                    "settings document", object_pairs_hook=ANY, parse_constant=ANY
                )
            else:
                read.assert_not_called()
                decoder.assert_not_called()


@contextlib.contextmanager
def legacy_documents(mirrors: object, overrides: object) -> Iterator[MagicMock]:
    with (
        patch(
            "dd_license_attribution.config.json_config_parser.open_file",
            side_effect=["mirrors document", "overrides document"],
        ) as read,
        patch(
            "dd_license_attribution.config.json_config_parser.decode_json",
            side_effect=[mirrors, overrides],
        ) as decoder,
    ):
        try:
            yield read
        finally:
            assert read.call_args_list == [call("mirrors.json"), call("overrides.json")]
            read.assert_has_calls([call("mirrors.json"), call("overrides.json")])
            assert decoder.call_args_list == [
                call("mirrors document"),
                call("overrides document"),
            ]
            decoder.assert_has_calls(
                [call("mirrors document"), call("overrides document")]
            )


@contextlib.contextmanager
def cli_dependencies(ecosystem: str | None) -> Iterator[dict[str, MagicMock]]:
    names = [
        "GitHubClient",
        "SourceCodeManager",
        "PythonEnvManager",
        "ThreePhaseMetadataCollector",
        "ensure_rust_license_tool_installed",
        "tempfile.TemporaryDirectory",
        *dict.fromkeys(RESOLVERS.values()),
    ]
    with contextlib.ExitStack() as stack:
        mocks = {name: stack.enter_context(patch(f"{MODULE}.{name}")) for name in names}
        mocks["tempfile.TemporaryDirectory"].return_value.__enter__.return_value = (
            "/cache"
        )
        source = mocks["SourceCodeManager"].return_value
        source.get_canonical_urls.return_value = (TARGET, None)
        for resolver in RESOLVERS.values():
            mocks[resolver].return_value.resolve_package.return_value = "/package"
        mocks[
            "ThreePhaseMetadataCollector"
        ].return_value.collect_metadata.return_value = [
            Metadata(
                "dependency",
                "1",
                "https://example.com/dep",
                None,
                ["BUSL-1.1"],
                ["Example, CORP"],
            )
        ]
        yield mocks
        mocks["GitHubClient"].assert_called_once_with()
        mocks["SourceCodeManager"].assert_called_once_with(
            "/cache", mocks["GitHubClient"].return_value, 86400, ANY
        )
        mocks["ThreePhaseMetadataCollector"].assert_called_once_with(
            pre_finders=ANY, finders=ANY, enrichers=ANY, override_strategy=ANY
        )
        mocks[
            "ThreePhaseMetadataCollector"
        ].return_value.collect_metadata.assert_called_once_with(TARGET)
        if ecosystem is None:
            assert source.get_canonical_urls.call_args_list == [call(TARGET)] * 3
            source.get_canonical_urls.assert_has_calls([call(TARGET)] * 3)
        else:
            source.get_canonical_urls.assert_not_called()
        if ecosystem in (None, "python", "pypi"):
            mocks["PythonEnvManager"].assert_called_once_with("/cache", 86400)
        else:
            mocks["PythonEnvManager"].assert_not_called()
        if ecosystem == "rust":
            mocks["ensure_rust_license_tool_installed"].assert_called_once_with()
        else:
            mocks["ensure_rust_license_tool_installed"].assert_not_called()
        for name in dict.fromkeys(RESOLVERS.values()):
            if ecosystem and name == RESOLVERS[ecosystem]:
                args = ("/cache", source) if ecosystem == "rust" else ("/cache",)
                mocks[name].assert_called_once_with(*args)
                mocks[name].return_value.resolve_package.assert_called_once_with(TARGET)
            else:
                mocks[name].assert_not_called()
        temp = mocks["tempfile.TemporaryDirectory"]
        if ecosystem is None:
            temp.assert_called_once_with()
            temp.return_value.__enter__.assert_called_once_with(temp.return_value)
            temp.return_value.__exit__.assert_called_once_with(
                temp.return_value, None, None, None
            )
        else:
            assert temp.call_args_list == [call(), call()]
            temp.assert_has_calls([call(), call()], any_order=True)
            temp.return_value.__enter__.assert_has_calls(
                [call(temp.return_value), call(temp.return_value)]
            )
            temp.return_value.__exit__.assert_has_calls(
                [
                    call(temp.return_value, None, None, None),
                    call(temp.return_value, None, None, None),
                ]
            )


def arguments(ecosystem: str | None, command: str = "generate-sbom") -> list[str]:
    args = [command, TARGET, "--no-gh-auth"]
    if ecosystem:
        args += ["--ecosystem", ecosystem]
    else:
        args += ["--no-rust-strategy"]
    return args


@pytest.mark.parametrize("ecosystem", [None, "go", "npm", "pypi", "python", "rust"])
@pytest.mark.parametrize("command", ["generate-sbom", "generate-sbom-csv"])
def test_all_branches_receive_per_invocation_settings(
    ecosystem: str | None, command: str, caplog: pytest.LogCaptureFixture
) -> None:
    with (
        cli_dependencies(ecosystem) as mocks,
        settings_document(SETTINGS) as read,
    ):
        result = RUNNER.invoke(
            app,
            arguments(ecosystem, command) + ["--config", "settings.json"],
            env={"GITHUB_TOKEN": ""},
        )
        assert result.exit_code == 0, result.output
        read.assert_called_once_with("settings.json")
        kwargs = mocks["ThreePhaseMetadataCollector"].call_args.kwargs
        strategies = kwargs["pre_finders"] + kwargs["finders"] + kwargs["enrichers"]
        scan = next(
            item
            for item in strategies
            if type(item).__name__ == "ScanCodeToolkitMetadataCollectionStrategy"
        )
        assert scan.license_source_files == ["custom-license"]
        assert scan.copyright_source_files == ["custom-authors"]
        suffix_consumers = [
            item
            for item in strategies
            if type(item).__name__
            in (
                "PypiMetadataCollectionStrategy",
                "GitHubSbomMetadataCollectionStrategy",
            )
        ]
        assert len(suffix_consumers) == (
            2 if ecosystem is None else 1 if ecosystem in ("pypi", "python") else 0
        )
        for consumer in suffix_consumers:
            assert consumer.splitter.custom_split("Example, CORP, Person") == [
                "Example, CORP",
                "Person",
            ]
        assert result.stdout.startswith('"component","origin","license","copyright"')
        assert "dependency" in result.stdout
        assert "cautionary licenses" in caplog.text
        assert "not a properly written SPDX" not in caplog.text


@pytest.mark.parametrize("deep", [False, True])
@pytest.mark.parametrize("output_format", ["csv", "markdown", "spdx"])
def test_clear_flags_and_deep_scanning_keep_empty_distinct_from_unfiltered(
    deep: bool, output_format: str
) -> None:
    args = arguments(None) + [
        "--config",
        "settings.json",
        "--clear-cautionary-licenses",
        "--clear-recognized-licenses",
        "--clear-company-suffixes",
        "--format",
        output_format,
    ]
    if deep:
        args += ["--deep-scanning"]
    else:
        args += ["--clear-license-file-locations", "--clear-copyright-file-locations"]
    with (
        cli_dependencies(None) as mocks,
        settings_document(SETTINGS) as read,
    ):
        result = RUNNER.invoke(app, args, env={"GITHUB_TOKEN": ""})
        assert result.exit_code == 0, result.output
        read.assert_called_once_with("settings.json")
        kwargs = mocks["ThreePhaseMetadataCollector"].call_args.kwargs
        scan = next(
            item
            for item in kwargs["enrichers"]
            if type(item).__name__ == "ScanCodeToolkitMetadataCollectionStrategy"
        )
        assert scan.license_source_files == (None if deep else [])
        assert scan.copyright_source_files == (None if deep else [])
        for consumer in kwargs["pre_finders"] + kwargs["finders"]:
            if hasattr(consumer, "splitter"):
                assert consumer.splitter.custom_split("Example, CORP") == [
                    "Example",
                    "CORP",
                ]


@pytest.mark.parametrize(
    "flags",
    [
        ["--license-file-location", "L", "--clear-license-file-locations"],
        ["--copyright-file-location", "C", "--clear-copyright-file-locations"],
        ["--cautionary-license", "GPL", "--clear-cautionary-licenses"],
        ["--recognized-license", "MIT", "--clear-recognized-licenses"],
        ["--company-suffix", "corp", "--clear-company-suffixes"],
        ["--recognized-license", "MIT OR Apache-2.0"],
        ["--company-suffix", " "],
        *[
            ["--deep-scanning", flag, *values]
            for flag, values in [
                ("--license-file-location", ["L"]),
                ("--copyright-file-location", ["C"]),
                ("--clear-license-file-locations", []),
                ("--clear-copyright-file-locations", []),
            ]
        ],
    ],
)
@pytest.mark.parametrize("command", ["generate-sbom", "generate-sbom-csv"])
def test_invalid_flags_fail_before_any_collection_or_resolution(
    flags: list[str], command: str
) -> None:
    names = [
        "GitHubClient",
        "SourceCodeManager",
        "PythonEnvManager",
        "ThreePhaseMetadataCollector",
        "ensure_rust_license_tool_installed",
        "tempfile.TemporaryDirectory",
        "ReportGenerator",
        *dict.fromkeys(RESOLVERS.values()),
    ]
    with contextlib.ExitStack() as stack:
        mocks = [stack.enter_context(patch(f"{MODULE}.{name}")) for name in names]
        result = RUNNER.invoke(
            app,
            [command, TARGET, "--no-gh-auth", "--no-scancode-strategy", *flags],
            env={"GITHUB_TOKEN": ""},
        )
        assert result.exit_code != 0
        assert result.stdout == ""
        assert "Invalid value" in result.stderr
        for mock in mocks:
            mock.assert_not_called()


@pytest.mark.parametrize(
    "file_kind,data",
    [
        ("config", {"schema_version": True}),
        ("config", {"schema_version": 1, "recognized_licenses": ["bad"]}),
        ("use-mirrors", JSONDecodeError("invalid document", "bad", 0)),
        ("override-spec", JSONDecodeError("invalid document", "bad", 0)),
        (
            "override-spec",
            [{"override_type": "remove", "target": {"bad-field": "dependency"}}],
        ),
        ("config", {"schema_version": 1, "preset_license_file_locations": [" "]}),
    ],
)
def test_all_input_files_are_preloaded_before_side_effects(
    file_kind: str, data: object
) -> None:
    names = [
        "GitHubClient",
        "SourceCodeManager",
        "PythonEnvManager",
        "ThreePhaseMetadataCollector",
        "ensure_rust_license_tool_installed",
        "tempfile.TemporaryDirectory",
        "ReportGenerator",
        *dict.fromkeys(RESOLVERS.values()),
    ]
    loader_module = (
        "dd_license_attribution.config.tool_config"
        if file_kind == "config"
        else "dd_license_attribution.config.json_config_parser"
    )
    with contextlib.ExitStack() as stack:
        mocks = [stack.enter_context(patch(f"{MODULE}.{name}")) for name in names]
        read = stack.enter_context(
            patch(f"{loader_module}.open_file", return_value="document")
        )
        decoder = stack.enter_context(
            patch(
                f"{loader_module}.decode_json",
                return_value=data,
                side_effect=data if isinstance(data, JSONDecodeError) else None,
            )
        )
        result = RUNNER.invoke(
            app,
            [
                "generate-sbom",
                TARGET,
                "--no-gh-auth",
                "--deep-scanning",
                f"--{file_kind}",
                "bad.json",
                "--recognized-license",
                "MIT",
            ],
            env={"GITHUB_TOKEN": ""},
        )
        assert result.exit_code != 0
        assert result.stdout == ""
        assert "bad.json" in result.stderr
        read.assert_called_once_with("bad.json")
        if file_kind == "config":
            decoder.assert_called_once_with(
                "document", object_pairs_hook=ANY, parse_constant=ANY
            )
        else:
            decoder.assert_called_once_with("document")
        for mock in mocks:
            mock.assert_not_called()


def test_three_files_and_flags_keep_separate_responsibilities() -> None:
    mirrors = [{"original_url": TARGET, "mirror_url": "https://github.com/mirror/repo"}]
    overrides = [
        {
            "override_type": "replace",
            "target": {"component": "dependency"},
            "replacement": {"license": ["MIT"]},
        }
    ]
    # Use the existing accepted override format, without imposing schema_version.
    with (
        cli_dependencies(None) as mocks,
        settings_document(SETTINGS) as config_read,
        legacy_documents(mirrors, overrides) as legacy_read,
    ):
        result = RUNNER.invoke(
            app,
            arguments(None)
            + [
                "--config",
                "settings.json",
                "--use-mirrors",
                "mirrors.json",
                "--override-spec",
                "overrides.json",
                "--cautionary-license",
                "GPL",
                "--cautionary-license",
                "AGPL",
            ],
            env={"GITHUB_TOKEN": ""},
        )
        assert result.exit_code == 0, result.output
        config_read.assert_called_once_with("settings.json")
        assert legacy_read.call_args_list == [
            call("mirrors.json"),
            call("overrides.json"),
        ]
        legacy_read.assert_has_calls([call("mirrors.json"), call("overrides.json")])
        assert mocks["SourceCodeManager"].call_args.args[3] == [
            MirrorSpec(
                original_url=TARGET,
                mirror_url=mirrors[0]["mirror_url"],
                ref_mapping=None,
            )
        ]
        strategy = mocks["ThreePhaseMetadataCollector"].call_args.kwargs[
            "override_strategy"
        ]
        assert isinstance(strategy, OverrideCollectionStrategy)
        assert len(strategy.override_rules) == 1


def test_sequential_cli_runs_keep_defaults_isolated() -> None:
    selected = []
    for flags in (
        [
            "--license-file-location",
            "CUSTOM",
            "--license-file-location",
            "OTHER",
            "--company-suffix",
            "CORP",
        ],
        [],
    ):
        with cli_dependencies(None) as mocks:
            result = RUNNER.invoke(
                app, arguments(None) + flags, env={"GITHUB_TOKEN": ""}
            )
            assert result.exit_code == 0, result.output
            scan = next(
                item
                for item in mocks["ThreePhaseMetadataCollector"].call_args.kwargs[
                    "enrichers"
                ]
                if type(item).__name__ == "ScanCodeToolkitMetadataCollectionStrategy"
            )
            selected.append(scan.license_source_files)
    assert selected[0] == ["custom", "other"]
    assert selected[1] == [
        item.lower() for item in resolve_tool_config().preset_license_file_locations
    ]


def test_three_files_with_real_collector_check_overridden_metadata(
    caplog: pytest.LogCaptureFixture,
) -> None:
    mirrors = [{"original_url": TARGET, "mirror_url": "https://github.com/mirror/repo"}]
    overrides = [
        {
            "override_type": "replace",
            "target": {"component": "github.com/org/repo"},
            "replacement": {
                "name": "github.com/org/repo",
                "origin": TARGET,
                "license": ["BUSL-1.1"],
                "copyright": ["Example Authors"],
            },
        }
    ]
    with (
        patch(f"{MODULE}.GitHubClient") as github,
        patch(f"{MODULE}.SourceCodeManager") as source,
        patch(f"{MODULE}.PythonEnvManager") as environment,
        patch(
            f"{MODULE}.tempfile.TemporaryDirectory",
            return_value=contextlib.nullcontext("/cache"),
        ) as temp,
        settings_document(SETTINGS) as config_read,
        legacy_documents(mirrors, overrides) as legacy_read,
    ):
        result = RUNNER.invoke(
            app,
            [
                "generate-sbom",
                TARGET,
                "--no-gh-auth",
                "--config",
                "settings.json",
                "--use-mirrors",
                "mirrors.json",
                "--override-spec",
                "overrides.json",
                "--debug",
                '{"enabled_strategies":["CleanupCopyrightMetadataStrategy"]}',
            ],
            env={"GITHUB_TOKEN": ""},
        )
    assert result.exit_code == 0, result.output
    assert "BUSL-1.1" in result.stdout
    assert "Example Authors" in result.stdout
    assert "cautionary licenses" in caplog.text
    assert "not a properly written SPDX" not in caplog.text
    github.assert_called_once_with()
    source.assert_called_once_with(
        "/cache",
        github.return_value,
        86400,
        [
            MirrorSpec(
                original_url=TARGET,
                mirror_url=mirrors[0]["mirror_url"],
                ref_mapping=None,
            )
        ],
    )
    environment.assert_called_once_with("/cache", 86400)
    temp.assert_called_once_with()
    config_read.assert_called_once_with("settings.json")
    assert legacy_read.call_args_list == [call("mirrors.json"), call("overrides.json")]
    legacy_read.assert_has_calls([call("mirrors.json"), call("overrides.json")])


@pytest.mark.parametrize("with_file", [False, True])
def test_value_flags_replace_every_field_without_extending(
    with_file: bool,
    caplog: pytest.LogCaptureFixture,
) -> None:
    args = arguments(None) + [
        "--license-file-location",
        "CLI-LICENSE",
        "--copyright-file-location",
        "CLI-AUTHORS",
        "--cautionary-license",
        "GPL",
        "--cautionary-license",
        "AGPL",
        "--recognized-license",
        "mit",
        "--recognized-license",
        "Apache-2.0",
        "--company-suffix",
        "WORKS",
    ]
    if with_file:
        args += ["--config", "settings.json"]
    with (
        cli_dependencies(None) as mocks,
        settings_document(SETTINGS) as read,
    ):
        result = RUNNER.invoke(app, args, env={"GITHUB_TOKEN": ""})
        assert result.exit_code == 0, result.output
        if with_file:
            read.assert_called_once_with("settings.json")
        else:
            read.assert_not_called()
        kwargs = mocks["ThreePhaseMetadataCollector"].call_args.kwargs
        scan = next(
            item
            for item in kwargs["enrichers"]
            if type(item).__name__ == "ScanCodeToolkitMetadataCollectionStrategy"
        )
        assert scan.license_source_files == ["cli-license"]
        assert scan.copyright_source_files == ["cli-authors"]
        for consumer in kwargs["pre_finders"] + kwargs["finders"]:
            if hasattr(consumer, "splitter"):
                assert consumer.splitter.custom_split("Example, WORKS, CORP") == [
                    "Example, WORKS",
                    "CORP",
                ]
        assert "configured recognized-license policy" in caplog.text
        assert "cautionary licenses" not in caplog.text


def test_version_only_file_matches_no_options_report_and_diagnostics(
    caplog: pytest.LogCaptureFixture,
) -> None:
    reports = []
    diagnostics = []
    for use_file in (False, True):
        with (
            cli_dependencies(None),
            settings_document({"schema_version": 1}) as read,
        ):
            caplog.clear()
            result = RUNNER.invoke(
                app,
                arguments(None) + (["--config", "settings.json"] if use_file else []),
                env={"GITHUB_TOKEN": ""},
            )
            assert result.exit_code == 0, result.output
            reports.append(result.stdout)
            diagnostics.append(list(caplog.messages))
            if use_file:
                read.assert_called_once_with("settings.json")
            else:
                read.assert_not_called()
    assert reports[0] == reports[1]
    assert diagnostics[0] == diagnostics[1]


def test_existing_python_caller_positional_parameters_are_unchanged() -> None:
    parameters = list(inspect.signature(generate_sbom).parameters)
    assert parameters[
        parameters.index("yarn_subdirs") + 1 : parameters.index("config")
    ] == ["output_formats", "output_dir"]
