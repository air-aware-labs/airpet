"""Turn the chosen source clips into what the device plays.

    sounds/src/<slot>.wav  ->  sounds/<slot>.wav        (16 kHz, mono, 16-bit PCM)

For each row of sounds/sources.tsv: trim to the part that is actually sound, remove any
DC offset, bring every clip to the same loudness (so a sniff isn't lost next to a bark),
and fade the edges. Standard library only. Run it with `just sounds`, which uses a
container; never the host interpreter.

sources.tsv columns: slot, source file, start s, end s, gain. A dash means automatic:
start/end are found from the envelope, gain is 1.0 (a multiplier on the matched level,
for balancing by ear: 0.8 quieter, 1.2 louder).
"""
import struct
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "sounds"
TARGET_RMS = 0.14        # of full scale, over the trimmed clip
PEAK_CEILING = 0.89      # never louder than this, whatever the RMS says (about -1 dBFS)
ACTIVE = 0.03            # the sound "is there" while its 5 ms envelope is above 3% of peak
LEAD_S, TAIL_S = 0.012, 0.14
FADE_IN_S, FADE_OUT_S = 0.004, 0.03


def read(path):
    with wave.open(str(path)) as w:
        assert w.getnchannels() == 1 and w.getsampwidth() == 2, "%s: need mono 16-bit" % path
        n = w.getnframes()
        return list(struct.unpack("<%dh" % n, w.readframes(n))), w.getframerate()


def active_span(s, rate):
    win = max(1, rate * 5 // 1000)
    env = [max(abs(v) for v in s[i:i + win]) for i in range(0, len(s), win)]
    floor = max(env) * ACTIVE
    live = [i for i, e in enumerate(env) if e > floor]
    return live[0] * win, min(len(s), (live[-1] + 1) * win)


def prepare(slot, start, end, gain):
    s, rate = read(ROOT / "src" / ("%s.wav" % slot))
    whole = len(s)
    mean = sum(s) / len(s)
    s = [v - mean for v in s]
    a, b = active_span(s, rate)
    a = int(float(start) * rate) if start != "-" else max(0, a - int(LEAD_S * rate))
    b = int(float(end) * rate) if end != "-" else min(len(s), b + int(TAIL_S * rate))
    s = s[a:b]
    rms = (sum(v * v for v in s) / len(s)) ** 0.5
    peak = max(abs(v) for v in s)
    g = min(TARGET_RMS * 32768 / rms, PEAK_CEILING * 32768 / peak) * (1.0 if gain == "-" else float(gain))
    g = min(g, 0.999 * 32768 / peak)
    s = [v * g for v in s]
    fi, fo = int(FADE_IN_S * rate), int(FADE_OUT_S * rate)
    for k in range(min(fi, len(s) // 2)):
        s[k] *= k / fi
    for k in range(min(fo, len(s) // 2)):
        s[-1 - k] *= k / fo
    out = ROOT / ("%s.wav" % slot)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack("<%dh" % len(s), *[int(round(max(-32767, min(32767, v)))) for v in s]))
    limited = "peak-limited" if g * peak >= PEAK_CEILING * 32768 * 0.99 else ""
    print("%-7s %5.2fs of %5.2fs kept (%.2f-%.2f)  gain x%-5.2f rms %4.1f%%  peak %3.0f%%  %6d bytes  %s" % (
        slot, len(s) / rate, whole / rate, a / rate, b / rate, g,
        100 * rms * g / 32768, 100 * peak * g / 32768, out.stat().st_size, limited))


def main():
    for line in (ROOT / "sources.tsv").read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        slot, _name, start, end, gain = (line.split("\t") + ["-"] * 5)[:5]
        prepare(slot, start, end, gain)


if __name__ == "__main__":
    sys.exit(main())
