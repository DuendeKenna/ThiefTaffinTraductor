#!/usr/bin/env python3
"""
Semi-automatic version bumper & changelog generator for ThiefTaffinTraductor (TTT).

Usage:
    python scripts/bump_version.py alpha   # 0.1.0-alpha.1 -> 0.1.0-alpha.2
    python scripts/bump_version.py beta    # 0.1.0-alpha.2 -> 0.1.0-beta.1
    python scripts/bump_version.py patch   # 0.1.0-alpha.2 -> 0.1.1
    python scripts/bump_version.py minor   # 0.1.0-alpha.2 -> 0.2.0
    python scripts/bump_version.py --dry-run alpha
"""

from __future__ import annotations

import argparse
import datetime
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
VERSION_FILE = ROOT / "VERSION"
README_FILE = ROOT / "README.md"
CHANGELOG_FILE = ROOT / "CHANGELOG.md"


def parse_version(v: str) -> tuple[int, int, int, str, int]:
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)(?:-(alpha|beta)\.(\d+))?$", v.strip())
    if not m:
        raise ValueError(f"Formato de versión inválido en VERSION: {v!r}")
    return (
        int(m.group(1)),
        int(m.group(2)),
        int(m.group(3)),
        m.group(4) or "",
        int(m.group(5) or 0),
    )


def compute_next(current: str, kind: str) -> str:
    maj, min_, pat, pre, pre_n = parse_version(current)
    if kind == "alpha":
        if pre == "alpha":
            return f"{maj}.{min_}.{pat}-alpha.{pre_n + 1}"
        return f"{maj}.{min_}.{pat + 1}-alpha.1"
    if kind == "beta":
        if pre == "beta":
            return f"{maj}.{min_}.{pat}-beta.{pre_n + 1}"
        if pre == "alpha":
            return f"{maj}.{min_}.{pat}-beta.1"
        return f"{maj}.{min_}.{pat + 1}-beta.1"
    if kind == "patch":
        if pre:
            return f"{maj}.{min_}.{pat}"
        return f"{maj}.{min_}.{pat + 1}"
    if kind == "minor":
        return f"{maj}.{min_ + 1}.0"
    if kind == "major":
        return f"{maj + 1}.0.0"
    raise ValueError(f"Tipo desconocido: {kind}")


def collect_commits_since_last_tag() -> list[str]:
    try:
        last_tag = subprocess.check_output(
            ["git", "describe", "--tags", "--abbrev=0"],
            cwd=str(ROOT),
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        rev_range = f"{last_tag}..HEAD"
    except subprocess.CalledProcessError:
        rev_range = "HEAD~15..HEAD"
    try:
        out = subprocess.check_output(
            ["git", "log", rev_range, "--pretty=format:- %s (`%h`)"],
            cwd=str(ROOT),
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        return [ln for ln in out.splitlines() if ln.strip()]
    except subprocess.CalledProcessError:
        return []


def main() -> None:
    parser = argparse.ArgumentParser(description="Bump TTT version, update README/CHANGELOG, and create git tag.")
    parser.add_argument("kind", choices=["alpha", "beta", "patch", "minor", "major"])
    parser.add_argument("--dry-run", action="store_true", help="Mostrar qué cambiaría sin escribir ni hacer commit.")
    args = parser.parse_args()

    cur = VERSION_FILE.read_text(encoding="utf-8").strip() if VERSION_FILE.exists() else "0.1.0-alpha.1"
    nxt = compute_next(cur, args.kind)
    today = datetime.date.today().isoformat()
    commits = collect_commits_since_last_tag()

    print(f"[TTT Version] {cur} -> {nxt} ({today})")
    if args.dry_run:
        print("Commits a incluir en CHANGELOG.md:")
        print("\n".join(commits) or "- (sin commits nuevos)")
        return

    VERSION_FILE.write_text(nxt + "\n", encoding="utf-8")

    # Sync version badge in README.md
    if README_FILE.exists():
        rd = README_FILE.read_text(encoding="utf-8")
        badge_ver = nxt.replace("-", "--")
        rd = re.sub(
            r"Versi%C3%B3n-[^\s)]+-amber\.svg",
            f"Versi%C3%B3n-{badge_ver}-amber.svg",
            rd,
        )
        rd = re.sub(r"`v[0-9]+\.[0-9]+\.[0-9]+(?:-(?:alpha|beta)\.[0-9]+)?`", f"`v{nxt}`", rd)
        README_FILE.write_text(rd, encoding="utf-8")

    # Prepend section to CHANGELOG.md
    entry_lines = [f"## v{nxt} ({today})", ""] + (commits or ["- Actualización de mantenimiento."]) + [""]
    existing_cl = CHANGELOG_FILE.read_text(encoding="utf-8") if CHANGELOG_FILE.exists() else "# Changelog\n\n"
    if existing_cl.startswith("# Changelog"):
        head, _, rest = existing_cl.partition("\n\n")
        new_cl = f"{head}\n\n" + "\n".join(entry_lines) + "\n" + rest.lstrip("\n")
    else:
        new_cl = "# Changelog\n\n" + "\n".join(entry_lines) + "\n" + existing_cl
    CHANGELOG_FILE.write_text(new_cl, encoding="utf-8")

    subprocess.run(["git", "add", "VERSION", "README.md", "CHANGELOG.md"], cwd=str(ROOT), check=True)
    subprocess.run(["git", "commit", "-m", f"chore(release): v{nxt}"], cwd=str(ROOT), check=True)
    subprocess.run(["git", "tag", f"v{nxt}"], cwd=str(ROOT), check=True)
    print(f"\nListo! Tag v{nxt} creado localmente.")
    print("Para publicar el release en GitHub (y compilar binarios con Actions), ejecutá:")
    print("  git push origin main --tags")


if __name__ == "__main__":
    main()
