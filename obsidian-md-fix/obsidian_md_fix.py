#!/usr/bin/env python3
"""obsidian_md_fix: fix two Markdown mistakes that stop Obsidian from rendering a note.

1. A table directly under a line of text. Obsidian reads it as part of that
   paragraph and shows raw pipes. Fix: insert a blank line before the table.
2. A bare <placeholder> such as <date> outside code. Obsidian reads it as an
   unclosed HTML tag and stops formatting the rest of the note. Fix: wrap it
   in backticks. Real HTML is left alone: a known tag that is void (br, hr,
   img...), has attributes, or is closed in the same file. Code blocks, inline
   code, HTML comments and frontmatter are never changed.

Usage:
  obsidian_md_fix.py --check [--vault DIR] [--tables-only] PATH...
        report problems, change nothing; exit 1 if any
  obsidian_md_fix.py --fix [--vault DIR] [--tables-only] PATH...
        fix in place
  obsidian_md_fix.py --hook
        Claude Code PostToolUse hook: read the tool call JSON on stdin and
        fix the .md file that was just written

PATH may be a file or a folder (searched for *.md, skipping dot-folders).
The placeholder fix only touches notes inside the vault (--vault, or the
OBSIDIAN_VAULT environment variable, or for --check/--fix on one folder that
folder). In hook mode the vault is OBSIDIAN_VAULT, else the Claude Code
project folder. Notes in dot-folders (.obsidian, .claude...) are skipped.
"""
import json
import os
import re
import sys

SEP = re.compile(r"^\s*\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)*\|?\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")
SKIP_DIRS = {".git", ".obsidian", "node_modules", ".trash", ".Trash"}


def is_table_header(lines, i):
    """Line i is a table header row: starts with '|' and next line is a separator."""
    return (
        lines[i].lstrip().startswith("|")
        and i + 1 < len(lines)
        and "-" in lines[i + 1]
        and "|" in lines[i + 1]
        and SEP.match(lines[i + 1].rstrip("\n")) is not None
    )


def needs_gap(prev):
    s = prev.strip()
    if not s:
        return False
    if s.startswith("#"):  # heading: renders fine
        return False
    if s.startswith("|"):  # another table row: not a new table
        return False
    if s == "---" or s.startswith("<!--"):
        return False
    return True


def find_problems(lines):
    out, fence = [], False
    for i, line in enumerate(lines):
        if FENCE.match(line):
            fence = not fence
            continue
        if fence or i == 0:
            continue
        # only top-level tables (not indented inside lists/code)
        if line.startswith("|") and is_table_header(lines, i) and needs_gap(lines[i - 1]):
            out.append(i)
    return out


def fix_text(text):
    lines = text.splitlines(keepends=True)
    probs = set(find_problems(lines))
    if not probs:
        return text, 0
    new = []
    for i, line in enumerate(lines):
        if i in probs:
            new.append("\n")
        new.append(line)
    return "".join(new), len(probs)


HTML_TAGS = set("""a abbr address article aside audio b bdi bdo blockquote body br button canvas caption
center cite code col colgroup data dd del details dfn dialog div dl dt em embed fieldset figcaption figure
font footer form h1 h2 h3 h4 h5 h6 head header hr html i iframe img input ins kbd label legend li link main
mark meter nav object ol optgroup option output p param picture pre progress q rp rt ruby s samp script
section select small source span strong style sub summary sup svg table tbody td template textarea tfoot th
thead time title tr track u ul var video wbr path math""".split())
VOID = {"br", "hr", "img", "wbr", "input", "col", "embed", "source", "track", "link", "param"}
TAG = re.compile(r"<(/?)([A-Za-z][\w-]*)((?:\s[^<>`]*)?)>")
CODE_SPAN = re.compile(r"(`+)(.+?)\1")


def renders_in_obsidian(path, vault):
    """True for a note Obsidian shows: inside the vault and not under a dot-folder."""
    if not vault:
        return False
    rp, root = os.path.realpath(path), os.path.realpath(vault)
    if not rp.startswith(root + os.sep):
        return False
    parts = os.path.relpath(rp, root).split(os.sep)[:-1]
    return not any(p.startswith(".") for p in parts)


def is_real_html(m, text):
    name = m.group(2).lower()
    if name not in HTML_TAGS:
        return False
    if m.group(1) or name in VOID or m.group(3).strip():
        return True
    return f"</{name}" in text.lower()


def fix_tags(text):
    """Wrap bare <placeholder> tags (outside code, comments, frontmatter) in backticks."""
    lines = text.splitlines(keepends=True)
    fence = comment = False
    front = bool(lines) and lines[0].strip() == "---"
    n = 0
    for i, line in enumerate(lines):
        if front:
            if i > 0 and line.strip() == "---":
                front = False
            continue
        if FENCE.match(line):
            fence = not fence
            continue
        if fence:
            continue
        # HTML comments, possibly spanning lines: keep only text outside them
        segs, rest = [], line
        while rest:
            if comment:
                j = rest.find("-->")
                if j < 0:
                    segs.append((rest, False)); rest = ""
                else:
                    segs.append((rest[:j + 3], False)); rest = rest[j + 3:]; comment = False
            else:
                j = rest.find("<!--")
                if j < 0:
                    segs.append((rest, True)); rest = ""
                else:
                    segs.append((rest[:j], True)); rest = rest[j:]; comment = True
        out = []
        for seg, live in segs:
            if not live:
                out.append(seg); continue
            parts = CODE_SPAN.split(seg)
            # split keeps groups: [text, ticks, body, text, ticks, body, ...]
            k = 0
            while k < len(parts):
                if k % 3 == 0:
                    def sub(m):
                        nonlocal n
                        if is_real_html(m, text):
                            return m.group(0)
                        n += 1
                        return "`" + m.group(0) + "`"
                    out.append(TAG.sub(sub, parts[k]))
                    k += 1
                else:
                    out.append(parts[k] + parts[k + 1] + parts[k])
                    k += 2
        lines[i] = "".join(out)
    return "".join(lines), n


def fix_all(text, path, vault, tables_only=False):
    new, t = fix_text(text)
    g = 0
    if not tables_only and renders_in_obsidian(path, vault):
        new, g = fix_tags(new)
    return new, t, g


def iter_md(paths):
    for p in paths:
        if os.path.isfile(p):
            if p.endswith(".md"):
                yield p
            continue
        for root, dirs, files in os.walk(p):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS]
            for f in files:
                if f.endswith(".md"):
                    yield os.path.join(root, f)


def run(paths, fix, vault, tables_only):
    total_files = total = 0
    for f in iter_md(paths):
        try:
            text = open(f, encoding="utf-8").read()
        except (UnicodeDecodeError, OSError):
            continue
        new, nt, ng = fix_all(text, f, vault, tables_only)
        if nt or ng:
            total_files += 1
            total += nt + ng
            print(f"{nt} table(s), {ng} placeholder(s)\t{f}")
            if fix:
                with open(f, "w", encoding="utf-8") as fh:
                    fh.write(new)
    verb = "fixed" if fix else "found"
    print(f"{verb} {total} problem(s) in {total_files} file(s)", file=sys.stderr)
    return total


def hook():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    path = (data.get("tool_input") or {}).get("file_path") or ""
    if not path.endswith(".md") or not os.path.isfile(path):
        return 0
    vault = os.environ.get("OBSIDIAN_VAULT") or os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd")
    text = open(path, encoding="utf-8").read()
    new, nt, ng = fix_all(text, path, vault)
    if nt or ng:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(new)
        what = []
        if nt:
            what.append(f"inserted a blank line before {nt} table(s)")
        if ng:
            what.append(f"wrapped {ng} bare <placeholder>(s) in backticks")
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PostToolUse",
                "additionalContext": (
                    f"obsidian_md_fix: {' and '.join(what)} in {path} so it renders in "
                    "Obsidian. Re-read the file before editing it again."
                ),
            }
        }))
    return 0


def main(argv):
    if argv[:1] == ["--hook"]:
        return hook()
    if not argv or argv[0] not in ("--check", "--fix"):
        print(__doc__)
        return 2
    mode, rest = argv[0], argv[1:]
    tables_only = "--tables-only" in rest
    rest = [a for a in rest if a != "--tables-only"]
    vault = os.environ.get("OBSIDIAN_VAULT")
    if "--vault" in rest:
        i = rest.index("--vault")
        vault = rest[i + 1]
        del rest[i:i + 2]
    paths = rest or ["."]
    if not vault and len(paths) == 1 and os.path.isdir(paths[0]):
        vault = paths[0]
    if not vault and not tables_only:
        print("note: no vault given (--vault or OBSIDIAN_VAULT), so placeholders are not checked",
              file=sys.stderr)
    n = run(paths, mode == "--fix", vault, tables_only)
    return 1 if (n and mode == "--check") else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
