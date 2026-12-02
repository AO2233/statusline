# statusline

My status line + settings for Claude Code, Codex CLI, opencode and Gemini (Antigravity).

```
claude/    statusline.py  -> ~/.claude/statusline.py
           settings.json  -> ~/.claude/settings.json
codex/     config.toml    -> merge into ~/.codex/config.toml
opencode/  opencode.json  -> ~/.config/opencode/opencode.json
gemini/    statusline.sh  -> ~/.gemini/antigravity-cli/statusline.sh
           settings.json  -> Gemini settings
```

## Claude Code

3-line status line: model/effort/mode + cwd · current message (time, requests, tools, cache hit, tokens, cost, lines) · context + cache TTL + total cost + 5h/7d limits.
Optional 4th line: long-running jobs from the [`job` skill](https://github.com/AO2233/myskill) (`~/.claude/skills/job/job.py`), shown only when that skill is installed and a job is active.
Python 3, no dependencies.

Windows (PowerShell):

```powershell
git clone https://github.com/AO2233/statusline $env:TEMP\statusline
Copy-Item $env:TEMP\statusline\claude\statusline.py ~\.claude\
```

macOS / Linux:

```sh
git clone https://github.com/AO2233/statusline /tmp/statusline
cp /tmp/statusline/claude/statusline.py ~/.claude/
```

Then in `~/.claude/settings.json` (point at your own python):

```json
"statusLine": {
  "type": "command",
  "command": "python3 ~/.claude/statusline.py",
  "padding": 0
}
```

On Windows I use `'C:/Users/ao/my_env/Scripts/python.exe' 'C:/Users/ao/.claude/statusline.py'`.
Runtime state goes to `~/.claude/statusline_state/` and `~/.claude/statusline_rate_limits.json`.

## Codex CLI

Codex's status line is built in; just copy the `[tui]` block (and whatever else you want) from `codex/config.toml` into `~/.codex/config.toml`.

## opencode

`opencode/opencode.json`: local llama.cpp (OpenAI-compatible, `http://127.0.0.1:8080/v1`) running Qwen3.8-27B, 100k context.
Start `llama-server` on port 8080 first. (`service.json` holds a password and is deliberately not in this repo.)

## Gemini

`gemini/statusline.sh` (bash) — set its path as `statusLine.command` in the Gemini settings.
