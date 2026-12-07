# AirPet firmware.
#
# Tests run under a MicroPython container, never the host (the image is amd64-only;
# Docker Desktop runs it under emulation on Apple silicon).
#
# Talking to the device is the one host-side exception: Docker on macOS can't pass a USB
# serial port through, so mpremote runs on the host via uvx — pinned, no install, and
# with its own cache so it doesn't depend on the state of ~/.cache/uv.

export UV_CACHE_DIR := justfile_directory() / ".uv-cache"
# The board's port: mpremote's own search misses a StickS3 on UIFlow2 2.5.5 (its USB id is new to
# it), so name the first /dev/cu.usbmodem*; `just port=/dev/cu.usbmodemXXXX <recipe>` picks another.
port     := `ls /dev/cu.usbmodem* 2>/dev/null | head -1 || true`
mp       := "uvx mpremote@1.29.0 connect " + if port == "" { "auto" } else { port }
firmware := "faces.py reactions.py pulse.py history.py modem.py walk.py facts.py clock.py settings.py setup.py shared.py"
# the StickS3 (stick.py) needs fewer: no clock and none of the CoreS3's drawing (faces.py: 58 KB its flash has no room for)
stick_firmware := "stick_faces.py stick_input.py outing.py copycat.py shared.py reactions.py pulse.py history.py walk.py facts.py settings.py setup.py"   # no modem.py: the stick never loads it, and flash is tight
# what the device reports on its details screen: the version (or commit) it was deployed from, and when
version  := `git describe --tags --always --dirty 2>/dev/null || echo unknown` + ", " + `date +%Y-%m-%d`

# (-X heapsize: the stub records every draw call, and a flip-book animation makes a lot)
mpy := "docker run --rm --platform linux/amd64 -v " + justfile_directory() + ":/w micropython/unix:latest -X heapsize=32M"

# Run the stubbed firmware tests
test:
    {{mpy}} /w/tests/test_pulse.py
    {{mpy}} /w/tests/test_modem.py
    {{mpy}} /w/tests/test_reactions.py
    {{mpy}} /w/tests/test_faces.py
    {{mpy}} /w/tests/test_history.py
    {{mpy}} /w/tests/test_walk.py
    {{mpy}} /w/tests/test_outing.py
    {{mpy}} /w/tests/test_facts.py
    {{mpy}} /w/tests/test_clock.py
    {{mpy}} /w/tests/test_setup.py
    {{mpy}} /w/tests/test_pompom.py
    {{mpy}} /w/tests/test_stick.py
    {{mpy}} /w/tests/test_sniff_map.py
    {{mpy}} /w/tests/test_copycat.py

# Syntax-check the firmware files
check:
    {{mpy}} -c "import sys; sys.path.insert(0, '/w/tests/stubs'); sys.path.insert(0, '/w'); import pulse; print('pulse.py ok')"

# ---- device (plug the CoreS3 in over USB-C; close Thonny / M5Burner first) ----

# List serial ports — the CoreS3 appears as /dev/cu.usbmodem…
ports:
    {{mp}} connect list

# pompom.py lands as main.py; our boot.py replaces UIFlow's (the original is kept once as
# boot_uiflow.py.bak — see boot.py for why).
#
# Copy the firmware and this device's config to it, and restart it
deploy: _config
    {{mp}} exec "import os; 'boot_uiflow.py.bak' in os.listdir('/flash') or os.rename('/flash/boot.py', '/flash/boot_uiflow.py.bak')"
    {{mp}} exec "import os; 'sounds' in os.listdir('/flash') or os.mkdir('/flash/sounds')"
    {{mp}} cp -r sprites :/flash/
    {{mp}} exec "import os; [os.remove('/flash/' + f) for f in ('secrets.py', 'exposure.py', 'pompom_exposure.json') if f in os.listdir('/flash')]"
    {{mp}} cp sounds/*.wav :/flash/sounds/ + cp {{firmware}} boot.py config.py :/flash/ + cp pompom.py :/flash/main.py + exec "f = open('/flash/version.txt', 'w'); f.write('{{version}}'); f.close()" + reset
    @echo "Deployed. 'just logs' to watch it."

# The fast loop while tuning — edit, Ctrl-C, 'just run' again. The device imports these
# files over USB, so unplug and it's back to whatever was last deployed.
#
# Run straight from this folder with nothing copied to the device
run: _config
    {{mp}} mount . run pompom.py

# Watch what the device prints (Ctrl-] to leave, Ctrl-C to stop it, Ctrl-D to restart it)
logs:
    {{mp}} repl

# Restart the device
reset:
    {{mp}} reset

# What's on the device
ls:
    {{mp}} ls :/flash/

# Forget its last reading, history, pairing state and mute — a factory-fresh AirPet
wipe-state:
    {{mp}} exec "import os; [os.remove('/flash/' + f) for f in os.listdir('/flash') if f.startswith('pompom_') and f.endswith('.json')]" + reset

_config:
    @test -f config.py || (echo "No config.py — copy config.py.template, nothing in it needs filling in (see README.md)" && exit 1)

# ---- sounds ----

# Trims, levels and fades each clip listed in sounds/sources.tsv. Runs in a container.
#
# Rebuild the device sounds (sounds/<slot>.wav) from the chosen sources (sounds/src/)
sounds:
    docker run --rm -v {{justfile_directory()}}:/w -w /w python:3.12-slim python tools/prepare_sounds.py

# Pass 1: each candidate plays and you say which slot it suits. Pass 2: the candidates
# for each slot play together and you choose. Picks land in sounds/picks.tsv.
# `just audition jingle` auditions only files starting "jingle" and keeps your other picks.
#
# Audition the candidate sounds on this Mac and pick one per slot
audition only="":
    @bash tools/audition.sh {{only}}

# Play one candidate on the device's own speaker, e.g. `just hear bark_cute_caap_427167`
hear name volume="96":
    {{mp}} mount . exec "VOLUME = {{volume}}; ONLY = '{{name}}'" + run tools/hear_picks.py + reset

# Each is named on its screen as it plays; it restarts afterwards.
#
# Play its finished sounds (sounds/<slot>.wav) on the device, in order
hear-picks volume="96":
    {{mp}} mount . exec "VOLUME = {{volume}}" + run tools/hear_picks.py + reset

# ---- artwork ----

# Needs Google Chrome. The design page is the source: change a pose there, re-run this.
#
# Render the device artwork (sprites/) from design/moods.html
sprites:
    bash tools/render_sprites.sh

# Runs the real drawing code against a recorder and replays it as images, so layout can be
# checked by eye. Shapes are exact; text metrics are approximate; sprites show as outlines.
#
# Render the device's screens to preview/*.png without the device
preview:
    bash tools/preview.sh

# ---- history ----

# For showing the charts before it has lived a month: 35 days of made-up readings. The
# charts say "(demo data)" while it's in place. `just clear-history` removes it.
#
# Fill the device's history with clearly-labelled demo data
demo-history:
    {{mp}} mount . run tools/demo_history.py + reset

# Erase the device's air-quality history (real or demo)
clear-history:
    {{mp}} exec "import os; 'pompom_history.json' in os.listdir('/flash') and os.remove('/flash/pompom_history.json')" + reset

# ---- the StickS3: AirPet for a backpack (stick.py; plug it in over USB-C) ----
# Every call says `resume`: UIFlow2's own start-up app runs from its boot.py until the
# first deploy replaces it, and a soft reset would start it again.

# Render the StickS3's artwork (sprites_stick/) from design/moods.html; `just stick-sprites emoji` redraws only the mood emoji
stick-sprites *what:
    bash tools/render_sprites.sh stick {{what}}
    {{mpy}} /w/tools/pack_sprites.py /w/sprites_stick

# Pack the StickS3's artwork without re-rendering it (one file a folder: flash rounds every file up to 4 KB)
stick-pack:
    {{mpy}} /w/tools/pack_sprites.py /w/sprites_stick

# Put AirPet on a StickS3: the stick's modules, its artwork and sounds, config.py, and stick.py as main.py
deploy-stick: _config
    {{mp}} resume exec "import os; 'boot_uiflow.py.bak' in os.listdir('/flash') or os.rename('/flash/boot.py', '/flash/boot_uiflow.py.bak')"
    {{mp}} resume exec "import os; [os.mkdir('/flash/' + d) for d in ('sounds', 'sprites_stick') if d not in os.listdir('/flash')]"
    {{mp}} resume exec "import os; d = '/flash/sprites_stick'; [([os.remove(d + '/' + f + '/' + g) for g in os.listdir(d + '/' + f)], os.rmdir(d + '/' + f)) for f in os.listdir(d) if os.stat(d + '/' + f)[0] & 0x4000]"
    {{mp}} resume cp sprites_stick/*.pack :/flash/sprites_stick/
    {{mp}} resume cp sounds/*.wav :/flash/sounds/ + cp {{stick_firmware}} boot.py config.py :/flash/ + cp stick.py :/flash/main.py + exec "f = open('/flash/version.txt', 'w'); f.write('{{version}}'); f.close()" + reset
    @echo "Deployed to the StickS3. 'just logs' to watch it."

# Fetch its power log (a line every ten minutes: level, millivolts, bat/chg/usb) and report how
# long a charge lasts and how long charging takes. Reading the file stops its program, so it
# is restarted afterwards: that costs a boot (and the poll it makes on waking), so fetch it
# now and then, not every few minutes. The log stays on the device; `just power-clear` empties it
power-report:
    {{mp}} resume cp :/flash/pompom_power.log power.log + reset
    {{mpy}} /w/tools/power_report.py /w/power.log

power-clear:
    {{mp}} resume rm :/flash/pompom_power.log + reset

# Fetch its day log (one line per thing that happened: boots, wakes, sniffs, joins, outings, its bag, errors)
# and print the day in order with a summary. Fetching restarts it, like the power report.
day-report:
    {{mp}} resume cp :/flash/pompom_day.log day.log + reset
    {{mpy}} /w/tools/day_report.py /w/day.log

day-clear:
    {{mp}} resume rm :/flash/pompom_day.log + reset

# Fetch where its sniffs were and draw them on a map (sniffs.html, opened in the browser): a dot a
# sniff in its air's colour, in the order taken. `just sniff-map 2026-11-04` keeps one UK day.
# Served from localhost, not opened as a file: OpenStreetMap's tile servers refuse requests with no
# Referer, which is what a file:// page sends. Only map/ is served, never the repo (config.py has
# secrets), and the server stops itself after ten minutes.
sniff-map day="":
    {{mp}} resume cp :/flash/pompom_sniffs.log sniffs.log + reset
    mkdir -p map
    {{mpy}} /w/tools/sniff_map.py /w/sniffs.log /w/map/sniffs.html {{day}}
    docker rm -f pompom-map >/dev/null 2>&1 || true
    docker run -d --rm --name pompom-map -p 127.0.0.1:8765:8000 -v "{{justfile_directory()}}/map":/srv:ro -w /srv python:3.13-slim timeout 600 python -m http.server 8000 >/dev/null
    sleep 1
    open http://localhost:8765/sniffs.html

sniff-clear:
    {{mp}} resume rm :/flash/pompom_sniffs.log + reset
# Measure what each power state costs, ON BATTERY: puts tools/powertest.py on as main.py in place of
# AirPet. Unplug it and leave it an hour; then plug in and `just power-test-report`.
power-test:
    {{mp}} resume rm :/flash/power_probe.log 2>/dev/null || true
    {{mp}} resume cp tools/powertest.py :/flash/main.py + reset
    @echo "Unplug it and leave it for an hour. Then plug in and run: just power-test-report"

# Read the power test's result and put AirPet back
power-test-report:
    {{mp}} resume cp :/flash/power_probe.log power_probe.log + rm :/flash/power_probe.log
    {{mpy}} /w/tools/power_probe_report.py /w/power_probe.log
    just deploy-stick

# ---- the browser installer: AirPet on a StickS3 from Chrome or Edge, no tools ----
# The page is docs/ (GitHub Pages) and the image it installs is docs/firmware/.
# Releases are built by .github/workflows/release.yml from a version tag; see "Releasing" in the README.

uiflow_version := "2.5.5"
uiflow_asset   := "uiflow-a61a294-esp32s3-spiram-8mb-sticks3-v2.5.5-20261118.bin"
uiflow_sha256  := "fe651b58be64f46a461f24aefe890fd5b5db686fa7c022bc2c990df95d7963d3"   # what we tested; a changed download stops the build

# Build docs/firmware/ (git-ignored; a release attaches it): M5Stack's UIFlow2 image for the StickS3 with its files (comments stripped) on /flash, and its ESP Web Tools manifest
web-image:
    @test -z "$(git status --porcelain)" || { echo "Commit your changes first: the image is named after the version or commit it was built from."; exit 1; }
    mkdir -p .uiflow docs/firmware
    test -f .uiflow/{{uiflow_asset}} || curl -fL -o .uiflow/{{uiflow_asset}} https://github.com/m5stack/uiflow-micropython/releases/download/{{uiflow_version}}/{{uiflow_asset}}
    echo "{{uiflow_sha256}}  .uiflow/{{uiflow_asset}}" | shasum -a 256 -c -
    docker run --rm -v "{{justfile_directory()}}":/w:ro -v "{{justfile_directory()}}/docs/firmware":/out python:3.12-slim bash -c "pip install -q --root-user-action=ignore littlefs-python==0.12.0 && python -I /w/tools/build_web_image.py /w/.uiflow/{{uiflow_asset}} /w /out '$(git describe --tags --always), $(date +%Y-%m-%d)'"

# Serve docs/ on localhost (Web Serial needs a secure page, and localhost counts) to install a new
# image from the page before it's published. Only docs/ is served; it stops itself after half an hour.
web-page:
    docker rm -f airpet-page >/dev/null 2>&1 || true
    docker run -d --rm --name airpet-page -p 127.0.0.1:8766:8000 -v "{{justfile_directory()}}/docs":/srv:ro -w /srv python:3.13-slim timeout 1800 python -m http.server 8000 >/dev/null
    sleep 1
    open http://localhost:8766/#install
