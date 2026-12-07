#!/usr/bin/env python3
"""Build account preference files from shared and account-specific sources.

Sources (edit these):
  src/common.md    frontmatter + every section heading + items shared by all accounts
  src/<account>.md items for one account, under headings that already exist in common.md

Outputs (generated, do not edit):
  preferences.md       common + personal   (the file the !memory check compares against)
  preferences-work.md  common + work

Merge rule: each account section's items are appended to the end of the matching
common section. Section order comes from common.md. An account heading that does
not exist in common.md, a duplicate heading, or text before the first heading in an
account file is an error, so nothing is silently dropped.

A version line is inserted after the frontmatter:
  Defaults version: YYYY-MM-DD (cccccccc.aaaa)
  cccccccc  first 8 hex of SHA-256 of the normalised common.md; the same for every
            account when (and only when) their shared source is identical
  aaaa      first 4 hex of SHA-256 of this output without its version line and the
            blank line after it, so it changes whenever this account's output changes
            and can be checked from the file alone
  date      UTC date the hashes last changed; an unchanged build keeps the existing
            date, so the output is reproducible and --check stays stable

Usage:
  python3 build.py              build outputs
  python3 build.py --check      exit 1 if outputs are missing or out of date
  python3 build.py --no-stamp   build without the version line (for testing)
"""
import hashlib
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
TARGETS = {
    "preferences.md": "personal",
    "preferences-work.md": "work",
}
VERSION_PREFIX = "Defaults version: "
VERSION_RE = re.compile(
    "^" + re.escape(VERSION_PREFIX) + r"(\d{4}-\d{2}-\d{2}) \(([0-9a-f]{8}\.[0-9a-f]{4})\)$"
)


class BuildError(Exception):
    pass


def normalise(text):
    """LF line endings, no trailing whitespace on any line, no trailing blank lines."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    lines = [line.rstrip() for line in lines]
    while lines and lines[-1] == "":
        lines.pop()
    return lines


def parse(lines, name, allow_preamble):
    """Split into (preamble lines, [(heading, [item lines])]). Blank lines are dropped
    inside sections; the output layout is fixed by render()."""
    preamble, sections, seen = [], [], set()
    current = None
    for n, line in enumerate(lines, 1):
        if line.startswith("## "):
            heading = line[3:].strip()
            if heading in seen:
                raise BuildError(f"{name}:{n}: duplicate heading '{heading}'")
            seen.add(heading)
            current = (heading, [])
            sections.append(current)
        elif current is None:
            if line and not allow_preamble:
                raise BuildError(f"{name}:{n}: text before the first heading: {line!r}")
            preamble.append(line)
        elif line:
            if line.startswith("# ") or line.startswith("### "):
                raise BuildError(f"{name}:{n}: only '## ' headings are supported: {line!r}")
            current[1].append(line)
    while preamble and preamble[-1] == "":
        preamble.pop()
    return preamble, sections


def render(common, account, account_name):
    """Return (preamble lines, body lines). The version line goes between them."""
    preamble, sections = common
    _, extra = account
    known = {h for h, _ in sections}
    for heading, _ in extra:
        if heading not in known:
            raise BuildError(
                f"src/{account_name}.md: heading '{heading}' is not in src/common.md"
            )
    extra_items = dict(extra)
    body = []
    for i, (heading, items) in enumerate(sections):
        if i > 0:
            body.append("")
        body.append("## " + heading)
        body.extend(items)
        body.extend(extra_items.get(heading, []))
    return list(preamble), body


def join(lines):
    return "\n".join(lines) + "\n"


def short_hash(text, n):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:n]


def previous_date(path, hashes):
    """Date from the existing output's version line, if its hashes are unchanged."""
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8").split("\n"):
        m = VERSION_RE.match(line)
        if m:
            return m.group(1) if m.group(2) == hashes else None
    return None


def build(stamp=True):
    common_path = SRC / "common.md"
    if not common_path.exists():
        raise BuildError("src/common.md not found")
    common_lines = normalise(common_path.read_text(encoding="utf-8"))
    common = parse(common_lines, "src/common.md", allow_preamble=True)
    common_hash = short_hash(join(common_lines), 8)
    today = datetime.now(timezone.utc).date().isoformat()
    outputs = {}
    for target, account_name in TARGETS.items():
        path = SRC / f"{account_name}.md"
        if not path.exists():
            raise BuildError(f"src/{account_name}.md not found")
        account = parse(
            normalise(path.read_text(encoding="utf-8")),
            f"src/{account_name}.md",
            allow_preamble=False,
        )
        preamble, body = render(common, account, account_name)
        plain = join(preamble + body)
        if not stamp:
            outputs[target] = plain
            continue
        hashes = f"{common_hash}.{short_hash(plain, 4)}"
        date = previous_date(ROOT / target, hashes) or today
        outputs[target] = join(preamble + [f"{VERSION_PREFIX}{date} ({hashes})", ""] + body)
    return outputs


def main(argv):
    check = "--check" in argv
    stamp = "--no-stamp" not in argv
    try:
        outputs = build(stamp=stamp)
    except BuildError as e:
        print(f"build failed: {e}", file=sys.stderr)
        return 2
    stale = []
    for target, text in outputs.items():
        path = ROOT / target
        current = path.read_bytes() if path.exists() else None
        new = text.encode("utf-8")
        if current == new:
            continue
        if check:
            stale.append(target)
        else:
            path.write_bytes(new)
            print(f"wrote {target} ({len(new)} bytes)")
    if stale:
        print("out of date: " + ", ".join(stale), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
