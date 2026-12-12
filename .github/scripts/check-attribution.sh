#!/usr/bin/env bash
# Pică dacă un commit sau textul unui PR atribuie munca unui agent AI (regula din CLAUDE.md,
# „Agenții AI nu apar ca contribuitori”).
#
#     .github/scripts/check-attribution.sh <bază>..<vârf>   # fiecare commit din interval
#     .github/scripts/check-attribution.sh <commit>         # doar acel commit
#     PR_TITLE=… PR_BODY=… .github/scripts/check-attribution.sh [interval]
#
# Titlul și descrierea PR-ului vin doar din variabilele de mediu PR_TITLE și PR_BODY; se
# citesc ca text, nu se execută. Ieșire: 0 curat, 1 atribuire găsită, 2 argument greșit.
#
# Ce pică:
#   - o linie `Co-Authored-By:` sau `Signed-off-by:` (orice majuscule) care numește un agent,
#     un model sau un furnizor;
#   - `noreply@anthropic.com` oriunde; „generated with”, „generat cu”, „co-authored by”,
#     „written by” sau „created by” urmat pe aceeași linie de un astfel de nume; linia
#     „🤖 Generated with”;
#   - autorul sau committer-ul unui commit cu un astfel de nume sau cu o adresă @anthropic.com.
# Un nume de model pomenit ca subiect („Route complex tasks to Fable”) nu pică.
set -uo pipefail
export LC_ALL=C

NAMES='claude|anthropic|fable|opus|sonnet|haiku|mythos|chatgpt|openai|gpt-[0-9]|codex|copilot|cursor|gemini|devin|aider'
# Numele începe un cuvânt: „ClaudeBot” și „copilot-swe-agent” pică, „Andrei” nu.
NAME_RE="(^|[^[:alnum:]])($NAMES)"
TRAILER_RE="^[[:space:]]*(co-authored-by|signed-off-by)[[:space:]]*:.*$NAME_RE"
PHRASE_RE="(generated with|generat cu|co-authored by|written by|created by).*$NAME_RE"
IDENTITY_RE="$NAME_RE|@anthropic\\.com"

found=0

# Afișează fiecare linie din text care se potrivește regulii și ține minte că a găsit ceva.
report() { # unde regulă text grep-opțiuni tipar
  local where="$1" rule="$2" text="$3" flags="$4" pattern="$5" lines line
  lines="$(printf '%s\n' "$text" | tr -d '\r' | grep "$flags" -- "$pattern")" || return 0
  found=1
  while IFS= read -r line; do
    printf '%s: %s: %s\n' "$where" "$rule" "$line"
  done <<<"$lines"
}

check_text() { # unde text
  report "$1" "trailer cu agent" "$2" -iE "$TRAILER_RE"
  report "$1" "adresă Anthropic" "$2" -iF "noreply@anthropic.com"
  report "$1" "text de atribuire" "$2" -iE "$PHRASE_RE"
  report "$1" "semnătură cu robot" "$2" -iF "🤖 generated with"
}

check_identity() { # unde rol nume email
  if printf '%s\n%s\n' "$3" "$4" | grep -qiE -- "$IDENTITY_RE"; then
    found=1
    printf '%s: %s numește un agent: %s <%s>\n' "$1" "$2" "$3" "$4"
  fi
}

if [ $# -gt 1 ]; then
  echo "folosire: $0 [<bază>..<vârf> | <commit>]" >&2
  exit 2
fi

if [ $# -eq 1 ]; then
  case "$1" in
    *..*) commits="$(git rev-list "$1" --)" || { echo "interval invalid: $1" >&2; exit 2; } ;;
    *) commits="$(git rev-list --no-walk "$1" --)" || { echo "commit invalid: $1" >&2; exit 2; } ;;
  esac
  count=0
  for sha in $commits; do
    count=$((count + 1))
    where="commit $(git rev-parse --short "$sha")"
    IFS=$'\x1f' read -r an ae cn ce < <(git log -1 --format='%an%x1f%ae%x1f%cn%x1f%ce' "$sha")
    check_identity "$where" "autorul" "$an" "$ae"
    check_identity "$where" "committer-ul" "$cn" "$ce"
    check_text "$where" "$(git log -1 --format=%B "$sha")"
  done
  echo "verificate: $count commit-uri din $1"
fi

if [ -n "${PR_TITLE:-}" ]; then
  check_text "titlul PR-ului" "$PR_TITLE"
fi
if [ -n "${PR_BODY:-}" ]; then
  check_text "descrierea PR-ului" "$PR_BODY"
fi

if [ "$found" -ne 0 ]; then
  echo 'Atribuire către un agent AI găsită (regula din CLAUDE.md, „Agenții AI nu apar ca contribuitori”).' >&2
  echo "Scoate-o din commit (git commit --amend sau rebase pe ramura ta) ori din textul PR-ului." >&2
  exit 1
fi
echo "curat: nicio atribuire către un agent AI"
