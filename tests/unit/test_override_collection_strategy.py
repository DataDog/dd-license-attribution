# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2024-present Datadog, Inc.

import json

import pytest

from dd_license_attribution.metadata_collector.metadata import Metadata
from dd_license_attribution.metadata_collector.strategies.override_strategy import (
    OverrideCollectionStrategy,
    OverrideRule,
    OverrideTargetField,
    OverrideType,
)


def test_override_collection_strategy_json_to_rules() -> None:
    # Test input JSON
    test_json = """[
        {
            "override_type": "add",
            "target": {"origin": "example.com", "component": "test-component"},
            "replacement": {
                "name": "test-replacement",
                "origin": "test-replacement.com",
                "version": "1.0.0",
                "license": ["MIT"],
                "copyright": ["copyright holder"]
            }
        },
        {
            "override_type": "remove",
            "target": {"origin": "test-remove.com"}
        },
        {
            "override_type": "replace",
            "target": {"origin": "test-replace.com"},
            "replacement": {
                "name": "test-replace",
                "origin": "test-replace.com",
                "version": "2.0.0"
            }
        }
    ]"""
    json_obj = json.loads(test_json)

    # Expected output
    expected_rules = [
        OverrideRule(
            override_type=OverrideType.ADD,
            target={
                OverrideTargetField.ORIGIN: "example.com",
                OverrideTargetField.COMPONENT: "test-component",
            },
            replacement=Metadata(
                name="test-replacement",
                origin="test-replacement.com",
                version="1.0.0",
                license=["MIT"],
                copyright=["copyright holder"],
                local_src_path=None,
            ),
        ),
        OverrideRule(
            override_type=OverrideType.REMOVE,
            target={OverrideTargetField.ORIGIN: "test-remove.com"},
            replacement=None,
        ),
        OverrideRule(
            override_type=OverrideType.REPLACE,
            target={OverrideTargetField.ORIGIN: "test-replace.com"},
            replacement=Metadata(
                name="test-replace",
                origin="test-replace.com",
                version="2.0.0",
                license=[],
                copyright=[],
                local_src_path=None,
            ),
        ),
    ]

    # Convert JSON to rules
    rules = OverrideCollectionStrategy.json_to_override_rules(json_obj)

    # Assert the conversion
    assert rules == expected_rules


def test_override_collection_strategy_adds_on_target_match() -> None:
    rules = [
        OverrideRule(
            override_type=OverrideType.ADD,
            target={
                OverrideTargetField.ORIGIN: "example.com",
            },
            replacement=Metadata(
                name="test-addition",
                origin="test-addition.com",
                version="1.0.0",
                license=["MIT"],
                copyright=["copyright holder"],
                local_src_path=None,
            ),
        )
    ]

    strategy = OverrideCollectionStrategy(rules)

    metadata = [
        Metadata(
            name="test-package",
            origin="example.com",
            version="1.0.0",
            local_src_path="/path/to/package",
            license=["MIT"],
            copyright=["copyright holder"],
        )
    ]
    updated_metadata = strategy.augment_metadata(metadata)
    assert len(updated_metadata) == 2
    assert updated_metadata[1].name == "test-addition"
    assert updated_metadata[1].origin == "test-addition.com"
    assert updated_metadata[1].version == "1.0.0"
    assert updated_metadata[1].license == ["MIT"]
    assert updated_metadata[1].copyright == ["copyright holder"]
    assert updated_metadata[1].local_src_path is None
    assert updated_metadata[0] == metadata[0]
    assert len(strategy.unused_targets()) == 0


def test_override_collection_strategy_add_appends_copy_not_rule_object() -> None:
    """Mutating an added row never alters the rule used on later passes."""
    replacement = Metadata(
        name="example.com/LIB",
        origin="https://example.com/LIB",
        version="v1.0.0",
        license=["MIT"],
        copyright=["Curated Corp"],
        local_src_path=None,
    )
    rule = OverrideRule(
        override_type=OverrideType.ADD,
        target={OverrideTargetField.COMPONENT: "github.com/acme/repo"},
        replacement=replacement,
    )
    strategy = OverrideCollectionStrategy([rule])
    seed = Metadata(
        name="github.com/acme/repo",
        origin="https://github.com/acme/repo",
        version=None,
        local_src_path=None,
        license=[],
        copyright=[],
    )

    first_pass = strategy.augment_metadata([seed])
    added = first_pass[1]
    added.name = "example.com/Lib"
    added.license.append("Apache-2.0")
    added.copyright.clear()
    second_pass = strategy.augment_metadata([seed])

    assert added is not replacement
    assert rule.replacement == Metadata(
        name="example.com/LIB",
        origin="https://example.com/LIB",
        version="v1.0.0",
        license=["MIT"],
        copyright=["Curated Corp"],
        local_src_path=None,
    )
    assert second_pass[1] == rule.replacement
    assert second_pass[1] is not replacement


def test_override_collection_strategy_add_without_replacement_raises() -> None:
    """An ADD rule without a replacement fails with an actionable error.

    The error names the rule type and the expected shape, so a malformed
    override spec is diagnosed at the point of use instead of silently
    appending nothing.
    """
    rule = OverrideRule(
        override_type=OverrideType.ADD,
        target={OverrideTargetField.COMPONENT: "github.com/acme/repo"},
        replacement=None,
    )
    strategy = OverrideCollectionStrategy([rule])
    seed = Metadata(
        name="github.com/acme/repo",
        origin="https://github.com/acme/repo",
        version=None,
        local_src_path=None,
        license=[],
        copyright=[],
    )

    with pytest.raises(
        ValueError, match="^Replacement for add should always be a dictionary.$"
    ):
        strategy.augment_metadata([seed])


def test_override_collection_strategy_replaces_on_target_match() -> None:
    expected_replacement = Metadata(
        name="test-replace",
        origin="test-replace.com",
        version="1.0.0",
        license=["MIT"],
        copyright=["copyright holder"],
        local_src_path=None,
    )
    rules = [
        OverrideRule(
            override_type=OverrideType.REPLACE,
            target={
                OverrideTargetField.ORIGIN: "test-replace.com",
            },
            replacement=expected_replacement,
        )
    ]
    strategy = OverrideCollectionStrategy(rules)

    metadata = [
        Metadata(
            name="test-package",
            origin="test-replace.com",
            version="1.0.0",
            local_src_path="/path/to/package",
            license=["MIT"],
            copyright=["copyright holder"],
        )
    ]
    updated_metadata = strategy.augment_metadata(metadata)
    assert updated_metadata == [expected_replacement]
    assert len(strategy.unused_targets()) == 0


def test_override_collection_strategy_removes_on_target_match() -> None:
    rules = [
        OverrideRule(
            override_type=OverrideType.REMOVE,
            target={
                OverrideTargetField.ORIGIN: "example.com",
            },
            replacement=None,
        )
    ]
    strategy = OverrideCollectionStrategy(rules)

    metadata = [
        Metadata(
            name="test-package",
            origin="example.com",
            version="1.0.0",
            local_src_path="/path/to/package",
            license=["MIT"],
            copyright=["copyright holder"],
        )
    ]
    updated_metadata = strategy.augment_metadata(metadata)
    assert len(updated_metadata) == 0
    assert len(strategy.unused_targets()) == 0


def test_override_collection_strategy_does_not_target_match_notifies_failure() -> None:
    rules = [
        OverrideRule(
            override_type=OverrideType.REMOVE,
            target={
                OverrideTargetField.ORIGIN: "example.com",
            },
            replacement=None,
        )
    ]
    strategy = OverrideCollectionStrategy(rules)

    metadata = [
        Metadata(
            name="test-package",
            origin="not-example.com",
            version="1.0.0",
            local_src_path="/path/to/package",
            license=["MIT"],
            copyright=["copyright holder"],
        )
    ]
    updated_metadata = strategy.augment_metadata(metadata)
    assert updated_metadata == metadata
    assert len(strategy.unused_targets()) == 1
    assert strategy.unused_targets()[0] == rules[0].target


def test_override_collection_strategy_raises_when_add_rule_has_no_replacement() -> None:
    import pytest

    rules = [
        OverrideRule(
            override_type=OverrideType.ADD,
            target={OverrideTargetField.ORIGIN: "example.com"},
            replacement=None,
        )
    ]
    strategy = OverrideCollectionStrategy(rules)
    metadata = [
        Metadata(
            name="test-package",
            origin="example.com",
            version="1.0.0",
            local_src_path=None,
            license=[],
            copyright=[],
        )
    ]
    with pytest.raises(ValueError, match="Replacement for add"):
        strategy.augment_metadata(metadata)


def test_override_collection_strategy_raises_when_replace_rule_has_no_replacement() -> (
    None
):
    import pytest

    rules = [
        OverrideRule(
            override_type=OverrideType.REPLACE,
            target={OverrideTargetField.ORIGIN: "example.com"},
            replacement=None,
        )
    ]
    strategy = OverrideCollectionStrategy(rules)
    metadata = [
        Metadata(
            name="test-package",
            origin="example.com",
            version="1.0.0",
            local_src_path=None,
            license=[],
            copyright=[],
        )
    ]
    with pytest.raises(ValueError, match="Replacement for replace"):
        strategy.augment_metadata(metadata)


def test_json_to_override_rules_raises_on_invalid_target_field() -> None:
    import json

    import pytest

    bad_json = json.loads(
        '[{"override_type": "remove", "target": {"invalid_field": "value"}}]'
    )
    with pytest.raises(ValueError, match="Target field must be"):
        OverrideCollectionStrategy.json_to_override_rules(bad_json)


def test_remove_rule_still_applies_on_second_augment_call() -> None:
    # Regression: override_rules and unused_rules must NOT share the same list
    # object. If they do, remove() on unused_rules also removes from override_rules,
    # so the REMOVE rule silently stops firing on the second call — exactly what
    # happens in the ThreePhaseMetadataCollector fixpoint loop when a finder
    # re-adds a dep that an override is supposed to suppress.
    rules = [
        OverrideRule(
            override_type=OverrideType.REMOVE,
            target={OverrideTargetField.ORIGIN: "example.com"},
            replacement=None,
        )
    ]
    strategy = OverrideCollectionStrategy(rules)

    dep = Metadata(
        name="test-package",
        origin="example.com",
        version="1.0.0",
        local_src_path=None,
        license=[],
        copyright=[],
    )

    # First call: dep is removed.
    result_1 = strategy.augment_metadata([dep])
    assert len(result_1) == 0

    # Second call (simulates a finder re-adding the dep in the next loop
    # iteration): dep must still be removed.
    result_2 = strategy.augment_metadata([dep])
    assert (
        len(result_2) == 0
    ), "REMOVE rule must fire on every augment_metadata call, not just the first"


def test_json_to_override_rules_raises_when_non_remove_has_null_replacement() -> None:
    import json

    import pytest

    # override_type "add" with explicit null replacement triggers the validation error
    bad_json = json.loads(
        '[{"override_type": "add", "target": {"origin": "x"}, "replacement": null}]'
    )
    with pytest.raises(ValueError):
        OverrideCollectionStrategy.json_to_override_rules(bad_json)
