# Senses is a pure state machine: feed readings, get events. Voice/perform_* are
# exercised through the main-loop smoke test.
import sys
sys.path.insert(0, "/w"); sys.path.insert(0, "/w/tests/stubs")
import reactions as R

def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond: sys.exit(1)

REST = (0.0, 0.0, 1.0)
def run(seq, raw=False):
    s = R.Senses(); out = []
    for touch, accel, prox, now in seq:
        out += s.update(touch, accel, prox, now)
    return out if raw else [e for e in out if e != "tapped"]   # "tapped" is the instant echo of a tap

LATER = R.MULTI_TAP_MS + 10
check(run([(True, REST, 0, 0), (True, REST, 0, 100), (False, REST, 0, 200)]) == [], "a tap isn't reported the instant the finger lifts...")
check(run([(True, REST, 0, 0), (True, REST, 0, 100), (False, REST, 0, 200), (False, REST, 0, 200 + LATER)]) == ["tap"], "... but a beat later, once it's clearly not the start of three")
def taps(n, gap=120, press=60):
    seq = []; t = 0
    for i in range(n):
        seq += [(True, REST, 0, t), (False, REST, 0, t + press)]; t += press + gap
    return seq + [(False, REST, 0, t + LATER), (False, REST, 0, t + 2 * LATER)]
check(run(taps(3)) == ["triple"], "three quick taps = triple, and no stray tap")
check(run(taps(3, gap=330)) == ["triple"], "three taps at a leisurely human pace still count as a triple")
check(run(taps(1), raw=True) == ["tapped", "tap"], "a tap echoes at once (tapped), then resolves (tap)")
check(run(taps(3), raw=True) == ["tapped", "triple"], "a triple echoes once, on its first tap")
b = R.Senses(); b.update(True, REST, 0, 0)
check(b.busy(), "busy while a finger is down")
b.update(False, REST, 0, 60)
check(b.busy(), "... and while a burst is still being counted")
b.update(False, REST, 0, 60 + LATER)
check(not b.busy(), "... and free again once it has resolved")
check(run(taps(2)) == ["tap"], "two quick taps = one tap")
check(run(taps(3, gap=R.MULTI_TAP_MS + 80)) == ["tap", "tap", "tap"], "three slow taps = three taps")
check(run([(True, REST, 0, 0), (True, REST, 0, R.HOLD_MS), (False, REST, 0, R.HOLD_MS + 50), (False, REST, 0, R.HOLD_MS + 50 + LATER)]) == ["hold"], "held touch = hold, no tap on release")
ev = run([(True, REST, 0, 0), (True, REST, 0, R.HOLD_MS), (True, REST, 0, R.LONG_MS), (True, REST, 0, R.LONG_MS + 500), (False, REST, 0, R.LONG_MS + 600)])
check(ev == ["hold", "longhold"], "long hold fires hold then longhold, each once: %s" % ev)

# swipes: a touch that travels sideways is neither a tap nor a pat
def swipe(x0, y0, x1, y1):
    s = R.Senses(); out = []
    out += s.update(True, REST, 0, 0, (x0, y0))
    out += s.update(True, REST, 0, 60, ((x0 + x1) // 2, (y0 + y1) // 2))
    out += s.update(True, REST, 0, 120, (x1, y1))
    out += s.update(False, REST, 0, 180, None)
    out += s.update(False, REST, 0, 180 + LATER, None)
    return out
no_strokes = lambda ev: [e for e in ev if e != "stroke"]
check(no_strokes(swipe(250, 120, 90, 130)) == ["swipe_left"], "a leftward drag = swipe_left, and no tap or echo")
check(no_strokes(swipe(60, 120, 230, 110)) == ["swipe_right"], "a rightward drag = swipe_right")
check(no_strokes(swipe(160, 60, 170, 200)) == [] and "stroke" in swipe(160, 60, 170, 200), "a vertical drag is not a swipe (nor a tap: it's a stroke)")
check(swipe(160, 120, 180, 122) == ["tapped", "tap"], "a small wobble is still a tap")
s2 = R.Senses(); s2.update(True, REST, 0, 0, (250, 16)); s2.update(False, REST, 0, 60, None)
check(s2.tap_pos == (250, 16), "a tap remembers where it landed, for on-screen buttons")

# strokes: a finger moving across it is petting, reported as it happens
def rub(points, step=60, lift=True):
    s = R.Senses(); out = []; t = 0
    for p in points:
        out += s.update(True, REST, 0, t, p); t += step
    if lift:
        out += s.update(False, REST, 0, t, None)
        out += s.update(False, REST, 0, t + LATER, None)
    return out
back_and_forth = [(100, 120), (160, 124), (220, 120), (160, 118), (100, 122), (160, 120), (220, 121)]
ev = rub(back_and_forth)
check(ev.count("stroke") >= 5 and "tapped" not in ev and "tap" not in ev, "rubbing back and forth: a stroke each pass, and never a tap: %s" % ev)
ev = rub(back_and_forth, lift=False)
check(ev.count("stroke") >= 5, "strokes are reported while the finger is still down")
ev = rub([(160, 60), (162, 110), (158, 160), (160, 210)])
check("stroke" in ev and "swipe_left" not in ev and "tap" not in ev, "stroking downwards is petting too")
ev = rub([(100, 120), (160, 121), (230, 120)])
check("stroke" in ev and "swipe_right" in ev, "one sideways drag is a stroke AND, on release, a swipe (the charts use the swipe)")
ev = rub([(160, 120)] * 20, step=80)
check(ev == ["hold"], "a still finger held down is a hold: %s" % ev)
ev = rub([(100 + (i % 2) * 70, 120) for i in range(20)], step=80)
check("hold" not in ev and "longhold" not in ev and ev.count("stroke") >= 10, "a moving finger held down is petting, never a hold")
poses = []
for tick in range(6): R.petting(lambda pose="base", hearts=None, **k: poses.append((pose, hearts is not None)), "happy", tick)
check([p[0] for p in poses] == ["paw_l_up", "paw_l_dn", "joy_up", "paw_r_dn", "paw_r_up", "joy_dn"] and all(p[1] for p in poses), "petting a well dog: it paddles left then right, wagging, with hearts: %s" % poses)
poses = []
for tick in range(6): R.petting(lambda pose="base", hearts=None, **k: poses.append(pose), "yucky", tick)
check(poses == ["paw_l", "paw_l", "joy", "paw_r", "paw_r", "joy"], "petting a poorly dog: it paddles and smiles, without the wag")
import os
missing = [m + "/" + p + ".png" for m in ("thriving", "happy", "sleepy", "panting") for p in ("paw_l", "paw_r", "paw_l_up", "paw_l_dn", "paw_r_up", "paw_r_dn")] + ["yucky/paw_l.png", "yucky/paw_r.png"]
def there(f):
    try: os.stat("/w/sprites/" + f); return True
    except OSError: return False
missing = [f for f in missing if not there(f)]
check(not missing, "every paddling pose has its artwork: missing %s" % missing)

jolt = (0.0, 0.0, 1.0 + R.SHAKE_G + 0.2)
seq = [(False, jolt if i % 2 == 0 else REST, 0, i * 100) for i in range(8)]
ev = run(seq)
check(ev.count("shake") == 1, "three jolts within the window = one shake (cooldown): %s" % ev)
check(run([(False, jolt, 0, 0), (False, REST, 0, 2000), (False, jolt, 0, 4000)]) == [], "two jolts far apart are not a shake")

lean = [0.0, 0.0, 1.0]; lean[R.TILT_AXIS] = R.TILT_SIGN * (R.TILT_G + 0.1)
ev = run([(False, tuple(lean), 0, 0), (False, tuple(lean), 0, 100), (False, REST, 0, 200)])
check(ev == ["tilt_right", "tilt_none"], "lean right then level: %s" % ev)
mid = [0.0, 0.0, 1.0]; mid[R.TILT_AXIS] = R.TILT_SIGN * (R.TILT_G - 0.05)
ev = run([(False, tuple(lean), 0, 0), (False, tuple(mid), 0, 100), (False, tuple(lean), 0, 200)])
check(ev == ["tilt_right"], "hysteresis: hovering near the threshold doesn't flicker: %s" % ev)

ev = run([(False, REST, R.PROX_COVER + 100, 0), (False, REST, R.PROX_COVER + 100, R.COVER_MS + 10), (False, REST, 0, R.COVER_MS + 500)])
check(ev == ["cover", "uncover"], "hand held over, then away = peekaboo: %s" % ev)
check(run([(False, REST, R.PROX_COVER + 100, 0), (False, REST, 0, 100)]) == [], "a passing wave is not a cover")
check(run([(False, REST, None, 0)]) == [], "no proximity sensor = no events")

# ---- what it says about the air right here ----
words, pose, clip = R.sniff_verdict(92)
check(words == "Ooh, lovely fresh air!" and pose == "joy" and clip == "whine", "clean air: delight")
check(R.sniff_verdict(30)[0] == "Achoo! Whiffy here." and R.sniff_verdict(30)[2] == "sneeze", "poor air: a sneeze, said about the place")
check(R.sniff_verdict(8) == ("Cough! Let's find a park.", "closed", "cough"), "bad air: a cough and somewhere nicer to try")
check(R.sniff_verdict(70, before=45)[0] == "Better than before!" and R.sniff_verdict(88, before=60)[0] == "Ooh, much fresher!", "an improvement since the last sniff is the headline")
check(R.sniff_verdict(48, before=75)[0] == "Not as nice as before." and R.sniff_verdict(15, before=75)[0] == "Cough! Let's find a park.", "worse than before; but bad air keeps its own line")
check(R.sniff_verdict(66, before=65)[0] == "Same as before. Nice.", "no change says so")
for sc in range(0, 101, 5):
    w = R.sniff_verdict(sc, before=50)[0].lower()
    check("you" not in w.split() and "bad dog" not in w, "never blames the child (score %d: %s)" % (sc, w)) if sc in (0, 50, 100) else None

poses = []
for tick in range(12): R.sniffing(lambda pose, **k: poses.append(pose), tick)
check(poses[:6] == ["sniff_in", "sniff", "sniff_in", "sniff", "sniff", "sniff"] and poses[6:] == poses[:6], "sniffing: sniff-sniff, pause, on a loop")

# idle animations give the loop a turn between every frame, so a tap is never swallowed
seen = []
frames = R.idle_wag_frames(lambda pose="base", **k: seen.append(pose))
steps = 0
try:
    while True:
        next(frames); steps += 1
except StopIteration:
    pass
check(steps == 6 and seen == ["wag_up", "wag_dn"] * 3 + ["base"], "the idle wag yields after each of its six frames, then stands it straight: %s" % seen)
seen = []; frames = R.blink_frames(lambda pose="base", **k: seen.append(pose)); next(frames)
check(seen == ["blink"], "a blink yields with its eyes shut, so the loop can look for a touch")

# ---- sampled sound: loaded into memory, faded, padded, and held ----
import struct, M5
def wav(samples, rate=16000, filler=True):
    data = b"".join(struct.pack("<h", v) for v in samples)
    fmt = b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
    fill = (b"FLLR" + struct.pack("<I", 6) + bytes(6)) if filler else b""     # afconvert's filler chunk
    body = b"WAVE" + fmt + fill + b"data" + struct.pack("<I", len(data)) + data
    return b"RIFF" + struct.pack("<I", len(body)) + body
open("/tmp/loud.wav", "wb").write(wav([20000] * 1600))        # 100 ms that starts and stops mid-wave
pcm, rate = R.load_clip("/tmp/loud.wav")
n_audio = 1600
s = lambda k: struct.unpack_from("<h", pcm, 2 * k)[0]
check(rate == 16000 and len(pcm) == 2 * (n_audio + 16000 * R.TAIL_MS // 1000), "clip found past the filler chunk, silence appended")
check(s(0) == 0 and 0 < s(10) < 20000 and s(800) == 20000, "fades in from zero, full level in the middle")
check(s(n_audio - 1) == 0 and 0 < s(n_audio - 20) < 20000 and s(n_audio + 5) == 0, "fades out to zero, then silence")
v = R.Voice(); v.muted = False
check(v.play_file("/tmp/loud.wav") and M5._Speaker.raws[-1][1] == 16000, "plays from memory at the clip's rate")
first = M5._Speaker.raws[-1][0]
v.play_file("/tmp/loud.wav")
check(M5._Speaker.raws[-1][0] is first, "the same buffer is kept and reused (it must outlive the sound)")
check(v.play_file("/tmp/nope.wav") is False, "a missing clip returns False rather than raising")
# say(): the real clip when it's on the device, the tone phrase when it isn't
import os
try: os.mkdir("/tmp/snd")
except OSError: pass
open("/tmp/snd/bark.wav", "wb").write(wav([9000] * 800))
R.SOUNDS_DIR = "/tmp/snd"
M5._Speaker.tones = []; M5._Speaker.raws = []
v.say("bark", v.CHIRP)
check(len(M5._Speaker.raws) == 1 and M5._Speaker.tones == [], "say() plays the clip when present")
v.say("jingle", v.CHIRP)
check(len(M5._Speaker.raws) == 1 and M5._Speaker.tones[0] == (1319, 70), "say() falls back to the tone phrase when absent")
M5._Speaker.tones = []; M5._Speaker.raws = []
v.say("sniff")
check(M5._Speaker.raws == [] and M5._Speaker.tones == [], "say() with no fallback and no clip is silent")
# what the air change says
open("/tmp/snd/cough.wav", "wb").write(wav([9000] * 800)); open("/tmp/snd/sneeze.wav", "wb").write(wav([9000] * 800))
open("/tmp/snd/jingle.wav", "wb").write(wav([9000] * 800))
def said(*a, **k):
    M5._Speaker.raws = []; v._last = None
    R.on_air_change(*a, **k)
    return [p for p, c in v._clips.items() if M5._Speaker.raws and c[0] is M5._Speaker.raws[-1][0]]
check(said(-30, 20, v) == ["/tmp/snd/cough.wav"], "a sharp drop into poor air: cough")
check(said(-30, 55, v) == ["/tmp/snd/sneeze.wav"], "a sharp drop that isn't yet poor: sneeze")
check(said(-30, 20, v, True) == ["/tmp/snd/jingle.wav"], "up a mood band: the jingle wins")
check(said(-5, 50, v) == [] and said(None, 50, v) == [], "a small change, or no history: silence")
v.muted = True
check(v.sample("bark") is False, "muted: no sample")
# a word about the air, unprompted: about the place, fits its bubble (three lines of 13)
def wrap13(t):
    out, line = [], ""
    for w in t.split(" "):
        nxt = (line + " " + w) if line else w
        if len(nxt) > 13 and line:
            out.append(line); line = w
        else:
            line = nxt
    return out + ([line] if line else [])
every = [l for _, _, lines in R.REMARKS for l in lines] + [R.air_remark(70, 40)[0], R.air_remark(50, 80)[0], R.air_remark(70, None, 5)[0]]
check(all(len(wrap13(t)) <= 3 for t in every), "every remark fits its bubble: %s" % [t for t in every if len(wrap13(t)) > 3])
check(R.air_remark(None) is None, "no reading: nothing to say")
check(R.air_remark(90)[1] == "joy" and R.air_remark(30)[1] == "closed", "clean air is said happily, poor air with a scrunched face")
check(R.air_remark(70, 55)[0] == "The air's got better!", "a real change is what it mentions")
check(R.air_remark(70, 72, 4)[0].startswith("Time for a sniff"), "an old reading: it asks for a sniff instead")
check(all("you" not in t.lower() for t in every), "about the place, never the child")
print("all reactions tests passed")
