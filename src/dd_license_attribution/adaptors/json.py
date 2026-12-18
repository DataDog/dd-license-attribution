# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2026-present Datadog, Inc.

"""JSON decoding boundary, including optional application-owned hooks."""

import json
import logging
from collections.abc import Callable
from json import JSONDecodeError as JSONDecodeError
from typing import Any

logger = logging.getLogger(__name__)


def decode_json(
    text: str,
    *,
    object_pairs_hook: Callable[[list[tuple[str, object]]], object] | None = None,
    parse_constant: Callable[[str], object] | None = None,
) -> Any:
    return json.loads(
        text,
        object_pairs_hook=object_pairs_hook,
        parse_constant=parse_constant,
    )
