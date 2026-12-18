# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2026-present Datadog, Inc.

"""Contracts for the decoder features used by configuration loaders."""

import json
import math

import pytest

from dd_license_attribution.adaptors.json import JSONDecodeError, decode_json


def test_decode_json_returns_configuration_objects() -> None:
    assert decode_json('[{"schema_version":1,"values":["MIT",true,null]}]') == [
        {"schema_version": 1, "values": ["MIT", True, None]}
    ]


def test_decode_json_without_hooks_retains_legacy_defaults() -> None:
    result = decode_json('{"key":"first","key":"last","constant":NaN}')
    assert result["key"] == "last"
    assert math.isnan(result["constant"])


def test_decode_json_invokes_hooks_and_uses_their_results() -> None:
    objects: list[list[tuple[str, object]]] = []
    constants: list[str] = []

    def pairs_hook(pairs: list[tuple[str, object]]) -> object:
        objects.append(pairs)
        return ("object", pairs)

    def constant_hook(value: str) -> object:
        constants.append(value)
        return ("constant", value)

    result = decode_json(
        '{"nested":{"key":1,"key":2},"constants":[NaN,Infinity,-Infinity]}',
        object_pairs_hook=pairs_hook,
        parse_constant=constant_hook,
    )
    nested = [("key", 1), ("key", 2)]
    outer = [
        ("nested", ("object", nested)),
        ("constants", [("constant", value) for value in constants]),
    ]
    assert constants == ["NaN", "Infinity", "-Infinity"]
    assert objects == [nested, outer]
    assert result == ("object", outer)


def test_decode_json_exposes_original_decoding_exception() -> None:
    assert JSONDecodeError is json.JSONDecodeError
    with pytest.raises(JSONDecodeError) as error:
        decode_json("{")
    assert type(error.value) is json.JSONDecodeError
    assert error.value.doc == "{"
    assert error.value.pos == 1


@pytest.mark.parametrize("hook", ["pairs", "constant"])
def test_decode_json_propagates_hook_exceptions(hook: str) -> None:
    cause = ValueError("application policy")

    def pairs_hook(pairs: list[tuple[str, object]]) -> object:
        raise cause

    def constant_hook(value: str) -> object:
        raise cause

    with pytest.raises(ValueError) as error:
        decode_json(
            "{}" if hook == "pairs" else "NaN",
            object_pairs_hook=pairs_hook,
            parse_constant=constant_hook,
        )
    assert error.value is cause
