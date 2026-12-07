#!/bin/bash
# Render AirPet's artwork for the device from the design (design/moods.html).
#
# For each mood: a full-screen background (the scene, no dog), and one image per pose of
# just the box the dog occupies, WITH the scene behind it baked in. Baking the background
# in keeps its outline anti-aliased; the device draws the background, then the pose box
# on top, and never needs transparency.
#
#   sprites/<mood>/bg.png, sprites/<mood>/<pose>.png, sprites/layout.json
#   sprites/yucky_walk/<pose>.png (the poorly dog up and walking), sprites/finds/<find>[_ghost].png
#   sprites/clock/<mood>/<pose>.png (small, on plain sky, for the clock face)
#
# Needs Google Chrome (headless). Run with `just sprites`.
set -euo pipefail
cd "$(dirname "$0")/.."
CHROME="${CHROME:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}"
[ -x "$CHROME" ] || { echo "Chrome not found at $CHROME (set CHROME=...)"; exit 1; }

# where the dog is on the 320x240 screen: x y w h. The single source of truth: the device
# reads these from sprites/layout.json.
BOX_SIT="78 2 176 226"
BOX_LIE="46 90 244 142"
MOODS="thriving happy sleepy panting yucky"
SIT_POSES="trot_0 trot_1 trot_2 hop_up hop_dn base blink look_l look_r wag_up wag_dn joy joy_up joy_dn wide closed sniff sniff_in shake_a shake_b paw_l paw_r paw_l_up paw_l_dn paw_r_up paw_r_dn"
LIE_POSES="base joy wide sniff sniff_in paw_l paw_r"
FINDS="pebble stick leaf acorn daisy feather pinecone conker butterfly clover shell ladybird"

WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
# the harness: the design's own generator, plus a few lines that draw one sprite named by the URL
{
  echo '<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Color+Emoji&display=swap"><style>html,body{margin:0;background:#000;overflow:hidden}svg{display:block}.ec{visibility:hidden}</style><body><script>'
  sed -n '/^<script>$/,/^<\/script>$/p' design/moods.html | sed '1d;$d' | sed '/^\/\/ ---- page ----$/,$d'
  cat <<'JS'
const q = new URLSearchParams(location.search);
const mood = q.get('mood'), pose = q.get('pose');
// box is the window (what the screenshot is); vb, if given, is the box in design units
const box = (q.get('vb') || q.get('box')).split(',').map(Number);
const find_ = q.get('find'), emoji = q.get('emoji');
if (emoji) {                        // the StickS3's mood on the strip: its emoji on its white disc, on the band's colour (stTop)
  document.body.innerHTML = `<svg viewBox="7 3 24 24" width="24" height="24" xmlns="http://www.w3.org/2000/svg"><rect x="0" y="0" width="40" height="30" fill="${bandColour(MOODS[emoji].score)}"/>${stEmoji(7, 15, emoji)}</svg>`;
} else if (find_) {                        // one of its finds, 44 x 44 on white (the shelf, the badge and the summary are all white)
  const size = Number(q.get('size') || 44), ground = q.get('bg') || '#fff';   // the StickS3 wants other sizes, and its shelf is cream
  document.body.innerHTML = `<svg viewBox="-22 -22 44 44" width="${size}" height="${size}" xmlns="http://www.w3.org/2000/svg"><defs>${SIL}</defs><rect x="-22" y="-22" width="44" height="44" fill="${ground}"/>${find(find_, 0, 0, 1.05, !!q.get('ghost'))}</svg>`;
} else {
  if (q.get('fill')) document.body.style.background = MOODS[mood].sky;   // above the scene (the StickS3's tall crop of the lying dog)
  const sit = !!q.get('sit');       // the poorly dog, out of bed for a walk
  const table = MOODS[mood].pose === 'lie' && !sit ? LIE_POSES : POSES;
  const entry = table[pose];
  const o = pose === 'bg' ? { dog: false } : Object.assign({}, typeof entry === 'function' ? entry(mood) : entry);
  const scale = Number(q.get('scale') || 1), plain = !!q.get('plain');
  document.body.innerHTML = pom(mood, Object.assign(o, { ui: false, box, sit, scale, plain }));
}
JS
  echo '</script></body>'
} > "$WORK/sprite.html"

shot() {  # mood pose "x y w h" out.png
  local box=($3)
  "$CHROME" --headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=1 \
    --window-size="${box[2]},${box[3]}" --screenshot="$4" \
    "file://$WORK/sprite.html?mood=$1&pose=$2&box=${box[0]},${box[1]},${box[2]},${box[3]}${5:-}" >/dev/null 2>&1
}

emoji_shots() {  # the StickS3's five mood emoji (Noto Color Emoji, OFL), 24 x 24; the font comes from Google Fonts, so give it time
  mkdir -p "$1/emoji"
  for mood in $MOODS; do
    "$CHROME" --headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=1 --virtual-time-budget=5000 \
      --window-size=24,24 --screenshot="$1/emoji/$mood.png" "file://$WORK/sprite.html?emoji=$mood&box=0,0,24,24" >/dev/null 2>&1
  done
}

# `just stick-sprites emoji` redraws only the emoji, leaving its poses alone
if [ "${1:-}" = stick ] && [ "${2:-}" = emoji ]; then
  emoji_shots sprites_stick
  docker run --rm -v "$PWD/sprites_stick/emoji":/s alpine:3.20 sh -c \
    "apk add -q pngquant >/dev/null && find /s -name '*.png' -exec pngquant --force --skip-if-larger --quality 75-98 --speed 1 --ext .png {} \; ; exit 0"
  echo "$(du -sh sprites_stick/emoji | cut -f1) in sprites_stick/emoji/"
  exit 0
fi

# ---- the StickS3 (`just stick-sprites`): 135 x 240 portrait, about 1.6 MB of flash ----
# Its region is the 135 x 184 under the mood strip. Each pose is the whole region with the
# scene baked in (no separate background: on this screen it IS the region), only the
# poses the stick uses, squeezed to a palette. The crops match the design page's StickS3
# section (stDog), so what the page shows is what the stick shows.
if [ "${1:-}" = stick ]; then
  OUT=sprites_stick
  SIT_VB="74,2,172,234.4"; SIT_SCALE=0.78488      # 172 x 234.4 design units -> 135 x 184
  LIE_VB="34,-127,262,357"; LIE_SCALE=0.51527     # the lying dog is wide: sky fills in above
  STICK_POSES="base blink wag_up wag_dn joy joy_up joy_dn closed look_l sniff sniff_in hop_up hop_dn trot_0 trot_1 trot_2 paw_l paw_r tilt_l tilt_r bow_up bow_dn belly_l belly_r"
  # zoomies only follow a sniff of 80 or more (always thriving), a shake one under 40 (panting:
  # the poorly dog lies in bed): render each only where it can show, flash is tight (7 Nov 2026)
  ZOOM_POSES="zoom_l zoom_up zoom_r"; SHAKE_POSES="shake_l shake_r"
  WALK_POSES="base joy closed look_l sniff sniff_in hop_up hop_dn trot_0 trot_1 trot_2"
  rm -rf "$OUT"; mkdir -p "$OUT/finds" "$OUT/yucky_walk"
  n=0
  for mood in $MOODS; do
    mkdir -p "$OUT/$mood"
    if [ "$mood" = yucky ]; then poses="$LIE_POSES"; vb="$LIE_VB"; sc="$LIE_SCALE"; else poses="$STICK_POSES"; vb="$SIT_VB"; sc="$SIT_SCALE"; fi
    [ "$mood" = thriving ] && poses="$poses $ZOOM_POSES"
    [ "$mood" = panting ] && poses="$poses $SHAKE_POSES"
    for pose in $poses; do shot "$mood" "$pose" "0 0 135 184" "$OUT/$mood/$pose.png" "&vb=$vb&scale=$sc&fill=1"; n=$((n + 1)); done
    printf '%s ' "$mood"
  done
  for pose in $WALK_POSES; do shot yucky "$pose" "0 0 135 184" "$OUT/yucky_walk/$pose.png" "&vb=$SIT_VB&scale=$SIT_SCALE&sit=1"; n=$((n + 1)); done
  printf 'yucky_walk '
  for f in $FINDS; do     # the shelf (96, cream, and its shadow), the walk's badge (56) and the summary (44)
    shot happy base "0 0 96 96" "$OUT/finds/$f.png" "&find=$f&size=96&bg=%23FFF8EA"
    shot happy base "0 0 96 96" "$OUT/finds/${f}_ghost.png" "&find=$f&size=96&bg=%23FFF8EA&ghost=1"
    shot happy base "0 0 56 56" "$OUT/finds/${f}_56.png" "&find=$f&size=56"
    shot happy base "0 0 44 44" "$OUT/finds/${f}_44.png" "&find=$f&size=44"; n=$((n + 4))
  done
  echo "finds"
  emoji_shots "$OUT"; n=$((n + 5))
  echo "$n images, $(du -sh "$OUT" | cut -f1) before squeezing"
  # to a palette: pngquant in a container (nothing on the host); a file it can't improve is left alone
  docker run --rm -v "$PWD/$OUT":/s alpine:3.20 sh -c \
    "apk add -q pngquant >/dev/null && find /s -name '*.png' -exec pngquant --force --skip-if-larger --quality 75-98 --speed 1 --ext .png {} \; ; exit 0"
  echo "$(du -sh "$OUT" | cut -f1) in $OUT/"
  exit 0
fi

rm -rf sprites; mkdir -p sprites
n=0
for mood in $MOODS; do
  mkdir -p "sprites/$mood"
  if [ "$mood" = yucky ]; then box="$BOX_LIE"; poses="$LIE_POSES"; else box="$BOX_SIT"; poses="$SIT_POSES"; fi
  shot "$mood" bg "0 0 320 240" "sprites/$mood/bg.png"; n=$((n + 1))
  for pose in $poses; do shot "$mood" "$pose" "$box" "sprites/$mood/$pose.png"; n=$((n + 1)); done
  printf '%s ' "$mood"
done
# the poorly dog normally lies in bed; on a walk it's up, in the same murky scene
mkdir -p sprites/yucky_walk
for pose in $SIT_POSES; do shot yucky "$pose" "$BOX_SIT" "sprites/yucky_walk/$pose.png" "&sit=1"; n=$((n + 1)); done
printf 'yucky_walk '
# what it finds on walks: each as found, and as the faint outline of one not found yet
mkdir -p sprites/finds
for f in $FINDS; do
  shot happy base "0 0 44 44" "sprites/finds/$f.png" "&find=$f"
  shot happy base "0 0 44 44" "sprites/finds/${f}_ghost.png" "&find=$f&ghost=1"; n=$((n + 2))
done
printf 'finds '
# small, on its plain sky, for the clock face: awake, blinking and asleep
CLOCK_SCALE=0.4
for mood in $MOODS; do
  mkdir -p "sprites/clock/$mood"
  if [ "$mood" = yucky ]; then box="$BOX_LIE"; else box="$BOX_SIT"; fi
  b=($box); small="${b[0]} ${b[1]} $(printf '%.0f' "$(echo "${b[2]} * $CLOCK_SCALE" | bc)") $(printf '%.0f' "$(echo "${b[3]} * $CLOCK_SCALE" | bc)")"
  for pose in base blink closed; do
    shot "$mood" "$pose" "$small" "sprites/clock/$mood/$pose.png" "&plain=1&scale=$CLOCK_SCALE&vb=${b[0]},${b[1]},${b[2]},${b[3]}"; n=$((n + 1))
  done
done
printf 'clock'
echo
b1=($BOX_SIT); b2=($BOX_LIE)
cat > sprites/layout.json <<JSON
{"sit": [${b1[0]}, ${b1[1]}, ${b1[2]}, ${b1[3]}], "lie": [${b2[0]}, ${b2[1]}, ${b2[2]}, ${b2[3]}], "lying": ["yucky"]}
JSON
echo "$n images, $(du -sh sprites | cut -f1) in sprites/"
