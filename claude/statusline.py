#!/usr/bin/env python3

"""Geek-style Claude Code statusline."""

import json
import os
import sys
from datetime import datetime


YELLOW = "\033[38;5;178m"
RED = "\033[38;5;196m"
CYAN = "\033[38;5;39m"
ORANGE = "\033[38;5;208m"
TEAL = "\033[38;5;73m"
GREEN = "\033[38;5;71m"
PURPLE = "\033[38;5;141m"
DIM = "\033[38;5;243m"
TEXT = "\033[39m"  # terminal default, readable on light and dark themes
RESET = "\033[0m"


def format_tokens(tokens: int) -> str:
    if tokens >= 1_000_000:
        return f"{tokens / 1_000_000:.1f}M"
    if tokens >= 1_000:
        return f"{tokens / 1_000:.1f}k"
    return str(tokens)


def model_name(data: dict) -> str:
    model = data.get("model") or {}
    name = str(model.get("display_name") or model.get("id") or "Model")
    if name.lower().startswith("claude "):
        name = name[7:]
    elif name.lower().startswith("claude-"):
        name = name[7:]
    return name or "Model"


def parse_reset(value):
    if value in (None, ""):
        return None
    try:
        ts = float(value)
        if ts > 1e12:
            ts /= 1000
        return datetime.fromtimestamp(ts)
    except (TypeError, ValueError):
        pass
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.astimezone() if dt.tzinfo else dt
    except ValueError:
        return None


CACHE_PATH = os.path.expanduser("~/.claude/statusline_rate_limits.json")


def load_rate_limits(data: dict) -> dict:
    rate_limits = data.get("rate_limits")
    if isinstance(rate_limits, dict) and rate_limits:
        try:
            with open(CACHE_PATH, "w") as f:
                json.dump(rate_limits, f)
        except OSError:
            pass
        return rate_limits
    try:
        with open(CACHE_PATH) as f:
            cached = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(cached, dict):
        return {}
    now = datetime.now().astimezone()
    for key, limit in cached.items():
        if isinstance(limit, dict):
            reset = parse_reset(limit.get("resets_at"))
            if reset and reset.astimezone() <= now:
                cached[key] = {"used_percentage": 0}
    return cached


def format_limit(label: str, limit, reset_fmt: str) -> str:
    if not isinstance(limit, dict):
        return ""
    try:
        used = float(limit.get("used_percentage") or 0)
    except (TypeError, ValueError):
        return ""
    remaining = max(0, min(100, round(100 - used)))
    color = RED if remaining <= 20 else ORANGE if remaining <= 40 else YELLOW
    text = f"{DIM}{label}{RESET} {color}{remaining}%{RESET}"
    reset = parse_reset(limit.get("resets_at"))
    if reset:
        text += f"{DIM}@{reset.strftime(reset_fmt)}{RESET}"
    return text


STATE_DIR = os.path.expanduser("~/.claude/statusline_state")
STATE_VERSION = 8


def new_state() -> dict:
    return {
        "v": STATE_VERSION, "offset": 0,
        "effort": None, "perm": None,
        "prompts": 0, "turn": None, "compacts": 0,
        "prev_cost": None, "prev_lines": None,
        "last_msg_id": None, "last_ts": None, "cache_1h": False,
        "last_read": 0, "last_write": 0, "last_input": 0,
        "api_error": None, "quota": None,
    }


def reset_state(old: dict) -> dict:
    """Rebuild from the transcript, keeping the cost baseline it cannot provide."""
    st = new_state()
    for key in ("prev_cost", "prev_lines"):
        if old.get(key) is not None:
            st[key] = old[key]
    turn = old.get("turn")
    if isinstance(turn, dict) and turn.get("start_ts"):
        st["carry"] = {k: turn.get(k) for k in ("start_ts", "cost_start", "lines_start")}
    return st


def is_prompt(d: dict) -> bool:
    """A message the user typed, as opposed to tool results, meta or local commands."""
    if d.get("isSidechain") or d.get("isMeta") or d.get("isCompactSummary"):
        return False
    origin = d.get("origin")
    if isinstance(origin, dict) and origin.get("kind") not in (None, "human"):
        return False
    content = (d.get("message") or {}).get("content")
    if isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return False
        content = " ".join(b.get("text", "") for b in content if isinstance(b, dict))
    if not isinstance(content, str) or not content.strip():
        return False
    return not content.lstrip().startswith(("<command-", "<local-command", "<bash-", "<task-notification"))


def stdin_totals(data: dict):
    cost = data.get("cost") or {}
    try:
        total = float(cost["total_cost_usd"])
    except (KeyError, TypeError, ValueError):
        total = None
    lines = [int(cost.get("total_lines_added") or 0), int(cost.get("total_lines_removed") or 0)]
    return total, lines


def apply_entry(st: dict, d: dict) -> None:
    t = d.get("type")
    if t == "permission-mode":
        st["perm"] = d.get("permissionMode")
    elif t == "system":
        sub = d.get("subtype")
        if sub == "turn_duration" and not d.get("isSidechain") and st["turn"]:
            st["turn"]["done_ms"] = d.get("durationMs")
        elif sub == "compact_boundary":
            st["compacts"] += 1
    if d.get("isSidechain"):
        return
    if t == "user" and d.get("permissionMode"):
        st["perm"] = d["permissionMode"]
    if t == "user" and is_prompt(d):
        st["prompts"] += 1
        st["turn"] = {
            "n": st["prompts"], "start_ts": d.get("timestamp"), "done_ms": None,
            "req": 0, "tools": 0, "out": 0, "think": 0, "read": 0, "fresh": 0,
            "ctx_start": st["last_read"] + st["last_write"] + st["last_input"],
            "cost_start": st["prev_cost"], "lines_start": st["prev_lines"],
        }
        carry = st.get("carry")
        if carry and carry["start_ts"] == d.get("timestamp"):
            st["turn"]["cost_start"] = carry["cost_start"]
            st["turn"]["lines_start"] = carry["lines_start"]
    if t != "assistant":
        return
    msg = d.get("message") or {}
    if d.get("isApiErrorMessage"):
        content = msg.get("content") or []
        text = next((b.get("text") for b in content if isinstance(b, dict) and b.get("text")), None)
        st["api_error"] = (text or d.get("error") or "api error").splitlines()[0][:60]
        return
    st["api_error"] = None
    if d.get("effort"):
        st["effort"] = d["effort"]
    quota = d.get("quotaLimits")
    if isinstance(quota, dict):
        st["quota"] = quota if quota.get("status") not in (None, "allowed") else None
    st["last_ts"] = d.get("timestamp") or st["last_ts"]
    turn = st["turn"]
    if turn:
        turn["tools"] += sum(
            1 for b in msg.get("content") or [] if isinstance(b, dict) and b.get("type") == "tool_use"
        )
    usage = msg.get("usage")
    # Streamed content blocks repeat the same message id and usage; count once.
    if not isinstance(usage, dict) or msg.get("id") == st["last_msg_id"]:
        return
    st["last_msg_id"] = msg.get("id")
    st["last_read"] = int(usage.get("cache_read_input_tokens") or 0)
    st["last_write"] = int(usage.get("cache_creation_input_tokens") or 0)
    st["last_input"] = int(usage.get("input_tokens") or 0)
    out = int(usage.get("output_tokens") or 0)
    think = int((usage.get("output_tokens_details") or {}).get("thinking_tokens") or 0)
    if turn:
        turn["req"] += 1
        turn["read"] += st["last_read"]
        turn["fresh"] += st["last_write"] + st["last_input"]
        turn["out"] += out
        turn["think"] += think
    creation = usage.get("cache_creation") or {}
    if int(creation.get("ephemeral_1h_input_tokens") or 0) > 0:
        st["cache_1h"] = True


def load_transcript_state(data: dict) -> dict:
    path = data.get("transcript_path")
    if not path or not os.path.isfile(path):
        return {}
    sid = data.get("session_id") or os.path.splitext(os.path.basename(path))[0]
    state_path = os.path.join(STATE_DIR, f"{sid}.json")
    try:
        with open(state_path) as f:
            st = json.load(f)
    except (OSError, json.JSONDecodeError):
        st = {}
    if st.get("v") != STATE_VERSION:
        st = reset_state(st)
    cost, lines = stdin_totals(data)
    try:
        size = os.path.getsize(path)
        if size < st["offset"]:
            st = reset_state(st)
        dirty = (st["prev_cost"], st["prev_lines"]) != (cost, lines)
        if size > st["offset"]:
            with open(path, "rb") as f:
                f.seek(st["offset"])
                chunk = f.read()
            end = chunk.rfind(b"\n") + 1  # leave a partially written line for next time
            for line in chunk[:end].splitlines():
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict):
                    apply_entry(st, entry)
            st["offset"] += end
            dirty = True
        # Totals seen now become the baseline for the next prompt that shows up.
        st["prev_cost"], st["prev_lines"] = cost, lines
        if dirty:
            os.makedirs(STATE_DIR, exist_ok=True)
            tmp = state_path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(st, f)
            os.replace(tmp, state_path)
    except OSError:
        pass
    return st


def format_duration(ms) -> str:
    secs = int((ms or 0) / 1000)
    if secs < 60:
        return f"{secs}s"
    if secs < 3600:
        return f"{secs // 60}m{secs % 60:02d}s"
    return f"{secs // 3600}h{secs % 3600 // 60:02d}m"


SEP = f" {DIM}|{RESET} "


def short_dir(data: dict) -> str:
    workspace = data.get("workspace") or {}
    path = os.path.expanduser(workspace.get("current_dir") or data.get("cwd") or "?")
    home = os.path.expanduser("~")
    if path == home or path.startswith(home + os.sep):
        path = "~" + path[len(home):]
    return path


def model_group(data: dict, st: dict) -> str:
    # stdin reflects /model, /effort, /fast and mode switches immediately;
    # the transcript only catches up after the next reply.
    effort = data.get("effort")
    effort = effort.get("level") if isinstance(effort, dict) else effort
    effort = effort or st.get("effort")
    perm = data.get("permission_mode") or st.get("perm")
    thinking = data.get("thinking")

    text = f"{CYAN}{model_name(data)}{RESET}"
    extras = [effort]
    if data.get("fast_mode"):
        extras.append("fast")
    if isinstance(thinking, dict) and thinking.get("enabled") is False:
        extras.append("no-think")
    if perm and perm != "default":
        extras.append(perm)
    for extra in filter(None, extras):
        text += f" {TEAL}{extra}{RESET}"
    return text


def session_line(data: dict, st: dict) -> str:
    groups = [model_group(data, st), f"{TEXT}{short_dir(data)}{RESET}"]

    if st.get("api_error"):
        groups.append(f"{RED}! {st['api_error']}{RESET}")
    quota = st.get("quota")
    if quota:
        text = f"{RED}quota {quota.get('status')}"
        reset = parse_reset(quota.get("resetsAt"))
        if reset:
            text += f"@{reset.strftime('%H:%M')}"
        groups.append(text + RESET)
    if st.get("compacts"):
        groups.append(f"{ORANGE}compact x{st['compacts']}{RESET}")
    return SEP.join(groups)


def turn_line(data: dict, st: dict) -> str:
    """Stats for the message currently being answered (or the last answered one)."""
    turn = st.get("turn")
    if not turn:
        return ""
    if turn["done_ms"] is not None:
        elapsed = f"{DIM}{format_duration(turn['done_ms'])}{RESET}"
    else:
        start = parse_reset(turn["start_ts"])
        ms = (datetime.now().astimezone() - start.astimezone()).total_seconds() * 1000 if start else 0
        elapsed = f"{ORANGE}{format_duration(ms)}...{RESET}"
    activity = f"{DIM}msg{RESET} {TEXT}#{turn['n']}{RESET} {elapsed}"
    if turn["req"]:
        activity += f" {DIM}req{RESET} {TEXT}{turn['req']}{RESET}"
    if turn["tools"]:
        activity += f" {DIM}tool{RESET} {TEXT}{turn['tools']}{RESET}"
    groups = [activity]

    if turn["req"]:
        prompt = turn["read"] + turn["fresh"]
        hit = round(100 * turn["read"] / prompt) if prompt else 0
        color = GREEN if hit >= 80 else ORANGE if hit >= 50 else RED
        tokens = (
            f"{DIM}hit{RESET} {color}{hit}%{RESET} "
            f"{DIM}in{RESET} {PURPLE}{format_tokens(turn['fresh'])}{RESET} "
            f"{DIM}out{RESET} {PURPLE}{format_tokens(turn['out'])}{RESET}"
        )
        if turn["think"]:
            tokens += f" {DIM}think{RESET} {PURPLE}{format_tokens(turn['think'])}{RESET}"
        groups.append(tokens)

    cost, lines = stdin_totals(data)
    spend = []
    # Delta of Claude Code's own running total: no price table to go stale.
    if cost is not None and turn["cost_start"] is not None:
        spend.append(f"{YELLOW}${cost - turn['cost_start']:.2f}{RESET}")
    if turn["lines_start"] is not None:
        added = lines[0] - turn["lines_start"][0]
        removed = lines[1] - turn["lines_start"][1]
        if added or removed:
            spend.append(
                f"{GREEN if added else DIM}+{added}{RESET}{DIM}/{RESET}"
                f"{RED if removed else DIM}-{removed}{RESET}"
            )
    if spend:
        groups.append(" ".join(spend))
    return SEP.join(groups)


def cache_minutes_left(data: dict, st: dict):
    """Minutes until the prompt cache expires, None when cold, False when unknown."""
    now = datetime.now().astimezone().timestamp()
    cache = data.get("prompt_cache")
    if isinstance(cache, dict) and cache:
        expires = cache.get("expires_at")
        if cache.get("warm") and isinstance(expires, (int, float)) and expires > now:
            return int((expires - now) // 60)
        return None
    last = parse_reset(st.get("last_ts"))
    if not last:
        return False
    left = last.astimezone().timestamp() + (3600 if st.get("cache_1h") else 300) - now
    return int(left // 60) if left > 0 else None


def context_group(data: dict, st: dict) -> str:
    context = data.get("context_window") or {}
    try:
        percentage = int(float(context.get("used_percentage") or 0))
    except (TypeError, ValueError):
        percentage = 0
    usage = context.get("current_usage")
    if isinstance(usage, dict):
        used = sum(
            int(usage.get(key) or 0)
            for key in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
        )
    else:
        try:
            used = int(context.get("total_input_tokens") or 0)
        except (TypeError, ValueError):
            used = 0
    try:
        size = int(context.get("context_window_size") or 1_000_000)
    except (TypeError, ValueError):
        size = 1_000_000
    color = RED if percentage >= 80 else ORANGE if percentage >= 60 else GREEN
    text = (
        f"{DIM}ctx{RESET} {color}{percentage}%{RESET} "
        f"{DIM}{format_tokens(used)}/{format_tokens(size)}{RESET}"
    )

    # Growth caused by the current message.
    turn = st.get("turn")
    if turn and turn["ctx_start"]:
        delta = st["last_read"] + st["last_write"] + st["last_input"] - turn["ctx_start"]
        if delta:
            text += f" {TEXT}{'+' if delta > 0 else '-'}{format_tokens(abs(delta))}{RESET}"

    left = cache_minutes_left(data, st)
    if left is None:
        text += f" {DIM}cache{RESET} {RED}cold{RESET}"
    elif left is not False:
        text += f" {DIM}cache{RESET} {GREEN if left >= 1 else ORANGE}{left}m{RESET}"
    return text


def usage_line(data: dict, st: dict) -> str:
    cost, _ = stdin_totals(data)
    money = [f"{YELLOW}${cost or 0:.2f}{RESET}"]
    rate_limits = load_rate_limits(data)
    for label, key, fmt in (("5h", "five_hour", "%H:%M"), ("7d", "seven_day", "%m-%d")):
        part = format_limit(label, rate_limits.get(key), fmt)
        if part:
            money.append(part)
    return SEP.join([context_group(data, st), " ".join(money)])


def jobs_line() -> str:
    """Long-running jobs from the job skill (systemd user units), one compact line."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("job", os.path.expanduser("~/.claude/skills/job/job.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.status_line()
    except Exception:
        return ""


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, OSError):
        data = {}
    try:
        st = load_transcript_state(data)
    except Exception:  # transcript format changed: keep the stdin-only parts working
        st = {}
    for line in (session_line(data, st), turn_line(data, st), usage_line(data, st), jobs_line()):
        if line:
            print(line)


if __name__ == "__main__":
    main()
