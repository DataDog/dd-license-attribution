# Change Log

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](http://keepachangelog.com/)
and this project adheres to [Semantic Versioning](http://semver.org/).

## [Unreleased]

### Fixed
- Go modules enriched by both the GitHub SBOM strategy and `go list` no longer produce duplicate rows: GitHub's dependency graph lowercases Go module paths while `go list` reports the canonical casing, and the two spellings now merge into a single canonical row with license and copyright attribution preserved. The merge is order-independent: when several `go list` modules compete for one lowercase row, only a module whose version equals the row's version can consume it, and an unresolved competition keeps a separate row per module. When a merged row's existing and incoming versions are both known and different, the license and copyright attribution is cleared — a row that now claims another version must not keep a license pinned to the old one — and a warning names both module names and both versions; an absent or empty version is treated as unknown and never triggers the wipe. Root-only scans match the analyzed Go module through a case-insensitive fallback when the case-sensitive tiers do not identify it, and Markdown reports resolve a Go root row case-insensitively. Note for `.ddla-overrides` users: Go `component` targets should use canonical `go list` casing; the existing post-run unused-target warning surfaces stale targets.
- The Go casing merge only consumes genuine lowercase GitHub SBOM projections of Go modules: rows with mixed-case names (such as curated override additions), npm, PyPI, and other non-Go rows, and the row carrying the requested repository's URL spelling keep their identity, with the canonical `go list` module appended alongside. A module present in the Go module graph but absent from the package listing keeps its own SBOM row, a trailing `/V2` path segment never merges with a `/v2` major-version suffix, and competing case variants consider every version observed across scanned directories and finder passes, so the outcome no longer depends on traversal order. A `go list` record that omits `Version` (such as a nested `Main` module) no longer blanks a version observed earlier.
- When `go list` reports a Go module as replaced, the row it merges into has its license and copyright attribution cleared with a warning, even when versions agree, so the replacement source is scanned instead of inheriting the upstream attribution.
- Markdown reports for repository URL scans recover the root row when the Go module casing differs from the URL casing, keeping the root license and copyright in the summary.
- `.ddla-overrides` `add` rules append a copy of their replacement, so later metadata merges can no longer alter the rule for subsequent passes.

### Added
- Explicit `--config PATH` versioned JSON settings and repeatable replacement/clear flags for ScanCode license/copyright filenames, cautionary license prefixes, recognized SPDX identifiers, and company suffixes. Settings resolve per field as CLI > file > defaults, without automatic discovery or cross-run state changes, for `generate-sbom` and its CSV alias. Configuration, mirror, and metadata-override files are validated before package resolution or collection. See the [configuration guide](docs/configuration.md) for formats, validation, deep-scanning conflicts, and replacement risks.

## [0.11.0] - 2026-12-08

### Added
- `--go-single-module` scopes a repository scan to the Go module whose `go.mod` is at the repository root, ignoring nested modules and `go.work` (`GOWORK=off`), so a monorepo's root module report no longer lists the dependencies of every nested module. It also skips the GitHub SBOM strategy for the whole scan, and under `--only-transitive-dependencies` drops the root module's own entry. Default behavior is unchanged.
- Repository subdirectory URLs (`https://github.com/<owner>/<repo>/tree/<ref>/<path>`) are now scoped to that subdirectory, so packages published from a monorepo subfolder (e.g. a nested Go module or Python package) can be analyzed on their own. The Go, PyPI, npm, and Rust strategies keep the `/tree/<ref>/<path>` suffix instead of canonicalizing back to the repository root, the GitHub SBOM strategy is skipped for subdirectory URLs, Go modules in a subdirectory are listed with `GOWORK=off`, and `--only-transitive-dependencies` excludes the selected Go module, including appearances in nested dependency lists, without dropping dependencies on a distinct parent repository module. Linked npm workspace dependencies retain their local manifest attribution instead of being looked up as public registry releases. Scoped Rust members retain repository-level license overrides when no member-local configuration exists and select their actual Cargo workspace lockfile, ignoring unrelated nearer lockfiles. Combine with `--go-single-module` to analyze a single nested Go module without walking deeper modules. Repository-root URLs behave as before.

### Fixed
- Explicit GitHub refs, including `@`, resolve exact branch/tag names longest-first and retain their source type through mirror mappings. Mapped destinations are validated in their configured namespace. Commit SHAs are fetched directly, with fallback to later mirrors when an unverified SHA fetch fails and verified reuse of the successful mapped checkout.
- Repository clones use bounded attempt-owned staging names so long branch names remain usable. All new checkouts publish under independent immutable generation names and atomically switch a per-ref cache pointer, so nested refs cannot redirect publication through a concurrent checkout symlink. Forced refreshes preserve existing readers and their snapshots. Python environment cache keys are hashed in a separate namespace so longer checkout paths remain usable. Cached checkouts and scoped paths must stay within their cache and checkout roots.
- npm workspace member scans no longer report the selected member as its own dependency when `npm list` wraps it under the workspace root. Shared transitive dependencies are preserved even when npm configuration includes the workspace root.
- Rust workspace member enrichment now finds ancestor `Cargo.lock` files and follows only a uniquely identified member's dependency graph, skipping ambiguous roots when the member inherits its version. Git and path dependencies are distinguished from crates.io packages to avoid applying registry metadata to dependencies from other sources. Unused Git or path aliases in workspace manifests no longer block enrichment of packages resolved from crates.io.
- Default ScanCode license and copyright presets now recognize additional standard umbrella license filename extensions (`COPYING.md`, `COPYING.txt`, `COPYING.rst`, `LICENSE.rst`, `LICENCE.txt`, `LICENCE.rst`), allowing repositories such as `github.com/cyphar/filepath-securejoin` (which declares its license in `COPYING.md`) to be detected locally without merging separate per-license choice files into an incorrect `AND`.
- ScanCode license cleanup no longer splits parenthesized SPDX expressions with naive `" AND "` string splitting, which previously produced unbalanced fragments (e.g. `"(Apache-2.0"`, `"(Apache-2.0 OR BSD-3-Clause))"`, `"(MIT"`, `"Apache-2.0)"`) that failed SPDX validation. Top-level `AND` conjuncts are now extracted using `license_expression` parsing (keeping `OR` sub-expressions unwrapped for CSV output and cautionary-license prefix checks, and keeping `WITH` exceptions intact), and `SPDXReportingWritter` parenthesizes `OR` operands when joining multiple license entries with `AND` so operator precedence is preserved across single-row and merged metadata.
- `ScanCodeToolkitMetadataCollectionStrategy` now falls back to the parent path when a cloned repository does not contain a trailing Go `v2+` semantic import version subdirectory (e.g. `/v2`, `/v3`, `/v10`) and the parent directory's `go.mod` declares the requested module path, while preserving module-specific subdirectory scanning for directory-based Go `v2+` modules where `vN/` exists on disk. Repositories using major-version branches/tags (such as `github.com/containerd/typeurl/v2` or `github.com/puzpuzpuz/xsync/v3`) are now enriched instead of skipped, while mismatched or unreadable `go.mod` files continue to skip safely.

## [0.10.1] - 2026-11-19

### Fixed
- The GitHub SBOM strategy no longer merges the default branch dependency graph into the report of a repository whose default branch is remapped by a mirror `ref_mapping` (e.g. `{"branch:main": "tag:v1.0"}`). GitHub's dependency graph only describes the default branch, so for such repositories it listed dependencies the analyzed ref does not have; the strategy now skips the SBOM for them and logs a warning. Dependencies found by the other strategies from the checked-out ref are unaffected. As for checkout, only the first mirror matching a repository is considered. This also applies to the GitHub Action's runs on a pull request, merge queue or non-default branch push: their auto-built mirror maps the default branch onto the branch under test, so they now take dependencies from the source-based strategies only, without setting `github-sbom-strategy: false`. Default branch pushes and `pull_request_target` runs are unchanged.
- `--only-transitive-dependencies` reports of a GitHub repository no longer list the analyzed repository itself (`github.com/<owner>/<repo>`). Only the GitHub SBOM strategy used to remove it, so it leaked whenever that strategy did not run for the repository (disabled, failed, or skipped for a remapped default branch).
- `--only-transitive-dependencies` reports of a Python repository no longer list the scanned project itself as a dependency: the unpinned `pip install .` installs it into the scan virtualenv, so `pip list` reported it (e.g. `scfw` when analyzing `DataDog/supply-chain-firewall`). The PyPI strategy now drops the distribution named in the project's `pyproject.toml` (`[project]` or `[tool.poetry]`); `setup.py`-only projects are unchanged.
- `--only-transitive-dependencies` reports of an npm repository no longer list the scanned project itself when the GitHub SBOM strategy does not run for it (e.g. behind a mirror that maps the default branch to another ref): the npm strategy renames the root entry to its `package.json` name, which its transitive-only filter did not match (e.g. a lone `dc-polyfill` row when analyzing `DataDog/dc-polyfill`).
- Rust crates.io archives with up to crates.io's 30,000-entry publication limit can now be analyzed, while the generic archive limit remains 10,000 entries and all existing size, path, link, and member-type protections remain enforced.

## [0.10.0] - 2026-11-12

### Changed
- **Breaking upstream GitHub API change:** Migrated GitHub SBOM retrieval to GitHub's replacement asynchronous API. GitHub retires the synchronous API on November 13, 2026. Versions of datadog-license-attribution before 0.10.0 will no longer retrieve GitHub-generated SBOMs after retirement. Reports may still complete, but dependency, license, and copyright enrichment may be reduced. Upgrade to 0.10.0 or later to retain GitHub SBOM enrichment. The new flow (request report generation, retry a pending report with a bounded 1/2/4/8/16-second backoff, then download the ready report's signed URL through the existing bounded downloader, forwarding no GitHub credentials to it) preserves the previous enrichment semantics and per-package failure recovery; a malformed, unreachable, or never-ready report degrades that package's enrichment instead of aborting the run.

### Fixed
- Pinned `typer==0.27.2`: newer typer releases changed `BadParameter`'s `param` type in a way our CLI callback helpers no longer satisfy, failing the strict mypy gate. The pin will be removed once a typer release accepts the callback parameter type again.

## [0.9.0] - 2026-10-29

### Added
- Mirror `ref_mapping` targets can now be tags, not only branches: a mapping such as `{"branch:main": "tag:v1.0"}` makes `--use-mirrors` check out the mirror repository at that tag. The tag is fetched by its fully qualified `refs/tags/` ref, so a same-named branch in the mirror cannot shadow it. This enables analyzing packages whose published source corresponds to a tag rather than to the default branch.

## [0.8.0] - 2026-10-19

### Fixed
- Pinned `pluggy<1.7`: pluggy 1.7.0 hardens hookspec discovery in a way `plugincode` 32.0.0 (a `scancode-toolkit` dependency) does not support, so importing the CLI under pluggy 1.7 raises `ValueError: did not find any 'plugincode.location_provider' hooks`. The constraint will be removed once an upstream `plugincode`/`scancode-toolkit` release supports pluggy 1.7.
- Python projects with no installable dependency source no longer get a scan environment whose only content is the virtualenv's bootstrap toolchain: `PythonEnvManager.get_environment` now returns no environment for a project with neither a `pylock.toml` nor a build manifest (`pyproject.toml`/`setup.py`) - before even creating one - and also for a lock-only project whose `pylock.toml` install fails with no build manifest for the unpinned `pip install .` fallback. Previously such projects (e.g. only a `requirements.txt` or `Pipfile`) produced a bare or partly pruned virtualenv whose `pip list` enumeration reported the venv's own pip as a spurious dependency row in the SBOM while the declared dependencies were omitted; the PyPI collection strategy now cleanly skips enumeration for them instead.

### Changed
- The classic single-pass collector has been removed: the three-phase collector (pre-find / find / enrich, previously gated behind `--experimental-strategy`) is now the only collection strategy for `generate-sbom`. Output is unchanged — before the switch, both paths were validated at full scale (all npm/Python packages and 1,130 Go packages) with indistinguishable results. `--experimental-strategy` is now a deprecated no-op: the flag is kept for backward compatibility (the composite GitHub Action still passes it through) and as the gate for future strategy improvements; passing it has no effect on collection.

## [0.7.2] - 2026-10-02

### Fixed
- Go ecosystem scans (`--ecosystem go`) no longer fail with empty output for modules whose root directory contains no importable Go package — either no Go files at the module root (e.g. `github.com/DataDog/package-blast-radius`, whose code lives under `cmd/` and `internal/`) or a `package main` root that Go refuses to import (e.g. `github.com/mgechev/revive`): the synthetic project's blank import made `go mod tidy` or `go list` fail, which aborted the whole run. The resolver now detects both failures and falls back to module-graph resolution - the requirement added by `go get` is kept, the module sources are downloaded at their pinned versions, and dependencies are enumerated with `go list -m all`.
- Rust crate author lookups no longer read the first archive member ending in `/Cargo.toml` (which a nested manifest such as a test fixture could shadow ahead of the real one); the crates.io source archive is now searched for the exact root member `{crate}-{version}/Cargo.toml`, preventing wrong copyright attribution for crates containing nested manifests.
- Rust crates.io metadata and author lookups now URL-encode crate names and versions (via `urllib.parse.quote`) in crates.io API URLs, preventing malformed requests for crates or versions containing URL-reserved characters.

## [0.7.1] - 2026-09-22

### Fixed
- Silent enricher skips under GitHub API rate pressure: a dependency whose source could not be resolved or cloned is now reported at WARNING (`Skipping source scan for <package>: could not resolve or clone <origin>`) together with a run summary (`Enrichment skipped for N of M dependencies`), a failed canonical-URL resolution logs at WARNING with the status code and URL, and a cached permanent repository-info failure (e.g. a 404 or a permission 403) logs at INFO. Previously these paths were silent or DEBUG-only, so under rate pressure the experimental strategy silently skipped all source cloning, dropping `copyright` (sometimes `license`) metadata and leaving raw origin URLs, with no log output to diagnose.
- GitHub secondary/abuse rate limits that surface as a 403 whose message does not mention "rate limit" (e.g. "You have triggered an abuse detection mechanism", "You have been blocked from the API") and often carries no `Retry-After` header are now classified as transient rate limits and get the existing retry/backoff treatment, instead of being misclassified as permanent failures and silently skipped. Permission 403 responses ("Resource not accessible by integration") remain permanent and are not retried.

## [0.7.0] - 2026-09-15

### Added
- The runtime dependency closure is now pinned in a committed `pylock.toml` (PEP 751) lockfile, and `dd-license-attribution` prefers it when scanning Python projects: dependency enumeration installs the hashed, pinned closure instead of resolving the latest PyPI versions at scan time, making SBOM output (including this repository's own `LICENSE-3rdparty.csv` validation) reproducible. The scan environment's pip is upgraded to a PEP 751 capable version (>= 26.1) before the lockfile install, since fresh virtualenvs may bundle an older pip, and the venv bootstrap's setuptools seed is pruned (via `pip freeze --all`, which skips it by default). For projects pinned by a pylock.toml, the SBOM enumeration comes from the lockfile itself rather than `pip list`, so the venv's bootstrap pip (scan toolchain, not a dependency of the scanned project) no longer leaks into the SBOM and a new pip release can no longer change the generated output - while a pip the scanned project genuinely declares as a runtime dependency stays in the lockfile and in the enumeration - the pip entry's marker is evaluated against the scan virtualenv's own interpreter (its marker environment is collected from the venv's python, via the newly-declared `packaging` dependency - not the interpreter running the scan), so a marker-gated pip entry that does not apply here never reintroduces the toolchain copy. When the lockfile cannot be installed (a platform without matching wheels for a pinned artifact, or an offline pip upgrade), the scan falls back to an unpinned install with a warning - except for lock-only projects (a pylock.toml with no build manifest), which degrade with a warning instead of attempting `pip install .`. Because only the locked closure is installed (the scanned project itself is no longer installed into the enumeration environment), the generated third-party CSV no longer lists the scanned project as a dependency row. Regenerate the lockfile with `uv pip compile --universal --generate-hashes --format pylock.toml pyproject.toml -o pylock.toml` whenever the runtime dependencies in `pyproject.toml` change.

### Fixed
- GitHub repository-info lookups no longer silently drop copyright/license metadata or leave origin URLs unresolved when the GitHub API returns a transient failure: a rate-limit response (a 429, or a 403 confirmed as a rate limit by a `Retry-After` header or by the `X-RateLimit-Remaining` header reaching 0 - a positive `X-RateLimit-Remaining` never rules out a secondary rate limit, which the message confirms - falling back to the response message when headers are unavailable) or a 5xx server error. Retries follow the server-advised timeline: `Retry-After` for secondary rate limits, or until the `X-RateLimit-Reset` epoch for primary ones (capped at 60 seconds; advised waits beyond the cap are not retried at all, since retrying before the server allows would be aggressive). When no header advice is available, retries use exponential backoff (3 attempts, 2s/4s delays). Transient results are not cached (unlike permanent errors such as 404 or access-denied 403 responses) so a later caller can succeed once the failure recovers. This makes the experimental `--experimental-strategy` output stable against API bursts and server blips and reduces nondeterministic diffs against classic strategy output. The GitHub SBOM retrieval (`repos/{owner}/{repo}/dependency-graph/sbom`) applies the same retry so a transient failure no longer drops the SBOM phase either - notably, a transient 500 from the dependency-graph endpoint previously made packages that only it discovers (dev tooling such as `black`, `ruff`, `isort`) disappear from the generated CSV.

### Changed
- The composite GitHub Action (`action.yml`) now installs the published `datadog-license-attribution` package from PyPI (pinned to the release version) instead of building from the checked-out source tree. External consumers no longer need the repository source to run the action.

### Added
- New `skip-install` input for the composite GitHub Action. Set to `true` to skip installing from PyPI and use the `dd-license-attribution` already on PATH (e.g. a source build installed by the calling workflow). Defaults to `false`.
- New `package-version` input for the composite GitHub Action. Controls which version of `datadog-license-attribution` is installed from PyPI. Defaults to the pinned release version (`0.8.0`); set to `latest` to install the newest published release. Ignored when `skip-install` is `true`.

## [0.6.0] - 2026-08-11

### Added
- New reusable composite GitHub Action (`action.yml` at the repository root) that regenerates a third-party license SBOM and validates it against a committed `LICENSE-3rdparty.csv` file. It sets up its own Python, Go, Node.js/npm/Yarn, and Rust/dd-rust-license-tool toolchains as needed, installs the pinned tool version, and takes the target as an `owner/name` `repository` input (defaulting to the current repository). It automatically builds a mirror so the branch actually under test (`pull_request` head, merge-queue, or pushed branch) is scanned; when `github-token` is provided, the mirror supports cloning **private repositories**. `pull_request_target` intentionally remains on the base branch to avoid exposing privileged tokens while scanning untrusted code. Additional inputs control `ecosystem`/`package`, the `csv-path` to compare, `--override-spec`, per-strategy enable/disable toggles including `rust-strategy`, `--experimental-strategy`, `--deep-scanning`, `--yarn-subdir`, the `default-branch`, the `github-token`, Python/Go/Node.js/Rust versions (each can be set to `false` to skip the internal toolchain setup when the calling workflow already provides it), and the exact-vs-structural `compare` mode; it exposes `sbom-path` and `matches` outputs. Callers with special needs can supply their own mirror-specification file via `use-mirrors`, whose entries are merged ahead of (and thus take precedence over) the auto-built mirror. Reference it as `DataDog/dd-license-attribution@<ref>`.
- New `yarn-subdir` action input accepts newline-separated paths and forwards each path as a `--yarn-subdir` argument.
- New `--experimental-strategy` flag for `generate-sbom`. When enabled, dependency discovery and metadata extraction run in three phases: pre-finders run once on the root package (e.g. GitHub SBOM, which already returns a full transitive closure); finders run in a fixpoint loop (up to 5 iterations) until the dependency set stabilises; enrichers run once on the complete set. When combined with `--ecosystem`, only the ecosystem-relevant finder is enabled by default; `--no-*` flags still override these defaults. This resolves cases where transitive dependencies discovered by one finder were not explored by other finders.
- New `markdown` value for `generate-sbom --format` to emit Markdown license compliance reports.
- New repeatable `generate-sbom --format` support with `--output-dir` to emit CSV, Markdown, and SPDX report files in one run.
- New `generate-sbom` subcommand with a `--format` option supporting CSV output by default and SPDX 2.3 JSON output via `--format spdx`.
- `generate-sbom-csv` now emits a WARNING for each package whose license value is not a properly written SPDX expression composed entirely of OSI-approved identifiers. Using a non-OSI-approved license may be acceptable depending on your project's requirements. The warning message includes a reference to `generate-overrides` (interactive) and `clean-spdx-id` (AI-assisted) as remediation options.
- Add `--ecosystem go` support for direct Go package/module dependency analysis (e.g., `ddla generate-sbom-csv --ecosystem go github.com/stretchr/testify@v1.9.0`)
- New `--ecosystem` CLI option for `generate-sbom-csv` to accept package names by ecosystem. Supports `npm`, `python`, and `pypi` (e.g., `ddla generate-sbom-csv --ecosystem python --no-gh-auth requests==2.31.0`)
- Support for GitHub renamed/transferred repositories
- Support for Yarn package manager in npm collection
- New `--yarn-subdir` CLI option for specifying subdirectories with additional `yarn.lock` files in monorepos
- New `clean-spdx-id` CLI command to convert long license descriptions to valid SPDX license expressions using LLMs (OpenAI, Anthropic), including support for composite licenses (e.g., "MIT OR Apache-2.0")
- Rust ecosystem support: auto-detect Cargo projects in GitHub URL mode, plus `--ecosystem rust` for direct crate analysis. Delegates to dd-rust-license-tool and honors per-project `license-tool.toml`.
- `--ecosystem rust` now supports binary-only crates by falling back to the published crates.io source archive when Cargo cannot use the crate as a library dependency.

### Changed
- The action's `github-token` input now defaults to empty. Public and untrusted targets run without credentials unless the caller explicitly provides a token.
- The minimum supported Typer version is now 0.27.0.
- Markdown `generate-sbom` reports now show the root package version explicitly, exclude the root package from the dependency table, and include root license and copyright in the summary.
- PyPI collection strategy now performs case-insensitive key matching for project_urls dictionary to better handle different key capitalizations from PyPI metadata
- PyPI package name is now `datadog-license-attribution` to follow Datadog's PyPI packaging conventions. The CLI command name (`dd-license-attribution`) is unchanged.
- `authors` metadata in `pyproject.toml` now lists Datadog, Inc. instead of individual maintainers, and `project.urls` now also sets `Repository`.

### Deprecated
- `generate-sbom-csv` is deprecated in favor of `generate-sbom --format csv`; it still works and emits a deprecation warning.

### Fixed
- Fixed Rust crates.io source archive handling by moving download and extraction logic out of OS adaptors and enforcing bounded decompression before extraction.
- Fixed repeated action invocations overwriting earlier SBOM outputs by creating a unique output file for each invocation.
- Fixed the action's default tokenless mode failing before a scan because it did not pass `--no-gh-auth` when `github-token` was empty.
- Fixed the action requiring `csv-path` to exist during structural-only validation with `compare: false`.
- Fixed `generate-sbom --no-gh-auth` so it ignores a `GITHUB_TOKEN` environment variable instead of using a potentially invalid token.
- Fixed npm ecosystem SBOM generation when `npm list --json` emits warnings on stderr, which previously caused empty CSV output for packages such as `dd-trace`.
- Fixed npm metadata collection using semver ranges instead of resolved versions, causing incorrect or failed npm registry API lookups
- Fixed support for package aliases in both Yarn and npm projects (e.g., `"@datadog/source-map": "npm:source-map@^0.6.0"`). The tool now parses both yarn.lock and package-lock.json files to resolve aliases to their real package names before fetching npm registry metadata, eliminating 404 errors for aliased packages
- Fixed CSV output to use consistent Windows-style line endings (`\r\n`) across all platforms and Python versions, preventing line ending inconsistencies between different Python versions

## [0.5.0] - 2025-10-29

### Added
- New `generate-overrides` CLI command to create valid ddla-overrides files (#124, #115)
- New collection strategy that reads existing LICENSE-3rdparty.csv files (#114)
- Node.js/NPM support for collecting Node.js dependency metadata (#88)
- `--no-scancode-toolkit-strategy` parameter to skip the ScanCode Toolkit strategy (#90)
- `--no-github-sbom-strategy` parameter to skip the GitHub SBOM strategy
- `--use-mirrors` parameter to support alternative repository URLs for source code fetching
- Support for reference mapping for mirror declarations
- Copyright metadata cleanup strategy that eliminates extra whitespace, dates, and copyright strings (#107)
- Custom splitting utility for copyright metadata used in GitHub SBOM and PyPI collection strategies (#111)

### Changed
- Improved UTF encoding handling to support UTF-16 and system default encodings (#106)
- Enhanced NPM strategy to skip projects using workspaces with a warning
- Enhanced NPM strategy to skip execution when package.json is not available
- Improved logging to avoid noisy debug messages from third-party dependencies (#101)
- Improved PyPI strategy metadata extraction to handle packages with None values in project_urls
- Improved PyPI strategy to log warnings when packages return 404 or 503 errors
- Performance improvements by removing repeated HEAD check calls on remote repositories for Go
- Better handling of GitHub API rate limits

### Fixed
- Fixed issues with PyPI metadata extraction for packages with missing information explicitly declared
- Fixed bug where PyPI returns dependency with None as project-urls
- Improved error handling for non-existent repositories
- Fixed copyright metadata output to remove 'ed' suffix when word was 'copyrighted'


## [0.4.0-beta] - 2025-04-10

### Added

- `--no-pypi-strategy` optional parameter in CLI to skip pypi usage when unsupported binary dependencies are required.
- `--no-gopkg-strategy` optional parameter in CLI to skip gopkg usage when unsuppord module definition is part of the dependencies required.
- Warning emited when a dependency includes a License that requires special attention. List of cautionary licenses is defined by config.
- Logging support
- `--override-spec` optional parameter in CLI to specify how to manually override known packages.

## Removed

- Autocomplete support for CLI.

## Changed

- `get-licenses-copyright` CLI was renamed to `dd-license-attribution`.

## [0.3.0-beta] - 2025-03-03

### Added

- Pypi support to augment the dependency metadata.
- Better error message when fetching github-sbom returns is called without proper permissions.

## [0.2.1-beta] - 2025-02-21

### Fixed

- Bug crashing excecution for constructing the wrong path for Go projects which root was nested multiple directories inside the root-project repository.

## [0.2.0-beta] - 2025-02-11

### Added

- New strategy based in GoPkg to replace the GoLicenses one and improve results reliability.

### Changed

- Improvements to CLI argument management.
- Performance improvements to the deep scan file collection logic.
- Consolidating testing adaptors in new module.
- Refactor to consolidate cache and fetching of external artifacts in new artifacts management component.

### Fixed

- Silenced detach head warnings from git calls.
- Pin transitive dependency `beautifulsoup4` since latest version breaks `scancode-toolkit` intermidiate dependency.

### Removed

- GoLicenses based strategy. Use the new GoPkg based strategy which provides more reliable output.

## [0.1.0-beta] - 2025-01-08

### Added

- Initial release with support for github-sbom, scancode-toolkit, repository-metadata, and go-license based strategies.
