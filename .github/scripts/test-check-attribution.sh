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

# Commit gol, cu autorul și committer-ul date. Mesajul rămâne exact cum e dat.
make_commit() { # mesaj [autor] [email autor] [committer] [email committer]
  GIT_AUTHOR_NAME="${2:-$human_name}" GIT_AUTHOR_EMAIL="${3:-$human_email}" \
  GIT_COMMITTER_NAME="${4:-${2:-$human_name}}" GIT_COMMITTER_EMAIL="${5:-${3:-$human_email}}" \
    git commit -q --allow-empty --cleanup=verbatim -m "$1"
}
merge_side() { # mesaj ramură
  GIT_AUTHOR_NAME="$human_name" GIT_AUTHOR_EMAIL="$human_email" \
  GIT_COMMITTER_NAME="$human_name" GIT_COMMITTER_EMAIL="$human_email" \
    git merge -q --no-ff --no-edit -m "$1" "$2"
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

# Ca expect, dar cere și un text anume în ce afișează scriptul.
expect_output() { # nume text_căutat comandă...
  local name="$1" needle="$2"
  shift 2
  local out
  out="$("$@" 2>&1)"
  if printf '%s\n' "$out" | grep -F -- "$needle" >/dev/null; then
    passed=$((passed + 1))
    printf 'ok    %s (conține „%s”)\n' "$name" "$needle"
  else
    failed=$((failed + 1))
    printf 'GREȘIT %s: lipsește „%s” din\n%s\n' "$name" "$needle" "$out"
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

# Un caz de text: descrierea PR-ului, fără commit-uri.
body_case() { # nume cod_așteptat text
  expect "$1" "$2" env PR_BODY="$3" bash "$script"
}

echo "== Fiecare nume din listă, ca trailer"
for name in claude anthropic fable opus sonnet haiku mythos chatgpt openai gpt-5 codex copilot \
  cursor gemini devin aider claudecode claudebot windsurf jules; do
  body_case "trailer cu $name" 1 "Co-Authored-By: $name <x@example.com>"
done
body_case "trailer cu gpt-4o" 1 "Co-Authored-By: gpt-4o <x@example.com>"

echo "== Formele reale de agent, ca trailer"
body_case "claude[bot]" 1 "Co-authored-by: claude[bot] <209825114+claude[bot]@users.noreply.github.com>"
body_case "copilot-swe-agent[bot]" 1 "Co-authored-by: copilot-swe-agent[bot] <1+Copilot@users.noreply.github.com>"
body_case "devin-ai-integration[bot]" 1 "Co-authored-by: devin-ai-integration[bot] <1+devin@users.noreply.github.com>"
body_case "Claude Opus 4.5 (1M context)" 1 "Co-Authored-By: Claude Opus 4.5 (1M context) <x@example.com>"
body_case "claude-fable-5-2" 1 "Co-Authored-By: claude-fable-5-2 <x@example.com>"

echo "== Trailere: forma"
commit_case "Co-Authored-By în commit" 1 $'Add login\n\nCo-Authored-By: Claude <bot@example.com>'
commit_case "co-authored-by, litere mici" 1 $'Add login\n\nco-authored-by: Opus 5.5 <x@example.com>'
commit_case "Signed-off-by cu agent" 1 $'Add login\n\nSigned-off-by: GitHub Copilot <x@example.com>'
commit_case "SIGNED-OFF-BY cu gpt-<cifră>" 1 $'Add login\n\nSIGNED-OFF-BY: gpt-5 <x@example.com>'
commit_case "fără spațiu după două puncte" 1 $'Add login\n\nCo-Authored-By:Claude <noreply@example.com>'
commit_case "spații la început" 1 $'Add login\n\n   Co-Authored-By: Claude <x@example.com>'
commit_case "spațiu înainte de două puncte" 1 $'Add login\n\nCo-Authored-By : Claude <x@example.com>'
body_case "trailer citat cu >" 1 "> Co-Authored-By: Claude <x@example.com>"
body_case "Assisted-by într-o listă" 1 "- Assisted-by: Claude"
body_case "Generated-by" 1 "Generated-by: Copilot"
body_case "Co-Developed-By" 1 "Co-Developed-By: Devin <d@example.com>"
body_case "Reviewed-by cu agent" 1 "Reviewed-by: Gemini"
body_case "adresă @anthropic.com cu nume de om" 1 "Co-authored-by: Ana Pop <ana@anthropic.com>"
body_case "partea locală a adresei" 1 "Co-authored-by: Ana Pop <claude@example.com>"
body_case "trailer în mijlocul liniei" 0 "The Co-Authored-By: Claude convention is banned here."
body_case "Signed-off-by cu om" 0 "Signed-off-by: Andrei Nita <andrei@example.com>"
body_case "domeniu cu opus" 0 "Co-authored-by: Ana Pop <ana@opus-studio.ro>"
body_case "Devinder" 0 "Co-authored-by: Devinder Singh <d@example.com>"
body_case "nume care conține claude" 0 "Co-authored-by: Ana Mclaude <ana@example.com>"
body_case "Reviewed-by cu om" 0 "Reviewed-by: Andrei Nita <andrei@example.com>"
commit_case "Co-Authored-By cu om, în commit" 0 $'Add login\n\nCo-Authored-By: Andrei Nita <andrei@example.com>'

echo "== Formule de atribuire care pică"
body_case "robot, Generated with și link" 1 "🤖 Generated with [Claude Code](https://claude.com/claude-code)"
body_case "Generated with **Claude Code**" 1 "Generated with **Claude Code**"
body_case "două spații" 1 "Generated  with  Claude"
body_case "tab" 1 $'Generated\twith Claude'
body_case "Generated by Copilot" 1 "Generated by Copilot"
body_case "Made with Cursor" 1 "Made with Cursor"
body_case "Created with Claude" 1 "Created with Claude"
body_case "Created by Cursor" 1 "Created by Cursor."
body_case "Authored by Claude" 1 "Authored by Claude"
body_case "Written by Gemini" 1 "Written by Gemini"
body_case "Built with Claude" 1 "Built with Claude"
body_case "Co-authored by ChatGPT" 1 "Co-authored by ChatGPT"
body_case "Generat de Claude" 1 "Generat de Claude"
body_case "Generată cu Fable" 1 "Generată cu Fable"
body_case "> Scris de Claude Code" 1 "> Scris de Claude Code"
body_case "Realizat cu Copilot" 1 "Realizat cu Copilot"
body_case "Creată de Devin" 1 "* Creată de Devin"
commit_case "în corpul unui commit" 1 $'Add login\n\nGenerated with Claude Code'

echo "== Text obișnuit care trece"
body_case "generat cu XcodeGen" 0 "Proiectul Xcode este generat cu XcodeGen; taskurile complexe merg la Fable."
body_case "created by the simulator" 0 "The fixtures are created by the simulator; Opus tasks stay on feat/web."
body_case "written by hand" 0 "The client is written by hand, reviewed against Gemini's format."
body_case "Generated with XcodeGen" 0 "Generated with XcodeGen; see CLAUDE.md"
body_case "devin aglomerate" 0 "Raportul este generat cu datele din simulator când zonele devin aglomerate."
body_case "sens opus" 0 "Traseul este generat cu pași de 5 m, iar vizitatorii merg în sens opus."
body_case "cursorul hărții" 0 "Clientul TypeScript este generat cu openapi-typescript 7; cursorul hărții rămâne neschimbat."
body_case "created by the agent loop" 0 "Decision rows are created by the agent loop (Claude API, A8)."
body_case "Generated with npm run api" 0 "Generated with \`npm run api\` from the contract; the agent uses Claude Opus."
body_case "Written by hand, not by codex" 0 "Written by hand, not by codex"
body_case "o frază de produs" 0 "Mesajul către staff este generat cu Claude prin API."
body_case "written by Andrei" 0 "The README was written by Andrei; it explains how Claude reaches the MCP server."
body_case "robot cu o unealtă obișnuită" 0 "🤖 Generated with XcodeGen"
body_case "Regenerated with" 0 "Regenerated with Claude in mind"
body_case "Generated with Cursorless" 0 "Generated with Cursorless, a voice tool"
body_case "adresa GitHub" 0 "Merged by GitHub <noreply@github.com>"
body_case "corp cu Fable ca subiect" 0 "Rutează taskurile complexe la Fable (\`claude-fable-5-2\`)"
commit_case "subiect: Route complex tasks to Fable" 0 "Route complex tasks to Fable"
commit_case "subiect: Add Claude API client" 0 "Add Claude API client"
commit_case "Generated with + unealtă, în commit" 0 $'Regenerate the client\n\nGenerated with openapi-typescript 7.'

echo "== Adresa Anthropic, sesiuni de agent, aider"
commit_case "identitate Anthropic în commit" 1 $'Add login\n\nPair: Ana <noreply@anthropic.com>'
body_case "identitate cu NoReply@Anthropic.COM" 1 "Lucrat cu Ana <NoReply@Anthropic.COM>"
body_case "regula explicată în proză, cu adresa" 0 "Regula interzice adrese de tip \`noreply@anthropic.com\` în commit-uri."
commit_case "adresa pomenită în proză, în commit" 0 $'Explain the rule\n\nTrailers naming noreply@anthropic.com are rejected.'
body_case "sesiune app.devin.ai" 1 "Link to Devin run: https://app.devin.ai/sessions/abc123"
body_case "formulă în listă numerotată" 1 "1. Generated with Claude Code"
body_case "formulă în listă cu paranteză" 1 "2) Scris de Claude"
body_case "număr urmat de text obișnuit" 0 "1. Clientul este generat cu openapi-typescript."
body_case "Generated using + nume" 1 "Generated using Claude Code"
body_case "Written with + nume" 1 "Written with Claude"
body_case "Assisted by + nume" 1 "Assisted by Copilot"
body_case "Made by + nume" 1 "Made by Claude"
body_case "trailer cu opencode" 1 "Co-authored-by: opencode <bot@example.com>"
body_case "diacritice lipite de un nume: literă, nu margine" 0 "Signed-off-by: Ioana Opusă <ioana@example.com>"
body_case "Generated using + unealtă" 0 "Generated using openapi-typescript 7."
body_case "trailer cu adresă cursoragent" 1 "Co-authored-by: Agent <cursoragent@cursor.com>"
body_case "sesiune claude.ai/code" 1 "Session: https://claude.ai/code/session_01ABCdef"
body_case "sarcină chatgpt.com/codex" 1 "Task: https://chatgpt.com/codex/tasks/task_e_42"
commit_case "sesiune în commit" 1 $'Add login\n\nhttps://claude.ai/code/session_01ABCdef'
body_case "link obișnuit spre claude.ai" 0 "Documentația: https://claude.ai/ și https://chatgpt.com/"
commit_case "subiect aider:" 1 "aider: fix the login form"
commit_case "subiect AIDER:" 1 "AIDER: fix the login form"
commit_case "aider: în corp, nu în subiect" 0 $'Fix the login form\n\naider: este o unealtă pe care n-o folosim'

echo "== Sfârșituri de linie CR"
body_case "CR singur" 1 $'Intro\rGenerated with Claude'
body_case "CRLF" 1 $'Intro\r\nGenerated with Claude\r\n'
commit_case "CRLF în commit" 1 $'Add login\r\n\r\nCo-Authored-By: Claude <x@example.com>\r\n'
commit_case "CR singur în commit" 1 $'Add login\rCo-Authored-By: Claude <x@example.com>'

echo "== Autor și committer"
commit_case "autor cu nume de agent" 1 "Add login" "Claude" "ana@example.com" "$human_name" "$human_email"
commit_case "autor claude[bot]" 1 "Add login" "claude[bot]" "1+claude[bot]@users.noreply.github.com" "$human_name" "$human_email"
commit_case "autor cu adresă @anthropic.com" 1 "Add login" "$human_name" "ana@anthropic.com" "$human_name" "$human_email"
commit_case "autor cu ANTHROPIC.COM" 1 "Add login" "$human_name" "ana@ANTHROPIC.COM" "$human_name" "$human_email"
commit_case "committer cu nume de agent" 1 "Add login" "$human_name" "$human_email" "Codex" "ana@example.com"
commit_case "committer cu adresă de agent" 1 "Add login" "$human_name" "$human_email" "Robot" "copilot@example.com"
commit_case "autor Devinder Singh" 0 "Add login" "Devinder Singh" "devinder@example.com"
commit_case "autor Ana Mclaude" 0 "Add login" "Ana Mclaude" "ana@example.com"
commit_case "autor cu domeniu opus" 0 "Add login" "$human_name" "ana@opus-studio.ro"
commit_case "merge făcut de GitHub" 0 "Merge pull request #1 from org/feat" \
  "Ana Pop" "123+anapop@users.noreply.github.com" "GitHub" "noreply@github.com"

echo "== Codificarea declarată a commit-ului"
# Un commit cu antetul `encoding` altul decât UTF-8 pică pentru codificare, oricare ar fi textul:
# `git log --format` l-ar converti, iar IBM037 sau cp500 ar face autorul și mesajul goale.
encoded_case() { # nume cod_așteptat codificare mesaj [autor] [email]
  local name="$1" want="$2" encoding="$3"
  shift 3
  git checkout -q --detach base
  GIT_AUTHOR_NAME="${2:-$human_name}" GIT_AUTHOR_EMAIL="${3:-$human_email}" \
  GIT_COMMITTER_NAME="${2:-$human_name}" GIT_COMMITTER_EMAIL="${3:-$human_email}" \
    git -c i18n.commitEncoding="$encoding" commit -q --allow-empty --cleanup=verbatim -m "$1"
  expect "$name" "$want" bash "$script" base..HEAD
}
# Un commit scris direct ca obiect, cu antetul `encoding` dat (git commit nu scrie antetul pentru UTF-8).
raw_encoding_case() { # nume cod_așteptat codificare mesaj
  local sha
  sha="$(printf 'tree %s\nparent %s\nauthor %s <%s> 1765000000 +0200\ncommitter %s <%s> 1765000000 +0200\nencoding %s\n\n%s\n' \
    "$(git rev-parse 'base^{tree}')" "$(git rev-parse base)" "$human_name" "$human_email" \
    "$human_name" "$human_email" "$3" "$4" | git hash-object -t commit -w --stdin)"
  expect "$1" "$2" bash "$script" "base..$sha"
}
encoded_case "IBM037 cu trailer de agent" 1 IBM037 $'Add thing\n\nCo-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>' \
  Claude noreply@anthropic.com
encoded_case "IBM037 cu mesaj curat de om" 1 IBM037 "Add the login form"
encoded_case "cp500 cu trailer de agent" 1 cp500 $'Add thing\n\nCo-Authored-By: Claude <x@example.com>'
encoded_case "cp500 cu mesaj curat de om" 1 cp500 "Add the login form"
encoded_case 'ISO-8859-1 cu ș, mesaj cinstit' 1 ISO-8859-1 "Adaugă ștergerea zonei"
raw_encoding_case "antet encoding UTF-8, curat" 0 UTF-8 "Add the login form"
raw_encoding_case "antet encoding utf8, curat" 0 utf8 "Add the login form"
raw_encoding_case "antet encoding UTF-8 cu trailer de agent" 1 UTF-8 $'Add thing\n\nCo-Authored-By: Claude <x@example.com>'
git checkout -q --detach base
GIT_AUTHOR_NAME="$human_name" GIT_AUTHOR_EMAIL="$human_email" GIT_COMMITTER_NAME="$human_name" \
GIT_COMMITTER_EMAIL="$human_email" git -c i18n.commitEncoding=IBM037 commit -q --allow-empty -m "Add x"
expect_output "mesajul numește codificarea" 'codificare declarată „IBM037”' bash "$script" base..HEAD

echo "== Commit-uri de merge"
git checkout -q --detach base
make_commit "Add feature"
side="$(git rev-parse HEAD)"
git checkout -q --detach base
make_commit "Add other feature"
merge_side $'Merge feature\n\nCo-Authored-By: Claude <x@example.com>' "$side"
expect "merge cu trailer de agent" 1 bash "$script" base..HEAD
git checkout -q --detach base
make_commit "Add other feature"
merge_side "Merge feature" "$side"
expect "merge curat" 0 bash "$script" base..HEAD
git checkout -q --detach base
make_commit $'Add feature on the side\n\nCo-Authored-By: Claude <x@example.com>'
bad_side="$(git rev-parse HEAD)"
git checkout -q --detach base
make_commit "Add other feature"
merge_side "Merge feature" "$bad_side"
expect "commit rău pe partea adusă de merge" 1 bash "$script" base..HEAD

echo "== Interval, un singur commit, toată istoria"
git checkout -q --detach base
make_commit $'Add one\n\nCo-Authored-By: Devin <devin@example.com>'
make_commit "Add two"
make_commit "Add three"
expect "primul din trei" 1 bash "$script" base..HEAD
expect "doar vârful, fără interval" 0 bash "$script" HEAD
expect "doar primul, fără interval" 1 bash "$script" HEAD~2
expect "toată istoria până la vârf" 1 bash "$script" --history HEAD
expect "toată istoria curată" 0 bash "$script" --history base

echo "== Commit-uri deja pe main, aduse într-o ramură de domeniu"
git checkout -q --detach base
make_commit $'Old work on main\n\nCo-Authored-By: Claude <noreply@anthropic.com>'
git branch -f already-on-main HEAD
make_commit "Add the feature"
expect "commit rău venit din main, fără ATTRIBUTION_ALREADY_ON" 1 bash "$script" base..HEAD
expect "commit rău venit din main, sărit" 0 env ATTRIBUTION_ALREADY_ON=already-on-main bash "$script" base..HEAD
expect "ref necunoscut: se verifică tot intervalul" 1 env ATTRIBUTION_ALREADY_ON=nu-exista bash "$script" base..HEAD
make_commit $'More\n\nSigned-off-by: Copilot'
expect "commit rău propriu, cu ATTRIBUTION_ALREADY_ON" 1 env ATTRIBUTION_ALREADY_ON=already-on-main bash "$script" base..HEAD
# O etichetă `origin/main` pusă pe vârful PR-ului nu are voie să umbrească ramura din origin:
# altfel tot intervalul ar părea „deja pe main” și commit-ul rău ar trece.
git update-ref refs/remotes/origin/main already-on-main
git tag origin/main HEAD
expect "eticheta origin/main nu umbrește refs/remotes/origin/main" 1 env ATTRIBUTION_ALREADY_ON=origin/main bash "$script" base..HEAD
expect "ref complet refs/remotes/origin/main" 1 env ATTRIBUTION_ALREADY_ON=refs/remotes/origin/main bash "$script" base..HEAD
git checkout -q --detach already-on-main
make_commit "Clean work"
expect "ref complet: commit-ul rău din main se sare" 0 env ATTRIBUTION_ALREADY_ON=refs/remotes/origin/main bash "$script" base..HEAD
expect "nume scurt: commit-ul rău din main se sare" 0 env ATTRIBUTION_ALREADY_ON=origin/main bash "$script" base..HEAD
git tag -d origin/main >/dev/null
git update-ref -d refs/remotes/origin/main

echo "== Titlul și descrierea PR-ului"
git checkout -q --detach base
expect "fără nimic de verificat" 0 bash "$script" base..base
expect "titlu Generated with" 1 env PR_TITLE='Generated with Copilot' bash "$script" base..base
expect "titlu obișnuit" 0 env PR_TITLE='Add Claude API client' bash "$script" base..base
expect_output "mesajul arată linia" "descrierea PR-ului" env PR_BODY=$'Text\nGenerated with Claude Code' bash "$script"
expect_output "trailerul se arată cu adresa întreagă" "Claude <claude@opus-studio.ro>" env PR_BODY=$'Gata.\nCo-Authored-By: Claude <claude@opus-studio.ro>' bash "$script"
expect_output "mesajul spune cum se reformulează" "Reformulează" env PR_BODY='Generated with Claude Code' bash "$script"

# Metacaracterele din corp nu se execută niciodată.
marker="$work/executat"
body_meta="Text cu \`touch $marker-1\` și \$(touch $marker-2) și \"ghilimele\" și 'apostrof'
linie nouă; touch $marker-3 && echo \${HOME} | cat
\$((1+1)) * ? [a] ~ # ! %"
expect "corp cu metacaractere, curat" 0 env PR_BODY="$body_meta" bash "$script" base..base
expect "corp cu metacaractere și atribuire" 1 env PR_BODY="$body_meta
Generated with Claude \$(touch $marker-4)" bash "$script" base..base
expect "titlu cu metacaractere" 0 env PR_TITLE="Fix \`touch $marker-5\` \$(touch $marker-6)" bash "$script" base..base
if ls "$marker"-* >/dev/null 2>&1; then
  failed=$((failed + 1))
  echo "GREȘIT descrierea a fost executată: $(ls "$marker"-*)"
else
  passed=$((passed + 1))
  echo "ok    nimic din descriere nu s-a executat"
fi

echo "== Argumente"
expect "interval inexistent" 2 bash "$script" nu-exista..HEAD
expect "--history fără commit" 2 bash "$script" --history
expect "două argumente" 2 bash "$script" base HEAD

echo
echo "$passed trecute, $failed greșite"
[ "$failed" -eq 0 ]
