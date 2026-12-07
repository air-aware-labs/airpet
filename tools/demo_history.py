# Runs ON the device (`just demo-history`): fills its history with 35 days of made-up
# readings so the charts can be shown before it has lived a month. Marked as demo data,
# and the charts say so. Needs the clock, so it joins Wi-Fi and asks for the time first.
import time

import history
import pulse

try:
    import config
    link = pulse.Pulse(getattr(config, "API_BASE", "https://example.invalid"), "x://", token="demo")
    if link.connect(getattr(config, "WIFI_SSID", ""), getattr(config, "WIFI_PASSWORD", "")):
        link.sync_clock()
except Exception as e:
    print("demo: no clock from the network:", e)

now = time.time()
if not history.clock_ok(now):
    raise SystemExit("demo: the clock isn't set (no Wi-Fi?), so the days would be wrong. Nothing written.")

h = history.History()
h.hours, h.days, h.demo = {}, {}, True
seed = 7
for back in range(35 * 24, -1, -1):
    t = now - back * 3600
    hour = history.local(t)[3]
    seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
    day_mood = ((t // 86400) * 37 % 29) - 12                 # some days are simply worse
    v = 72 + day_mood - (18 if hour in (8, 9, 17, 18) else 0) - (6 if 10 <= hour <= 16 else 0) + (seed % 13) - 6
    h.add(max(4, min(98, v)), t, save=False)
h.save()
print("demo: wrote %d days of made-up history" % len(h.days))
