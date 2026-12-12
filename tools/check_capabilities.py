#!/usr/bin/env python3
"""Verify the OpenCode/Antigravity capability surface for Melodify.

Ensures every skill, agent, command and local plugin is:
  1. well-formed (frontmatter with the required keys),
  2. consistently named (skill ``name`` matches its directory id),
  3. registered in ``docs/kb/CAPABILITIES.md`` (no unlisted drift),
  4. supported by every ``.agents/rules/*.md`` file being referenced from ``AGENTS.md``.

Exit code 0 when everything is consistent, 1 otherwise. Standard library only; no
project imports, so it is safe to run anywhere in CI or from a hook.

Usage:
    python tools/check_capabilities.py [--root PATH] [-v]
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

AGENTS_MD = "AGENTS.md"
REGISTRY = Path("docs") / "kb" / "CAPABILITIES.md"

SKILL_DIRS = (Path(".agents") / "skills", Path(".opencode") / "skills")
AGENTS_DIR = Path(".opencode") / "agents"
COMMANDS_DIR = Path(".opencode") / "commands"
PLUGINS_DIR = Path(".opencode") / "plugins"
RULES_DIR = Path(".agents") / "rules"

REQUIRED_SKILL_KEYS = ("name", "description")
REQUIRED_AGENT_KEYS = ("description", "mode")
REQUIRED_COMMAND_KEYS = ("description",)

_FM_RE = re.compile(r"^---\s*$")


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


def parse_frontmatter(path: Path) -> Optional[Dict[str, str]]:
    """Return the top-level ``key: value`` pairs of a YAML frontmatter block, or None."""
    lines = _read_text(path).splitlines()
    if not lines or not _FM_RE.match(lines[0]):
        return None
    out: Dict[str, str] = {}
    for line in lines[1:]:
        if _FM_RE.match(line):
            return out
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[:1].isspace():
            continue  # nested mapping/list item - required keys are top-level
        if ":" in line:
            key, _, value = line.partition(":")
            key = key.strip()
            if key:
                out[key] = value.strip().strip("\"'")
    return None  # no closing fence


def check_frontmatter_entries(
    root: Path,
    base: Path,
    pattern: str,
    required: Tuple[str, ...],
    label: str,
    match_dir_name: bool = False,
) -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    seen: List[str] = []
    directory = root / base
    if not directory.is_dir():
        return errors, seen
    for entry in sorted(directory.iterdir()):
        if not entry.is_dir():
            continue
        target = entry / pattern
        if not target.is_file():
            errors.append(f"{label} '{entry.name}': missing {pattern}")
            continue
        fm = parse_frontmatter(target)
        if fm is None:
            errors.append(f"{label} '{entry.name}': missing or unterminated YAML frontmatter")
            continue
        missing = [k for k in required if not fm.get(k)]
        if missing:
            errors.append(f"{label} '{entry.name}': frontmatter missing {', '.join(missing)}")
            continue
        if match_dir_name and fm.get("name") != entry.name:
            errors.append(
                f"{label} '{entry.name}': frontmatter name '{fm.get('name')}' != directory id"
            )
            continue
        seen.append(entry.name)
    return errors, seen


def check_flat_frontmatter(
    root: Path, base: Path, required: Tuple[str, ...], label: str
) -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    seen: List[str] = []
    directory = root / base
    if not directory.is_dir():
        return errors, seen
    for entry in sorted(directory.glob("*.md")):
        fm = parse_frontmatter(entry)
        if fm is None:
            errors.append(f"{label} '{entry.name}': missing or unterminated YAML frontmatter")
            continue
        missing = [k for k in required if not fm.get(k)]
        if missing:
            errors.append(f"{label} '{entry.name}': frontmatter missing {', '.join(missing)}")
            continue
        seen.append(entry.stem)
    return errors, seen


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--root", default=str(Path(__file__).resolve().parents[1]),
        help="Repository root (default: parent of tools/)",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    errors: List[str] = []

    # --- 1. Skills -----------------------------------------------------------
    skills: List[str] = []
    for base in SKILL_DIRS:
        errs, seen = check_frontmatter_entries(
            root, base, "SKILL.md", REQUIRED_SKILL_KEYS,
            label=f"skill ({base.as_posix()})", match_dir_name=True,
        )
        errors.extend(errs)
        skills.extend(seen)

    # --- 2. Agents -----------------------------------------------------------
    agent_errors, agents = check_flat_frontmatter(
        root, AGENTS_DIR, REQUIRED_AGENT_KEYS, "agent"
    )
    errors.extend(agent_errors)

    # --- 3. Commands ---------------------------------------------------------
    command_errors, commands = check_flat_frontmatter(
        root, COMMANDS_DIR, REQUIRED_COMMAND_KEYS, "command"
    )
    errors.extend(command_errors)

    # --- 4. Plugins & rules --------------------------------------------------
    plugins = sorted(p.name for p in (root / PLUGINS_DIR).glob("*") if p.is_file()) \
        if (root / PLUGINS_DIR).is_dir() else []
    rules = sorted(p.name for p in (root / RULES_DIR).glob("*.md")) \
        if (root / RULES_DIR).is_dir() else []

    agents_md = root / AGENTS_MD
    agents_text = _read_text(agents_md) if agents_md.is_file() else ""
    if not agents_text:
        errors.append(f"missing canonical {AGENTS_MD}")
    else:
        for rule in rules:
            if rule not in agents_text:
                errors.append(
                    f"rule '{rule}' is not referenced in {AGENTS_MD} "
                    "(OpenCode does not auto-load .agents/rules/)"
                )

    # --- 5. Registry coverage ------------------------------------------------
    registry = root / REGISTRY
    registry_text = _read_text(registry) if registry.is_file() else ""
    if not registry_text:
        errors.append(f"missing capability registry {REGISTRY.as_posix()}")
    else:
        for name in skills:
            if f"`{name}`" not in registry_text:
                errors.append(f"skill '{name}' is not listed in {REGISTRY.as_posix()}")
        for name in agents:
            if f"`{name}`" not in registry_text:
                errors.append(f"agent '{name}' is not listed in {REGISTRY.as_posix()}")
        for name in commands:
            if f"`/{name}`" not in registry_text and f"`{name}`" not in registry_text:
                errors.append(f"command '{name}' is not listed in {REGISTRY.as_posix()}")
        for plugin in plugins:
            if plugin not in registry_text:
                errors.append(f"plugin '{plugin}' is not listed in {REGISTRY.as_posix()}")

    # --- Report --------------------------------------------------------------
    print("Capability surface")
    print(f"  skills  : {len(skills):2d}  {', '.join(skills) if args.verbose else ''}".rstrip())
    print(f"  agents  : {len(agents):2d}  {', '.join(agents) if args.verbose else ''}".rstrip())
    print(f"  commands: {len(commands):2d}  {', '.join(commands) if args.verbose else ''}".rstrip())
    print(f"  plugins : {len(plugins):2d}  {', '.join(plugins) if args.verbose else ''}".rstrip())
    print(f"  rules   : {len(rules):2d}  {', '.join(rules) if args.verbose else ''}".rstrip())

    if errors:
        print(f"\nFAIL: {len(errors)} problem(s)")
        for err in errors:
            print(f"  - {err}")
        return 1
    print("\nPASS: every skill, agent, command, plugin and rule is well-formed and registered.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
