# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2026-present Datadog, Inc.

import pytest

from dd_license_attribution.config.cli_configs import default_config
from dd_license_attribution.metadata_collector.license_checker import LicenseChecker
from dd_license_attribution.metadata_collector.metadata import Metadata


def package(license_text: str) -> list[Metadata]:
    return [Metadata("example", "1", None, None, [license_text], [])]


def test_default_warning_is_exactly_preserved(caplog: pytest.LogCaptureFixture) -> None:
    checker = LicenseChecker([], default_config.recognized_licenses)
    checker.check_spdx_ids(package("not-spdx"))
    assert caplog.messages == [
        "Package example has a license (not-spdx) that is not a properly written SPDX "
        "expression composed entirely of OSI-approved identifiers. Using a "
        "non-OSI-approved license may be acceptable depending on your project's "
        "requirements. To address this, use 'generate-overrides' for interactive "
        "correction or 'clean-spdx-id' for AI-assisted cleanup."
    ]


@pytest.mark.parametrize(
    "recognized", [frozenset(), default_config.recognized_licenses]
)
def test_custom_warning_uses_policy_not_osi_even_for_default_equivalent_policy(
    recognized: frozenset[str], caplog: pytest.LogCaptureFixture
) -> None:
    checker = LicenseChecker([], recognized, custom_recognized_license_policy=True)
    checker.check_spdx_ids(package("not-spdx"))
    assert len(caplog.messages) == 1
    assert "configured recognized-license policy" in caplog.messages[0]
    assert "OSI-approved" not in caplog.messages[0]


@pytest.mark.parametrize(
    "text,allowed",
    [
        ("BUSL-1.1", True),
        ("busl-1.1", True),
        ("BUSL-1.1 OR MIT", True),
        ("MIT WITH Classpath-exception-2.0", True),
        ("GPL-3.0-only", False),
    ],
)
def test_configured_recognized_membership(
    text: str, allowed: bool, caplog: pytest.LogCaptureFixture
) -> None:
    checker = LicenseChecker(
        [], frozenset({"BUSL-1.1", "MIT"}), custom_recognized_license_policy=True
    )
    checker.check_spdx_ids(package(text))
    assert (not caplog.messages) == allowed


def test_cautionary_collection_is_copied_and_case_insensitive(
    caplog: pytest.LogCaptureFixture,
) -> None:
    cautionary = ["busl"]
    checker = LicenseChecker(cautionary, frozenset())
    cautionary.clear()
    checker.check_cautionary_licenses(package("BUSL-1.1"))
    assert len(caplog.messages) == 1
    assert "cautionary licenses" in caplog.messages[0]
    caplog.clear()
    LicenseChecker([], frozenset()).check_cautionary_licenses(package("BUSL-1.1"))
    assert not caplog.messages
