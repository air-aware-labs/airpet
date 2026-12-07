# CLAUDE.md — AirPet

> For anyone, or any assistant, working on this firmware. What it is, how the code is
> shaped, and the design rules that were argued over and settled, so they aren't argued
> over again. The README is for building and using AirPet; this is for changing it.

## What this is

A Tamagotchi-style creature whose wellbeing is the real air quality around it, so that
air pollution is *felt* through a character rather than read off a number. AirPet is a
fluffy Shiba Inu. It runs on two M5Stack boards, in MicroPython, on M5Stack's UIFlow2
firmware (M5GFX graphics, M5Unified sensors):

- **StickS3** (`stick.py`): the pocket AirPet for a backpack. 135 × 240 portrait screen,
  two buttons, no touch, accelerometer, speaker, 250 mAh. Home Wi-Fi only; out of range
  it works offline.
- **CoreS3** (`pompom.py`): the bigger one. 320 × 240 touchscreen, proximity sensor,
  bedside clock, charts, optional LTE-M modem.

AirPet talks to the AirTrack public API exactly as any third party would: a connection
token paired to a user's account, `POST /v1/airquality/score` with a Wi-Fi scan or
coordinates, one credit per call. It has no side door, by design: it is a demonstration
of what the public API can do. The project is run by Air Aware Labs, the company behind
the AirTrack app.

## The code

| File | Role |
|---|---|
| `stick.py` | The StickS3's day: config, the main loop, the wiring. Deployed as `main.py`. |
| `pompom.py` | The CoreS3's day. Deployed as `main.py`. |
| `stick_faces.py`, `faces.py` | Everything that draws, per body. Composed on an off-screen canvas and pushed whole: no flicker. |
| `stick_input.py` | Buttons (press / hold) and the body (cuddle, rocking) from the accelerometer. |
| `reactions.py` | The CoreS3's seconds loop (touch, shake, tilt, peekaboo), the voice, and the sniff verdict words both bodies use. |
| `copycat.py` | Copycat: finds the words in a short recording and evens them out, for playing back faster or slower. In memory only. |
| `outing.py` | Outings and the bag: setting off and stopping by movement, offline sniffs saved for later. Draws nothing. |
| `walk.py`, `facts.py`, `history.py`, `clock.py` | Finds and the shelf, the air facts and the book, the score history, the clock. Draw nothing. |
| `pulse.py` | Everything network-shaped: Wi-Fi, the token, the poll, the radio's on/off, classified into plain outcomes. |
| `modem.py` | The SIM7080G over AT commands, as generators that yield while they wait. |
| `setup.py`, `settings.py` | Setup mode (the device's own Wi-Fi network, a QR for the app, a web wizard as fallback) and the settings file it writes. |
| `shared.py` | What both bodies share: the config loader, moods and bands, battery reading and smoothing, the power log. |
| `design/moods.html` | The design *and* the generator: one parametric SVG dog, every screen as a clickable prototype, the source of every sprite. |
| `tests/` | Stubbed tests of all of the above, run under a MicroPython container. `tests/stubs/` fakes `M5`, `network`, `requests2`, `machine` and `config`. |
| `tools/` | Sprite rendering (headless Chrome), sound preparation, the power report. |

Modules that hold rules draw nothing and touch no hardware beyond their own file, so all
of them run under the tests. Keep it that way: new behaviour goes in a rules module with
tests, and the body file only wires it up.

## How it runs

- **One loop, nothing blocks it.** Every tick reads the buttons and the accelerometer,
  steps the current background job for a few milliseconds, and redraws if anything
  changed. A tick over 200 ms is logged, because a slow tick is a button nobody saw.
  Animations are a frame a tick. Slow work draws its screen first.
- **Network work is a job.** Scans, requests and joins run as generators; blocking calls
  run in a thread (`pulse.background`) and the job yields until they finish. Only one job
  runs at a time, so nothing else touches the radio meanwhile. Tests run them inline.
- **The radio rests.** Thirty seconds after the last job the Wi-Fi radio is switched off;
  offline, at once. A sniff, a poll, the bag or the clock first queues a join job; a button
  wake brings the radio back early, since a sniff often follows. Joined, the radio runs in
  power-save mode. A failed join is what sends a sniff to the bag, and its scan is reused
  so the sniff doesn't scan twice. Off Wi-Fi for the day, unasked polls back off by
  doubling, up to half an hour.
- **Asleep it dozes.** Screen off, radio off and nothing queued, the CPU clock drops to
  80 MHz and on battery the loop light-sleeps 60 ms between ticks. Short, because a click
  lasts 80–300 ms and must land on a look. Never on USB: light
  sleep drops the serial link that deploys need. The display panel goes into power save,
  the power chip's LED is off (by its register; the firmware's LED call is a no-op on the
  StickS3), and the Grove 5 V output is off (it is a boost converter from the battery;
  left on, it fought the charger and a full charge took seven hours).
- **The mood is the last reading, nothing more.** Whatever band the last score falls in
  is how AirPet looks, at once. A cumulative "wellbeing" model was built and removed: in
  a child's hands the lag read as a bug. Don't rebuild it, and don't add trend arrows.
- **Polling cadence is the cost.** Battery and credits both bill per request. Sitting
  still it checks every three hours; handled since the last check, after fifteen minutes;
  never faster than fifteen minutes except a sniff. On outings the sniffs are its own and
  the child's. Pressed again within twenty seconds, a sniff repeats the last answer and
  makes no request.
- **State on flash**, as small JSON files: settings and token, the last score, the hourly
  history (scores only, never places), the finds, the facts heard, the bag, a capped
  battery log. Flash on the StickS3 is tight (4 KB blocks; tens of KB free): every file
  costs a block, and `deploy-stick` never deletes a file it no longer copies.
- **Artwork is rendered, not drawn in code.** Edit the design page, run `just
  stick-sprites` or `just sprites`, deploy. Sprites carry their scene baked in, so no
  alpha is needed on the device. Without sprites the firmware falls back to a shapes
  face, which is what the tests exercise.
- **Sound is sampled.** Clips are loaded into memory once and played with `playRaw`;
  never `playWavFile`, which clicks. On the StickS3 the speaker is switched off between
  sounds because its amplifier hisses idle.

## Design rules (settled; don't reopen without a reason)

- **AirPet is "it"** in prose, comments and on screen when it speaks of itself in the
  third person. The child is "the child" or "they".
- **Kindness over guilt.** No death, no neglect, nothing is ever taken away. Poor air is
  never the child's fault; the reward is for the choices they can make, like walking
  somewhere cleaner. AirPet's words are always about the place, never about the child.
- **The answer is now.** A child who carries it to a busy road expects a reaction there
  and then. Hence the Sniff button, the mood-is-the-last-reading rule, and the wrinkly
  nose: while it waits it never stops moving, because a held pose reads as frozen.
- **Knocks do nothing.** A tap on the case was tried and dropped: any reaction, even a
  telling-off, teaches a child to bang it on the table. Gentleness is what's rewarded.
- **Petting earns affection, never treats.** Treats, if ever built, come only from the
  real world, or the quickest way to fill the bowl would be rubbing the screen.
- **The facts are reviewed, not improvised.** Every fact was checked against sources
  (`notes/air-facts-review.html`). "Particles", not "bits". Nothing frightening. Wood
  burners and asthma stay in. Two a day, ten minutes apart, none repeats until all are
  heard.
- **One kind of button** on the CoreS3: round icons in two columns. On the StickS3, the
  hint pill above the front button always says what a press and a hold do.
- **The strip** on the StickS3 is band colour with white pills: the mood as an emoji on a
  disc, the battery, the score with a house or a paw print. Bars with no pills were
  prototyped three ways and looked worse.
- **The setup QR screen is dim** and the code as wide as the screen allows: at full
  brightness a phone camera couldn't read it.
- **Pretend air** (`FAKE_AIR` in `config.py`) is for demos: it says "Dummy" on screen and
  writes nothing down, so it can never be mistaken for a reading.
- **Plain black-on-white QR codes.** A styled one is one some phones refuse.

## The API, as AirPet uses it

- **Servers.** `settings.SERVERS` is the real AirTrack servers, the only ones it knows by
  name. `API_BASE` / `PAIR_SCHEME` in `config.py` point it at others (a test server of
  your own). Order: `API_BASE`, then what setup saved, then `settings.SERVERS`. Setup
  keeps the servers the stick is on and ignores the app's `environment`, so a stick set
  to a test server can be set up from that server's build of the app.
- **Pairing.** The app mints a six-digit pairing code (`POST /v1/connections/pairing-code`,
  one minute, single use, needs Premium). The device redeems it, unauthenticated, with
  `POST /v1/connections/token {code, name}` and keeps the token. In setup mode the app
  does this over the device's Wi-Fi network using the protocol in
  `notes/device-setup-protocol.md`; the web wizard and `config.py` are the fallbacks.
- **The poll.** `POST /v1/airquality/score` with `{"wifi": [{mac, rssi}...]}` or
  `{"lat", "lon"}`, plus `"client": "airpet"` and, for a sniff from the bag, `"time"`.
  Back comes `{score, ttl}`: 100 is the cleanest air, 0 the worst (bands at 80 / 60 /
  40 / 20). One credit. `GET /v1/quota` is free.
- **Errors**, and what the device does: 401 it's unpaired, back to setup; 403 the account
  has no Premium, keep the mood and say so quietly; 422 no usable location, try the home
  coordinates then keep the mood; 429 out of credits or too fast, wait `Retry-After`;
  503 wait `ttl`.
- Tokens go in headers, never URLs. Only the token's prefix is ever logged.

## Privacy rules

Wi-Fi identifiers are location-revealing personal data. They go to the API to be
resolved and are discarded there; on the device they live only in the bag until scored,
and are never logged or displayed. The history keeps scores, never places. The one
place-bearing file is the sniff log (`/flash/pompom_sniffs.log`): the point the API
scored, rounded to about 10 m, with the score and time of each sniff, for `just
sniff-map`. It never leaves the device except by USB. The microphone records only during
Copycat, into memory, for that game: never written, logged or sent.

## Conventions

- **British English**, conversational, in code comments and on screen. En dashes for
  ranges, no em dashes.
- **Comments say why, briefly.** One or two sentences. Dates in decision notes are fine.
- **Never import inside a function that runs often.** On this firmware an import statement
  searches the filesystem before it finds a built-in module, about 240 ms at 80 MHz every
  time. An `import machine` before every light sleep once cost a night's battery. Imports
  go at the top of the module; the test stubs provide all of them.
- **Never write to flash where a stall would show.** One small append averages 350 ms at
  80 MHz and can take 8 s. The logs are buffered in memory and written when the screen is
  dark (`Pet.log_tick`); new logging goes through `FlashLog` the same way.
- **Tests run in the container**, never on the host: `just test`. Anything that can be
  exercised without the device should be, and the loop tests drive a whole day on a
  pretend clock.
- **Keep the design page and the device in step.** A screen changes on the design page
  first; the device follows.
- **Measure on the device** before trusting a threshold: the cuddle, the outing and the
  wake thresholds were all set from readings, and the notes say so.

## Known gaps

- Outing thresholds (setting off by itself after three minutes of being carried, stopping
  after two minutes still, ten for a walkies) have not yet been tried on a real walk or bus.
- The CoreS3's modem path does not verify the server's TLS certificate; load the API's
  root certificate into the modem before relying on it.
- Deep sleep with wake on the accelerometer's interrupt is not built; the doze is light
  sleep on a 60 ms timer.

## Tools

- **Device:** M5Burner flashes UIFlow2 once. `just deploy-stick` / `just deploy` copy the
  code; `just run` runs from the folder with nothing copied; `just logs` attaches;
  `just wipe-state` resets the device; `just power-report` fetches the battery log;
  `just sniff-map` draws where the sniffs were.
- **Releasing:** "Releasing" in the README. A version tag (`v1.2.0`) builds the image in
  `.github/workflows/release.yml`, makes the GitHub release and publishes the page with it;
  `pages.yml` republishes the page when `docs/` changes. The image is never committed.
- **Everything else in Docker:** tests, sound preparation, sprite squeezing. Headless
  Chrome renders sprites.
