# AirTrack device setup protocol

How the AirTrack app sets up a device that has no keyboard: the device opens a Wi-Fi
network and shows a QR code; the app joins the network, asks the device what it needs,
sends it the home Wi-Fi details and a fresh pairing code, and watches it join and pair.
No file to edit, no code to type, nothing of the account's ever stored on the device
but its own connection token.

Any device can speak this. AirPet is the first.

## 1. The device's own network and its code

While unset up, the device runs an **open Wi-Fi network** (no password) and shows a QR
code of a deep link:

```
airtrack://setup/<network name>
```

The network name is percent-encoded (`AirPet` needs none; `Sam's iPhone` would be `Sam%27s%20iPhone`). Three optional query parameters:

- `pw=<password>`, if the network has one; open is simpler and the network carries no
  secret of the user's.
- `h=1` if the device can borrow a phone's hotspot when no home network is in range;
  the app then offers that step (it is also in `/api/info`'s `needs`, but the link lets
  the app ask before it has joined the device).
- `n=<name>,<name>,…`, the Wi-Fi networks the device can see, strongest first, each
  percent-encoded. The app offers them as a list (the phone's own network pre-selected)
  before it has joined the device. Keep it to the five strongest and the whole link under
  about 220 characters, or the QR gets too dense for a small screen.

Scanned with the phone's camera, the link opens the app on its device-setup screen. The
app joins the network itself; the user is never asked to.

The device should answer the phones' **connectivity checks** as a working network does
(`200 Success` for Apple's `hotspot-detect.html`, `204` for Android's `generate_204`), so
no "sign in to network" sheet appears while the app is talking to it.

## 2. The device's JSON endpoints

Plain HTTP on the device's network, at its gateway address (usually `192.168.4.1`).

### `GET /api/info`

```json
{ "protocol": 1, "name": "AirPet", "model": "airtrack-companion",
  "firmware": "9ab12cd, 2026-10-11", "needs": ["wifi"],
  "networks": ["Home", "Next door"] }
```

- `protocol`: this document's version.
- `name`: what the device calls itself; the app shows it, and it becomes the connection's
  name.
- `needs`: what the app should collect. `wifi` is the home network; a device that can use
  a phone's hotspot on the move adds `hotspot` (the app asks for it only then).
- `networks`: Wi-Fi networks the device can see, strongest first, to offer as a list.

### `POST /api/setup`

```json
{ "networks": [ { "ssid": "Home", "password": "..." },
                { "ssid": "Sam's iPhone", "password": "...", "phone": true } ],
  "code": "048213",
  "environment": "pdn" }
```

- The first network must be a home network. `phone: true` marks a hotspot the device
  may borrow when no home network is in range.
- `code` is a six-digit pairing code the app minted with `POST /v1/connections/pairing-code`
  for the scopes the device needs (`aq:read` for AirPet). Codes live about a
  minute and are single-use, so the app mints one just before this request.
- `environment` names the app's servers. AirPet ignores it and stays on the servers it
  is set to (the real ones unless its `config.py` names others), so a code minted by
  another environment's app fails as `code_expired`, which the app can't tell apart from a
  stale code. A device may also accept `api_base` and
  `pair_scheme` outright.

Replies `202 {"status": "joining"}`, or `400` with `{"error": "no_network" | "bad_code" |
"bad_json", "message": "..."}`, or `409 {"error": "busy"}` if a setup is already in
progress.

The device then joins the home network, redeems the code itself
(`POST /v1/connections/token {code, name}`; the code is the proof, no auth), keeps the
token and the networks, and keeps its own network up for a while so the app can read how
it went.

### `GET /api/status`

```json
{ "status": "waiting" | "joining" | "pairing" | "done" | "failed", "name": "AirPet",
  "reason": "That Wi-Fi password doesn't work.", "code": "wifi_bad_password" }
```

`reason` and `code` are present when `failed`. Codes: `wifi_not_found`,
`wifi_bad_password`, `wifi_timeout`, `wifi_security` (found, but not with security it can
match, such as an open network given a password), `code_expired` (expired or already used),
`offline` (joined the Wi-Fi but can't reach AirTrack), `refused`.

A failed join also carries `detail`, for diagnosis, never for the user:
`{"status": 204, "tries": 2, "seen": true, "rssi": -64, "channel": 6, "auth": 3}`.
`status` is the radio's own code, `tries` the attempts made (a timeout is tried once
more, for longer), and `seen` whether a scan straight after found the network; if it
did, its strongest signal in dBm, channel and security code (ESP-IDF's `wifi_auth_mode_t`).
It never holds the network's name. `reason` says only what the device knows: a timeout is
never called a wrong password.

Joining can block a small device for up to a minute, during which it may not
answer; the app should keep polling for a minute before giving up. Joining also moves
the device's own network onto the home network's channel, which can drop the phone for
a moment; the app should expect a reconnect.

### `POST /api/done`

The app has read the result. The device may close its own network; it should do so
anyway after a minute or two.

## 3. What the app does

1. Reads the deep link, mints a pairing code (needs the internet, so before joining).
2. Joins the device's network (iOS `NEHotspotConfiguration`, Android
   `WifiNetworkSpecifier`), pinning its requests to that network, since the phone's
   internet is elsewhere.
3. `GET /api/info`; asks the user for what `needs` lists, pre-filling the home Wi-Fi name
   from the network the phone was on.
4. `POST /api/setup`; polls `/api/status` until `done` or `failed`; shows the reason on
   failure and offers to try again (a `code_expired` retry needs a fresh code, so the app
   lets go of the device's network, mints again and rejoins).
   After a failure that got as far as joining the home Wi-Fi (`offline`, `refused`,
   `code_expired`), AirPet restarts once the app has left its network and comes back to
   setup within about ten seconds: on some networks its firmware keeps every socket it
   has, and only a restart frees them. An app that tries again meanwhile finds its
   network briefly gone.
5. `POST /api/done`, lets go of the device's network, and shows the new connection.

## 4. Without the app's setup screen

A device may also serve a plain web page on the same network, for a phone whose app
predates device setup, a phone that won't join the device's network by itself, or a
laptop. AirPet does: join its network and open `http://airtrack` (while it's being set
up it answers every name with its own address; `http://192.168.4.1/` works too). The page
still asks for a pairing code, so the AirTrack app is needed either way: it is the only
thing that issues codes (Settings, then Connections). The page is the device's own; this
protocol only covers the JSON side.
