# copycat.py — AirPet says it back (6 Nov 2026, from the family trial and the research
# into what keeps children playing: a pet that repeats you in a funny voice). The stick
# records a couple of seconds from its microphone; this finds the words in it, trims the
# silence and evens the volume. Playing the same samples faster gives a squeaky puppy,
# slower a big dog. Held in memory only: never written to flash, logged or sent.
import array

RATE = 16000                 # samples a second from the microphone
LISTEN_MS = 2600             # how long it listens, SETTLE_MS included
SETTLE_MS = 400              # the microphone's first moments are rubbish (full scale, measured 6 Nov 2026)
WINDOW = 320                 # 20 ms of samples: the step for finding the words
LOUDER = 4                   # a window this many times the room's noise is words...
FLOOR = 400                  # ... and never quieter than this (a silent room)
PEAK = 24000                 # the words are scaled so their loudest sample reaches this
VOICES = ((1.9, "Squeak squeak!"), (0.7, "Woof woof!"))   # 1.6 wasn't squeaky enough (6 Nov 2026)   # playback speed, and what it says


def listen_buffer():
    return bytearray(RATE * 2 * LISTEN_MS // 1000)


def prepare(buf, rate=RATE):
    """The words in a recording, trimmed and evened out, as 16-bit PCM bytes; None when
    nothing stood out from the room's noise."""
    s = array.array("h", buf)
    first = SETTLE_MS * rate // 1000
    levels = []
    for i in range(first, len(s) - WINDOW + 1, WINDOW):
        total = 0
        for j in range(i, i + WINDOW, 4):            # every fourth sample is plenty for a level
            v = s[j]
            total += v if v >= 0 else -v
        levels.append(total // (WINDOW // 4))
    if not levels:
        return None
    quiet = sorted(levels)[len(levels) // 5]        # the room: the quietest fifth of the windows
    loud = max(quiet * LOUDER, FLOOR)
    hits = [k for k, level in enumerate(levels) if level >= loud]
    if not hits:
        return None
    a = first + max(0, hits[0] - 2) * WINDOW         # a little either side, so words aren't clipped
    b = min(len(s), first + (hits[-1] + 3) * WINDOW)
    words = s[a:b]
    del s
    peak = max(max(words), -min(words)) or 1
    if peak < PEAK:
        gain = (PEAK << 8) // peak               # whole numbers: a float per sample made this take most of a second
        for k in range(len(words)):
            words[k] = (words[k] * gain) >> 8
    return bytes(words)
