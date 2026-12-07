#!/bin/bash
# Audition the candidate sounds and choose one per slot.
#
#   Pass 1: every candidate plays in turn. Type the number of the slot it could fill
#           (several numbers if it suits more than one), or Enter to skip it.
#   Pass 2: for each slot with candidates, they play one after another and you pick.
#
# Picks are written to sounds/picks.tsv (slot <tab> file). Pass 1 is saved as you go in
# sounds/candidates/assignments.tsv, so you can stop and come back.
#
# With an argument, only candidates whose filename starts with it are auditioned, and only
# the slots you assign them to are re-chosen; every other pick is kept. For example
# `audition.sh jingle` after new jingles arrive.
#
# Works with the stock macOS bash (3.2). AUDITION_PLAYER overrides the player (tests).

DIR="$(cd "$(dirname "$0")/.." && pwd)/sounds"
CAND="$DIR/candidates"
ASSIGN="$CAND/assignments.tsv"
PICKS="$DIR/picks.tsv"
PLAYER="${AUDITION_PLAYER:-afplay}"
ONLY="${1:-}"

SLOTS=(bark woof whine sniff pant sneeze yawn cough jingle chirp)
NAMES=("Bark or yip" "Soft woof or boof" "Happy whine" "Sniffing" "Panting" "Sneeze" "Yawn or sleepy sigh" "Cough" "Found-something jingle" "Chirp or pop")

bold() { printf '\033[1m%s\033[0m' "$1"; }
play() { "$PLAYER" "$1" 2>/dev/null; }
menu() {
  echo
  local i=0
  while [ $i -lt ${#SLOTS[@]} ]; do printf '  %2d  %s\n' $((i + 1)) "${NAMES[$i]}"; i=$((i + 1)); done
  echo
}
valid() { case "$1" in ''|*[!0-9]*) return 1 ;; esac; [ "$1" -ge 1 ] && [ "$1" -le ${#SLOTS[@]} ]; }

TOUCHED=""
FILES=()
for f in "$CAND"/"$ONLY"*.16k.wav; do [ -e "$f" ] && FILES+=("$f"); done
if [ ${#FILES[@]} -eq 0 ]; then echo "No candidates matching '$ONLY' in $CAND"; exit 1; fi
touch "$ASSIGN" "$PICKS"

# ---- pass 1: assign ----
skip_pass1=no
if [ -n "$ONLY" ]; then
  # a partial run: forget what was said before about just these files, keep the rest
  for f in "${FILES[@]}"; do
    base="$(basename "$f" .16k.wav)"
    awk -F'\t' -v b="$base" '$2 != b' "$ASSIGN" > "$ASSIGN.tmp" && mv "$ASSIGN.tmp" "$ASSIGN"
  done
  echo "Auditioning the ${#FILES[@]} candidates starting '$ONLY'. Other picks are kept."
elif [ -s "$ASSIGN" ]; then
  printf 'Found earlier assignments (%s). Keep them and go straight to choosing? [y/N] ' "$(wc -l < "$ASSIGN" | tr -d ' ') saved"
  read -r ans
  case "$ans" in y|Y) skip_pass1=yes ;; *) : > "$ASSIGN" ;; esac
else
  : > "$ASSIGN"
fi

if [ "$skip_pass1" = no ]; then
  echo
  echo "$(bold 'Pass 1 of 2: what could each sound be?')"
  echo "After each sound, type a slot number (or several, e.g. 1 2), or:"
  echo "  Enter = skip    r = replay    m = show the slots again    q = finish this pass early"
  menu
  n=0
  for f in "${FILES[@]}"; do
    n=$((n + 1))
    base="$(basename "$f" .16k.wav)"
    printf '[%d/%d] %s\n' "$n" "${#FILES[@]}" "$(bold "$base")"
    play "$f"
    while true; do
      printf '   slot? '
      read -r ans || { ans=q; echo; }
      case "$ans" in
        r|R) play "$f"; continue ;;
        m|M) menu; continue ;;
        q|Q) break 2 ;;
        '') break ;;
      esac
      ok=yes
      for num in $ans; do valid "$num" || ok=no; done
      if [ "$ok" = no ]; then echo "   numbers 1-${#SLOTS[@]} only (or Enter, r, m, q)"; continue; fi
      for num in $ans; do
        printf '%s\t%s\n' "${SLOTS[$((num - 1))]}" "$base" >> "$ASSIGN"
        TOUCHED="$TOUCHED ${SLOTS[$((num - 1))]} "
        echo "   -> ${NAMES[$((num - 1))]}"
      done
      break
    done
  done
fi

# ---- summary ----
echo
echo "$(bold 'Candidates so far')"
i=0
while [ $i -lt ${#SLOTS[@]} ]; do
  list="$(awk -F'\t' -v s="${SLOTS[$i]}" '$1 == s { print $2 }' "$ASSIGN" | sort -u)"
  if [ -n "$list" ]; then
    printf '  %2d  %s\n' $((i + 1)) "${NAMES[$i]}"
    echo "$list" | sed 's/^/        /'
  else
    printf '  %2d  %s: none\n' $((i + 1)) "${NAMES[$i]}"
  fi
  i=$((i + 1))
done

# ---- pass 2: choose ----
echo
echo "$(bold 'Pass 2 of 2: pick one for each slot')"
echo "The candidates play in order. Then type the number you want, or:"
echo "  Enter = none for this slot    r = play them all again    a number + r (e.g. 2r) = replay just that one"
[ -z "$ONLY" ] && : > "$PICKS"
i=0
while [ $i -lt ${#SLOTS[@]} ]; do
  slot="${SLOTS[$i]}"
  if [ -n "$ONLY" ]; then
    case "$TOUCHED" in *" $slot "*) ;; *) i=$((i + 1)); continue ;; esac
    awk -F'\t' -v s="$slot" '$1 != s' "$PICKS" > "$PICKS.tmp" && mv "$PICKS.tmp" "$PICKS"
  fi
  OPTS=()
  while IFS= read -r line; do [ -n "$line" ] && OPTS+=("$line"); done <<EOT
$(awk -F'\t' -v s="$slot" '$1 == s { print $2 }' "$ASSIGN" | sort -u)
EOT
  i=$((i + 1))
  [ ${#OPTS[@]} -eq 0 ] && continue
  echo
  echo "$(bold "${NAMES[$((i - 1))]}")"
  replay=all
  while true; do
    if [ "$replay" = all ]; then
      k=0
      while [ $k -lt ${#OPTS[@]} ]; do
        printf '   %d  %s\n' $((k + 1)) "${OPTS[$k]}"
        play "$CAND/${OPTS[$k]}.16k.wav"
        sleep 0.3
        k=$((k + 1))
      done
    fi
    replay=none
    if [ ${#OPTS[@]} -eq 1 ]; then printf '   keep it? 1 = yes, Enter = no: '; else printf '   which one? (1-%d): ' ${#OPTS[@]}; fi
    read -r ans || { ans=''; echo; }
    case "$ans" in
      '') echo "   -> none"; break ;;
      r|R) replay=all; continue ;;
      *r|*R)
        num="${ans%[rR]}"
        if [ -n "$num" ] && [ -z "${num//[0-9]/}" ] && [ "$num" -ge 1 ] && [ "$num" -le ${#OPTS[@]} ]; then
          play "$CAND/${OPTS[$((num - 1))]}.16k.wav"
        else
          echo "   that isn't one of them"
        fi
        continue ;;
    esac
    if [ -z "${ans//[0-9]/}" ] && [ "$ans" -ge 1 ] && [ "$ans" -le ${#OPTS[@]} ]; then
      printf '%s\t%s\n' "$slot" "${OPTS[$((ans - 1))]}" >> "$PICKS"
      echo "   -> ${OPTS[$((ans - 1))]}"
      break
    fi
    echo "   type a number from 1 to ${#OPTS[@]}, r to replay, or Enter for none"
  done
done

# ---- result ----
echo
echo "$(bold 'Your picks')"
if [ -s "$PICKS" ]; then
  i=0
  while [ $i -lt ${#SLOTS[@]} ]; do
    pick="$(awk -F'\t' -v s="${SLOTS[$i]}" '$1 == s { print $2 }' "$PICKS")"
    printf '  %-24s %s\n' "${NAMES[$i]}" "${pick:--}"
    i=$((i + 1))
  done
  echo
  echo "Saved to sounds/picks.tsv. To hear one on AirPet's own speaker: just hear <name>"
else
  echo "  none chosen"
fi
