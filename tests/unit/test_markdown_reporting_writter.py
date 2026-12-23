# SPDX-License-Identifier: Apache-2.0
#
# Unless explicitly stated otherwise all files in this repository are licensed under the Apache License Version 2.0.
#
# This product includes software developed at Datadog (https://www.datadoghq.com/).
# Copyright 2026-present Datadog, Inc.

from datetime import datetime

import pytest

from dd_license_attribution.metadata_collector.metadata import Metadata
from dd_license_attribution.report_generator.writters.markdown_reporting_writter import (
    MarkdownReportingWritter,
)


def test_markdown_reporting_writter_writes_combined_metadata_table() -> None:
    metadata = [
        Metadata(
            name="root-project",
            version="1.0.0",
            origin="https://github.com/example/root-project",
            local_src_path=None,
            license=["MIT"],
            copyright=["Copyright root"],
        ),
        Metadata(
            name="dep|alpha",
            version="1.0.0",
            origin="git+ssh://git@github.com/example/dep|alpha.git",
            local_src_path=None,
            license=["MIT"],
            copyright=["Copyright | alpha"],
        ),
        Metadata(
            name="dep|alpha",
            version="1.0.0",
            origin="git+ssh://git@github.com/example/dep|alpha.git",
            local_src_path=None,
            license=["Apache-2.0"],
            copyright=["Copyright beta"],
        ),
        Metadata(
            name="z-dep",
            version="2.0.0",
            origin="git://github.com/example/z-dep.git",
            local_src_path=None,
            license=["BSD-3-Clause"],
            copyright=["Copyright z"],
        ),
    ]

    markdown_report_writter = MarkdownReportingWritter(
        document_name="root-project@1.0.0",
        ecosystem="npm",
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )

    markdown = markdown_report_writter.write(metadata)

    expected = "\n".join(
        [
            "# License Compliance Report: root-project",
            "",
            "| Field | Value |",
            "| --- | --- |",
            "| Package | `root-project` |",
            "| Version | 1.0.0 |",
            "| Ecosystem | npm |",
            "| Date | 2026-06-24 |",
            "| Dependencies | 2 |",
            "| License | ['MIT'] |",
            "| Copyright | ['Copyright root'] |",
            "",
            "## Third-Party Dependencies",
            "",
            "| Component | Origin | License | Copyright |",
            "| --- | --- | --- | --- |",
            "| dep\\|alpha | git+ssh://git@github.com/example/dep\\|alpha.git | "
            "['Apache-2.0', 'MIT'] | "
            "['Copyright beta', 'Copyright \\| alpha'] |",
            "| z-dep | git://github.com/example/z-dep.git | "
            "['BSD-3-Clause'] | ['Copyright z'] |",
            "",
        ]
    )
    assert markdown == expected


def test_markdown_reporting_writter_escapes_underscores_in_dependency_cells() -> None:
    metadata = [
        Metadata(
            name="root_project",
            version="1.0.0",
            origin="https://github.com/example/root_project",
            local_src_path=None,
            license=["MIT"],
            copyright=["Copyright root"],
        ),
        Metadata(
            name="dep_alpha",
            version="1.0.0",
            origin="https://github.com/example/dep_alpha",
            local_src_path=None,
            license=["MIT_License"],
            copyright=["Copyright dep_alpha"],
        ),
    ]
    markdown_report_writter = MarkdownReportingWritter(
        document_name="root_project@1.0.0",
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )

    markdown = markdown_report_writter.write(metadata)

    assert "| Package | `root_project` |" in markdown
    assert (
        "| dep\\_alpha | https://github.com/example/dep\\_alpha | "
        "['MIT\\_License'] | ['Copyright dep\\_alpha'] |"
    ) in markdown


def test_markdown_reporting_writter_matches_pypi_exact_version_spec_root() -> None:
    metadata = [
        Metadata(
            name="requests",
            version="2.31.0",
            origin="https://github.com/psf/requests",
            local_src_path=None,
            license=["Apache-2.0"],
            copyright=["Python Software Foundation"],
        ),
        Metadata(
            name="urllib3",
            version="2.2.0",
            origin="https://github.com/urllib3/urllib3",
            local_src_path=None,
            license=["MIT"],
            copyright=["urllib3 contributors"],
        ),
    ]
    markdown_report_writter = MarkdownReportingWritter(
        document_name="Requests==2.31.0",
        ecosystem="pypi",
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )

    markdown = markdown_report_writter.write(metadata)

    assert markdown.startswith("# License Compliance Report: requests\n")
    assert "| Package | `requests` |" in markdown
    assert "| Version | 2.31.0 |" in markdown
    assert "| Dependencies | 1 |" in markdown
    assert "| License | ['Apache-2.0'] |" in markdown
    assert "| requests | https://github.com/psf/requests |" not in markdown
    assert (
        "| urllib3 | https://github.com/urllib3/urllib3 | "
        "['MIT'] | ['urllib3 contributors'] |"
    ) in markdown


def test_markdown_reporting_writter_matches_rust_requirement_root_by_name() -> None:
    metadata = [
        Metadata(
            name="serde",
            version="1.0.228",
            origin="https://github.com/serde-rs/serde",
            local_src_path=None,
            license=["MIT OR Apache-2.0"],
            copyright=["Serde Developers"],
        ),
        Metadata(
            name="serde_derive",
            version="1.0.228",
            origin="https://github.com/serde-rs/serde",
            local_src_path=None,
            license=["MIT OR Apache-2.0"],
            copyright=["Serde Developers"],
        ),
    ]
    markdown_report_writter = MarkdownReportingWritter(
        document_name="serde@1.0",
        ecosystem="rust",
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )

    markdown = markdown_report_writter.write(metadata)

    assert markdown.startswith("# License Compliance Report: serde\n")
    assert "| Package | `serde` |" in markdown
    assert "| Version | 1.0.228 |" in markdown
    assert "| Dependencies | 1 |" in markdown
    assert "| License | ['MIT OR Apache-2.0'] |" in markdown
    assert "| serde | https://github.com/serde-rs/serde |" not in markdown
    assert (
        "| serde\\_derive | https://github.com/serde-rs/serde | "
        "['MIT OR Apache-2.0'] | ['Serde Developers'] |"
    ) in markdown


def test_markdown_reporting_writter_matches_exact_rust_version_root() -> None:
    metadata = [
        Metadata(
            name="serde",
            version="1.0.228",
            origin="https://github.com/serde-rs/serde/v1",
            local_src_path=None,
            license=["MIT OR Apache-2.0"],
            copyright=["Serde Developers"],
        ),
        Metadata(
            name="serde",
            version="1.0.229",
            origin="https://github.com/serde-rs/serde/v2",
            local_src_path=None,
            license=["MIT"],
            copyright=["Serde Developers 2"],
        ),
    ]
    markdown_report_writter = MarkdownReportingWritter(
        document_name="serde@1.0.229",
        ecosystem="rust",
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )

    markdown = markdown_report_writter.write(metadata)

    assert markdown.startswith("# License Compliance Report: serde\n")
    assert "| Package | `serde` |" in markdown
    assert "| Version | 1.0.229 |" in markdown
    assert "| Dependencies | 1 |" in markdown
    assert "| License | ['MIT'] |" in markdown
    assert "| serde | https://github.com/serde-rs/serde/v2 |" not in markdown
    assert (
        "| serde | https://github.com/serde-rs/serde/v1 | "
        "['MIT OR Apache-2.0'] | ['Serde Developers'] |"
    ) in markdown


def test_markdown_reporting_writter_does_not_guess_ambiguous_rust_root_by_name() -> (
    None
):
    metadata = [
        Metadata(
            name="serde",
            version="1.0.228",
            origin="https://github.com/serde-rs/serde/v1",
            local_src_path=None,
            license=["MIT OR Apache-2.0"],
            copyright=["Serde Developers"],
        ),
        Metadata(
            name="serde",
            version="1.0.229",
            origin="https://github.com/serde-rs/serde/v2",
            local_src_path=None,
            license=["MIT"],
            copyright=["Serde Developers 2"],
        ),
    ]
    markdown_report_writter = MarkdownReportingWritter(
        document_name="serde@^1.0",
        ecosystem="rust",
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )

    markdown = markdown_report_writter.write(metadata)

    assert markdown.startswith("# License Compliance Report: serde\n")
    assert "| Package | `serde` |" in markdown
    assert "| Version | ^1.0 |" in markdown
    assert "| Dependencies | 2 |" in markdown
    assert "| License | [] |" in markdown
    assert (
        "| serde | https://github.com/serde-rs/serde/v1 | "
        "['MIT OR Apache-2.0'] | ['Serde Developers'] |"
    ) in markdown
    assert (
        "| serde | https://github.com/serde-rs/serde/v2 | "
        "['MIT'] | ['Serde Developers 2'] |"
    ) in markdown


def test_markdown_reporting_writter_uses_defaults_for_empty_metadata() -> None:
    markdown_report_writter = MarkdownReportingWritter(
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )

    markdown = markdown_report_writter.write([])

    expected = "\n".join(
        [
            "# License Compliance Report: sbom",
            "",
            "| Field | Value |",
            "| --- | --- |",
            "| Package | `sbom` |",
            "| Version |  |",
            "| Ecosystem | N/A |",
            "| Date | 2026-06-24 |",
            "| Dependencies | 0 |",
            "| License | [] |",
            "| Copyright | [] |",
            "",
            "## Third-Party Dependencies",
            "",
            "| Component | Origin | License | Copyright |",
            "| --- | --- | --- | --- |",
            "",
        ]
    )
    assert markdown == expected


def test_markdown_reporting_writter_uses_first_metadata_name_and_empty_none_cells() -> (
    None
):
    metadata = [
        Metadata(
            name="root-project",
            version="1.0.0",
            origin="https://github.com/example/root-project",
            local_src_path=None,
            license=["MIT"],
            copyright=["Copyright root"],
        ),
        Metadata(
            name=None,
            version=None,
            origin=None,
            local_src_path=None,
            license=[],
            copyright=[],
        ),
    ]
    markdown_report_writter = MarkdownReportingWritter(
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )

    markdown = markdown_report_writter.write(metadata)

    assert markdown.startswith("# License Compliance Report: root-project\n")
    assert "| Dependencies | 1 |" in markdown
    assert "| License | ['MIT'] |" in markdown
    assert "| Copyright | ['Copyright root'] |" in markdown
    assert "|  |  | [] | [] |" in markdown


def test_markdown_reporting_writter_handles_scoped_packages_and_preserves_origins() -> (
    None
):
    metadata = [
        Metadata(
            name="@scope/root",
            version="1.2.3",
            origin="github.com/scope/root",
            local_src_path=None,
            license=["Apache-2.0"],
            copyright=["Scope"],
        ),
        Metadata(
            name="dep-a",
            version="1.0.0",
            origin="git@github.com:example/dep-a.git",
            local_src_path=None,
            license=["MIT"],
            copyright=[],
        ),
        Metadata(
            name="dep-b",
            version="2.0.0",
            origin="git+https://github.com/example/dep-b.git",
            local_src_path=None,
            license=["BSD-3-Clause"],
            copyright=[],
        ),
        Metadata(
            name="dep-c",
            version="3.0.0",
            origin="github.com/example/dep-c",
            local_src_path=None,
            license=["ISC"],
            copyright=[],
        ),
    ]
    markdown_report_writter = MarkdownReportingWritter(
        document_name="@scope/root@1.2.3",
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )

    markdown = markdown_report_writter.write(metadata)

    assert markdown.startswith("# License Compliance Report: @scope/root\n")
    assert "| Version | 1.2.3 |" in markdown
    assert "| dep-a | git@github.com:example/dep-a.git | ['MIT'] | [] |" in markdown
    assert (
        "| dep-b | git+https://github.com/example/dep-b.git | ['BSD-3-Clause'] | [] |"
    ) in markdown
    assert "| dep-c | github.com/example/dep-c | ['ISC'] | [] |" in markdown


def test_markdown_reporting_writter_preserves_unsplit_document_names() -> None:
    git_markdown_report_writter = MarkdownReportingWritter(
        document_name="git@github.com:example/root",
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )
    malformed_markdown_report_writter = MarkdownReportingWritter(
        document_name="root@",
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )

    git_markdown = git_markdown_report_writter.write([])
    malformed_markdown = malformed_markdown_report_writter.write([])

    assert git_markdown.startswith(
        "# License Compliance Report: git@github.com:example/root\n"
    )
    assert "| Package | `git@github.com:example/root` |" in git_markdown
    assert "| Version |  |" in git_markdown
    assert malformed_markdown.startswith("# License Compliance Report: root@\n")
    assert "| Package | `root@` |" in malformed_markdown
    assert "| Version |  |" in malformed_markdown


def test_markdown_reporting_writter_resolves_go_root_row_ignoring_case() -> None:
    metadata = [
        Metadata(
            name="github.com/datadog/lib",
            version="v1.2.3",
            origin="https://github.com/DataDog/lib",
            local_src_path=None,
            license=["MIT"],
            copyright=["DataDog, Inc."],
        ),
        Metadata(
            name="github.com/spf13/cobra",
            version="v1.8.0",
            origin="https://github.com/spf13/cobra",
            local_src_path=None,
            license=["Apache-2.0"],
            copyright=["Cobra authors"],
        ),
    ]
    markdown_report_writter = MarkdownReportingWritter(
        document_name="github.com/DataDog/lib",
        ecosystem="go",
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )

    markdown = markdown_report_writter.write(metadata)

    assert markdown.startswith("# License Compliance Report: github.com/datadog/lib\n")
    assert "| Package | `github.com/datadog/lib` |" in markdown
    assert "| Version | v1.2.3 |" in markdown
    assert "| Dependencies | 1 |" in markdown
    assert "| License | ['MIT'] |" in markdown
    # The case-differing root row is consumed as the document root instead of
    # being reported as its own dependency.
    assert "| github.com/datadog/lib |" not in markdown
    assert (
        "| github.com/spf13/cobra | https://github.com/spf13/cobra | "
        "['Apache-2.0'] | ['Cobra authors'] |"
    ) in markdown


def test_markdown_reporting_writter_go_root_prefers_exact_case_over_sorted_variant() -> (
    None
):
    """A case-variant Go row must not win the root when an exact row exists.

    Rows sort by component and uppercase sorts first, so a variant like
    `github.com/DataDog/lib` is encountered before the exact-case row for a
    lowercase document name; the exact-case row must still become the root.
    """
    metadata = [
        Metadata(
            name="github.com/DataDog/lib",
            version="v1.0.0",
            origin="https://github.com/DataDog/lib",
            local_src_path=None,
            license=["BSD-3-Clause"],
            copyright=["Variant Corp"],
        ),
        Metadata(
            name="github.com/datadog/lib",
            version="v1.0.0",
            origin="https://github.com/DataDog/lib",
            local_src_path=None,
            license=["MIT"],
            copyright=["DataDog, Inc."],
        ),
    ]
    markdown_report_writter = MarkdownReportingWritter(
        document_name="github.com/datadog/lib",
        ecosystem="go",
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )

    markdown = markdown_report_writter.write(metadata)

    assert markdown.startswith("# License Compliance Report: github.com/datadog/lib\n")
    assert "| Package | `github.com/datadog/lib` |" in markdown
    assert "| Version | v1.0.0 |" in markdown
    assert "| License | ['MIT'] |" in markdown
    # The exact-case row is the root; the variant row stays a dependency.
    assert "| Dependencies | 1 |" in markdown
    assert (
        "| github.com/DataDog/lib | https://github.com/DataDog/lib | "
        "['BSD-3-Clause'] | ['Variant Corp'] |"
    ) in markdown


def test_markdown_reporting_writter_go_root_without_any_match_falls_back_to_document_name() -> (
    None
):
    """A Go document whose package matches no row keeps the document name as root.

    This exercises the full exhaustion of the case-insensitive fallback pass:
    every row fails both the exact pass and the case-insensitive pass, so no
    row is consumed as the root and every row stays a dependency.
    """
    metadata = [
        Metadata(
            name="github.com/spf13/cobra",
            version="v1.8.0",
            origin="https://github.com/spf13/cobra",
            local_src_path=None,
            license=["Apache-2.0"],
            copyright=["Cobra authors"],
        ),
        Metadata(
            name="github.com/DataDog/lib",
            version="v1.0.0",
            origin="https://github.com/DataDog/lib",
            local_src_path=None,
            license=["BSD-3-Clause"],
            copyright=["Variant Corp"],
        ),
    ]
    markdown_report_writter = MarkdownReportingWritter(
        document_name="github.com/unknown/lib",
        ecosystem="go",
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )

    markdown = markdown_report_writter.write(metadata)

    assert markdown.startswith("# License Compliance Report: github.com/unknown/lib\n")
    assert "| Package | `github.com/unknown/lib` |" in markdown
    assert "| Dependencies | 2 |" in markdown


def test_markdown_reporting_writter_go_root_fallback_honors_document_version() -> None:
    """The case-insensitive Go root fallback applies the document's version check.

    A document name carrying a version must only claim a fallback row whose
    version equals it, so the row's license reaches the report instead of an
    empty root package.
    """
    metadata = [
        Metadata(
            name="github.com/datadog/lib",
            version="v1.2.3",
            origin="https://github.com/DataDog/lib",
            local_src_path=None,
            license=["MIT"],
            copyright=["DataDog, Inc."],
        ),
    ]
    markdown_report_writter = MarkdownReportingWritter(
        document_name="github.com/DataDog/lib@v1.2.3",
        ecosystem="go",
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )

    markdown = markdown_report_writter.write(metadata)

    assert markdown.startswith("# License Compliance Report: github.com/datadog/lib\n")
    assert "| Package | `github.com/datadog/lib` |" in markdown
    assert "| Version | v1.2.3 |" in markdown
    assert "| License | ['MIT'] |" in markdown


def test_markdown_reporting_writter_rust_root_selection_stays_case_sensitive() -> None:
    metadata = [
        Metadata(
            name="foo",
            version="1.0.0",
            origin="https://github.com/org/foo",
            local_src_path=None,
            license=["Apache-2.0"],
            copyright=["foo authors"],
        ),
        Metadata(
            name="Foo",
            version="1.0.1",
            origin="https://github.com/org/Foo",
            local_src_path=None,
            license=["MIT"],
            copyright=["Foo authors"],
        ),
    ]
    markdown_report_writter = MarkdownReportingWritter(
        document_name="Foo@1.0.1",
        ecosystem="rust",
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )

    markdown = markdown_report_writter.write(metadata)

    assert markdown.startswith("# License Compliance Report: Foo\n")
    assert "| Version | 1.0.1 |" in markdown
    assert "| Dependencies | 1 |" in markdown
    assert "| License | ['MIT'] |" in markdown
    # Rust root selection keeps requiring exact-case equality, so the
    # lowercase foo row stays a dependency instead of hijacking the root.
    assert (
        "| foo | https://github.com/org/foo | ['Apache-2.0'] | ['foo authors'] |"
    ) in markdown


def _repository_root_rows(
    root_name: str, root_origin: str, root_version: str | None
) -> list[Metadata]:
    return [
        Metadata(
            name=root_name,
            version=root_version,
            origin=root_origin,
            local_src_path=None,
            license=["Apache-2.0"],
            copyright=["Owner Inc."],
        ),
        Metadata(
            name="github.com/spf13/cobra",
            version="v1.8.0",
            origin="https://github.com/spf13/cobra",
            local_src_path=None,
            license=["Apache-2.0"],
            copyright=["Cobra authors"],
        ),
    ]


def test_markdown_reporting_writter_repository_document_recovers_recased_root() -> None:
    """A repository URL scan keeps root attribution under go.mod casing.

    Repository scans pass no ecosystem; the root row carries the go.mod
    spelling while the document carries the URL spelling, and the component
    and origin both identify the requested repository ignoring case.
    """
    markdown_report_writter = MarkdownReportingWritter(
        document_name="github.com/Owner/Repo",
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )

    markdown = markdown_report_writter.write(
        _repository_root_rows(
            "github.com/owner/repo", "https://github.com/owner/repo", None
        )
    )

    assert markdown.startswith("# License Compliance Report: github.com/owner/repo\n")
    assert "| Package | `github.com/owner/repo` |" in markdown
    assert "| License | ['Apache-2.0'] |" in markdown
    assert "| Copyright | ['Owner Inc.'] |" in markdown
    assert "| Dependencies | 1 |" in markdown
    assert "| github.com/owner/repo |" not in markdown


@pytest.mark.parametrize(
    ("document_name", "root_name", "root_origin", "root_version"),
    [
        # Not shaped like github.com/owner/repo.
        (
            "github.com/Owner/Repo/sub",
            "github.com/owner/repo/sub",
            "https://github.com/owner/repo/sub",
            None,
        ),
        (
            "example.com/Owner/Repo",
            "example.com/owner/repo",
            "https://example.com/owner/repo",
            None,
        ),
        # The origin does not identify the requested repository.
        (
            "github.com/Owner/Repo",
            "github.com/owner/repo",
            "https://github.com/other/repo",
            None,
        ),
        ("github.com/Owner/Repo", "github.com/owner/repo", None, None),
        # The component does not identify the requested repository.
        (
            "github.com/Owner/Repo",
            "github.com/owner/repo2",
            "https://github.com/owner/repo",
            None,
        ),
        # The document version does not match the row version.
        (
            "github.com/Owner/Repo@v1.0.0",
            "github.com/owner/repo",
            "https://github.com/owner/repo",
            "v2.0.0",
        ),
        # A full URL document is not a bare repository path; the fallback
        # never fires for it.
        (
            "https://github.com/Owner/Repo",
            "github.com/owner/repo",
            "https://github.com/owner/repo",
            None,
        ),
    ],
)
def test_markdown_reporting_writter_repository_fallback_requires_full_identity(
    document_name: str,
    root_name: str,
    root_origin: str | None,
    root_version: str | None,
) -> None:
    """The repository fallback recovers nothing unless every gate holds."""
    markdown_report_writter = MarkdownReportingWritter(
        document_name=document_name,
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )
    rows = _repository_root_rows(root_name, "", root_version)
    rows[0].origin = root_origin

    markdown = markdown_report_writter.write(rows)

    assert "| License | [] |" in markdown
    assert "| Dependencies | 2 |" in markdown


def test_markdown_reporting_writter_repository_fallback_matches_versioned_document() -> (
    None
):
    markdown_report_writter = MarkdownReportingWritter(
        document_name="github.com/Owner/Repo@v2.0.0",
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )

    markdown = markdown_report_writter.write(
        _repository_root_rows(
            "github.com/owner/repo", "https://github.com/owner/repo", "v2.0.0"
        )
    )

    assert "| Version | v2.0.0 |" in markdown
    assert "| License | ['Apache-2.0'] |" in markdown
    assert "| Dependencies | 1 |" in markdown


def test_markdown_reporting_writter_repository_fallback_skips_ambiguous_rows() -> None:
    """Two rows identifying the repository ignoring case recover no root."""
    rows = _repository_root_rows(
        "github.com/owner/repo", "https://github.com/owner/repo", None
    )
    rows.append(
        Metadata(
            name="github.com/OWNER/repo",
            version=None,
            origin="https://github.com/OWNER/repo",
            local_src_path=None,
            license=["MIT"],
            copyright=["Variant Corp"],
        )
    )
    markdown_report_writter = MarkdownReportingWritter(
        document_name="github.com/Owner/Repo",
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )

    markdown = markdown_report_writter.write(rows)

    assert "| License | [] |" in markdown
    assert "| Dependencies | 3 |" in markdown


def test_markdown_reporting_writter_repository_fallback_needs_no_ecosystem() -> None:
    """Documents with an ecosystem never use the repository fallback."""
    markdown_report_writter = MarkdownReportingWritter(
        document_name="github.com/Owner/Repo",
        ecosystem="npm",
        created_at=lambda: datetime(2026, 6, 24, 12, 30, 0),
    )

    markdown = markdown_report_writter.write(
        _repository_root_rows(
            "github.com/owner/repo", "https://github.com/owner/repo", None
        )
    )

    assert "| License | [] |" in markdown
    assert "| Dependencies | 2 |" in markdown
