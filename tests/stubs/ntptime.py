# The ESP32 port's NTP client; the unix container has none. settime() is a no-op.
def settime():
    pass
