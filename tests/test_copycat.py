# copycat.py: finding the words in a recording, and evening them out
import sys, struct
sys.path.insert(0, "/w")
import copycat

failed = 0
def check(ok, what):
    global failed
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        failed += 1

def audio(parts):
    """parts: [(ms, amplitude)]; a square-ish wave, so a level is easy to read."""
    out = bytearray()
    for ms, amp in parts:
        n = copycat.RATE * ms // 1000
        out += struct.pack("<%dh" % n, *[(amp if (i // 8) % 2 else -amp) for i in range(n)])
    return out

def recording(parts):
    buf = copycat.listen_buffer()
    a = audio(parts)
    buf[:len(a)] = a[:len(buf)]
    return buf

room = recording([(copycat.SETTLE_MS, 32000), (900, 120), (700, 6000), (1000, 120)])
pcm = copycat.prepare(room)
check(pcm is not None, "words over a quiet room are found")
n = len(pcm) // 2
check(copycat.RATE * 700 // 1000 <= n <= copycat.RATE * 900 // 1000, "... trimmed to the words, give or take a little: %d ms" % (n * 1000 // copycat.RATE))
peak = max(abs(v) for v in struct.unpack("<%dh" % n, pcm))
check(copycat.PEAK - 2 <= peak <= copycat.PEAK, "... and evened out to a good loudness: %d" % peak)
check(copycat.prepare(recording([(copycat.SETTLE_MS, 32000), (2200, 150)])) is None, "the room alone: nothing heard (the settling noise is skipped)")
check(copycat.prepare(recording([(copycat.LISTEN_MS, 0)])) is None, "silence: nothing heard")
check(len(copycat.listen_buffer()) == copycat.RATE * 2 * copycat.LISTEN_MS // 1000, "it listens for %d ms" % copycat.LISTEN_MS)
check(copycat.VOICES[0][0] > 1 > copycat.VOICES[1][0], "a high voice, then a low one")

if failed:
    raise SystemExit("%d copycat checks failed" % failed)
print("all copycat tests passed")
