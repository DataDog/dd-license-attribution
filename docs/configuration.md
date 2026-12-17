# Tool configuration, metadata overrides, and mirrors

`generate-sbom` and its deprecated `generate-sbom-csv` alias accept an explicit
`--config PATH` and individual settings flags. These settings work with repository,
Go, npm, PyPI (`python` or `pypi`), and Rust scans and all report formats. Runs
without these inputs retain the built-in defaults. The alias always emits CSV.

## Three different files

| Recommended filename | Select with | Format and purpose |
| --- | --- | --- |
| `.ddla-config` | `--config PATH` | Versioned JSON **object** replacing tool defaults |
| `.ddla-overrides` | `--override-spec PATH` | Existing JSON **array** of package-metadata rules |
| `.ddla-mirrors` | `--use-mirrors PATH` | Existing JSON **array** of repository/reference mappings |

These are conventions, not mandatory filenames. Arbitrary paths work. **None is
automatically discovered.** `.ddla-overrides` is still the default *output* name
of `generate-overrides`, not an automatically loaded input. Only `.ddla-config`
requires `schema_version`; do not add it to the existing array formats.

### Tool settings: `.ddla-config`

```json
{
  "schema_version": 1,
  "preset_license_file_locations": ["LICENSE", "COPYING", "LICENSE.txt"],
  "preset_copyright_file_locations": ["NOTICE", "AUTHORS", "COPYRIGHT"],
  "preset_cautionary_licenses": ["GPL", "EUPL", "AGPL", "LGPL"],
  "recognized_licenses": ["MIT", "Apache-2.0", "BSD-3-Clause"],
  "preset_company_suffixes": ["inc", "inc.", "llc", "llc.", "ltd", "ltd."]
}
```

This is an illustrative replacement policy, **not a complete copy of the
built-in defaults**. Every setting is optional: `{"schema_version": 1}` selects
all built-in defaults. The five settings are:

| JSON field | Repeatable value flag | Explicit empty flag | Effect |
| --- | --- | --- | --- |
| `preset_license_file_locations` | `--license-file-location NAME` | `--clear-license-file-locations` | Filenames ScanCode examines for licenses |
| `preset_copyright_file_locations` | `--copyright-file-location NAME` | `--clear-copyright-file-locations` | Filenames ScanCode examines for copyright |
| `preset_cautionary_licenses` | `--cautionary-license PREFIX` | `--clear-cautionary-licenses` | Case-insensitive prefixes that trigger cautionary-license warnings |
| `recognized_licenses` | `--recognized-license ID` | `--clear-recognized-licenses` | SPDX identifiers allowed by the checker's recognized-license policy |
| `preset_company_suffixes` | `--company-suffix SUFFIX` | `--clear-company-suffixes` | Case-insensitive terms protected after commas when splitting PyPI authors and GitHub SBOM copyrights |

Existing ScanCode filename matching is unchanged: names are matched
case-insensitively, without new glob expansion or traversal rules. Nonblank
filename and suffix strings are not trimmed. Lists preserve input order;
recognized identifiers form a set. Recognized identifiers must be individual
license IDs supported by the installed SPDX parser, including supported non-OSI
licenses such as `BUSL-1.1`. Expressions (`MIT OR Apache-2.0`), exception-only
identifiers, custom `LicenseRef-...` values, parentheses, and surrounding
whitespace are not accepted as settings identifiers. Supported casing and
aliases are canonicalized to the parser's keys (for example `mit` becomes `MIT`
and `GPL-2.0+` becomes `GPL-2.0-or-later`). Built-in defaults are not revalidated
against the installed parser, so copying every built-in identifier into an
explicit policy may fail if the parser does not support one of them.

### Replacement and precedence

Each field resolves independently: **CLI flags → file field → built-in default**.
A selection replaces the entire lower-priority list; it never appends to it.
Omitting a field inherits it. JSON `[]` or a matching clear flag selects an
explicitly empty collection. Repeated value flags form one ordered replacement:

```bash
dd-license-attribution generate-sbom https://github.com/owner/repo \
  --recognized-license MIT --recognized-license Apache-2.0 \
  --clear-cautionary-licenses
```

A value flag and its matching clear flag conflict. Overrides apply only to this
invocation; they do not mutate defaults for later runs.

**Review replacement lists carefully.** Reducing filename lists can reduce
attribution extraction. Empty filename lists scan no matching files; they do
not enable deep scanning. Removing cautionary prefixes suppresses warnings.
Empty recognized policy warns for every nonempty license expression; selecting
an identifier permits it under that policy and does **not** certify OSI approval
or legal compatibility. Replacing company suffixes can change attribution
splitting. A custom recognized policy uses policy-specific diagnostics; the
default OSI-approved diagnostic is unchanged.

`--deep-scanning` continues to scan without filename filters. Valid filename
settings in the file are ignored in that mode, but still validated. Explicit
filename value **or clear** flags conflict with `--deep-scanning`, even when
`--no-scancode-strategy` is also supplied. Other settings continue to apply.

### Validation and versioning

The entire selected settings file is validated before precedence is applied,
even for fields shadowed by CLI values or ignored during deep scanning. Invalid
JSON, duplicate keys, unknown keys, nonstandard constants (`NaN`, `Infinity`),
missing or unsupported versions, `null`, wrong types, blank entries, and invalid
recognized IDs are rejected. `schema_version` must be the exact integer `1`,
not `true`, `1.0`, or `"1"`. Errors name the file/flag and field where applicable,
go to stderr, and exit nonzero without generating a report.

Settings, mirrors, and metadata overrides are loaded before package resolution,
repository probing, strategy setup, or collection. Existing cache-option
callbacks can still validate or create a cache directory before this step. The
legacy mirror/override parsers retain their existing acceptance semantics.

Future incompatible changes require a new schema version and an explicit
compatibility or migration decision. Compatible additions may keep version 1;
older binaries reject unknown keys rather than silently ignoring them. DDLA
never silently rewrites settings files. To recover, correct or omit the file
or remove the overriding flags; no migration or discovery is performed.

### Metadata rules: `.ddla-overrides`

```json
[
  {
    "override_type": "replace",
    "target": {"component": "example-package"},
    "replacement": {
      "name": "example-package",
      "version": "1.0.0",
      "origin": "https://github.com/example/package",
      "license": ["MIT"],
      "copyright": ["Example Authors"]
    }
  }
]
```

See the [override guide](overrides.md) for add/remove/replace semantics. Rules
change metadata **between collection phases**, not just at the end: after
pre-finders, after each finder iteration, and after each enricher (when those
stages run). A replacement can therefore affect later collection and checking.

### Source mappings: `.ddla-mirrors`

```json
[
  {
    "original_url": "https://github.com/example/package",
    "mirror_url": "https://github.com/your-org/package-mirror",
    "ref_mapping": {"branch:main": "tag:v1.0.0"}
  }
]
```

Mirrors select source repositories and reference mappings. They are not
metadata-replacement rules. Existing first-matching-mirror behavior is
unchanged. GitHub's repository-wide dependency graph is skipped when a mirror
remaps the default branch to another ref; source-based strategies still run.

### Combined invocation

```bash
dd-license-attribution generate-sbom https://github.com/example/package \
  --config .ddla-config \
  --use-mirrors .ddla-mirrors \
  --override-spec .ddla-overrides \
  --cautionary-license GPL \
  --cautionary-license AGPL
```

Here the two cautionary flags replace just that field from the settings file.
There is **no precedence ranking among the three files**: settings control
scanning/checking, mirrors control source retrieval, and metadata rules are
interleaved with collection. Finally, the license checker evaluates the
resulting metadata using the resolved cautionary and recognized collections.

## GitHub Action and Rust configuration

The existing composite Action's `use-mirrors` input merges user entries ahead
of its auto-built repository mirror, so user entries take precedence for
matching URLs while the generated entry remains a fallback. In ecosystem mode,
that input is passed verbatim without an auto-built repository mirror. The
Action can map the repository's default branch to the branch under test; the
GitHub SBOM strategy then skips the default-branch graph. The Action's existing
`override-spec` input remains a metadata-rules input. This CLI feature does not
add Action settings inputs; use the CLI directly for `--config` and the new
flags.

Rust's `license-tool.toml` is a **separate** configuration consumed by
`dd-rust-license-tool` in the target repository. Its existing automatic handling
is not discovery of any DDLA file and is unchanged by `--config`.
