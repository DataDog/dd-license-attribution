# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2026-present Datadog, Inc.

"""Explicit, per-invocation replacements for the tool's built-in defaults."""

import logging
import re
from dataclasses import dataclass

from license_expression import ExpressionError, LicenseSymbol, get_spdx_licensing

from dd_license_attribution.adaptors.json import decode_json
from dd_license_attribution.adaptors.os import open_file
from dd_license_attribution.config import cli_configs, string_formatting_config

logger = logging.getLogger(__name__)

_SETTING_FLAGS = {
    "preset_license_file_locations": (
        "--license-file-location",
        "--clear-license-file-locations",
    ),
    "preset_copyright_file_locations": (
        "--copyright-file-location",
        "--clear-copyright-file-locations",
    ),
    "preset_cautionary_licenses": (
        "--cautionary-license",
        "--clear-cautionary-licenses",
    ),
    "recognized_licenses": ("--recognized-license", "--clear-recognized-licenses"),
    "preset_company_suffixes": ("--company-suffix", "--clear-company-suffixes"),
}
_spdx_licensing = get_spdx_licensing()


@dataclass(frozen=True)
class ToolConfig:
    """Immutable settings; consumers receive their own list copies."""

    preset_license_file_locations: tuple[str, ...]
    preset_copyright_file_locations: tuple[str, ...]
    preset_cautionary_licenses: tuple[str, ...]
    recognized_licenses: frozenset[str]
    preset_company_suffixes: tuple[str, ...]
    custom_recognized_license_policy: bool


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key '{key}'")
        result[key] = value
    return result


def _reject_constant(value: str) -> object:
    raise ValueError(f"nonstandard JSON constant '{value}'")


def _validate_entries(value: object, field: str, source: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ValueError(f"{source}: {field} must be an array of nonblank strings")
    result: list[str] = []
    for entry in value:
        if not isinstance(entry, str) or not entry.strip():
            raise ValueError(f"{source}: {field} entries must be nonblank strings")
        if field == "recognized_licenses":
            try:
                parsed = _spdx_licensing.parse(entry, validate=True)
            except ExpressionError:
                parsed = None
            if (
                not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+-]*", entry)
                or not isinstance(parsed, LicenseSymbol)
                or parsed.is_exception
                or parsed.key.lower().startswith("licenseref-")
            ):
                raise ValueError(
                    f"{source}: {field} entry {entry!r} must be an individual supported SPDX license identifier"
                )
            entry = parsed.key
        result.append(entry)
    return tuple(result)


def _load_settings(path: str) -> dict[str, tuple[str, ...]]:
    try:
        data = decode_json(
            open_file(path),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except (OSError, ValueError) as exc:
        raise ValueError(f"--config {path}: {exc}") from exc
    source = f"--config {path}"
    if not isinstance(data, dict):
        raise ValueError(f"{source}: expected a JSON object")
    unknown = data.keys() - (_SETTING_FLAGS.keys() | {"schema_version"})
    if unknown:
        raise ValueError(f"{source}: unknown keys: {', '.join(sorted(unknown))}")
    if "schema_version" not in data:
        raise ValueError(f"{source}: missing schema_version (expected integer 1)")
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ValueError(f"{source}: schema_version must be integer 1")
    return {
        field: _validate_entries(value, field, source)
        for field, value in data.items()
        if field != "schema_version"
    }


def resolve_tool_config(
    config_path: str | None = None,
    *,
    license_file_locations: list[str] | None = None,
    copyright_file_locations: list[str] | None = None,
    cautionary_licenses: list[str] | None = None,
    recognized_licenses: list[str] | None = None,
    company_suffixes: list[str] | None = None,
    clear_license_file_locations: bool = False,
    clear_copyright_file_locations: bool = False,
    clear_cautionary_licenses: bool = False,
    clear_recognized_licenses: bool = False,
    clear_company_suffixes: bool = False,
    deep_scanning: bool = False,
) -> ToolConfig:
    """Validate all selected inputs, then resolve each field CLI > file > default.

    Built-in recognized identifiers are deliberately not revalidated: their
    existing policy remains compatible even across installed parser versions.
    """
    file_settings = _load_settings(config_path) if config_path is not None else {}
    default = cli_configs.default_config
    choices = {
        "preset_license_file_locations": (
            license_file_locations,
            clear_license_file_locations,
            default.preset_license_file_locations,
        ),
        "preset_copyright_file_locations": (
            copyright_file_locations,
            clear_copyright_file_locations,
            default.preset_copyright_file_locations,
        ),
        "preset_cautionary_licenses": (
            cautionary_licenses,
            clear_cautionary_licenses,
            default.preset_cautionary_licenses,
        ),
        "recognized_licenses": (
            recognized_licenses,
            clear_recognized_licenses,
            default.recognized_licenses,
        ),
        "preset_company_suffixes": (
            company_suffixes,
            clear_company_suffixes,
            string_formatting_config.default_config.preset_company_suffixes,
        ),
    }
    resolved: dict[str, tuple[str, ...]] = {}
    for field, (values, clear, defaults) in choices.items():
        flag, clear_flag = _SETTING_FLAGS[field]
        supplied = values is not None
        if supplied and clear:
            raise ValueError(f"{flag} conflicts with {clear_flag}")
        if (
            deep_scanning
            and field
            in ("preset_license_file_locations", "preset_copyright_file_locations")
            and (supplied or clear)
        ):
            raise ValueError(f"{flag}/{clear_flag} conflicts with --deep-scanning")
        if supplied:
            resolved[field] = _validate_entries(values, field, flag)
        elif clear:
            resolved[field] = ()
        else:
            resolved[field] = file_settings.get(field, tuple(defaults))
    return ToolConfig(
        preset_license_file_locations=resolved["preset_license_file_locations"],
        preset_copyright_file_locations=resolved["preset_copyright_file_locations"],
        preset_cautionary_licenses=resolved["preset_cautionary_licenses"],
        recognized_licenses=frozenset(resolved["recognized_licenses"]),
        preset_company_suffixes=resolved["preset_company_suffixes"],
        custom_recognized_license_policy=(
            "recognized_licenses" in file_settings
            or recognized_licenses is not None
            or clear_recognized_licenses
        ),
    )
