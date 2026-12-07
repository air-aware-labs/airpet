# sniff_map.py — draws AirPet's sniff log (/flash/pompom_sniffs.log, fetched by `just
# sniff-map`) as a map: one dot a sniff in its air's colour, joined in the order they were
# taken, with the time, score and kind on each. Runs under the MicroPython container.
# Usage: sniff_map.py <log> <out.html> [YYYY-MM-DD]   (a date keeps only that UK day)
import json
import sys
import time

sys.path.insert(0, "/w")
import history                                   # UK local time, as the device works it out

# the strip's bands (stick_faces.BANDS): the colour a score is drawn in
BANDS = ((80, "#00C853"), (60, "#8DD600"), (40, "#FFD600"), (20, "#FF8C00"), (0, "#FF1A1A"))
KINDS = {"asked": "pressed", "own": "its own, out and about", "handled": "after being handled",
         "unasked": "scheduled", "bag": "from the bag"}


def colour(score):
    for at, c in BANDS:
        if score >= at:
            return c
    return BANDS[-1][1]


def read(path, day):
    """The sniffs, oldest first: dicts of t (or None), when, score, lat, lon, kind, via."""
    out = []
    with open(path) as f:
        for n, line in enumerate(f):
            cols = line.rstrip("\n").split("\t")
            if len(cols) < 8 or cols[2] == "repeat" or cols[2] == "dropped":
                continue
            kind, taken, score, lat, lon, via = cols[2:8]
            try:
                score, lat, lon = int(score), float(lat), float(lon)
            except ValueError:
                continue
            t = int(float(taken)) if taken not in ("-", "") else None
            when = "clock not set"
            if t is not None:
                y, mo, d, h, mi = time.localtime(t + history.uk_offset(t))[:5]
                key = "%04d-%02d-%02d" % (y, mo, d)
                if day and key != day:
                    continue
                when = "%s %02d:%02d" % (key, h, mi)
            elif day:
                continue
            out.append({"n": n, "t": t, "when": when, "score": score, "lat": lat, "lon": lon,
                        "kind": KINDS.get(kind, kind), "via": via, "colour": colour(score)})
    # MicroPython's sort isn't stable: the line number keeps untimed sniffs in logged order
    out.sort(key=lambda s: (s["t"] if s["t"] is not None else -1, s["n"]))
    return out


PAGE = """<!doctype html>
<html lang="en-GB"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AirPet's sniffs</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css">
<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js"></script>
<style>
  :root { --bg: #fff; --ink: #1c1c1c; --muted: #666; }
  @media (prefers-color-scheme: dark) { :root { --bg: #161616; --ink: #eee; --muted: #aaa; } }
  html, body { margin: 0; height: 100%%; background: var(--bg); color: var(--ink);
               font: 15px/1.4 system-ui, sans-serif; }
  body { display: flex; flex-direction: column; height: 100dvh; }
  header { flex: none; padding: 10px 16px; }
  header p { margin: 2px 0 0; color: var(--muted); }
  #map { flex: 1; min-height: 0; }
  .leaflet-tooltip.num { background: none; border: 0; box-shadow: none; padding: 0;
                         font: 700 11px system-ui, sans-serif; color: #1c1c1c; }
  .leaflet-tooltip.num:before { display: none; }
</style></head><body>
<header><b>AirPet's sniffs</b><p>%s</p></header>
<div id="map"></div>
<script>
const sniffs = %s;
const map = L.map('map');
L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
  { maxZoom: 19, attribution: '&copy; OpenStreetMap contributors' }).addTo(map);
const placed = sniffs.filter(s => s.via !== 'home');
if (placed.length > 1) L.polyline(placed.map(s => [s.lat, s.lon]), { color: '#073886', weight: 2, opacity: .5 }).addTo(map);
sniffs.forEach((s, i) => {
  L.circleMarker([s.lat, s.lon], { radius: 9, color: '#073886', weight: s.via === 'home' ? 1 : 2,
    dashArray: s.via === 'home' ? '3' : null, fillColor: s.colour, fillOpacity: .9 })
   .bindTooltip(String(i + 1), { permanent: true, direction: 'center', className: 'num' })
   .bindPopup(`<b>${i + 1}. Score ${s.score}</b><br>${s.when}<br>${s.kind}` +
              (s.via === 'home' ? '<br>(the scan could not be placed: this is home)' : ''))
   .addTo(map);
});
if (sniffs.length) map.fitBounds(sniffs.map(s => [s.lat, s.lon]), { padding: [30, 30], maxZoom: 16 });
else map.setView([54.5, -3], 5);
</script></body></html>
"""


def main(argv):
    if len(argv) < 3:
        print("usage: sniff_map.py <log> <out.html> [YYYY-MM-DD]")
        return
    day = argv[3] if len(argv) > 3 and argv[3] else None
    sniffs = read(argv[1], day)
    homes = len([s for s in sniffs if s["via"] == "home"])
    note = "%d sniff%s%s, positions to about 10 m%s." % (
        len(sniffs), "" if len(sniffs) == 1 else "s", " on " + day if day else "", (", %d placed at home (scan not placed)" % homes) if homes else "")
    with open(argv[2], "w") as f:
        f.write(PAGE % (note, json.dumps(sniffs)))
    print(note)
    for i, s in enumerate(sniffs):
        print("%2d  %s  score %3d  %.4f,%.4f  %s%s" % (i + 1, s["when"], s["score"], s["lat"], s["lon"], s["kind"],
                                                   " (home)" if s["via"] == "home" else ""))


if __name__ == "__main__":
    main(sys.argv)
