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
    real_path,
    walk_directory,
)
from dd_license_attribution.artifact_management.go_package_resolver import (
    SYNTHETIC_MODULE_NAME,
)
from dd_license_attribution.artifact_management.source_code_manager import (
    SourceCodeManager,
    keep_tree_path,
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

        self._requested_top_package = top_package
        if local_project_path is not None:
            # In go-package mode, top_package is a Go import path, not a URL
            self.top_package = top_package
        else:
            # Resolve the canonical GitHub URL, keeping any /tree/<ref>/<path>
            # suffix so subdirectory URLs stay scoped to that subdirectory.
            canonical_url, _ = source_code_manager.get_canonical_urls(top_package)
            self.top_package = keep_tree_path(canonical_url, top_package)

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
        # A repository-level go.work would pull sibling modules outside the
        # requested subdirectory into the build list; consumers of a published
        # module never see it, so ignore it when scoped to a subdirectory.
        selected_module_dir = real_path(source_code_ref.local_full_path)
        disable_workspace = selected_module_dir != real_path(
            source_code_ref.local_root_path
        )
        analyzed_modules: set[str] = set()
        discovered_modules: list[dict[str, Any]] = []
        for root, _, files in walk_directory(source_code_ref.local_full_path):
            if "go.mod" in files:
                if self._is_example_package(root):
                    continue
                current_module_dir = real_path(root)
                module_data_list = self._run_go_list_modules(
                    root, disable_workspace=disable_workspace
                )
                for module_data in module_data_list:
                    if (
                        self.only_transitive_dependencies
                        and current_module_dir == selected_module_dir
                        and module_data.get("Main")
                        and (
                            module_data.get("Dir") is None
                            or real_path(module_data["Dir"]) == selected_module_dir
                        )
                    ):
                        analyzed_modules.add(module_data["Path"])
                    if self.only_root_project:
                        if not self._matches_root_project(
                            metadata,
                            module_data,
                            selected_module_dir=selected_module_dir,
                            current_module_dir=current_module_dir,
                        ):
                            continue
                    discovered_modules.append(module_data)
        # Merge every discovered module as one repository-level batch so the
        # reservation set and conflict decisions cover the whole walk, and
        # the same module path reported by several go.mod directories reaches
        # the merge as duplicate records collapsed by exact path.
        self._merge_batch(metadata, discovered_modules)

        return [entry for entry in metadata if entry.name not in analyzed_modules]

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
        selected_module_dir = real_path(module_dir)
        batch: list[dict[str, Any]] = []
        for module_data in self._run_go_list_modules(
            module_dir, disable_workspace=True
        ):
            if self.only_transitive_dependencies and module_data.get("Main"):
                continue
            if self.only_root_project and not self._matches_root_project(
                metadata,
                module_data,
                selected_module_dir=selected_module_dir,
                current_module_dir=selected_module_dir,
            ):
                continue
            batch.append(module_data)
        self._merge_batch(metadata, batch)
        return metadata

    def _matches_root_project(
        self,
        metadata: list[Metadata],
        module_data: dict[str, Any],
        selected_module_dir: str,
        current_module_dir: str,
    ) -> bool:
        if not module_data.get("Main") and current_module_dir != selected_module_dir:
            return False
        module_path = module_data["Path"]
        if any(meta.name == module_path for meta in metadata):
            return True
        if not module_data.get("Main") or current_module_dir != selected_module_dir:
            return False
        module_dir = module_data.get("Dir")
        if module_dir is not None and real_path(module_dir) != selected_module_dir:
            return False
        seed_urls = {self.top_package, self._requested_top_package}
        seed_names = {
            url.removeprefix("https://").removeprefix("http://") for url in seed_urls
        }
        if any(
            meta.origin in seed_urls or meta.name in seed_names for meta in metadata
        ):
            return True
        # Case-insensitive fallback, reached only when every case-sensitive
        # tier above failed: GitHub SBOM entries carry lowercased Go module
        # paths, so the analyzed module can still be identified by its name
        # ignoring case. The Main-flag and directory gates above are
        # unchanged and still decide which modules get this far, so a
        # non-root module can never be pulled in by the fallback.
        return any(
            meta.name is not None and meta.name.lower() == module_path.lower()
            for meta in metadata
        )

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

        batch = [
            module_data
            for module_data in module_data_list
            if module_data["Path"] != SYNTHETIC_MODULE_NAME
        ]
        if self.only_root_project:
            batch = self._match_seed_modules(batch, root_package_names)
        self._merge_batch(metadata, batch)

        return metadata

    def _match_seed_modules(
        self, modules: list[dict[str, Any]], seed_names: set[str]
    ) -> list[dict[str, Any]]:
        """Keep the modules that the requested go-package seeds resolve to.

        The first tier is the case-sensitive match: a module matches a seed
        on exact equality, or when the seed is a subpackage path within the
        module (e.g. the seed "github.com/foo/bar/assert" maps to module
        "github.com/foo/bar"). The prefix check must not cross major-version
        boundaries: for a seed like "github.com/org/lib/v2/foo",
        "github.com/org/lib" is a different module and must NOT match even
        though it is a prefix.

        A case-insensitive fallback then runs, but only for seeds that found
        no module in the first tier: GitHub SBOM entries carry lowercased Go
        module paths while go list reports the canonical casing. In the
        fallback the longest matching module path wins any remaining
        ambiguity, so the choice is deterministic.
        """

        def seed_matches_module(seed: str, module_path: str) -> bool:
            return seed == module_path or (
                seed.startswith(module_path + "/")
                and not re.match(r"v\d+(/|$)", seed[len(module_path) + 1 :])
            )

        tier_one_modules = [
            module_data
            for module_data in modules
            if any(
                seed_matches_module(seed, module_data["Path"]) for seed in seed_names
            )
        ]
        matched_seeds = {
            seed
            for seed in seed_names
            if any(
                seed_matches_module(seed, module_data["Path"])
                for module_data in modules
            )
        }
        selected_paths = {module_data["Path"] for module_data in tier_one_modules}
        for seed in sorted(seed_names - matched_seeds):
            candidate_paths = [
                module_data["Path"]
                for module_data in modules
                if self._seed_matches_module_ignoring_case(seed, module_data["Path"])
            ]
            if not candidate_paths:
                continue
            longest_path_length = max(len(path) for path in candidate_paths)
            selected_paths.update(
                path for path in candidate_paths if len(path) == longest_path_length
            )
        return [
            module_data
            for module_data in modules
            if module_data["Path"] in selected_paths
        ]

    @staticmethod
    def _seed_matches_module_ignoring_case(seed: str, module_path: str) -> bool:
        """Case-insensitive seed match with a case-sensitive version boundary.

        The major-version boundary check runs on the original seed spelling:
        a subpackage directory named "V2" is a directory, not a "/v2" module
        major-version segment, and must not block the parent module from
        matching the seed.
        """
        if seed.lower() == module_path.lower():
            return True
        if not seed.lower().startswith(module_path.lower() + "/"):
            return False
        return not re.match(r"v\d+(/|$)", seed[len(module_path) + 1 :])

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
            # Keep the last occurrence per path: the merge must base its
            # version-conflict decision and the written version on the same
            # occurrence of the module.
            seen_modules[module["Path"]] = module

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
            # Keep the last occurrence per path: the merge must base its
            # version-conflict decision and the written version on the same
            # occurrence of the module.
            seen_modules[module_path] = module_data

        return list(seen_modules.values())

    def _merge_batch(
        self, metadata: list[Metadata], module_data_list: list[dict[str, Any]]
    ) -> None:
        """Merge one go list batch into the metadata list.

        GitHub's dependency graph reports Go module paths lowercased while
        go list reports the canonical casing, so the same module can reach
        this point under two spellings. Cross-source casing collisions merge
        into the canonical go list row with attribution preserved unless
        both versions are known and different; two distinct go list modules
        that differ only in case never merge with each other, and no
        decision depends on the order the modules appear in the batch.
        """
        # Collapse the batch by exact Path: the last occurrence wins for
        # Version and Dir so the conflict decision and the written version
        # come from the same occurrence.
        collapsed: dict[str, dict[str, Any]] = {}
        for module_data in module_data_list:
            collapsed[module_data["Path"]] = module_data

        # Index the existing entries once per batch. The exact index keeps
        # the first entry per name, as the previous per-module scan did.
        # Entries whose exact name is reserved by a batch module stay out
        # of the lowercase index, so a case-variant module cannot take over
        # an entry that belongs to an exact match.
        exact_index: dict[str, Metadata] = {}
        lowercase_index: dict[str, list[Metadata]] = {}
        for entry in metadata:
            if entry.name is None:
                continue
            exact_index.setdefault(entry.name, entry)
            if entry.name in collapsed:
                continue
            lowercase_index.setdefault(entry.name.lower(), []).append(entry)

        # Resolve every module against the pre-batch indexes before any
        # metadata is mutated, so the outcome cannot depend on module order.
        rename_plans: dict[int, tuple[Metadata, list[str]]] = {}
        for module_path in collapsed:
            if module_path in exact_index:
                continue
            candidates = lowercase_index.get(module_path.lower(), [])
            if len(candidates) != 1:
                continue
            entry = candidates[0]
            plan = rename_plans.get(id(entry))
            if plan is None:
                rename_plans[id(entry)] = (entry, [module_path])
            else:
                plan[1].append(module_path)

        rename_by_path: dict[str, Metadata] = {}
        for entry, competing_paths in rename_plans.values():
            winner = self._resolve_casing_competition(entry, competing_paths, collapsed)
            if winner is not None:
                rename_by_path[winner] = entry

        for module_path, module_data in collapsed.items():
            exact_entry = exact_index.get(module_path)
            if exact_entry is not None:
                # Exact match: update in place, attribution untouched.
                exact_entry.origin = self._translate_github_path(module_path)
                exact_entry.local_src_path = module_data.get("Dir") or None
                if module_data.get("Version") is not None:
                    exact_entry.version = module_data.get("Version")
                continue
            if module_path in rename_by_path:
                self._rename_merge_entry(rename_by_path[module_path], module_data)
                continue
            candidates = lowercase_index.get(module_path.lower(), [])
            if len(candidates) > 1:
                logger.warning(
                    "Go module %s matches %d existing entries that differ only "
                    "in case (%s); keeping a separate canonical row for the module",
                    module_path,
                    len(candidates),
                    ", ".join(sorted(candidate.name or "" for candidate in candidates)),
                )
            metadata.append(self._new_module_entry(module_data))

    def _resolve_casing_competition(
        self,
        entry: Metadata,
        competing_paths: list[str],
        collapsed: dict[str, dict[str, Any]],
    ) -> str | None:
        """Return the one module allowed to consume a case-colliding entry.

        When several distinct go list modules share the lowercase form of
        one entry, the module whose version equals the entry's version wins;
        if that does not resolve uniquely, no module consumes the entry, so
        discovery order can never decide which module claims the entry.
        """
        if len(competing_paths) == 1:
            return competing_paths[0]
        version_equal_paths = [
            path
            for path in competing_paths
            if (version := collapsed[path].get("Version"))
            and entry.version
            and version == entry.version
        ]
        if len(version_equal_paths) == 1:
            return version_equal_paths[0]
        competing_modules = ", ".join(
            "%s (version %s)" % (path, collapsed[path].get("Version"))
            for path in sorted(competing_paths)
        )
        logger.warning(
            "Go modules %s all match existing entry %s (version %s) ignoring "
            "case, and no unique version match resolves the collision; no "
            "module consumed the entry and each module keeps its own row",
            competing_modules,
            entry.name,
            entry.version,
        )
        return None

    def _rename_merge_entry(self, entry: Metadata, module_data: dict[str, Any]) -> None:
        """Rename an entry to the canonical go list module path.

        Attribution (license and copyright) is cleared only when both the
        existing and incoming versions are non-empty and different: an
        absent or empty version means unknown, not conflicting, so curated
        replacement entries (whose version defaults to empty) never lose
        attribution — but a row that now claims another version must not
        keep a license pinned to the old one.
        """
        module_path = module_data["Path"]
        previous_name = entry.name
        previous_version = entry.version
        incoming_version = module_data.get("Version")
        entry.name = module_path
        entry.origin = self._translate_github_path(module_path)
        entry.local_src_path = module_data.get("Dir") or None
        if (
            incoming_version
            and previous_version
            and incoming_version != previous_version
        ):
            logger.warning(
                "Go module %s (version %s) and existing entry %s (version %s) "
                "differ only in case but claim different versions; renamed "
                "the entry to the canonical module path and cleared its "
                "license and copyright attribution",
                module_path,
                incoming_version,
                previous_name,
                previous_version,
            )
            entry.license = []
            entry.copyright = []
        entry.version = (
            incoming_version if incoming_version is not None else previous_version
        )

    def _new_module_entry(self, module_data: dict[str, Any]) -> Metadata:
        """Build a fresh metadata entry from a go list module dict."""
        module_path = module_data["Path"]
        return Metadata(
            name=module_path,
            origin=self._translate_github_path(module_path),
            local_src_path=module_data.get("Dir") or None,
            license=[],
            version=module_data.get("Version"),
            copyright=[],
        )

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
