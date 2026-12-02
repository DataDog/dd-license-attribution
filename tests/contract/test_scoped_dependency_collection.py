# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2026-present Datadog, Inc.

import json
import shutil
from pathlib import Path
from unittest.mock import Mock, call, patch

import pytest

from dd_license_attribution.adaptors.os import run_command_with_check
from dd_license_attribution.artifact_management.artifact_manager import (
    SourceCodeReference,
)
from dd_license_attribution.metadata_collector.metadata import Metadata
from dd_license_attribution.metadata_collector.project_scope import ProjectScope
from dd_license_attribution.metadata_collector.strategies.gopkg_collection_strategy import (
    GoPkgMetadataCollectionStrategy,
)
from dd_license_attribution.metadata_collector.strategies.npm_collection_strategy import (
    NpmMetadataCollectionStrategy,
)
from dd_license_attribution.metadata_collector.strategies.rust_collection_strategy import (
    RustMetadataCollectionStrategy,
)


def _seed(url: str) -> Metadata:
    return Metadata(
        name=url.removeprefix("https://"),
        version=None,
        origin=url,
        local_src_path=None,
        license=[],
        copyright=[],
    )


@pytest.mark.skipif(shutil.which("go") is None, reason="Go is not installed")
@pytest.mark.parametrize(
    "selected_module", ["github.com/example/repo", "github.com/example/repo/pkg"]
)
def test_scoped_go_scan_excludes_itself_and_preserves_a_local_parent_dependency(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    selected_module: str,
) -> None:
    root = tmp_path / "repo"
    project = root / "pkg"
    project.mkdir(parents=True)
    parent = (
        "example.com/parent"
        if selected_module == "github.com/example/repo"
        else "github.com/example/repo"
    )
    (root / "go.mod").write_text(f"module {parent}\n\ngo 1.21\n")
    (root / "parent.go").write_text("package parent\n\nfunc Value() int { return 1 }\n")
    (project / "go.mod").write_text(
        f"module {selected_module}\n\ngo 1.21\n\nrequire {parent} v1.0.0\nreplace {parent} => ..\n"
    )
    (project / "pkg.go").write_text(
        f'package pkg\n\nimport "{parent}"\n\nvar Value = parent.Value()\n'
    )
    monkeypatch.setenv("GOPROXY", "off")
    monkeypatch.setenv("GOSUMDB", "off")
    monkeypatch.setenv("GOCACHE", str(tmp_path / "go-cache"))
    monkeypatch.setenv("GOMODCACHE", str(tmp_path / "go-mod-cache"))
    url = "https://github.com/example/repo/tree/main/pkg"
    scm = Mock()
    scm.get_canonical_urls.return_value = ("https://github.com/example/repo", "api")
    scm.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/example/repo",
        branch="main",
        local_root_path=str(root),
        local_full_path=str(project),
    )
    strategy = GoPkgMetadataCollectionStrategy(
        url, scm, ProjectScope.ONLY_TRANSITIVE_DEPENDENCIES
    )
    rows = strategy.augment_metadata([_seed(url)])
    assert {row.name for row in rows} == {url.removeprefix("https://"), parent}
    dependency = next(row for row in rows if row.name == parent)
    assert dependency.local_src_path == str(root)
    scm.get_canonical_urls.assert_called_once_with(url)
    scm.get_code.assert_called_once_with(url)


@pytest.mark.skipif(shutil.which("npm") is None, reason="npm is not installed")
def test_scoped_npm_workspace_preserves_linked_manifest_attribution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "repo"
    member = root / "packages" / "member"
    shared = root / "packages" / "shared"
    member.mkdir(parents=True)
    shared.mkdir(parents=True)
    (root / "package.json").write_text(
        json.dumps(
            {
                "name": "review-workspace",
                "version": "1.0.0",
                "private": True,
                "workspaces": ["packages/*"],
            }
        )
    )
    (member / "package.json").write_text(
        json.dumps(
            {
                "name": "@review/member",
                "version": "1.0.0",
                "private": True,
                "license": "MIT",
                "dependencies": {"@review/shared": "*"},
            }
        )
    )
    (shared / "package.json").write_text(
        json.dumps(
            {
                "name": "@review/shared",
                "version": "1.0.0",
                "private": True,
                "license": "MIT",
                "author": "Local Maintainer",
            }
        )
    )
    for name, value in {
        "npm_config_offline": "true",
        "npm_config_audit": "false",
        "npm_config_fund": "false",
        "npm_config_cache": str(tmp_path / "npm-cache"),
    }.items():
        monkeypatch.setenv(name, value)
    url = "https://github.com/example/repo/tree/main/packages/member"
    scm = Mock()
    scm.get_canonical_urls.return_value = ("https://github.com/example/repo", "api")
    scm.get_subdirectory_path.return_value = "/packages/member"
    scm.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/example/repo",
        branch="main",
        local_root_path=str(root),
        local_full_path=str(member),
    )
    strategy = NpmMetadataCollectionStrategy(
        url, scm, ProjectScope.ONLY_TRANSITIVE_DEPENDENCIES
    )
    with patch(
        "dd_license_attribution.metadata_collector.strategies.npm_collection_strategy.requests.get"
    ) as registry:
        rows = strategy.augment_metadata([_seed(url)])
        rows = strategy.augment_metadata(rows)
    registry.assert_not_called()
    assert len(rows) == 1
    assert rows[0].name == "@review/shared"
    assert rows[0].version == "1.0.0"
    assert rows[0].license == ["MIT"]
    assert rows[0].copyright == ["Local Maintainer"]
    assert rows[0].local_src_path == str(shared)
    assert rows[0].origin == "https://github.com/example/repo/tree/main/packages/shared"
    scm.get_canonical_urls.assert_called_once_with(url)
    scm.get_code.assert_has_calls([call(url), call(url)])


@pytest.mark.skipif(
    any(
        shutil.which(command) is None
        for command in ("cargo", "git", "dd-rust-license-tool")
    ),
    reason="Rust license tooling is not installed",
)
@pytest.mark.parametrize("member_config", [False, True])
def test_scoped_rust_member_keeps_workspace_license_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, member_config: bool
) -> None:
    dependency = tmp_path / "dependency"
    (dependency / "src").mkdir(parents=True)
    (dependency / "Cargo.toml").write_text(
        '[package]\nname="unlicensed-dep"\nversion="1.0.0"\nedition="2021"\n'
    )
    (dependency / "src/lib.rs").write_text("pub fn value() -> u8 { 1 }\n")
    for args in (
        ["git", "init", "--quiet"],
        ["git", "add", "."],
        [
            "git",
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.com",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "--quiet",
            "-m",
            "Fixture",
        ],
    ):
        code, _, error = run_command_with_check(args, cwd=str(dependency))
        assert code == 0, error
    root = tmp_path / "workspace"
    member = root / "crates/member"
    (member / "src").mkdir(parents=True)
    (root / "Cargo.toml").write_text(
        '[workspace]\nmembers=["crates/member"]\nresolver="2"\n'
    )
    (member / "Cargo.toml").write_text(
        '[package]\nname="member"\nversion="1.0.0"\nedition="2021"\n'
        f'[dependencies]\nunlicensed-dep={{git="{dependency.as_uri()}"}}\n'
    )
    (member / "src/lib.rs").write_text(
        "pub fn value() -> u8 { unlicensed_dep::value() }\n"
    )
    (root / "license-tool.toml").write_text(
        '[overrides]\nunlicensed-dep={license="MIT",origin="https://github.com/example/dependency"}\n'
    )
    if member_config:
        (member / "license-tool.toml").write_text(
            '[overrides]\nunlicensed-dep={license="BSD-3-Clause",origin="https://github.com/example/member-dependency"}\n'
        )
    monkeypatch.setenv("CARGO_HOME", str(tmp_path / "cargo-home"))
    url = "https://github.com/example/repo/tree/main/crates/member"
    scm = Mock()
    scm.get_canonical_urls.return_value = ("https://github.com/example/repo", "api")
    scm.get_code.return_value = SourceCodeReference(
        repo_url="https://github.com/example/repo",
        branch="main",
        local_root_path=str(root),
        local_full_path=str(member),
    )
    rows = RustMetadataCollectionStrategy(url, scm, ProjectScope.ALL).augment_metadata(
        []
    )
    assert len(rows) == 1
    assert rows[0].name == "unlicensed-dep"
    assert rows[0].license == ["BSD-3-Clause" if member_config else "MIT"]
    assert rows[0].origin == (
        "https://github.com/example/member-dependency"
        if member_config
        else "https://github.com/example/dependency"
    )
    scm.get_canonical_urls.assert_called_once_with(url)
    scm.get_code.assert_called_once_with(url)
