# A stand-in for the UIFlow2 M5 module: every Lcd call is a no-op, the IMU reports
# "flat and still", the touchscreen is untouched, and update() raises StopLoop after
# a set number of ticks so the firmware's forever-loop can be driven from a test.
class StopLoop(Exception):
    pass

class _Fonts:
    # any font name resolves to its own name, so tests can see which was used
    def __getattr__(self, name):
        return name

class _Lcd:
    calls = []
    FONTS = _Fonts()
    def newCanvas(self, w, h, bpp=-1, psram=False):
        return self                       # the "canvas" records into the same call list
    def textWidth(self, text):
        return 6 * len(text)
    def __getattr__(self, name):
        def f(*a, **k):
            _Lcd.calls.append((name,) + a)
        return f

class _Touch:
    count = 0
    x = 160
    y = 120
    def getCount(self):
        return _Touch.count
    def getX(self):
        return _Touch.x
    def getY(self):
        return _Touch.y

class _Imu:
    accel = (0.0, 0.0, 1.0)
    def getAccel(self):
        return _Imu.accel

class _Als:
    prox = 0
    def getProximitySensorData(self):
        return _Als.prox

class _Speaker:
    tones = []
    volume = None
    power = []                       # "begin" / "end", in order
    playing = False
    def begin(self): _Speaker.power.append("begin")
    def end(self): _Speaker.power.append("end")
    def isPlaying(self): return _Speaker.playing
    def stop(self, *a): _Speaker.power.append("stop")
    def setVolume(self, v):
        _Speaker.volume = v
    def tone(self, freq, ms, *a, **k):
        _Speaker.tones.append((freq, ms))
    raws = []
    def playRaw(self, buf, rate=44100, *a, **k):
        _Speaker.raws.append((buf, rate))
        return True

class _Power:
    level = 87
    vbus = 0
    def getBatteryLevel(self): return _Power.level
    def getBatteryVoltage(self): return 3910
    def getVBUSVoltage(self): return _Power.vbus
    def isCharging(self): return False
    leds = []
    def setLed(self, level): _Power.leds.append(level)

Power = _Power()
Lcd = _Lcd()
Touch = _Touch()
Imu = _Imu()
Als = _Als()
Speaker = _Speaker()

class _Mic:
    """Records what the test puts in audio (bytes), at once; recording says it's done."""
    audio = b""
    power = []
    def begin(self): _Mic.power.append("begin"); return True
    def end(self): _Mic.power.append("end")
    def record(self, buf, rate=16000, *a, **k):
        n = min(len(buf), len(_Mic.audio))
        buf[:n] = _Mic.audio[:n]
        return True
    def isRecording(self): return 0
Mic = _Mic()
ticks_left = 0
tick = 0
on_tick = None      # optional callable(tick) the test uses to script sensor changes

def begin():
    pass

def update():
    global ticks_left, tick
    ticks_left -= 1
    tick += 1
    if ticks_left < 0:
        raise StopLoop()
    if on_tick:
        on_tick(tick)

class _Btn:
    # the StickS3's buttons: a test sets .down
    def __init__(self):
        self.down = False
    def isPressed(self):
        return self.down

BtnA = _Btn()     # front, under the screen
BtnB = _Btn()     # side
