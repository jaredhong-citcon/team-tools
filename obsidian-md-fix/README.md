# Obsidian Markdown Fix: notes that render the way you wrote them

A short guide to the Markdown mistakes that break notes in Obsidian, most of them made by AI agents writing into a vault, plus a script that fixes the two worst ones automatically.

## Why

Obsidian is forgiving, but a few small things make a note render wrong, and you often don't notice until you open it:

- A table shows as raw `| pipes |`.
- Halfway down a note, headings, bold text and tables all stop formatting and show as plain text.
- Links don't go anywhere, or the tag pane fills with tags nobody meant to make.

AI agents (Claude Code and others) make these mistakes a lot, because they write Markdown that is valid elsewhere.

## The rules

| # | Rule | What goes wrong otherwise | Fixed by the script? |
|---|---|---|---|
| 1 | Put a **blank line before every table**. | A table directly under a line of text (like `**Status:**`) is read as part of that paragraph and shows raw pipes. | Yes |
| 2 | Write placeholders like `<date>` **in backticks**. | A bare `<date>` is read as an unclosed HTML tag, and Obsidian stops formatting the rest of the note. | Yes |
| 3 | Write Slack channels and hashtags **in backticks**: `` `#general` ``. | A bare `#general` becomes an Obsidian tag. It fills the tag pane, and inside bold text it shows as a broken pill. | No, follow it when writing |
| 4 | Keep `# ^ [ ] \|` out of **file names**. | Obsidian links can't reach a file whose name has these characters. | No |
| 5 | Name a folder's main note **after the folder** (`projects/apollo/apollo.md`), not `index.md`. | Links resolve by file name only. `[[apollo]]` won't find `index.md`, even with `aliases: [apollo]` in its properties. | No |
| 6 | In Bases, **group views by a formula** over a property the source system sets, not by a property someone updates by hand. | Hand-kept status fields drift from the real status, so the board view is quietly wrong. | No |

**Before and after, rules 1 and 2:**

```
**Status by team:**
| Team | Status |              ← shows raw pipes
|---|---|

Remind me on <date>.          ← everything below this line stops formatting
```

```
**Status by team:**

| Team | Status |
|---|---|

Remind me on `<date>`.
```

**One safety note for agents:** Obsidian's command-line tool reaches every open vault, and its `eval` command runs code as you. If an AI agent works in your vault, leave the CLI off and turn it on only for a task that needs it.

For everything else (callouts, embeds, Bases formulas, Canvas), the official Obsidian skills for Claude Code are the reference: [github.com/obsidianmd/obsidian-skills](https://github.com/obsidianmd/obsidian-skills).

## What the script changes

`obsidian_md_fix.py` fixes rules 1 and 2:

- **Tables:** inserts the missing blank line. Tables under a heading are fine and left alone.
- **Placeholders:** wraps `<date>`-style text in backticks.
  - **Left alone:** code blocks, inline code, HTML comments, frontmatter, links like `<https://…>`, and real HTML (a known tag such as `<br>`, `<details>…</details>` or `<span style="…">`).
  - **Only inside the vault**, and never in dot-folders like `.obsidian`.

It never deletes or rewords anything.

## Setup

It needs Python 3. macOS offers to install it the first time you run `python3`.

Get the repo first (`git clone https://github.com/jaredhong-citcon/team-tools.git`, or **Code → Download ZIP** on GitHub). Then, from its `obsidian-md-fix` folder:

```
mkdir -p ~/bin
cp obsidian_md_fix.py ~/bin/
chmod +x ~/bin/obsidian_md_fix.py
```

## Use it

Check a vault first. This changes nothing:

```
~/bin/obsidian_md_fix.py --check ~/Notes
```

Example output:

```
1 table(s), 2 placeholder(s)	/Users/you/Notes/meetings/weekly.md
found 3 problem(s) in 1 file(s)
```

Then fix:

```
~/bin/obsidian_md_fix.py --fix ~/Notes
```

To try it safely first, copy `example/before.md` into a test folder and run both commands on that folder.

**Options:**
- `--vault DIR`: needed when you check single files or several folders, so the script knows which notes are in your vault. You can set it once with `export OBSIDIAN_VAULT=~/Notes` instead.
- `--tables-only`: fix tables, leave placeholders alone.

## Optional: fix automatically in Claude Code

If Claude Code writes into your vault, a hook can run the fix after every file it writes or edits. Add this to `.claude/settings.json` in your vault folder (create the file if it doesn't exist):

```json
{
  "hooks": {
    "PostToolUse": [
      {
        "matcher": "Write|Edit|MultiEdit",
        "hooks": [
          { "type": "command", "command": "python3 ~/bin/obsidian_md_fix.py --hook", "timeout": 10 }
        ]
      }
    ]
  }
}
```

The hook treats the folder Claude Code was started in as the vault. If your vault is somewhere else, set `OBSIDIAN_VAULT`. When the hook changes a file, it tells Claude, so Claude re-reads the file before editing it again.

Files written by shell commands or other tools don't trigger the hook. Run `--fix` on the vault now and then to catch those.

## Troubleshooting

- **"no vault given, so placeholders are not checked":** you passed single files or several folders. Add `--vault ~/Notes`.
- **A placeholder wasn't fixed:** it may sit inside an HTML comment or the frontmatter, where Obsidian doesn't format anything, so it can't break the note.
- **Real HTML got backticks:** the tag isn't in the script's list of HTML tags, or it was never closed. Close it (`<mark>text</mark>`), or tell us which tag so we can add it.
