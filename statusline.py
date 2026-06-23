import sys
import os
import json
import math

COLOR_VIOLET = '\033[38;5;141m'
COLOR_SKY    = '\033[38;5;111m'
COLOR_TEAL   = '\033[38;5;117m'
COLOR_MINT   = '\033[38;5;120m'
COLOR_PEACH  = '\033[38;5;216m'
COLOR_YELLOW = '\033[38;5;222m'
COLOR_RED    = '\033[38;5;203m'
COLOR_DIM    = '\033[38;5;244m'
COLOR_SEP    = '\033[38;5;239m'
RESET        = '\033[0m'

def compact_pwd():
    pwd = os.getcwd()
    home = os.path.expanduser("~")
    if os.name == 'nt':
        if pwd.lower() == home.lower():
            return "~"
        elif pwd.lower().startswith(home.lower() + os.sep):
            return "~" + os.sep + pwd[len(home)+1:]
    else:
        if pwd == home:
            return "~"
        elif pwd.startswith(home + os.sep):
            return "~" + os.sep + pwd[len(home)+1:]
    return pwd

def token_fmt(t):
    try:
        t = round(float(t))
    except (TypeError, ValueError):
        t = 0
    if t <= 0:
        return "0"
    elif t >= 1000000:
        h = math.floor(t / 1000000)
        d = math.floor((t % 1000000) / 100000)
        return f"{h}.{d}M"
    elif t >= 1000:
        h = math.floor(t / 1000)
        d = math.floor((t % 1000) / 100)
        return f"{h}.{d}K"
    else:
        return str(t)

def duration(s):
    try:
        s = round(float(s))
    except (TypeError, ValueError):
        s = 0
    if s <= 0: return "0m"
    h = math.floor(s / 3600)
    m = math.floor((s % 3600) / 60)
    return f"{h}h{m}m" if h > 0 else f"{m}m"

def duration_days(s):
    try:
        s = round(float(s))
    except (TypeError, ValueError):
        s = 0
    if s <= 0: return "0m"
    d = math.floor(s / 86400)
    h = math.floor((s % 86400) / 3600)
    return f"{d}d{h}h" if d > 0 else f"{h}h"

def print_status_line(model, ctx_pct, used_tokens_str, max_tokens_str, cost_str, limits_str, color_ctx):
    curr_dir = compact_pwd()
    # On Windows, we need to ensure UTF-8 for emoji
    if os.name == 'nt':
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except AttributeError:
            pass
    print(f"{COLOR_SKY}◆{RESET} {model} {COLOR_SEP}|{RESET} {COLOR_DIM}ctx:{RESET}{color_ctx}{ctx_pct}% {COLOR_DIM}[{used_tokens_str}/{max_tokens_str}]{RESET} {COLOR_SEP}|{RESET} {COLOR_YELLOW}{cost_str}{RESET}{limits_str} {COLOR_SEP}|{RESET} {COLOR_TEAL}{curr_dir}{RESET}")

def main():
    if os.name == 'nt':
        # Enable virtual terminal processing for ANSI colors on Windows 10+
        os.system('')

    payload = ""
    if not sys.stdin.isatty():
        payload = sys.stdin.read().strip()

    model = "Gemini"
    ctx_pct = 0
    used_tokens_str = "0"
    max_tokens_str = "1.0M"
    cost_str = "$0.00"
    limits_str = ""
    color_ctx = COLOR_MINT
    
    if not payload:
        print_status_line(model, ctx_pct, used_tokens_str, max_tokens_str, cost_str, limits_str, color_ctx)
        return

    data = json.loads(payload)
    
    model_obj = data.get("model", {})
    model = model_obj.get("display_name") or model_obj.get("name") or "Gemini"
    
    cw = data.get("context_window") or data.get("contextWindow") or {}
    
    raw_ctx_pct = float(cw.get("used_percentage") or cw.get("percentage") or 0)
    size = float(cw.get("context_window_size") or cw.get("contextWindowSize") or 1000000)
    
    default_used = (raw_ctx_pct * size) / 100.0
    used = float(cw.get("used_tokens") or cw.get("usedTokens") or default_used)
    
    ctx_pct = round(raw_ctx_pct)
    used_tokens_str = token_fmt(used)
    max_tokens_str = token_fmt(size)
    
    cost_obj = data.get("cost") or {}
    cost = float(cost_obj.get("total_cost_usd") or 0)
    cost_precision = 4 if (0 < cost < 0.01) else 2
    cost_str = f"${cost:.{cost_precision}f}"
    
    quota = data.get("quota") or {}
    fh = quota.get("gemini-5h") or quota.get("3p-5h")
    weekly = quota.get("gemini-weekly") or quota.get("3p-weekly")
    
    if fh:
        remaining = float(fh.get("remaining_fraction") if fh.get("remaining_fraction") is not None else 1)
        fh_pct = round((1.0 - remaining) * 100.0)
        reset_sec = float(fh.get("reset_in_seconds") or 0)
        fh_time = duration(reset_sec)
        
        if fh_time != "0m":
            fh_time = f"({COLOR_DIM}{fh_time}{COLOR_VIOLET})"
        else:
            fh_time = ""
        limits_str += f" {COLOR_SEP}|{RESET} {COLOR_DIM}5h:{RESET}{COLOR_VIOLET}{fh_pct}%{fh_time}{RESET}"
        
    if weekly:
        remaining = float(weekly.get("remaining_fraction") if weekly.get("remaining_fraction") is not None else 1)
        weekly_pct = round((1.0 - remaining) * 100.0)
        reset_sec = float(weekly.get("reset_in_seconds") or 0)
        weekly_time = duration_days(reset_sec)
        
        if weekly_time != "0m":
            weekly_time = f"({COLOR_DIM}{weekly_time}{COLOR_VIOLET})"
        else:
            weekly_time = ""
        limits_str += f" {COLOR_SEP}|{RESET} {COLOR_DIM}7d:{RESET}{COLOR_VIOLET}{weekly_pct}%{weekly_time}{RESET}"
        
    if ctx_pct < 50:
        color_ctx = COLOR_MINT
    elif ctx_pct < 80:
        color_ctx = COLOR_PEACH
    else:
        color_ctx = COLOR_RED

    print_status_line(model, ctx_pct, used_tokens_str, max_tokens_str, cost_str, limits_str, color_ctx)

if __name__ == "__main__":
    main()
