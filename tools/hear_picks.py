# Runs ON the device (via `just hear-picks` / `just hear`), with this folder mounted over
# USB: plays sounds through AirPet's own speaker using the same loader the firmware
# uses (reactions.Voice), naming each on the screen and in the terminal.
#
# ONLY, if set beforehand, is one candidate name to play (from sounds/candidates/);
# otherwise the finished clips in sounds/, the ones the firmware itself plays.
import time

import M5

import reactions

NAMES = {"bark": "Bark or yip", "woof": "Soft woof", "whine": "Happy whine", "sniff": "Sniffing",
         "pant": "Panting", "sneeze": "Sneeze", "yawn": "Yawn", "cough": "Cough",
         "jingle": "Found something!", "chirp": "Chirp or pop"}
ORDER = ("bark", "woof", "whine", "sniff", "pant", "sneeze", "yawn", "cough", "jingle", "chirp")

M5.begin()
M5.Lcd.setBrightness(200)
voice = reactions.Voice()
voice.muted = False
M5.Speaker.setVolume(globals().get("VOLUME", reactions.VOLUME))

import os

only = globals().get("ONLY")
if only:
    todo = [(only, "sounds/candidates/%s.16k.wav" % only)]
else:
    have = os.listdir("sounds")
    todo = [(NAMES[s], "sounds/%s.wav" % s) for s in ORDER if s + ".wav" in have]

for n, (title, path) in enumerate(todo):
    M5.Lcd.fillScreen(0xCDEEFF)
    M5.Lcd.setTextColor(0x1A2238, 0xCDEEFF)
    M5.Lcd.drawCenterString("%d of %d" % (n + 1, len(todo)), 160, 70, M5.Lcd.FONTS.Montserrat18)
    M5.Lcd.drawCenterString(title[:22], 160, 104, M5.Lcd.FONTS.Montserrat24)
    ok = voice.play_file(path)
    t = time.ticks_ms()
    time.sleep_ms(120)
    while M5.Speaker.isPlaying() and time.ticks_diff(time.ticks_ms(), t) < 8000:
        time.sleep_ms(40)
    print("%d/%d  %-18s %s  %d ms" % (n + 1, len(todo), title[:18], "ok" if ok else "FAILED", time.ticks_diff(time.ticks_ms(), t)))
    time.sleep_ms(600)
print("done")
