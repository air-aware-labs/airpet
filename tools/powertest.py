# powertest.py — runs on the StickS3 in place of main.py, ON BATTERY, to measure what each
# power state costs. `just power-test` puts it on; unplug it and leave it an hour; plug
# in and `just power-test-report` reads the result and puts AirPet back.
#
# The board has no current sense, so the battery is the instrument: each state runs for
# PHASE_S with the cell voltage logged every LOG_S, and the slope says what it draws
# relative to the others. The first state is repeated at the end, so drift down the
# discharge curve can be seen. Nothing here touches Wi-Fi except to switch it off.
import time

import machine
import M5

LOG = "/flash/power_probe.log"
PHASE_S = 600           # ten minutes a state
LOG_S = 60

def volts():
    """The median of five reads: the raw figure jumps."""
    v = sorted(int(M5.Power.getBatteryVoltage()) for _ in range(5))
    return v[2]

def on_usb():
    try:
        return M5.Power.getVBUSVoltage() > 4000
    except Exception:
        return False

LINES = []              # every line, kept in RAM too: a full flash must not end the test (it did twice, 2 Nov 2026)

def log(line):
    LINES.append(line)
    try:
        with open(LOG, "a") as f:
            f.write(line + "\n")
    except Exception as e:
        print("powertest: couldn't write the log:", e)

def flush():
    """At the end, write everything again in one go, in case appends failed on the way."""
    try:
        with open(LOG, "w") as f:
            for line in LINES:
                f.write(line + "\n")
    except Exception as e:
        print("powertest: couldn't rewrite the log:", e)

def say(lines):
    M5.Lcd.setBrightness(80)
    M5.Lcd.fillScreen(0xFFFFFF)
    M5.Lcd.setTextColor(0x000000, 0xFFFFFF)
    M5.Lcd.setFont(M5.Lcd.FONTS.DejaVu18)
    for j, s in enumerate(lines):
        M5.Lcd.drawString(s, 6, 20 + j * 26)

def dark():
    M5.Lcd.setBrightness(0)
    try:
        M5.Lcd.powerSaveOn()
    except Exception:
        pass

def tick():
    M5.update()
    try:
        M5.Imu.getAccel()
    except Exception:
        pass

# ---- the states: each is a function that spends `ms` in that state ----
def spin240(ms):
    machine.freq(240000000)
    end = time.ticks_add(time.ticks_ms(), ms)
    while time.ticks_diff(end, time.ticks_ms()) > 0:
        tick(); time.sleep_ms(20)

def spin80(ms):
    machine.freq(80000000)
    end = time.ticks_add(time.ticks_ms(), ms)
    while time.ticks_diff(end, time.ticks_ms()) > 0:
        tick(); time.sleep_ms(20)

LS = [0, 0]             # light sleeps this phase, and the ms they really took: the firmware saw 285 ms for a 60 ms ask

def doze(ms, each, work=True):
    machine.freq(80000000)
    end = time.ticks_add(time.ticks_ms(), ms)
    while time.ticks_diff(end, time.ticks_ms()) > 0:
        if work:
            tick()
        t0 = time.ticks_ms()
        machine.lightsleep(each)
        LS[0] += 1
        LS[1] += time.ticks_diff(time.ticks_ms(), t0)

# ---- what the firmware does before it dozes, one thing at a time: which of them spoils the doze? ----
# Run 1 (2 Nov 2026) showed a bare doze is nearly flat while the firmware, dozing 93% of the time,
# still lost 17 points an hour. The difference must be in what came before: the radio having been
# started and stopped, a real join, a thread, an HTTPS request. Each prep runs once, then a plain
# doze60 phase measures what is left behind.
def wifi():
    import network
    w = network.WLAN(network.STA_IF)
    w.active(True)
    try:
        w.config(txpower=15)               # as the firmware does: at the full 20 dBm it browned out on battery (and the
    except Exception:                      # first run of this test died at the scan, 2 Nov 2026)
        pass
    return w

def prep_canvas():
    """A canvas in PSRAM with a packed sprite drawn and pushed, as stick_faces does, kept alive."""
    global CANVAS
    CANVAS = M5.Lcd.newCanvas(135, 240, 16, True)
    with open("/flash/sprites_stick/happy.pack", "rb") as f:
        f.read(4); n = int.from_bytes(f.read(4), "big")
        import json
        idx = json.loads(f.read(n).decode()); at = idx["base"]
        f.seek(8 + n + at[0]); png = f.read(at[1])
    CANVAS.drawPng(png, 0, 30)
    CANVAS.push(0, 0)
    time.sleep_ms(500)
    M5.Lcd.setBrightness(0)

def prep_thread_https():
    """An HTTPS request inside a 16 KB thread with the response closed, then the radio off: pulse's way."""
    import settings, _thread
    nets = [n for n in settings.load()["networks"] if not n.get("phone")]
    w = wifi()
    if nets:
        w.connect(nets[0]["ssid"], nets[0]["password"])
        for _ in range(150):
            if w.isconnected():
                break
            time.sleep_ms(100)
    box = {}
    def work():
        try:
            import requests2 as requests
            r = requests.get("https://api.airawarelabs.com/v1/quota", timeout=10)
            box["r"] = str(r.status_code); r.close()
        except Exception as e:
            box["r"] = repr(e)
        box["done"] = True
    _thread.stack_size(16 * 1024)
    _thread.start_new_thread(work, ())
    for _ in range(300):
        if box.get("done"):
            break
        time.sleep_ms(100)
    log("note\t0\tthread https %s" % box.get("r"))
    w.disconnect(); w.active(False)

def prep_radio_cfg():
    """Join, then power-save mode and the 15 dBm cap, as pulse sets them, then off."""
    import settings, network
    nets = [n for n in settings.load()["networks"] if not n.get("phone")]
    w = wifi()
    if nets:
        w.connect(nets[0]["ssid"], nets[0]["password"])
        for _ in range(150):
            if w.isconnected():
                break
            time.sleep_ms(100)
    try:
        w.config(pm=network.WLAN.PM_POWERSAVE)
    except Exception as e:
        log("note\t0\tpm %r" % e)
    time.sleep_ms(2000)
    w.disconnect(); w.active(False)

def prep_speaker():
    """The speaker switched on and off, as QuietVoice does."""
    M5.Speaker.begin(); M5.Speaker.setVolume(80); time.sleep_ms(300); M5.Speaker.end()

def prep_print():
    """One line to the console, as the firmware prints at boot and after every poll. With no USB host
    the console's buffer never drains; does every light sleep after that wait on it?"""
    print("stick: Result(ok, score=88, ttl=3600) and a little more, like a real line of its own")

def doze_print_each(ms):
    """Print every cycle: the worst case."""
    machine.freq(80000000)
    end = time.ticks_add(time.ticks_ms(), ms)
    while time.ticks_diff(end, time.ticks_ms()) > 0:
        tick()
        print("stick: tick")
        t0 = time.ticks_ms()
        machine.lightsleep(60)
        LS[0] += 1
        LS[1] += time.ticks_diff(time.ticks_ms(), t0)

def prep_wifi_scan():
    w = wifi()
    log("note\t0\tscanning")
    w.scan()
    log("note\t0\tscanned")
    w.disconnect(); w.active(False)

def prep_thread():
    import _thread
    _thread.stack_size(16 * 1024)
    _thread.start_new_thread(lambda: None, ())
    time.sleep_ms(500)

def prep_join():
    import settings
    nets = [n for n in settings.load()["networks"] if not n.get("phone")]
    if not nets:
        log("note\t0\tno home network saved")
        return
    w = wifi()
    log("note\t0\tjoining")
    w.connect(nets[0]["ssid"], nets[0]["password"])
    for _ in range(150):
        if w.isconnected():
            break
        time.sleep_ms(100)
    log("note\t0\tjoined %s" % w.isconnected())
    time.sleep_ms(2000)
    w.disconnect(); w.active(False)

def prep_https():
    import settings
    nets = [n for n in settings.load()["networks"] if not n.get("phone")]
    w = wifi()
    log("note\t0\tjoining for https")
    if nets:
        w.connect(nets[0]["ssid"], nets[0]["password"])
        for _ in range(150):
            if w.isconnected():
                break
            time.sleep_ms(100)
    ok = "no wifi"
    if w.isconnected():
        try:
            import requests2 as requests
            r = requests.get("https://api.airawarelabs.com/v1/quota", timeout=10)
            ok = str(r.status_code); r.close()
        except Exception as e:
            ok = repr(e)
    log("note\t0\thttps %s" % ok)
    w.disconnect(); w.active(False)

def after(prep, each=60):
    name = prep.__name__
    done = [False]                  # a list, not an attribute on run: MicroPython closures can't carry attributes
    def run(ms):
        if not done[0]:
            done[0] = True
            log("note\t0\tto 240 (usb %s, freq %d)" % (on_usb(), machine.freq()))
            try:
                machine.freq(240000000)
            except Exception as e:
                log("note\t0\tfreq raised %r" % e)
            log("note\t0\tprep %s at %d" % (name, machine.freq()))
            try:
                prep()
            except Exception as e:
                log("note\t0\tprep failed %r" % e)
            log("note\t0\tprep done")
        doze(ms, each)
    return run

# Run 2 (2 Nov 2026) cleared the radio, a thread, a join and a request: all flat. The firmware still
# dozes at the awake rate with each light sleep taking 285 ms, so run 3 tries what it does differently.
# Run 3 cleared the canvas, a threaded request, the radio's settings and the speaker too: all flat,
# all 60 ms. Run 4: the one thing the firmware does that no phase did. It prints.
PHASES = (
    ("doze60", lambda ms: doze(ms, 60)),            # the baseline
    ("doze_print", after(prep_print)),               # ... after one line was printed to a console nobody reads
    ("doze_print_each", doze_print_each),            # ... printing every cycle
    ("doze60", lambda ms: doze(ms, 60)),            # the baseline again
)
PHASE_S = 180           # three minutes a state for this one: twelve minutes in all

def main():
    M5.begin()
    try:
        M5.Power.setExtOutput(False)                # the Grove 5 V boost, as the firmware does
    except Exception:
        pass
    try:                                            # the power chip's LED, as the firmware does
        bus = machine.I2C(0, scl=machine.Pin(48), sda=machine.Pin(47), freq=100000)
        v = bus.readfrom_mem(0x6E, 0x06, 1)[0]
        bus.writeto_mem(0x6E, 0x06, bytes([v & ~0x10]))
    except Exception:
        pass
    try:
        import network
        w = network.WLAN(network.STA_IF)
        w.disconnect(); w.active(False)
    except Exception:
        pass
    while on_usb():
        say(["Power test", "", "Unplug me,", "then leave me", "for an hour."])
        time.sleep_ms(1000)
    say(["Power test", "", "Running.", "Don't touch me", "for an hour."])
    time.sleep_ms(3000)
    dark()
    log("start\t%d\t%d" % (time.ticks_ms() // 1000, volts()))
    log("note\t0\treset cause %d" % machine.reset_cause())
    plugged = False
    try:
        phases(PHASES)
    except Exception as e:
        import sys
        log("note\t0\tdied %r" % e)
        try:
            import io
            s = io.StringIO(); sys.print_exception(e, s); log("note\t0\t" + s.getvalue().replace("\n", " | "))
        except Exception:
            pass
    flush()
    machine.freq(240000000)
    try:
        M5.Lcd.powerSaveOff()
    except Exception:
        pass
    say(["Power test", "", "Done!", "Plug me in and", "run the report."])
    while True:
        tick(); time.sleep_ms(200)

def phases(which):
    for name, run in which:
        began = time.ticks_ms()
        log("%s\t0\t%d" % (name, volts()))
        LS[0] = LS[1] = 0
        for _ in range(PHASE_S // LOG_S):
            run(LOG_S * 1000)
            log("%s\t%d\t%d" % (name, time.ticks_diff(time.ticks_ms(), began) // 1000, volts()))
            if on_usb():                            # plugged in mid-test: stop, so USB works and the log isn't spoilt
                log("usb\t0\t0")
                return
        log("note\t0\t%s ls=%d/%dms" % (name, LS[0], (LS[1] // LS[0]) if LS[0] else 0))

main()
