# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2026-present Datadog, Inc.

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import FrozenInstanceError
from typing import Any
from unittest.mock import ANY, patch

import pytest

from dd_license_attribution.adaptors.json import JSONDecodeError
from dd_license_attribution.config import cli_configs, string_formatting_config
from dd_license_attribution.config.tool_config import resolve_tool_config

MODULE = "dd_license_attribution.config.tool_config"
FIELDS = [
    (
        "preset_license_file_locations",
        "license_file_locations",
        [" LICENSE ", "license"],
    ),
    (
        "preset_copyright_file_locations",
        "copyright_file_locations",
        ["NOTICE", "AUTHORS"],
    ),
    ("preset_cautionary_licenses", "cautionary_licenses", ["GPL", "custom"]),
    ("recognized_licenses", "recognized_licenses", ["MIT", "BUSL-1.1"]),
    ("preset_company_suffixes", "company_suffixes", ["CORP", "inc."]),
]


@contextmanager
def decoded_settings(
    data: object = None,
    *,
    path: str = "settings.json",
    pairs: list[tuple[str, object]] | None = None,
    constant: str | None = None,
    error: ValueError | None = None,
) -> Iterator[None]:
    """Supply decoded data or decoder hook events, without parsing JSON."""

    def decode(
        text: str,
        *,
        object_pairs_hook: Callable[[list[tuple[str, object]]], object],
        parse_constant: Callable[[str], object],
    ) -> object:
        if error is not None:
            raise error
        if pairs is not None:
            return object_pairs_hook(pairs)
        if constant is not None:
            return parse_constant(constant)
        return data

    with (
        patch(f"{MODULE}.open_file", return_value="settings document") as read,
        patch(f"{MODULE}.decode_json", side_effect=decode) as decoder,
    ):
        try:
            yield
        finally:
            read.assert_called_once_with(path)
            decoder.assert_called_once_with(
                "settings document", object_pairs_hook=ANY, parse_constant=ANY
            )


def test_defaults_are_compatible_and_snapshot_is_immutable() -> None:
    with (
        patch(f"{MODULE}.open_file") as read,
        patch(f"{MODULE}.decode_json") as decoder,
    ):
        config = resolve_tool_config()
    read.assert_not_called()
    decoder.assert_not_called()
    for field, _, _ in FIELDS:
        owner = (
            string_formatting_config
            if field == "preset_company_suffixes"
            else cli_configs
        )
        default = getattr(owner.default_config, field)
        expected = (
            frozenset(default) if field == "recognized_licenses" else tuple(default)
        )
        assert getattr(config, field) == expected
    assert not config.custom_recognized_license_policy
    with pytest.raises(FrozenInstanceError):
        config.preset_company_suffixes = ()  # type: ignore[misc]


@pytest.mark.parametrize("field,option,values", FIELDS)
@pytest.mark.parametrize(
    "mode", ["file", "cli", "both", "file-empty", "clear", "omitted", "cli-empty"]
)
def test_per_field_replacement_and_empty_selection(
    field: str, option: str, values: list[str], mode: str
) -> None:
    data: dict[str, Any] = {"schema_version": 1}
    kwargs: dict[str, Any] = {}
    if mode in ("file", "both", "file-empty", "clear"):
        data[field] = [] if mode == "file-empty" else values
    if mode in ("cli", "both"):
        kwargs[option] = values[:1]
    if mode == "clear":
        kwargs[f"clear_{option}"] = True
    if mode == "cli-empty":
        kwargs[option] = []
    with decoded_settings(data):
        config = resolve_tool_config("settings.json", **kwargs)
    if mode == "omitted":
        expected = getattr(resolve_tool_config(), field)
    else:
        selected = (
            []
            if mode in ("file-empty", "clear", "cli-empty")
            else values[:1] if mode in ("cli", "both") else values
        )
        expected = (
            frozenset(selected) if field == "recognized_licenses" else tuple(selected)
        )
    assert getattr(config, field) == expected
    assert config.custom_recognized_license_policy == (
        field == "recognized_licenses" and mode != "omitted"
    )


@pytest.mark.parametrize("field,option,values", FIELDS)
def test_value_and_clear_conflict(field: str, option: str, values: list[str]) -> None:
    kwargs: dict[str, Any] = {option: values, f"clear_{option}": True}
    with pytest.raises(ValueError, match="conflicts with --clear-"):
        resolve_tool_config(**kwargs)


@pytest.mark.parametrize(
    "data,message",
    [
        ([], "JSON object"),
        (None, "JSON object"),
        ({}, "missing schema_version"),
        ({"schema_version": True}, "integer 1"),
        ({"schema_version": 1.0}, "integer 1"),
        ({"schema_version": 2}, "integer 1"),
        ({"schema_version": None}, "integer 1"),
        ({"schema_version": "1"}, "integer 1"),
        ({"schema_version": 1, "extra": []}, "unknown keys: extra"),
    ],
)
def test_strict_schema_validation(data: object, message: str) -> None:
    with decoded_settings(data, path="bad.json"):
        with pytest.raises(ValueError) as error:
            resolve_tool_config("bad.json", company_suffixes=["cli"])
    assert "--config bad.json" in str(error.value)
    assert message in str(error.value)


@pytest.mark.parametrize("field", ["schema_version", "preset_company_suffixes"])
def test_duplicate_keys_are_rejected_by_application_hook(field: str) -> None:
    with decoded_settings(
        path="bad.json", pairs=[("schema_version", 1), (field, []), (field, [])]
    ):
        with pytest.raises(ValueError) as error:
            resolve_tool_config("bad.json", company_suffixes=["cli"])
    assert "--config bad.json" in str(error.value)
    assert f"duplicate key '{field}'" in str(error.value)


def test_object_hook_preserves_entries_for_schema_validation() -> None:
    with decoded_settings(
        pairs=[("schema_version", 1), ("preset_company_suffixes", ["CORP"])]
    ):
        config = resolve_tool_config("settings.json")
    assert config.preset_company_suffixes == ("CORP",)


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_nonstandard_constants_are_rejected_by_application_hook(constant: str) -> None:
    with decoded_settings(path="bad.json", constant=constant):
        with pytest.raises(ValueError) as error:
            resolve_tool_config("bad.json", company_suffixes=["cli"])
    assert "--config bad.json" in str(error.value)
    assert f"nonstandard JSON constant '{constant}'" in str(error.value)


def test_decode_failure_adds_path_and_preserves_cause() -> None:
    cause = JSONDecodeError("invalid document", "bad", 0)
    with decoded_settings(path="bad.json", error=cause):
        with pytest.raises(ValueError) as error:
            resolve_tool_config("bad.json", company_suffixes=["cli"])
    assert "--config bad.json" in str(error.value)
    assert "invalid document" in str(error.value)
    assert error.value.__cause__ is cause


@pytest.mark.parametrize("field,option,values", FIELDS)
@pytest.mark.parametrize(
    "invalid", [None, "string", 1, True, {}, [None], [False], [7], [""], [" \t\n"]]
)
def test_invalid_file_entries_are_not_shadowed(
    field: str, option: str, values: list[str], invalid: object
) -> None:
    kwargs: dict[str, Any] = {option: values}
    with decoded_settings({"schema_version": 1, field: invalid}, path="bad.json"):
        with pytest.raises(ValueError) as error:
            resolve_tool_config("bad.json", **kwargs)
    assert f"--config bad.json: {field}" in str(error.value)


@pytest.mark.parametrize("field,option,values", FIELDS)
def test_blank_cli_entries_identify_flag(
    field: str, option: str, values: list[str]
) -> None:
    kwargs: dict[str, Any] = {option: [" "]}
    with pytest.raises(ValueError, match="nonblank strings") as error:
        resolve_tool_config(**kwargs)
    assert "--" in str(error.value)
    assert field in str(error.value)


@pytest.mark.parametrize(
    "value",
    [
        "MIT OR Apache-2.0",
        "MIT AND BSD-3-Clause",
        "MIT WITH Classpath-exception-2.0",
        "Classpath-exception-2.0",
        "LicenseRef-test",
        "LicenseRef-scancode-other-permissive",
        "licenseref-scancode-other-permissive",
        "unknown-license",
        "(MIT)",
        " MIT ",
    ],
)
@pytest.mark.parametrize("from_file", [False, True])
def test_recognized_licenses_reject_non_identifiers(
    value: str, from_file: bool
) -> None:
    if from_file:
        with decoded_settings(
            {"schema_version": 1, "recognized_licenses": [value]}, path="bad.json"
        ):
            with pytest.raises(
                ValueError, match="individual supported SPDX license identifier"
            ):
                resolve_tool_config("bad.json", recognized_licenses=["MIT"])
    else:
        with pytest.raises(
            ValueError, match="--recognized-license: recognized_licenses"
        ):
            resolve_tool_config(recognized_licenses=[value])


def test_recognized_identifiers_use_checker_canonical_keys() -> None:
    config = resolve_tool_config(recognized_licenses=["mit", "GPL-2.0+", "BUSL-1.1"])
    assert config.recognized_licenses == frozenset(
        {"MIT", "GPL-2.0-or-later", "BUSL-1.1"}
    )
    assert config.custom_recognized_license_policy


@pytest.mark.parametrize(
    "option", ["license_file_locations", "copyright_file_locations"]
)
@pytest.mark.parametrize("clear", [False, True])
def test_deep_scanning_rejects_explicit_location_flags(
    option: str, clear: bool
) -> None:
    kwargs: dict[str, Any] = (
        {f"clear_{option}": True} if clear else {option: ["LICENSE"]}
    )
    with pytest.raises(ValueError, match="conflicts with --deep-scanning"):
        resolve_tool_config(deep_scanning=True, **kwargs)


def test_deep_scanning_validates_but_accepts_file_locations() -> None:
    with decoded_settings(
        {"schema_version": 1, "preset_license_file_locations": ["FILE"]}
    ):
        config = resolve_tool_config("settings.json", deep_scanning=True)
    assert config.preset_license_file_locations == ("FILE",)


def test_read_failure_identifies_path() -> None:
    with (
        patch(f"{MODULE}.open_file", side_effect=PermissionError("denied")) as read,
        patch(f"{MODULE}.decode_json") as decoder,
    ):
        with pytest.raises(ValueError, match="--config private.json: denied"):
            resolve_tool_config("private.json")
    read.assert_called_once_with("private.json")
    decoder.assert_not_called()


def test_sequential_resolutions_do_not_mutate_defaults_or_inputs() -> None:
    before = resolve_tool_config()
    values = ["CORP"]
    custom = resolve_tool_config(
        company_suffixes=values, clear_recognized_licenses=True
    )
    values.append("CHANGED")
    assert custom.preset_company_suffixes == ("CORP",)
    assert custom.recognized_licenses == frozenset()
    assert resolve_tool_config() == before


def test_explicit_policy_selection_is_recorded_for_default_identifiers() -> None:
    assert "MIT" in cli_configs.default_config.recognized_licenses
    with decoded_settings({"schema_version": 1, "recognized_licenses": ["MIT"]}):
        config = resolve_tool_config("settings.json")
    assert config.recognized_licenses == frozenset({"MIT"})
    assert config.custom_recognized_license_policy
