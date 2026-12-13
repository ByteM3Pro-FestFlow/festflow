#!/usr/bin/env bash
# Pică dacă un commit sau textul unui PR atribuie munca unui agent AI (regula din CLAUDE.md,
# „Agenții AI nu apar ca contribuitori”).
#
#     .github/scripts/check-attribution.sh <bază>..<vârf>      # fiecare commit din interval
#     .github/scripts/check-attribution.sh <commit>            # doar acel commit
#     .github/scripts/check-attribution.sh --history <commit>  # toată istoria până la el
#     PR_TITLE=… PR_BODY=… .github/scripts/check-attribution.sh [interval]
#
# Titlul și descrierea PR-ului vin doar din variabilele de mediu PR_TITLE și PR_BODY; se
# citesc ca text, nu se execută. Ieșire: 0 curat, 1 atribuire găsită, 2 argument greșit.
#
# Un „nume” este unul din NAMES, ca un cuvânt întreg: înainte și după el este marginea
# liniei sau un caracter care nu e literă sau cifră („claude[bot]”, „claude-fable-5-2” da;
# „Devinder”, „cursorul”, „Mclaude” nu). Literele cu diacritice contează ca litere. Într-o
# adresă de email contează doar partea dinaintea lui @, plus domeniul anthropic.com.
#
# Ce pică:
#   - un trailer: o linie care, după spații, `>`, `*` sau `-`, este `<cheie>: <valoare>`, cu
#     cheia terminată în `-by` (Co-Authored-By, Signed-off-by, Assisted-by, …), oricum scrisă,
#     iar valoarea numește un agent sau are o adresă @anthropic.com;
#   - o formulă de atribuire la începutul liniei (după semne, emoji, Markdown), urmată direct
#     de un nume: „Generated with Claude Code”, „> Scris de Claude”, „🤖 Generated with [Claude]”;
#   - o identitate cu adresă Anthropic (`Nume <…@anthropic.com>`) oriunde, un link spre o sesiune
#     de agent (claude.ai/code/session_, chatgpt.com/codex/tasks/, app.devin.ai/sessions/), un
#     subiect de commit care începe cu `aider:`;
#   - autorul sau committer-ul unui commit cu un nume sau o adresă ca mai sus;
#   - un commit cu o codificare declarată (antetul `encoding`) alta decât UTF-8.
# Un nume pomenit ca subiect („Route complex tasks to Fable”, „Mesajul este generat cu Claude
# prin API”) nu pică.
set -uo pipefail
export LC_ALL=C

NAMES='claude|anthropic|fable|opus|sonnet|haiku|mythos|chatgpt|openai|gpt-[0-9][[:alnum:]._-]*|codex|copilot|cursor|gemini|devin|aider|claudecode|claudebot|cursoragent|opencode|windsurf|jules'
# În localizarea C, octeții unei litere cu diacritice (UTF-8) sunt peste 0x7f: contează ca litere.
HI=$'\x80'-$'\xff'
EDGE="[^[:alnum:]$HI]"
NAME_RE="(^|$EDGE)($NAMES)($EDGE|\$)"
TRAILER_KEY='^[[:space:]>*-]*[a-z-]+-by[[:space:]]*:'
# Valoarea poate începe lipită de două puncte: `Co-Authored-By:Claude`.
TRAILER_RE="$TRAILER_KEY(.*$EDGE)?($NAMES)($EDGE|\$)"
TRAILER_ANTHROPIC_RE="$TRAILER_KEY.*@anthropic\\.com($EDGE|\$)"
S='[[:space:]]+'
A='(ă|Ă|e)?'
PHRASES="generated${S}(with|by|using)|made${S}(with|by)|created${S}(with|by)|written${S}(by|with)|authored${S}by|built${S}with|co-authored${S}by|assisted${S}by|generat${A}${S}(cu|de)|scris${A}${S}de|creat${A}${S}(cu|de)|realizat${A}${S}cu"
# Înaintea formulei pot sta semne și un număr de listă („1. ”, „2) ”).
PHRASE_RE="^[^[:alnum:]]*([0-9]+[.)][^[:alnum:]]*)?($PHRASES)[^[:alnum:]$HI]*($NAMES)($EDGE|\$)"
SESSION_RE='claude\.ai/code/session_|chatgpt\.com/codex/tasks/|app\.devin\.ai/sessions/'
ANTHROPIC_EMAIL_RE='@anthropic\.com$'
# Adresa în forma unei identități, `Nume <adresă>`; pomenită în proză (ca în CLAUDE.md) nu pică.
ANTHROPIC_IDENTITY_RE='<[^<>[:space:]]*@anthropic\.com>'

found=0
text_found=0
encoding_found=0

# Fiecare linie, cu CR tratat ca sfârșit de linie (Windows și Mac vechi).
lines_of() { printf '%s\n' "$1" | tr '\r' '\n'; }
# Aceeași linie, cu domeniile adreselor de email scoase: `ana@opus-studio.ro` devine `ana@`.
without_domains() { sed -E 's/@[[:alnum:]._-]+/@/g'; }

# Afișează fiecare linie care se potrivește regulii și ține minte că a găsit ceva. Când
# regula se aplică pe o formă filtrată a textului, se afișează linia originală.
report() { # unde regulă text-căutat grep-opțiuni tipar [text-afișat]
  local where="$1" rule="$2" text="$3" flags="$4" pattern="$5" shown="${6:-$3}" numbers n
  numbers="$(printf '%s\n' "$text" | grep -n "$flags" -- "$pattern" | cut -d: -f1)" || return 0
  found=1
  case "$where" in commit*) ;; *) text_found=1 ;; esac
  for n in $numbers; do
    printf '%s: %s: %s\n' "$where" "$rule" "$(printf '%s\n' "$shown" | sed -n "${n}p")"
  done
}

check_text() { # unde text
  local lines
  lines="$(lines_of "$2")"
  report "$1" "trailer cu agent" "$(printf '%s\n' "$lines" | without_domains)" -iE "$TRAILER_RE" "$lines"
  report "$1" "trailer cu adresă Anthropic" "$lines" -iE "$TRAILER_ANTHROPIC_RE"
  report "$1" "formulă de atribuire" "$lines" -iE "$PHRASE_RE"
  report "$1" "identitate cu adresă Anthropic" "$lines" -iE "$ANTHROPIC_IDENTITY_RE"
  report "$1" "link spre o sesiune de agent" "$lines" -iE "$SESSION_RE"
}

check_identity() { # unde rol nume email
  local local_part="${4%@*}"
  if printf '%s\n%s\n' "$3" "$local_part" | grep -iE -- "$NAME_RE" >/dev/null ||
    printf '%s\n' "$4" | grep -iE -- "$ANTHROPIC_EMAIL_RE" >/dev/null; then
    found=1
    printf '%s: %s numește un agent: %s <%s>\n' "$1" "$2" "$3" "$4"
  fi
}

# Desparte `Nume <email> marcaj-de-timp fus` ca git: numele până la primul `<`, fără spațiile
# de la sfârșit, adresa până la primul `>`. Scrie în variabilele id_name și id_email.
split_ident() { # valoare
  if [[ $1 =~ ^([^\<]*)\<([^\>]*)\> ]]; then
    id_name="${BASH_REMATCH[1]}"
    id_email="${BASH_REMATCH[2]}"
    while [[ $id_name == *" " ]]; do id_name="${id_name% }"; done
  else
    id_name="$1"
    id_email=""
  fi
}

check_commit() { # sha
  local sha="$1" where raw headers line message subject an="" ae="" cn="" ce="" id_name id_email
  where="commit $(git rev-parse --short "$sha")"
  # Obiectul commit-ului, citit așa cum e scris: `git log --format` ar converti autorul și
  # mesajul din codificarea declarată (`encoding`), iar una ca IBM037 le-ar face goale.
  raw="$(git cat-file commit "$sha")"
  headers="${raw%%$'\n\n'*}"
  case "$raw" in
    *$'\n\n'*) message="${raw#*$'\n\n'}" ;;
    *) message="" ;;
  esac
  while IFS= read -r line; do
    case "$line" in
      "author "*) split_ident "${line#author }"; an="$id_name"; ae="$id_email" ;;
      "committer "*) split_ident "${line#committer }"; cn="$id_name"; ce="$id_email" ;;
      # Doar UTF-8: altă codificare declarată poate ascunde textul de unelte care o respectă.
      "encoding "*)
        case "$(printf '%s' "${line#encoding }" | tr '[:upper:]' '[:lower:]')" in
          utf-8 | utf8) ;;
          *)
            found=1
            encoding_found=1
            printf '%s: codificare declarată „%s”, nu UTF-8: commit-ul nu se poate verifica\n' \
              "$where" "${line#encoding }"
            ;;
        esac
        ;;
    esac
  done <<< "$headers"
  check_identity "$where" "autorul" "$an" "$ae"
  check_identity "$where" "committer-ul" "$cn" "$ce"
  check_text "$where" "$message"
  subject="$(lines_of "$message" | head -n 1)"
  report "$where" "subiect scris de aider" "$subject" -iE '^[[:space:]]*aider:'
}

usage() {
  echo "folosire: $0 [<bază>..<vârf> | <commit> | --history <commit>]" >&2
  exit 2
}

mode=""
target=""
case $# in
  0) ;;
  1) [ "$1" = "--history" ] && usage; target="$1"; mode=one ;;
  2) [ "$1" = "--history" ] || usage; target="$2"; mode=history ;;
  *) usage ;;
esac
if [ "$mode" = one ] && [[ "$target" == *..* ]]; then
  mode=range
fi

if [ -n "$mode" ]; then
  case "$mode" in
    range)
      # Un PR spre o ramură de domeniu aduce des și commit-uri din main. Ele au fost judecate la
      # intrarea în main și autorul PR-ului nu le poate schimba: cu ATTRIBUTION_ALREADY_ON=<ref>
      # se sar commit-urile la care se ajunge din acel ref (dacă ref-ul există). Un nume scurt
      # (`origin/main`) se caută întâi ca refs/remotes/<nume>, ca o etichetă sau o ramură cu
      # același nume să nu-l poată umbri; ref-ul se folosește apoi prin commit-ul lui.
      skip=""
      if [ -n "${ATTRIBUTION_ALREADY_ON:-}" ]; then
        already=""
        case "$ATTRIBUTION_ALREADY_ON" in
          refs/*) ;;
          *) already="$(git rev-parse -q --verify "refs/remotes/$ATTRIBUTION_ALREADY_ON^{commit}")" ;;
        esac
        if [ -z "$already" ]; then
          already="$(git rev-parse -q --verify "$ATTRIBUTION_ALREADY_ON^{commit}")"
        fi
        if [ -n "$already" ]; then
          skip="^$already"
        fi
      fi
      # shellcheck disable=SC2086  # $skip este gol sau un singur argument
      commits="$(git rev-list "$target" $skip --)" || { echo "interval invalid: $target" >&2; exit 2; } ;;
    one) commits="$(git rev-list --no-walk "$target" --)" || { echo "commit invalid: $target" >&2; exit 2; } ;;
    history) commits="$(git rev-list "$target" --)" || { echo "commit invalid: $target" >&2; exit 2; } ;;
  esac
  count=0
  for sha in $commits; do
    count=$((count + 1))
    check_commit "$sha"
  done
  echo "verificate: $count commit-uri ($mode $target)"
fi

if [ -n "${PR_TITLE:-}" ]; then
  check_text "titlul PR-ului" "$PR_TITLE"
fi
if [ -n "${PR_BODY:-}" ]; then
  check_text "descrierea PR-ului" "$PR_BODY"
fi

if [ "$found" -ne 0 ]; then
  echo 'Atribuire către un agent AI găsită (regula din CLAUDE.md, „Agenții AI nu apar ca contribuitori”).' >&2
  echo 'Într-un commit: scoate linia (git commit --amend sau rebase pe ramura ta, înainte de integrare).' >&2
  if [ "$encoding_found" -ne 0 ]; then
    echo 'O codificare declarată alta decât UTF-8 pică mereu, oricare ar fi textul: refă commit-ul' >&2
    echo 'fără i18n.commitEncoding (git commit --amend sau rebase).' >&2
  fi
  if [ "$text_found" -ne 0 ]; then
    echo 'Reformulează linia arătată din titlul sau descrierea PR-ului: scoate numele uneltei din' >&2
    echo 'formula de atribuire („generated with”, „generat cu”, „scris de” și celelalte, la început' >&2
    echo 'de linie) sau spune direct ce face codul, de exemplu „Clientul se generează din contract' >&2
    echo 'cu openapi-typescript”. Un trailer „…-by:” cu un agent și linkurile spre sesiuni se scot.' >&2
  fi
  exit 1
fi
echo "curat: nicio atribuire către un agent AI"
