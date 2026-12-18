# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2026-present Datadog, Inc.

from unittest.mock import Mock, patch

import pytest

from dd_license_attribution.metadata_collector.project_scope import ProjectScope
from dd_license_attribution.metadata_collector.strategies.pypi_collection_strategy import (
    PypiMetadataCollectionStrategy,
)


@pytest.mark.parametrize(
    "suffixes,text,expected",
    [
        (None, "Example, Inc., Person", {"Example, Inc.", "Person"}),
        (["CORP"], "Example, CoRp, Person", {"Example, CoRp", "Person"}),
        ([], "Example, Inc., Person", {"Example", "Inc.", "Person"}),
    ],
)
def test_pypi_company_suffix_configuration(
    suffixes: list[str] | None, text: str, expected: set[str]
) -> None:
    suffixes = None if suffixes is None else list(suffixes)
    source = Mock()
    environment = Mock()
    response = Mock(status_code=200)
    response.json.return_value = {"info": {"name": "example", "author": text}}
    strategy = PypiMetadataCollectionStrategy(
        "example",
        source,
        environment,
        ProjectScope.ONLY_ROOT_PROJECT,
        local_project_path="/package",
        company_suffixes=suffixes,
    )
    if suffixes is not None:
        suffixes.append("Person")
    with patch(
        "dd_license_attribution.metadata_collector.strategies.pypi_collection_strategy.requests.get",
        return_value=response,
    ) as get:
        result = strategy.augment_metadata([])
    assert set(result[0].copyright) == expected
    get.assert_called_once_with("https://pypi.org/pypi/example/json")
    response.json.assert_called_once_with()
    source.assert_not_called()
    source.get_canonical_urls.assert_not_called()
    environment.assert_not_called()
    environment.get_environment.assert_not_called()
