#!/usr/bin/env python3
"""Verify GL.iNet BSP repository contents against known Rockchip BSP commits.

Usage: uv run python3 scripts/verify_bsp_repos.py [--write]

Clones gl-inet/kernel-4.19 and gl-inet/buildroot-2018 (shallow, no checkout),
records commit metadata, and checks for absence of RM1-specific artifacts
(device trees, defconfigs, board overlays).

With --write, saves results to results/bsp_repos.toml.
Otherwise prints TOML to stdout.
"""

import argparse
import fnmatch
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

import tomlkit


@dataclass(frozen=True)
class RmCheck:
    """Named RM1/vendor file search check for a repository."""

    field_suffix: str
    method_comment: str
    patterns: list[str]
    found_files: list[str]


@dataclass(frozen=True)
class ExtraCheck:
    """Additional repository verification field to emit in TOML."""

    field_suffix: str
    source_comment: str
    method_comment: str
    value: object


# Known Rockchip BSP commit hashes.
# Source: samueldr's diff analysis (KERNEL_DIFF_GIST below) compared GL.iNet's
# squashed commit against the Rockchip SDK release and found near-identical content.
# The Rockchip BSP SDK is distributed privately to partners; these commits are NOT
# reachable from the public rockchip-linux/kernel GitHub repo, so automated
# verification against upstream is not feasible.
KERNEL_BSP_COMMIT = "cc9228323509bf2bd59ed73ade9dd3276c97549c"
BUILDROOT_BSP_COMMIT = "a439fb32a06a78a2283aa03e32cabb6e531e73bd"

# Known tree SHAs from GL.iNet repos (content-addressable).
# If these change on a future run, GL.iNet has modified their repos again.
# Original Jan 2026 baseline SHAs (unmodified BSP):
#   kernel-4.19:    1dc3d7b37ac2410a89b20d376c3c43012f7baa24
#   buildroot-2018: 7c66b4fcb991a19aed0d51bdfa7ab77c27b08bc8
# Updated Sep 2026 SHAs (after RM1 DTS/defconfig & board/rockchip force-pushes):
KERNEL_KNOWN_TREE_SHA = "8c383d4808c089748259ecfc33c602d9c8a679e2"
BUILDROOT_KNOWN_TREE_SHA = "09c404fb472b218b4d773c963fa6dfb1ab265f79"

# Repository URLs
KERNEL_REPO_URL = "https://github.com/gl-inet/kernel-4.19.git"
BUILDROOT_REPO_URL = "https://github.com/gl-inet/buildroot-2018.git"
SDK_REPO_URL = "https://github.com/gl-inet/glkvm-opensdk-rv1126.git"

# External verification references
KERNEL_ISSUE_URL = "https://github.com/gl-inet/kernel-4.19/issues/1"
BUILDROOT_ISSUE_URL = "https://github.com/gl-inet/buildroot-2018/issues/1"
KERNEL_DIFF_GIST = "https://gist.github.com/samueldr/b68142df0b7843263294e913fee4f037"

# Patterns for RM1-specific files
KERNEL_RM1_DTS_PATTERNS = [
    "arch/arm/boot/dts/*rm1*",
    "arch/arm/boot/dts/*glrm1*",
    "arch/arm/boot/dts/*gl-rm1*",
]
KERNEL_RM1_DEFCONFIG_PATTERNS = [
    "arch/arm/configs/*rm1*",
    "arch/arm/configs/*glrm1*",
    "arch/arm/configs/*gl_rm1*",
]
BUILDROOT_RM1_DEFCONFIG_PATTERNS = [
    "configs/*rm1*",
    "configs/*glrm1*",
    "configs/*gl_rm1*",
]
# Broad GL.iNet search patterns (case-insensitive via fnmatch)
GLINET_PATTERNS = [
    "*gl-inet*",
    "*glinet*",
    "*gl_inet*",
]


def git(*args: str, cwd: Path | None = None) -> str:
    """Run a git command and return stdout."""
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def clone_shallow(url: str, dest: Path) -> None:
    """Shallow clone (depth=2) without checkout so commit_count distinguishes 1 vs >1 commits."""
    git("clone", "--depth=2", "--no-checkout", "--filter=blob:none", url, str(dest))


def get_commit_info(repo: Path) -> dict[str, str]:
    """Get HEAD commit metadata."""
    fmt = "%H%n%an%n%ae%n%aI%n%s%n%T"
    output = git("log", "-1", f"--format={fmt}", cwd=repo)
    lines = output.split("\n")
    return {
        "commit": lines[0],
        "author_name": lines[1],
        "author_email": lines[2],
        "author_date": lines[3],
        "subject": lines[4],
        "tree_sha": lines[5],
    }


def list_files(repo: Path) -> list[str]:
    """List all files in HEAD tree without checking out."""
    output = git("ls-tree", "-r", "--name-only", "HEAD", cwd=repo)
    return output.split("\n") if output else []


def count_commits(repo: Path) -> int:
    """Count commits reachable from HEAD (may be limited by clone depth)."""
    return int(git("rev-list", "--count", "HEAD", cwd=repo))


def find_matching(files: list[str], patterns: list[str]) -> list[str]:
    """Find files matching any of the given glob patterns."""
    matches = []
    for f in files:
        if any(fnmatch.fnmatch(f.lower(), p) for p in patterns):
            matches.append(f)
    return sorted(matches)


def list_defconfigs(files: list[str], prefix: str) -> list[str]:
    """List existing defconfig files under a prefix."""
    return sorted(f for f in files if f.startswith(prefix) and "defconfig" in f)


def repo_name_from_url(url: str) -> str:
    """Extract repository name from a git URL."""
    path = PurePosixPath(urlparse(url).path)
    return path.stem  # strips .git suffix and returns last component


def verify_repo(url: str, tmpdir: str) -> tuple[dict[str, str], list[str], int]:
    """Clone and return (commit_info, file_list, commit_count)."""
    name = repo_name_from_url(url)
    repo = Path(tmpdir) / name
    print(f"Cloning {url} ...", file=sys.stderr)
    clone_shallow(url, repo)
    info = get_commit_info(repo)
    files = list_files(repo)
    count = count_commits(repo)
    print(f"  HEAD: {info['commit']}", file=sys.stderr)
    print(f"  Tree: {info['tree_sha']}", file=sys.stderr)
    print(f"  Author: {info['author_name']} <{info['author_email']}>", file=sys.stderr)
    print(f"  Date: {info['author_date']}", file=sys.stderr)
    print(f"  Subject: {info['subject']}", file=sys.stderr)
    print(f"  Commits: {count}", file=sys.stderr)
    print(f"  Files: {len(files)}", file=sys.stderr)
    return info, files, count


def add_repo_section(
    doc: tomlkit.TOMLDocument,
    prefix: str,
    label: str,
    url: str,
    bsp_commit: str,
    issue_url: str,
    info: dict[str, str],
    files: list[str],
    commit_count: int,
    rm1_checks: list[RmCheck],
    extra_checks: list[ExtraCheck] | None = None,
) -> None:
    """Add a repository verification section to the TOML document."""
    doc.add(tomlkit.comment(f"--- {label} ---"))
    doc.add(tomlkit.nl())

    doc.add(tomlkit.comment("Source: GitHub repository"))
    doc.add(tomlkit.comment("Method: constant"))
    doc[f"{prefix}_repo_url"] = url.removesuffix(".git")
    doc[f"{prefix}_issue_url"] = issue_url

    doc.add(tomlkit.nl())
    doc.add(tomlkit.comment("Source: git log -1"))
    doc.add(tomlkit.comment("Method: shallow clone, read commit metadata"))
    doc[f"{prefix}_head_commit"] = info["commit"]
    doc[f"{prefix}_tree_sha"] = info["tree_sha"]
    doc[f"{prefix}_commit_author"] = f"{info['author_name']} <{info['author_email']}>"
    doc[f"{prefix}_commit_date"] = info["author_date"]
    doc[f"{prefix}_commit_subject"] = info["subject"]
    doc[f"{prefix}_commit_count"] = commit_count

    doc.add(tomlkit.nl())
    doc.add(tomlkit.comment("Source: compare HEAD with known Rockchip BSP commit"))
    doc.add(tomlkit.comment("Method: GL.iNet squashed BSP into single commit; content equivalence"))
    doc.add(tomlkit.comment("verified externally via diff (see issue_url)"))
    doc[f"{prefix}_bsp_reference_commit"] = bsp_commit
    doc[f"{prefix}_is_squashed_import"] = commit_count == 1

    for rm_check in rm1_checks:
        doc.add(tomlkit.nl())
        doc.add(tomlkit.comment("Source: git ls-tree -r HEAD | fnmatch"))
        doc.add(tomlkit.comment(f"Method: {rm_check.method_comment}"))
        doc[f"{prefix}_{rm_check.field_suffix}_found"] = len(rm_check.found_files) > 0
        doc[f"{prefix}_{rm_check.field_suffix}_files"] = rm_check.found_files

    if extra_checks:
        for extra_check in extra_checks:
            doc.add(tomlkit.nl())
            doc.add(tomlkit.comment(f"Source: {extra_check.source_comment}"))
            doc.add(tomlkit.comment(f"Method: {extra_check.method_comment}"))
            doc[f"{prefix}_{extra_check.field_suffix}"] = extra_check.value

    doc.add(tomlkit.nl())
    doc[f"{prefix}_total_files"] = len(files)


def _latest_commit_timestamp(dates: list[str]) -> str:
    """Return the latest ISO-8601 commit date normalized to UTC."""
    parsed: list[datetime] = []
    for raw in dates:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        parsed.append(dt.astimezone(UTC))
    return max(parsed).isoformat()


def _add_sdk_section(
    doc: tomlkit.TOMLDocument,
    s_info: dict[str, str],
    s_files: list[str],
    s_count: int,
) -> None:
    """Append gl-inet/glkvm-opensdk-rv1126 verification fields to *doc*."""
    s_toolchains = sorted(
        {
            PurePosixPath(f).parts[1]
            for f in s_files
            if f.startswith("toolchain/") and len(PurePosixPath(f).parts) > 2  # noqa: PLR2004
        }
    )
    s_has_build_script = "build.sh" in s_files
    s_has_update_sources = "update_sources.sh" in s_files
    s_uboot_present = any(f.startswith(("u-boot/", "uboot/")) for f in s_files)

    doc.add(tomlkit.comment("--- OpenSDK Repository (gl-inet/glkvm-opensdk-rv1126) ---"))
    doc.add(tomlkit.nl())
    doc.add(tomlkit.comment("Source: GitHub repository"))
    doc.add(tomlkit.comment("Method: constant"))
    doc["sdk_repo_url"] = SDK_REPO_URL.removesuffix(".git")

    doc.add(tomlkit.nl())
    doc.add(tomlkit.comment("Source: git log -1"))
    doc.add(tomlkit.comment("Method: shallow clone, read commit metadata"))
    doc["sdk_head_commit"] = s_info["commit"]
    doc["sdk_tree_sha"] = s_info["tree_sha"]
    doc["sdk_commit_author"] = f"{s_info['author_name']} <{s_info['author_email']}>"
    doc["sdk_commit_date"] = s_info["author_date"]
    doc["sdk_commit_subject"] = s_info["subject"]
    doc["sdk_commit_count"] = s_count

    doc.add(tomlkit.nl())
    doc.add(tomlkit.comment("Source: git ls-tree -r HEAD"))
    doc.add(tomlkit.comment("Method: inspect SDK build scripts, toolchains, and u-boot directory"))
    doc["sdk_has_build_script"] = s_has_build_script
    doc["sdk_has_update_sources"] = s_has_update_sources
    doc["sdk_toolchains"] = s_toolchains
    doc["sdk_uboot_present"] = s_uboot_present
    doc["sdk_total_files"] = len(s_files)


def build_toml(timestamp: str | None = None) -> str:
    """Run verification and return deterministic TOML string.

    When *timestamp* is omitted, the header records the latest upstream commit
    timestamp across the verified repositories so repeated runs against
    unchanged repos produce byte-for-byte identical output.
    """
    with tempfile.TemporaryDirectory(prefix="bsp_verify_") as tmpdir:
        k_info, k_files, k_count = verify_repo(KERNEL_REPO_URL, tmpdir)
        b_info, b_files, b_count = verify_repo(BUILDROOT_REPO_URL, tmpdir)
        s_info, s_files, s_count = verify_repo(SDK_REPO_URL, tmpdir)

    doc = tomlkit.document()
    doc.add(tomlkit.comment("BSP repository verification results"))
    if timestamp is not None:
        doc.add(tomlkit.comment(f"Generated: {timestamp}"))
    else:
        latest = _latest_commit_timestamp(
            [k_info["author_date"], b_info["author_date"], s_info["author_date"]]
        )
        doc.add(tomlkit.comment(f"Latest upstream commit: {latest}"))
    doc.add(
        tomlkit.comment(
            "Method: git clone --depth=2 --no-checkout --filter=blob:none, git ls-tree -r HEAD"
        )
    )
    doc.add(tomlkit.nl())

    # --- Kernel ---
    k_tree_unchanged = k_info["tree_sha"] == KERNEL_KNOWN_TREE_SHA
    if not k_tree_unchanged:
        print(
            f"  WARNING: tree SHA changed! expected {KERNEL_KNOWN_TREE_SHA}, "
            f"got {k_info['tree_sha']}",
            file=sys.stderr,
        )
    k_rm1_dts = find_matching(k_files, KERNEL_RM1_DTS_PATTERNS)
    k_rm1_defconfig = find_matching(k_files, KERNEL_RM1_DEFCONFIG_PATTERNS)
    k_glinet_files = find_matching(k_files, GLINET_PATTERNS)
    k_rv1126_defconfigs = list_defconfigs(k_files, "arch/arm/configs/rv1126")

    add_repo_section(
        doc,
        prefix="kernel",
        label="Kernel Repository (gl-inet/kernel-4.19)",
        url=KERNEL_REPO_URL,
        bsp_commit=KERNEL_BSP_COMMIT,
        issue_url=KERNEL_ISSUE_URL,
        info=k_info,
        files=k_files,
        commit_count=k_count,
        rm1_checks=[
            RmCheck(
                field_suffix="rm1_dts",
                method_comment="search for RM1 device tree sources",
                patterns=KERNEL_RM1_DTS_PATTERNS,
                found_files=k_rm1_dts,
            ),
            RmCheck(
                field_suffix="rm1_defconfig",
                method_comment="search for RM1 kernel defconfig",
                patterns=KERNEL_RM1_DEFCONFIG_PATTERNS,
                found_files=k_rm1_defconfig,
            ),
            RmCheck(
                field_suffix="glinet_files",
                method_comment="search for GL.iNet-specific files",
                patterns=GLINET_PATTERNS,
                found_files=k_glinet_files,
            ),
        ],
        extra_checks=[
            ExtraCheck(
                field_suffix="rv1126_defconfigs",
                source_comment="git ls-tree -r HEAD",
                method_comment="list existing RV1126 defconfigs",
                value=k_rv1126_defconfigs,
            ),
            ExtraCheck(
                field_suffix="tree_sha_unchanged",
                source_comment="compare tree SHA against known value",
                method_comment=f"True if tree SHA matches {KERNEL_KNOWN_TREE_SHA}",
                value=k_tree_unchanged,
            ),
            ExtraCheck(
                field_suffix="diff_gist_url",
                source_comment="external verification",
                method_comment="diff between GL.iNet commit and BSP reference (by samueldr)",
                value=KERNEL_DIFF_GIST,
            ),
        ],
    )

    doc.add(tomlkit.nl())

    # --- Buildroot ---
    b_tree_unchanged = b_info["tree_sha"] == BUILDROOT_KNOWN_TREE_SHA
    if not b_tree_unchanged:
        print(
            f"  WARNING: tree SHA changed! expected {BUILDROOT_KNOWN_TREE_SHA}, "
            f"got {b_info['tree_sha']}",
            file=sys.stderr,
        )
    b_rm1_defconfig = find_matching(b_files, BUILDROOT_RM1_DEFCONFIG_PATTERNS)
    b_glinet_files = find_matching(b_files, GLINET_PATTERNS)
    b_rv1126_defconfigs = list_defconfigs(b_files, "configs/rockchip_rv1126")
    b_has_board_overlay = any(f.startswith("board/rockchip/") for f in b_files)

    add_repo_section(
        doc,
        prefix="buildroot",
        label="Buildroot Repository (gl-inet/buildroot-2018)",
        url=BUILDROOT_REPO_URL,
        bsp_commit=BUILDROOT_BSP_COMMIT,
        issue_url=BUILDROOT_ISSUE_URL,
        info=b_info,
        files=b_files,
        commit_count=b_count,
        rm1_checks=[
            RmCheck(
                field_suffix="rm1_defconfig",
                method_comment="search for RM1 Buildroot defconfig",
                patterns=BUILDROOT_RM1_DEFCONFIG_PATTERNS,
                found_files=b_rm1_defconfig,
            ),
            RmCheck(
                field_suffix="glinet_files",
                method_comment="search for GL.iNet-specific files",
                patterns=GLINET_PATTERNS,
                found_files=b_glinet_files,
            ),
        ],
        extra_checks=[
            ExtraCheck(
                field_suffix="board_overlay_present",
                source_comment="git ls-tree -r HEAD",
                method_comment="check for board/rockchip/ overlay directory",
                value=b_has_board_overlay,
            ),
            ExtraCheck(
                field_suffix="rv1126_defconfigs",
                source_comment="git ls-tree -r HEAD",
                method_comment="list existing RV1126 defconfigs",
                value=b_rv1126_defconfigs,
            ),
            ExtraCheck(
                field_suffix="tree_sha_unchanged",
                source_comment="compare tree SHA against known value",
                method_comment=f"True if tree SHA matches {BUILDROOT_KNOWN_TREE_SHA}",
                value=b_tree_unchanged,
            ),
        ],
    )

    doc.add(tomlkit.nl())

    # --- OpenSDK wrapper (gl-inet/glkvm-opensdk-rv1126) ---
    _add_sdk_section(doc, s_info, s_files, s_count)

    result: str = tomlkit.dumps(doc)
    return result


def main() -> None:
    """Entry point."""
    parser = argparse.ArgumentParser(
        description="Verify GL.iNet BSP repositories against known Rockchip BSP commits"
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="Write results to results/bsp_repos.toml",
    )
    parser.add_argument(
        "--timestamp",
        default=None,
        help="Optional explicit timestamp header (defaults to latest upstream commit date)",
    )
    args = parser.parse_args()

    toml_output = build_toml(timestamp=args.timestamp)

    if args.write:
        out_path = Path("results/bsp_repos.toml")
        out_path.parent.mkdir(exist_ok=True)
        out_path.write_text(toml_output)
        print(f"Wrote {out_path}", file=sys.stderr)
    else:
        print(toml_output)


if __name__ == "__main__":
    main()
