#!/usr/bin/env bash
# Autotestul verificării de atribuire: construiește un depozit git de unică folosință
# într-un director temporar, cu commit-uri bune și rele, și verifică pentru fiecare
# codul de ieșire al lui check-attribution.sh.
#
#     bash .github/scripts/test-check-attribution.sh
#
# Numele de agenți și modele de mai jos sunt cazuri de test, nu atribuiri.
set -uo pipefail

script="$(cd "$(dirname "$0")" && pwd)/check-attribution.sh"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# Configurarea globală a omului (hook-uri, semnare) nu intră în test.
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
unset PR_TITLE PR_BODY

repo="$work/repo"
git init -q -b main "$repo"
cd "$repo" || exit 1

human_name="Ana Pop"
human_email="ana.pop@example.com"

# Commit gol, cu autorul și committer-ul date.
make_commit() { # mesaj [autor] [email autor] [committer] [email committer]
  GIT_AUTHOR_NAME="${2:-$human_name}" GIT_AUTHOR_EMAIL="${3:-$human_email}" \
  GIT_COMMITTER_NAME="${4:-${2:-$human_name}}" GIT_COMMITTER_EMAIL="${5:-${3:-$human_email}}" \
    git commit -q --allow-empty -m "$1"
}

make_commit "Initial commit"
git tag base

passed=0
failed=0
expect() { # nume cod_așteptat comandă...
  local name="$1" want="$2"
  shift 2
  local out got
  out="$("$@" 2>&1)"
  got=$?
  if [ "$got" -eq "$want" ]; then
    passed=$((passed + 1))
    printf 'ok    %s (ieșire %s)\n' "$name" "$got"
  else
    failed=$((failed + 1))
    printf 'GREȘIT %s: așteptat %s, primit %s\n%s\n' "$name" "$want" "$got" "$out"
  fi
}

# Un caz de commit: un singur commit peste `base`, verificat cu intervalul base..HEAD.
commit_case() { # nume cod_așteptat mesaj [autor] [email] [committer] [email committer]
  local name="$1" want="$2"
  shift 2
  git checkout -q --detach base
  make_commit "$@"
  expect "$name" "$want" bash "$script" base..HEAD
}

echo "== Trailere în mesajul commit-ului"
commit_case "Co-Authored-By cu agent" 1 $'Add login\n\nCo-Authored-By: Claude <bot@example.com>'
commit_case "co-authored-by, litere mici, model" 1 $'Add login\n\nco-authored-by: Opus 5.5 <x@example.com>'
commit_case "Signed-off-by cu agent" 1 $'Add login\n\nSigned-off-by: GitHub Copilot <x@example.com>'
commit_case "SIGNED-OFF-BY cu gpt-<cifră>" 1 $'Add login\n\nSIGNED-OFF-BY: gpt-5 <x@example.com>'
commit_case "Co-Authored-By cu om" 0 $'Add login\n\nCo-Authored-By: Andrei Nita <andrei@example.com>'
commit_case "Signed-off-by cu om" 0 $'Add login\n\nSigned-off-by: Ana Pop <ana.pop@example.com>'

echo "== Texte în mesajul commit-ului"
commit_case "adresa noreply@anthropic.com" 1 $'Add login\n\nContact: noreply@anthropic.com'
commit_case "Generated with + agent" 1 $'Add login\n\nGenerated with Claude Code'
commit_case "generat cu + model" 1 $'Adaugă login\n\nGenerat cu Fable'
commit_case "co-authored by + agent" 1 $'Add login\n\nCo-authored by ChatGPT'
commit_case "written by + agent" 1 $'Add login\n\nWritten by Gemini'
commit_case "created by + agent" 1 $'Add login\n\nThis file was created by Cursor.'
commit_case "linia cu robot" 1 $'Add login\n\n🤖 Generated with [Unealta](https://example.com)'
commit_case "Generated with + unealtă obișnuită" 0 $'Regenerate the client\n\nGenerated with openapi-typescript 7.'
commit_case "subiect: Route complex tasks to Fable" 0 "Route complex tasks to Fable"
commit_case "subiect: Add Claude API client" 0 "Add Claude API client"
commit_case "corp: modelul ca subiect" 0 $'Document models\n\nRutează taskurile complexe la Fable (`claude-fable-5-2`), restul la Opus.'

echo "== Autor și committer"
commit_case "autor cu nume de agent" 1 "Add login" "Claude" "bot@example.com" "$human_name" "$human_email"
commit_case "autor cu email @anthropic.com" 1 "Add login" "Bot" "bot@anthropic.com" "$human_name" "$human_email"
commit_case "committer cu nume de agent" 1 "Add login" "$human_name" "$human_email" "Codex" "codex@example.com"
commit_case "committer cu email de agent" 1 "Add login" "$human_name" "$human_email" "Robot" "copilot@example.com"
commit_case "merge făcut de GitHub" 0 "Merge pull request #1 from org/feat" \
  "Ana Pop" "123+anapop@users.noreply.github.com" "GitHub" "noreply@github.com"

echo "== Commit-uri de merge"
git checkout -q --detach base
make_commit "Add feature"
side="$(git rev-parse HEAD)"
git checkout -q --detach base
make_commit "Add other feature"
GIT_AUTHOR_NAME="$human_name" GIT_AUTHOR_EMAIL="$human_email" \
GIT_COMMITTER_NAME="$human_name" GIT_COMMITTER_EMAIL="$human_email" \
  git merge -q --no-ff --no-edit -m $'Merge feature\n\nCo-Authored-By: Claude <noreply@anthropic.com>' "$side"
expect "merge cu trailer de agent" 1 bash "$script" base..HEAD
git checkout -q --detach base
make_commit "Add other feature"
GIT_AUTHOR_NAME="$human_name" GIT_AUTHOR_EMAIL="$human_email" \
GIT_COMMITTER_NAME="$human_name" GIT_COMMITTER_EMAIL="$human_email" \
  git merge -q --no-ff --no-edit -m "Merge feature" "$side"
expect "merge curat" 0 bash "$script" base..HEAD

echo "== Interval cu mai multe commit-uri, unul singur rău"
git checkout -q --detach base
make_commit "Add one"
make_commit $'Add two\n\nCo-Authored-By: Devin <devin@example.com>'
make_commit "Add three"
expect "al doilea din trei" 1 bash "$script" base..HEAD
expect "doar ultimul, fără interval" 0 bash "$script" HEAD
expect "doar al doilea, fără interval" 1 bash "$script" HEAD~1

echo "== Titlul și descrierea PR-ului"
git checkout -q --detach base
clean_range="base..base"
expect "fără nimic de verificat" 0 bash "$script" "$clean_range"
expect "corp cu robot și link" 1 env PR_BODY='🤖 Generated with [Claude Code](https://claude.com/claude-code)' \
  bash "$script" "$clean_range"
# shellcheck disable=SC2016 # textul cu backtick-uri este literal, intenționat
expect "corp cu Fable ca subiect" 0 env PR_BODY='Rutează taskurile complexe la Fable (`claude-fable-5-2`)' \
  bash "$script" "$clean_range"
expect "titlu Generated with" 1 env PR_TITLE='Generated with Copilot' bash "$script" "$clean_range"
expect "titlu obișnuit" 0 env PR_TITLE='Add Claude API client' bash "$script" "$clean_range"
expect "corp cu noreply@anthropic.com" 1 env PR_BODY=$'Mulțumiri\n\nnoreply@anthropic.com' bash "$script" "$clean_range"
expect "corp cu trailer" 1 env PR_BODY=$'Gata.\n\nCo-Authored-By: Aider <a@example.com>' bash "$script" "$clean_range"

# Metacaracterele din corp nu se execută niciodată.
marker="$work/executat"
body_meta="Text cu \`touch $marker-1\` și \$(touch $marker-2) și \"ghilimele\" și 'apostrof'
linie nouă; touch $marker-3 && echo \${HOME} | cat
\$((1+1)) * ? [a] ~ # ! %"
expect "corp cu metacaractere, curat" 0 env PR_BODY="$body_meta" bash "$script" "$clean_range"
expect "corp cu metacaractere și robot" 1 env PR_BODY="$body_meta
🤖 Generated with \$(touch $marker-4)" bash "$script" "$clean_range"
expect "titlu cu metacaractere" 0 env PR_TITLE="Fix \`touch $marker-5\` \$(touch $marker-6)" bash "$script" "$clean_range"
if ls "$marker"-* >/dev/null 2>&1; then
  failed=$((failed + 1))
  echo "GREȘIT descrierea a fost executată: $(ls "$marker"-*)"
else
  passed=$((passed + 1))
  echo "ok    nimic din descriere nu s-a executat"
fi

echo "== Argumente"
expect "interval inexistent" 2 bash "$script" nu-exista..HEAD
expect "fără argument, descriere curată" 0 env PR_BODY='Adaugă CI' bash "$script"
expect "fără argument, descriere rea" 1 env PR_BODY='Written by Claude' bash "$script"
expect "două argumente" 2 bash "$script" base HEAD

echo
echo "$passed trecute, $failed greșite"
[ "$failed" -eq 0 ]
