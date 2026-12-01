# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2024-present Datadog, Inc.

import json
import logging
import re
from typing import Any

from dd_license_attribution.adaptors.os import (
    open_file,
    output_from_command,
    path_exists,
    path_join,
    walk_directory,
)
from dd_license_attribution.artifact_management.go_package_resolver import (
    SYNTHETIC_MODULE_NAME,
)
from dd_license_attribution.artifact_management.source_code_manager import (
    SourceCodeManager,
)
from dd_license_attribution.metadata_collector.metadata import Metadata
from dd_license_attribution.metadata_collector.project_scope import ProjectScope
from dd_license_attribution.metadata_collector.strategies.abstract_collection_strategy import (
    MetadataCollectionStrategy,
)

logger = logging.getLogger("dd_license_attribution")


class GoPkgMetadataCollectionStrategy(MetadataCollectionStrategy):
    def __init__(
        self,
        top_package: str,
        source_code_manager: SourceCodeManager,
        project_scope: ProjectScope,
        local_project_path: str | None = None,
        single_module: bool = False,
    ) -> None:
        self.local_project_path = local_project_path
        self.source_code_manager = source_code_manager
        self.only_root_project = project_scope == ProjectScope.ONLY_ROOT_PROJECT
        self.only_transitive_dependencies = (
            project_scope == ProjectScope.ONLY_TRANSITIVE_DEPENDENCIES
        )
        self.single_module = single_module
        self._head_branch_cache: dict[str, str] = {}

        if local_project_path is not None:
            # In go-package mode, top_package is a Go import path, not a URL
            self.top_package = top_package
        else:
            # Resolve canonical URL if this is a GitHub repository
            canonical_url, _ = source_code_manager.get_canonical_urls(top_package)
            self.top_package = canonical_url if canonical_url else top_package

    def augment_metadata(self, metadata: list[Metadata]) -> list[Metadata]:
        if self.local_project_path is not None:
            return self._augment_metadata_from_local_path(metadata)

        # Get the source code directory
        source_code_ref = self.source_code_manager.get_code(self.top_package)

        # Walk through the directory to find go.mod files
        if not source_code_ref:
            return metadata
        if self.single_module:
            return self._augment_metadata_from_single_module(
                metadata, source_code_ref.local_full_path
            )
        discovered_modules: list[dict[str, Any]] = []
        for root, _, files in walk_directory(source_code_ref.local_full_path):
            if "go.mod" in files:
                if self._is_example_package(root):
                    continue
                discovered_modules.extend(self._run_go_list_modules(root))
        if self.only_root_project:
            root_names = {meta.name for meta in metadata if meta.name is not None}
            discovered_modules = self._filter_exact_then_case_insensitive_modules(
                discovered_modules, root_names
            )
        self._upsert_module_list(metadata, discovered_modules)

        return metadata

    def _augment_metadata_from_single_module(
        self, metadata: list[Metadata], module_dir: str
    ) -> list[Metadata]:
        """Collect only the Go module whose go.mod is in module_dir.

        Nested modules are not walked and any enclosing go.work is ignored:
        consumers of the published module resolve its own go.mod only.
        """
        if not path_exists(path_join(module_dir, "go.mod")):
            logger.warning(
                "Single Go module mode: no go.mod in %s, skipping Go module collection.",
                module_dir,
            )
            return metadata
        module_data_list: list[dict[str, Any]] = []
        for module_data in self._run_go_list_modules(
            module_dir, disable_workspace=True
        ):
            if self.only_transitive_dependencies and module_data.get("Main"):
                continue
            if self.only_root_project:
                module_path_lower = module_data["Path"].lower()
                if not module_data.get("Main") or not any(
                    meta.name is not None and meta.name.lower() == module_path_lower
                    for meta in metadata
                ):
                    continue
            module_data_list.append(module_data)
        self._upsert_module_list(metadata, module_data_list)
        return metadata

    def _augment_metadata_from_local_path(
        self, metadata: list[Metadata]
    ) -> list[Metadata]:
        """Handle augment_metadata when local_project_path is set (go-package mode).

        In this mode, the local_project_path contains a synthetic Go project with
        go.mod generated by GoPackageResolver. We skip get_code() and run
        go list -json all directly in the local project directory to enumerate
        all modules in the dependency graph (including transitive dependencies).
        """
        # Capture root package names before removing the seed entry, so that
        # only_root_project filtering still includes the root package.
        # Strip @version suffixes (e.g. "github.com/foo/bar@v1.0" -> "github.com/foo/bar")
        # so that module paths from go list (which never include @version) can be matched.
        root_package_names = {
            m.name.split("@")[0] for m in metadata if m.name is not None
        }

        # Remove the seed entry created by the collector
        metadata = [
            m
            for m in metadata
            if not (m.name == self.top_package and m.version is None)
        ]
        project_path = self.local_project_path
        if project_path is None:
            raise ValueError(
                "local_project_path must be set before calling this method"
            )

        module_data_list = self._run_go_list_modules(project_path)
        if module_data_list and all(
            module_data["Path"] == SYNTHETIC_MODULE_NAME
            for module_data in module_data_list
        ):
            # The resolver fell back to module-graph resolution (the resolved
            # import path is a module without an importable root package), so
            # there are no imported dependency packages to walk. Enumerate the
            # transitive dependency closure at the module level instead.
            # An empty listing is not a fallback signal: it means `go list`
            # itself failed, which is handled by the early return below.
            module_data_list = self._run_go_module_graph(project_path)
        if not module_data_list:
            return metadata

        candidate_modules = [
            module_data
            for module_data in module_data_list
            if module_data["Path"] != SYNTHETIC_MODULE_NAME
        ]
        if self.only_root_project:
            module_data_list_filtered = self._filter_local_root_modules(
                candidate_modules, root_package_names
            )
        else:
            module_data_list_filtered = candidate_modules

        self._upsert_module_list(metadata, module_data_list_filtered)

        return metadata

    @staticmethod
    def _filter_exact_then_case_insensitive_modules(
        candidate_modules: list[dict[str, Any]],
        target_names: set[str],
    ) -> list[dict[str, Any]]:
        """Select root (Main) modules matching target_names, preferring exact case over case-insensitive fallback."""
        main_modules = [
            module_data for module_data in candidate_modules if module_data.get("Main")
        ]
        discovered_paths = {module_data["Path"] for module_data in main_modules}
        matched_paths: set[str] = set()
        for name in target_names:
            if name in discovered_paths:
                matched_paths.add(name)
            else:
                name_lower = name.lower()
                matched_paths.update(
                    path for path in discovered_paths if path.lower() == name_lower
                )
        return [
            module_data
            for module_data in main_modules
            if module_data["Path"] in matched_paths
        ]

    @staticmethod
    def _module_matches_package_name(
        module_path: str, package_name: str, *, case_sensitive: bool = False
    ) -> bool:
        """Return whether module_path owns package_name (exact or subpackage, not crossing /vN)."""
        compared_module = module_path if case_sensitive else module_path.lower()
        compared_name = package_name if case_sensitive else package_name.lower()
        return compared_name == compared_module or (
            compared_name.startswith(compared_module + "/")
            and not re.match(r"v\d+(/|$)", package_name[len(module_path) + 1 :])
        )

    @classmethod
    def _filter_local_root_modules(
        cls,
        candidate_modules: list[dict[str, Any]],
        root_package_names: set[str],
    ) -> list[dict[str, Any]]:
        """Select modules owning root_package_names, preferring case-sensitive matches."""
        matched_paths: set[str] = set()
        for name in root_package_names:
            exact_matches = {
                module_data["Path"]
                for module_data in candidate_modules
                if cls._module_matches_package_name(
                    module_data["Path"], name, case_sensitive=True
                )
            }
            if exact_matches:
                matched_paths.update(exact_matches)
            else:
                matched_paths.update(
                    module_data["Path"]
                    for module_data in candidate_modules
                    if cls._module_matches_package_name(module_data["Path"], name)
                )
        return [
            module_data
            for module_data in candidate_modules
            if module_data["Path"] in matched_paths
        ]

    def _run_go_list_modules(
        self, project_path: str, disable_workspace: bool = False
    ) -> list[dict[str, Any]]:
        """Run go list -json all and return deduplicated module dicts.

        Parses package-level output and extracts unique modules from the
        nested Module key, skipping stdlib packages (no Module key).
        When disable_workspace is set, any enclosing go.work is ignored.
        """
        env = {"GOTOOLCHAIN": "auto"}
        if disable_workspace:
            env["GOWORK"] = "off"
        output = output_from_command(
            ["go", "list", "-json", "all"],
            cwd=project_path,
            env=env,
        )
        if not output.strip():
            logger.warning("go list produced no output in %s", project_path)
            return []

        corrected_output = "[{}]".format(output.replace("}\n{", "},\n{"))
        package_data_list: list[dict[str, Any]] = json.loads(corrected_output)

        seen_modules: dict[str, dict[str, Any]] = {}
        for package_data in package_data_list:
            if "Module" not in package_data:
                continue
            module = package_data["Module"]
            module_path = module["Path"]
            if module_path not in seen_modules:
                seen_modules[module_path] = module

        return list(seen_modules.values())

    def _run_go_module_graph(self, project_path: str) -> list[dict[str, Any]]:
        """Run go list -m -json all and return deduplicated module dicts.

        Used in module-graph fallback mode (the resolved project has no
        importable dependency packages): the module graph provides the
        transitive dependency closure at the module level. The synthetic main
        module is filtered out; every remaining entry is already shaped like a
        module dict (Path, Version, and optionally Dir).
        """
        output = output_from_command(
            ["go", "list", "-m", "-json", "all"],
            cwd=project_path,
            env={"GOTOOLCHAIN": "auto"},
        )
        if not output.strip():
            logger.warning("go list -m produced no output in %s", project_path)
            return []

        # go list -m -json emits consecutive JSON objects (no array wrapper or
        # separators); stitch them into a JSON array so json.loads can parse it.
        corrected_output = "[{}]".format(output.replace("}\n{", "},\n{"))
        module_data_list: list[dict[str, Any]] = json.loads(corrected_output)

        seen_modules: dict[str, dict[str, Any]] = {}
        for module_data in module_data_list:
            module_path = module_data["Path"]
            if module_path == SYNTHETIC_MODULE_NAME:
                continue
            if module_path not in seen_modules:
                seen_modules[module_path] = module_data

        return list(seen_modules.values())

    def _upsert_module_list(
        self, metadata: list[Metadata], module_data_list: list[dict[str, Any]]
    ) -> None:
        """Upsert a batch of Go modules, reserving exact matches before consuming aliases."""
        reserved_exact_names = {module_data["Path"] for module_data in module_data_list}
        for module_data in module_data_list:
            self._upsert_metadata(
                metadata, module_data, reserved_exact_names=reserved_exact_names
            )

    def _upsert_metadata(
        self,
        metadata: list[Metadata],
        module_data: dict[str, Any],
        reserved_exact_names: set[str],
    ) -> None:
        """Add or update a metadata entry from a go list module dict."""
        module_path = module_data["Path"]
        version = module_data.get("Version")

        module_metadata = Metadata(
            name=module_path,
            origin=self._translate_github_path(module_path),
            local_src_path=module_data.get("Dir") or None,
            license=[],
            version=version,
            copyright=[],
        )

        for i, meta in enumerate(metadata):
            if meta.name == module_path:
                metadata[i].origin = module_metadata.origin
                metadata[i].local_src_path = module_metadata.local_src_path
                metadata[i].version = (
                    version if version is not None else metadata[i].version
                )
                return

        module_path_lower = module_path.lower()
        for i, meta in enumerate(metadata):
            if (
                meta.name is not None
                and meta.name not in reserved_exact_names
                and meta.name.lower() == module_path_lower
            ):
                if (
                    meta.version is not None
                    and version is not None
                    and meta.version != version
                ):
                    metadata[i].license = []
                    metadata[i].copyright = []
                metadata[i].name = module_path
                metadata[i].origin = module_metadata.origin
                metadata[i].local_src_path = module_metadata.local_src_path
                metadata[i].version = (
                    version if version is not None else metadata[i].version
                )
                return
        metadata.append(module_metadata)

    def _translate_github_path(self, path: str) -> str:
        if not path.startswith("github.com"):
            return f"https://{path}"
        parts = path.split("/", 3)
        if len(parts) > 3:
            # GoPkg has no info about what branch was used, assuming the HEAD.
            # Use branch cache initialized in constructor
            repo_url = f"https://{parts[0]}/{parts[1]}/{parts[2]}"
            if repo_url not in self._head_branch_cache:
                try:
                    ls_remote_output = output_from_command(
                        ["git", "ls-remote", "--symref", repo_url, "HEAD"]
                    )
                    tokens = ls_remote_output.split()
                    if len(tokens) >= 2:
                        self._head_branch_cache[repo_url] = tokens[1].removeprefix(
                            "refs/heads/"
                        )
                    else:
                        logger.warning("Could not detect HEAD branch for %s", repo_url)
                        self._head_branch_cache[repo_url] = ""
                except OSError:
                    logger.warning(
                        "git ls-remote failed for %s, skipping branch detection",
                        repo_url,
                    )
                    self._head_branch_cache[repo_url] = ""
            branch = self._head_branch_cache[repo_url]
            if branch:
                return f"{repo_url}/tree/{branch}/{parts[3]}"
            return repo_url
        return f"https://{path}"

    def _is_example_package(self, go_mod_path: str) -> bool:
        # a module is an example, if the name ends with /examples and requires the main module
        module_name = None
        requires_main_module = False

        file = open_file(f"{go_mod_path}/go.mod")

        if not file:
            return False
        for line in file.splitlines():
            line = line.strip()
            module_match = re.match(r"^module\s+(\S+)", line)
            if module_match:
                module_name = module_match.group(1)
            require_match = re.match(r"^require\s+(\S+)\s+v[\d\.]+", line)
            if require_match:
                required_module = require_match.group(1)
                # Check if required module is a parent module
                if module_name and required_module in module_name:
                    requires_main_module = True

        # The module name should end with /examples and require the main module
        return bool(
            module_name and module_name.endswith("/examples") and requires_main_module
        )
