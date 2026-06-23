#!/bin/bash

readonly COLOR_VIOLET=$'\033[38;5;141m'
readonly COLOR_SKY=$'\033[38;5;111m'
readonly COLOR_TEAL=$'\033[38;5;117m'
readonly COLOR_MINT=$'\033[38;5;120m'
readonly COLOR_PEACH=$'\033[38;5;216m'
readonly COLOR_YELLOW=$'\033[38;5;222m'
readonly COLOR_RED=$'\033[38;5;203m'
readonly COLOR_DIM=$'\033[38;5;244m'
readonly COLOR_SEP=$'\033[38;5;239m'
readonly RESET=$'\033[0m'

compact_pwd() {
  local dir=$PWD

  if [[ $dir == "$HOME" ]]; then
    current_dir="~"
  elif [[ $dir == "$HOME"/* ]]; then
    # shellcheck disable=SC2088 # Literal tilde is display text.
    printf -v current_dir "~/%s" "${dir#"$HOME"/}"
  else
    current_dir=$dir
  fi
}

print_status_line() {
  printf "%b◆%b %s %b|%b %bctx:%b%b%s%% %b[%s/%s]%b %b|%b %b%s%b%s %b|%b %b%s%b\n" \
    "$COLOR_SKY" "$RESET" "$MODEL" \
    "$COLOR_SEP" "$RESET" "$COLOR_DIM" "$RESET" "$COLOR_CTX" "$CTX_PCT" \
    "$COLOR_DIM" "$USED_TOKENS_STR" "$MAX_TOKENS_STR" "$RESET" \
    "$COLOR_SEP" "$RESET" "$COLOR_YELLOW" "$COST_STR" "$RESET" "$LIMITS_STR" \
    "$COLOR_SEP" "$RESET" "$COLOR_TEAL" "$current_dir" "$RESET"
}

# ── Defaults ──
MODEL="NULL"
CTX_PCT=0
USED_TOKENS_STR="0"
MAX_TOKENS_STR="0"
COST_STR="\$0.00"
LIMITS_STR=""
COLOR_CTX=$COLOR_MINT

# ── Parse stdin (if piped) ──
if [[ ! -t 0 ]]; then
  IFS= read -r -d '' payload || true

  if [[ $payload =~ [^[:space:]] ]] && parsed=$(
    jq -r '
      def token_fmt:
        (round | tonumber) as $t |
        if $t <= 0 then "0"
        elif $t >= 1000000 then "\(($t / 1000000 | floor)).\((($t % 1000000) / 100000 | floor))M"
        elif $t >= 1000 then "\(($t / 1000 | floor)).\((($t % 1000) / 100 | floor))K"
        else "\($t)"
        end;

      def duration:
        (round | tonumber) as $s |
        if $s <= 0 then "0m"
        else ($s / 3600 | floor) as $h |
             (($s % 3600) / 60 | floor) as $m |
             if $h > 0 then "\($h)h\($m)m" else "\($m)m" end
        end;

      def duration_days:
        (round | tonumber) as $s |
        if $s <= 0 then "0m"
        else ($s / 86400 | floor) as $d |
             (($s % 86400) / 3600 | floor) as $h |
             if $d > 0 then "\($d)d\($h)h" else "\($h)h" end
        end;

      (.quota."gemini-5h" // .quota."3p-5h" // null) as $fh |
      (.quota."gemini-weekly" // .quota."3p-weekly" // null) as $weekly |
      (.context_window.used_percentage // .contextWindow.percentage // 0) as $raw_ctx_pct |
      (.context_window.context_window_size // .contextWindow.contextWindowSize // 1000000) as $size |
      (.context_window.used_tokens // .contextWindow.usedTokens // ($raw_ctx_pct * $size / 100) // 0) as $used |

      [
        (.model.display_name // .model.name // ""),
        ($raw_ctx_pct | round),
        ($used | token_fmt),
        ($size | token_fmt),
        (.cost.total_cost_usd // 0),
        (if ((.cost.total_cost_usd // 0) > 0 and (.cost.total_cost_usd // 0) < 0.01) then 4 else 2 end),
        (($fh != null) | tostring),
        (((1 - ($fh.remaining_fraction // 1)) * 100) | round),
        ($fh.reset_in_seconds // 0 | duration),
        (($weekly != null) | tostring),
        (((1 - ($weekly.remaining_fraction // 1)) * 100) | round),
        ($weekly.reset_in_seconds // 0 | duration_days)
      ] | @tsv
    ' <<<"$payload" 2>/dev/null
  ); then

    IFS=$'\t' read -r \
      MODEL \
      CTX_PCT \
      USED_TOKENS_STR \
      MAX_TOKENS_STR \
      COST \
      COST_PRECISION \
      HAS_FH_LIMIT \
      FH_PCT \
      FH_TIME_STR \
      HAS_WEEKLY_LIMIT \
      WEEKLY_PCT \
      WEEKLY_TIME_STR <<<"$parsed"

    MODEL=${MODEL:-"NULL"}
    CTX_PCT=${CTX_PCT:-0}
    USED_TOKENS_STR=${USED_TOKENS_STR:-0}
    MAX_TOKENS_STR=${MAX_TOKENS_STR:-0}
    COST=${COST:-0}
    COST_PRECISION=${COST_PRECISION:-2}
    HAS_FH_LIMIT=${HAS_FH_LIMIT:-false}
    HAS_WEEKLY_LIMIT=${HAS_WEEKLY_LIMIT:-false}
    FH_PCT=${FH_PCT:-0}
    WEEKLY_PCT=${WEEKLY_PCT:-0}

    printf -v COST_STR '$%.*f' "$COST_PRECISION" "$COST"

    if ((CTX_PCT < 50)); then
      COLOR_CTX=$COLOR_MINT
    elif ((CTX_PCT < 80)); then
      COLOR_CTX=$COLOR_PEACH
    else
      COLOR_CTX=$COLOR_RED
    fi

    LIMITS_STR=""

    if [[ $HAS_FH_LIMIT == true ]]; then
      if [[ $FH_TIME_STR == "0m" ]]; then
        FH_TIME_STR=""
      else
        FH_TIME_STR="(${COLOR_DIM}${FH_TIME_STR}${COLOR_VIOLET})"
      fi
      LIMITS_STR+=" ${COLOR_SEP}|${RESET} ${COLOR_DIM}5h:${RESET}${COLOR_VIOLET}${FH_PCT}%${FH_TIME_STR}${RESET}"
    fi

    if [[ $HAS_WEEKLY_LIMIT == true ]]; then
      if [[ $WEEKLY_TIME_STR == "0m" ]]; then
        WEEKLY_TIME_STR=""
      else
        WEEKLY_TIME_STR="(${COLOR_DIM}${WEEKLY_TIME_STR}${COLOR_VIOLET})"
      fi
      LIMITS_STR+=" ${COLOR_SEP}|${RESET} ${COLOR_DIM}7d:${RESET}${COLOR_VIOLET}${WEEKLY_PCT}%${WEEKLY_TIME_STR}${RESET}"
    fi
  fi
fi

# ── Output ──
compact_pwd
print_status_line
