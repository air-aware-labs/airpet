# Stand-ins for the bits of `machine` the firmware touches: a UART wired to a scripted
# SIM7080G (fakemodem.py) and a clock that remembers what it was set to.
import fakemodem

freqs = []                     # every CPU clock asked for, in Hz
def freq(hz=None):
    if hz is not None:
        freqs.append(hz)
    return freqs[-1] if freqs else 240000000

class RTC:
    last = None
    def datetime(self, t=None):
        if t is not None:
            RTC.last = t
        return RTC.last

class UART:
    # Like a real serial line, the reply isn't there the instant the command is sent:
    # the first read after a write comes back empty, so the caller has to wait a step.
    def __init__(self, *a, **k):
        self._out = b""
        self._lag = 0
    def read(self):
        if self._lag:
            self._lag -= 1
            return None
        data, self._out = self._out, b""
        return data or None
    def write(self, data):
        if isinstance(data, str):
            data = data.encode()
        self._out += fakemodem.modem.respond(data)
        self._lag = 1
