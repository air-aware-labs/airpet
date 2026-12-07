# AirPet

AirPet is a small, fluffy Shiba Inu that lives on a child's backpack and feels the air.
Clean air and it's thriving; poor air and it's poorly. Press its nose and it sniffs the
air right where it is and tells you what it's like. AirPet is a £20 M5Stack StickS3, this
open-source firmware, and the public air-quality API behind the AirTrack app.

It exists to show what a maker can build on that API. The firmware is MIT-licensed, the
artwork is yours to remix, and AirPet uses nothing a third party can't. It's made by
[Air Aware Labs](https://www.airawarelabs.com), the company behind the AirTrack app.

<!-- photo: AirPet on the StickS3, on a backpack strap -->

## Quickstart

1. **Get an M5Stack StickS3** and a USB-C data cable ([what you need](#what-you-need)).
2. **[Install AirPet from your browser](https://airpet.airawarelabs.com/#install)**:
   Chrome or Edge on a computer, about two minutes.
3. **Switch it off and on** (double-press, then press, the left-hand button) and **scan the QR code** on the stick with your phone to set it up in the AirTrack app.
4. **Read [the family guide](https://airpet.airawarelabs.com/)**: how to
   play with AirPet, for children and grown-ups.

Want to change the code? [Build it yourself](#build-it-yourself).

## What it does

- **Its mood is the air.** A strip across the top shows the air-quality score in its
  colour; under it, AirPet is thriving, happy, sleepy, panting or poorly.
- **Sniff.** The front button checks the air right here. AirPet wrinkles its nose while it
  waits, then says what it smelt, and now and then adds a short, sourced fact about air.
- **Out and about.** On walkies, or once it has been carried for a few minutes, it sniffs
  by itself while it moves. Cleaner air means nicer finds, kept on a shelf of twelve.
- **No Wi-Fi needed outside.** Away from Wi-Fi each sniff goes in its bag. Home again, each
  is scored for when and where it was taken, and coming home is the reveal: the trip on one
  page, then today's chart.
- **Copycat and tricks.** It repeats what you say in a squeaky or deep voice (never saved or
  sent), and shows off five animations.

The [family guide](https://airpet.airawarelabs.com/) explains all of it for
children and parents. This README is for makers.

## What you need

| | Notes |
|---|---|
| **M5Stack StickS3** | About £20 from [The Pi Hut](https://thepihut.com/products/m5sticks3-esp32s3-mini-iot-dev-kit) or M5Stack: a 1.14" screen, two buttons, an accelerometer, a speaker, a microphone, a 250 mAh battery and a lanyard hole. |
| **A USB-C data cable** | To install and to charge. Some cables only charge. |
| **The AirTrack app with AirTrack Premium** | AirPet pairs to your account, and each sniff costs one of its credits (1,000 a month). |
| **2.4 GHz Wi-Fi at home** | It can't see 5 GHz networks. |
| A lanyard | Optional, for the backpack: [one like this](https://www.amazon.co.uk/dp/B0DNHVMZYH) fits the hole. |

So the real cost is about £20 plus a Premium subscription.

## Install it

### From your browser (easiest)

Open the [installer](https://airpet.airawarelabs.com/#install) in Chrome or Edge on a
computer and plug the stick in. Put it in install mode: hold the **left-hand (power) button**
for two seconds, until the green light blinks. Then press **Install AirPet** and pick the stick
("USB JTAG/serial debug unit"). It writes one image, M5Stack's UIFlow2 firmware with AirPet
on it, and wipes whatever was on the stick: about two minutes. When it's done, **double-press**
the left-hand button to switch the stick off and **press it once** to switch it on: it comes up
showing the setup QR code.

### Build it yourself

The steps are for a Mac. Linux works the same way with your package manager in place of
Homebrew.

**Install the tools (once)**

1. Install [Homebrew](https://brew.sh), if you don't have it:

   ```sh
   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
   ```

2. Install [`just`](https://just.systems), which runs the project's commands, and
   [`uv`](https://docs.astral.sh/uv/), which fetches a pinned copy of `mpremote`
   (MicroPython's tool for talking to a board over USB):

   ```sh
   brew install just uv
   ```

3. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/), which runs the
   tests and builds, and start it:

   ```sh
   brew install --cask docker
   ```

4. Install M5Stack's [M5Burner](https://docs.m5stack.com/en/download) from their downloads
   page. On a Mac, if Gatekeeper objects, allow it under **System Settings → Privacy &
   Security**.

**Put the firmware on**

5. Plug the stick in. On a Mac it shows as `/dev/cu.usbmodem…`, with no driver needed.
   Check it's there:

   ```sh
   ls /dev/cu.usbmodem*
   ```

6. In M5Burner, pick the **UIFlow2** firmware for the **StickS3** and press **Burn**. You
   only do this once. Close M5Burner when it's done: only one program can hold the port.

7. Get the code:

   ```sh
   git clone https://github.com/air-aware-labs/airpet
   ```

8. Go into it:

   ```sh
   cd airpet
   ```

9. Make your own settings file (nothing in it needs filling in):

   ```sh
   cp config.py.template config.py
   ```

10. Copy AirPet onto the stick:

    ```sh
    just deploy-stick
    ```

    The first time takes a few minutes, for the artwork and sounds; after that only
    changed files are copied. AirPet restarts and shows the setup QR code.

11. Check the tests pass on your machine (no stick needed):

    ```sh
    just test
    ```

The browser installer's page is `docs/index.html`, published with GitHub Pages at
[airpet.airawarelabs.com](https://airpet.airawarelabs.com). `just web-image` builds the image it
installs: M5Stack's UIFlow2 with AirPet on it, comments stripped. See [Releasing](#releasing).

## Set it up

With nothing set up, AirPet shows a QR code. Scan it with your phone's camera: the
AirTrack app opens, joins AirPet's own Wi-Fi network ("AirPet"), asks for your
home Wi-Fi (and, optionally, your phone's hotspot for outings) and pairs AirPet to your
account. Nothing to type on the stick. Keep the phone's hotspot **off** while setting up: a
phone running a hotspot can't join another network.

**No app to hand?** Join the open network **AirPet** on your phone and open
`http://airtrack`. The page asks for your Wi-Fi, then a pairing code from the AirTrack app
(**Settings → Connections**; codes last a minute, so get it last).

**Rather type it?** Everything the setup asks for can go in `config.py`, including a token
you redeem yourself:

```sh
curl -X POST https://api.airawarelabs.com/v1/connections/token \
  -H 'Content-Type: application/json' \
  -d '{ "code": "048213", "name": "AirPet" }'
# → { "token": "aapk_…", "scopes": ["aq:read", …] }   shown once: put it in config.py
```

Anything set in `config.py` wins over what setup saved. `config.py` is git-ignored: it holds
your Wi-Fi password and token, so keep it that way.

**Passing a stick on:** hold both buttons for ten seconds, then hold the front button for
three. AirPet forgets its Wi-Fi, account and everything it found, and shows the QR again.
Remove the old connection in the app under **Connections**.

## How it works

- **The API.** AirPet sends the Wi-Fi networks it can see to `POST /v1/airquality/score`
  and gets back `{score, ttl}`: 100 is the cleanest air, 0 the worst. The server works out
  where the scan was and the air there; the stick never knows a place name. Each call is
  one credit; `GET /v1/quota` is free. Docs: <https://docs.airawarelabs.com>.
- **Credits.** Sitting at home it checks every three hours. Out and about it sniffs every
  three minutes on the move, 40 at most an outing, and the bag holds up to 200 to score at
  home. A busy day can use 100–200 of the 1,000 a month.
- **Power.** The radio rests between jobs, the screen goes off after twenty seconds, and on
  battery it dozes between looks at its buttons. Expect a school day on a charge: charge it
  every night.
- **Staying up.** A watchdog restarts it if the loop ever hangs, and a failed start is
  logged and retried.

### The code

| File | What it holds |
|---|---|
| `stick.py` | AirPet's day: the loop, the screens, the buttons (deployed as `main.py`) |
| `stick_faces.py` | Everything that draws |
| `stick_input.py` | Buttons and the accelerometer, turned into events |
| `outing.py` | Outings and the bag |
| `walk.py`, `facts.py`, `history.py` | Finds, air facts, the hourly history |
| `pulse.py` | Everything network-shaped: Wi-Fi, the token, the score calls |
| `setup.py`, `settings.py` | Setup mode and what it saves |
| `reactions.py`, `copycat.py` | Sounds and the Copycat game |
| `shared.py` | Config loading, moods and bands, the logs |
| `design/moods.html` | The design and the generator: a parametric SVG dog, every screen as a clickable prototype, and the source of the sprites |

The rules (`outing.py`, `walk.py`, `facts.py`, `history.py`, `stick_input.py`) draw nothing
and are fully tested without a device. [`CLAUDE.md`](CLAUDE.md) describes the architecture
and the design rules for anyone, or any assistant, working on it.

## Developing

| Command | What it does |
|---|---|
| `just test` | All the tests, in a MicroPython container. No device needed. |
| `just run` | Runs from this folder over USB with nothing copied: edit, Ctrl-C, run again. |
| `just deploy-stick` | Copies everything to the stick and restarts it. |
| `just logs` | What the stick prints. Ctrl-] leaves, Ctrl-C stops it, Ctrl-D restarts it. |
| `just day-report` | Its day, read back from the log on the stick: wakes, sniffs, joins, outings. |
| `just power-report` | The battery log: drain on battery and charge rate. |
| `just sniff-map [YYYY-MM-DD]` | Where its sniffs were, on a map, one dot a sniff in its air's colour. |
| `just stick-sprites` | Re-renders the artwork from `design/moods.html` (needs Google Chrome). |
| `just sounds` | Rebuilds the sound clips from `sounds/src/`. |
| `just wipe-state` | A factory-fresh AirPet, keeping the code. |
| `just ls`, `just reset`, `just ports` | What's on the stick; restart it; find its port. |
| `just web-image` | Builds the browser installer's image into `docs/firmware/` (see [Releasing](#releasing)). |
| `just web-page` | Serves `docs/` on localhost, to install a new image from the page before it's released. |

Fetching a log stops the program, so a report restarts the stick. **Pretend air** for demos
or no network: `FAKE_AIR = True` in `config.py` walks through every band, and nothing is
saved.

**A test server of your own:** set `API_BASE` and `PAIR_SCHEME` in `config.py`. Setup keeps
the servers the stick is on, so that server's build of the AirTrack app can set it up. Once set up, it stays on those
servers; `just wipe-state` puts a stick back on the real ones.

**Troubleshooting:** "could not enter raw repl" or no port usually means something else
holds the port (M5Burner, a serial monitor): close it. Works under `just run` but blank
after a restart means UIFlow2's own `boot.py` is back: `just deploy-stick` replaces it.
Network names are case-sensitive.

## Releasing

Each version is a [GitHub release](https://github.com/air-aware-labs/airpet/releases) with
the installer's image attached, and the page at
[airpet.airawarelabs.com](https://airpet.airawarelabs.com) installs the latest one. Pushing
a version tag does the rest (`.github/workflows/release.yml`).

1. Merge what you want to ship. On an up-to-date `main` with nothing uncommitted, build the
   image:

   ```sh
   git switch main && git pull
   just test
   just web-image
   ```

2. Try it on a stick. `just web-page` serves the page on localhost; open it in Chrome or
   Edge. Hold the stick's left-hand button for 2 seconds, until the green light blinks, to
   put it in install mode, then press **Install AirPet**. When it has finished, double-press
   the left-hand button to switch it off, then press it once to switch it on.
3. Set it up from the AirTrack app and sniff once.
4. Tag the version and push the tag:

   ```sh
   git tag v1.1.0
   git push origin v1.1.0
   ```

   The workflow runs the tests, builds the image again from the tag, makes the release
   with notes from the merged pull requests, and publishes the page with the new image.
5. Check that [the live manifest](https://airpet.airawarelabs.com/firmware/manifest.json)
   shows the new version. The stick shows it too, on its details screen.

Versions go up by the minor number for something new and the patch number for a fix. A tag
with a hyphen (`v1.1.0-rc.1`) makes a pre-release, which the page doesn't install. A change
to `docs/` on `main` republishes the page with the latest release's image.

## Privacy

AirPet locates itself by the Wi-Fi networks it can see. Their identifiers go to the
AirTrack API, which turns them into a rough location, works out the air there and returns
a score; the API doesn't keep them, and the firmware never logs them. Away from Wi-Fi, a
sniff in the bag keeps its scan only until it's scored.

On the stick: the settings and token, the last score, an hourly history of scores (never
places), the finds, the facts heard, the bag, a day log and a battery log, and a sniff log
with the time, score and rough point (about 10 m) of each sniff for `just sniff-map`. That
is the one file with places in it; it stays on the device and `just sniff-clear` empties
it. Copycat's recording stays in memory for the game and is never saved or sent.

AirPet uses the parent's AirTrack account, so the
[AirTrack privacy policy](https://www.airawarelabs.com/policies/privacy) covers what the
API does.

## Safety

AirPet is a kit, not a certified toy. The M5Stack parts carry their own CE and UKCA
markings; what you build from them is yours. It has a small lithium battery: don't leave
it charging unattended on soft furnishings, and recycle it properly. Supervise young
children with it as with any small electronic device, and with a lanyard.

## The bigger AirPet

The same dog runs on the M5Stack CoreS3 too (`pompom.py`, `just deploy`): a touchscreen,
a bedside clock with the day's air around the dial, and an optional LTE-M modem. It's less
polished than the StickS3 and isn't covered here yet.

## Licence

- Firmware and tools: [MIT](LICENSE), © Air Aware Labs.
- Artwork, sprites and the design page's drawings: [Creative Commons Attribution
  4.0](https://creativecommons.org/licenses/by/4.0/), © Air Aware Labs. Remix AirPet; say where
  it came from.
- Sounds: CC0 recordings from Freesound and Kenney, listed in
  [sounds/SOURCES.md](sounds/SOURCES.md).
- The browser installer's image includes M5Stack's
  [UIFlow2](https://github.com/m5stack/uiflow-micropython) (MIT, © M5Stack).

## Questions and ideas

Use the repository's Discussions; bugs go in Issues. If you build one, or something else on
the API, we'd love to hear.
