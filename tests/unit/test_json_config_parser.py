# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2024-present Datadog, Inc.

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from unittest.mock import patch

import pytest

from dd_license_attribution.adaptors.json import JSONDecodeError
from dd_license_attribution.artifact_management.source_code_manager import RefType
from dd_license_attribution.config.json_config_parser import JsonConfigParser
from dd_license_attribution.metadata_collector.strategies.override_strategy import (
    OverrideRule,
    OverrideTargetField,
    OverrideType,
)

MODULE = "dd_license_attribution.config.json_config_parser"


@contextmanager
def decoded_config(
    data: object = None,
    *,
    path: str = "test.json",
    decode_error: ValueError | None = None,
    read_error: OSError | None = None,
) -> Iterator[None]:
    with (
        patch(
            f"{MODULE}.open_file", return_value="document", side_effect=read_error
        ) as read,
        patch(
            f"{MODULE}.decode_json", return_value=data, side_effect=decode_error
        ) as decoder,
    ):
        try:
            yield
        finally:
            read.assert_called_once_with(path)
            if read_error is None:
                decoder.assert_called_once_with("document")
            else:
                decoder.assert_not_called()


class TestJsonConfigParser:
    def test_parse_ref_mapping_valid(self) -> None:
        result = JsonConfigParser.parse_ref_mapping(
            {
                "branch:main": "branch:stephofx_eval-scripts",
                "tag:v1.0": "branch:development",
            }
        )
        assert result == {
            (RefType.BRANCH, "main"): (RefType.BRANCH, "stephofx_eval-scripts"),
            (RefType.TAG, "v1.0"): (RefType.BRANCH, "development"),
        }

    @pytest.mark.parametrize(
        "mapping,message",
        [
            ({"invalid_key": "branch:main"}, "Invalid ref mapping key format"),
            ({"branch:main": "invalid_value"}, "Invalid ref mapping value format"),
            ({"invalid:main": "branch:main"}, "Invalid ref type in key"),
            ({"branch:main": "invalid:release"}, "Invalid ref type in value"),
        ],
    )
    def test_parse_ref_mapping_invalid(
        self, mapping: dict[str, str], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            JsonConfigParser.parse_ref_mapping(mapping)

    def test_parse_ref_mapping_splits_only_first_colon(self) -> None:
        # The parser's public type:name format retains the entire name suffix.
        assert JsonConfigParser.parse_ref_mapping(
            {"branch:topic:one:two": "tag:release:three:four"}
        ) == {(RefType.BRANCH, "topic:one:two"): (RefType.TAG, "release:three:four")}

    @pytest.mark.parametrize("with_mapping", [False, True])
    def test_load_mirror_configs_valid(self, with_mapping: bool) -> None:
        config: dict[str, object] = {
            "original_url": "https://github.com/DataDog/test",
            "mirror_url": "https://github.com/mirror/test",
        }
        if with_mapping:
            config["ref_mapping"] = {"branch:main": "branch:development"}
        with decoded_config([config]):
            mirrors = JsonConfigParser.load_mirror_configs("test.json")
        assert len(mirrors) == 1
        mirror = mirrors[0]
        assert mirror.original_url == "https://github.com/DataDog/test"
        assert mirror.mirror_url == "https://github.com/mirror/test"
        assert mirror.ref_mapping == (
            {(RefType.BRANCH, "main"): (RefType.BRANCH, "development")}
            if with_mapping
            else None
        )

    def test_load_override_configs_valid(self) -> None:
        with decoded_config(
            [
                {
                    "override_type": "add",
                    "target": {"component": "test-component"},
                    "replacement": {
                        "name": "new-component",
                        "origin": "new-origin",
                        "version": "1.0.0",
                        "license": ["MIT"],
                        "copyright": ["Copyright 2024"],
                    },
                }
            ]
        ):
            rules = JsonConfigParser.load_override_configs("test.json")
        assert len(rules) == 1
        rule = rules[0]
        assert isinstance(rule, OverrideRule)
        assert rule.override_type == OverrideType.ADD
        assert rule.target[OverrideTargetField.COMPONENT] == "test-component"
        assert rule.replacement is not None
        assert rule.replacement.name == "new-component"


@pytest.mark.parametrize("kind", ["mirror", "override"])
@pytest.mark.parametrize("failure", ["missing", "json", "permission"])
def test_legacy_boundary_error_is_logged_and_propagated(
    kind: str, failure: str, caplog: pytest.LogCaptureFixture
) -> None:
    loader = (
        JsonConfigParser.load_mirror_configs
        if kind == "mirror"
        else JsonConfigParser.load_override_configs
    )
    cause: OSError | ValueError
    if failure == "missing":
        cause = FileNotFoundError("missing configuration")
    elif failure == "json":
        cause = JSONDecodeError("invalid document", "bad", 0)
    else:
        cause = PermissionError("access denied")
    with decoded_config(
        path="private.json",
        decode_error=cause if isinstance(cause, ValueError) else None,
        read_error=cause if isinstance(cause, OSError) else None,
    ):
        with pytest.raises(type(cause)) as error:
            loader("private.json")
    assert error.value is cause
    records = [
        record for record in caplog.records if record.name == "dd_license_attribution"
    ]
    assert len(records) == 1
    record = records[0]
    assert record.levelno == logging.ERROR
    message = record.getMessage()
    assert kind in message.casefold()
    if failure == "permission":
        assert "access denied" in message
    else:
        assert "private.json" in message
        assert ("not found" if failure == "missing" else "json") in message.casefold()


@pytest.mark.parametrize("kind", ["mirror", "override"])
def test_legacy_domain_error_is_logged_and_propagated(
    kind: str, caplog: pytest.LogCaptureFixture
) -> None:
    if kind == "mirror":
        loader: Callable[[str], object] = JsonConfigParser.load_mirror_configs
        data = [{"original_url": "https://github.com/org/repo"}]
        error_type: type[Exception] = KeyError
        cause_text = "mirror_url"
    else:
        loader = JsonConfigParser.load_override_configs
        data = [{"override_type": "unsupported"}]
        error_type = ValueError
        cause_text = "unsupported"
    with decoded_config(data):
        with pytest.raises(error_type) as error:
            loader("test.json")
    assert cause_text in str(error.value)
    records = [
        record for record in caplog.records if record.name == "dd_license_attribution"
    ]
    assert len(records) == 1
    assert records[0].levelno == logging.ERROR
    message = records[0].getMessage()
    assert kind in message.casefold()
    assert cause_text in message
