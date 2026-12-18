# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2026-present Datadog, Inc.

"""Installed SPDX parser behavior used by settings validation and checking."""

import pytest
from license_expression import ExpressionError, LicenseSymbol, get_spdx_licensing


@pytest.mark.parametrize(
    "value,canonical",
    [
        ("MIT", "MIT"),
        ("mit", "MIT"),
        ("apache-2.0", "Apache-2.0"),
        ("GPL-2.0+", "GPL-2.0-or-later"),
        ("BUSL-1.1", "BUSL-1.1"),
    ],
)
def test_supported_license_symbols_have_canonical_checker_keys(
    value: str, canonical: str
) -> None:
    symbol = get_spdx_licensing().parse(value, validate=True)
    assert isinstance(symbol, LicenseSymbol)
    assert symbol.key == canonical
    assert not symbol.is_exception


def test_exception_only_symbol_is_distinguishable_from_license() -> None:
    symbol = get_spdx_licensing().parse("Classpath-exception-2.0", validate=True)
    assert isinstance(symbol, LicenseSymbol)
    assert symbol.is_exception


@pytest.mark.parametrize(
    "value",
    [
        "MIT AND Apache-2.0",
        "MIT OR Apache-2.0",
        "GPL-2.0-only WITH Classpath-exception-2.0",
    ],
)
def test_expressions_are_not_individual_license_symbols(value: str) -> None:
    assert not isinstance(
        get_spdx_licensing().parse(value, validate=True), LicenseSymbol
    )


@pytest.mark.parametrize("value", ["LicenseRef-test", "not-a-supported-license"])
def test_validation_rejects_custom_and_unknown_identifiers(value: str) -> None:
    with pytest.raises(ExpressionError):
        get_spdx_licensing().parse(value, validate=True)
