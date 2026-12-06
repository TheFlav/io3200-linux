"""Bus Pirate v3 raw bit-bang mode: drive CS, MISO, CLK, MOSI, AUX as static outputs."""
import glob, os, termios, time
PORT = os.environ.get("BUSPIRATE_PORT") or glob.glob("/dev/ttyUSB*")[0]
PINS = {"CS": 0x01, "MISO": 0x02, "CLK": 0x04, "MOSI": 0x08, "AUX": 0x10}

class BitBang:
    def __init__(self):
        self.fd = os.open(PORT, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        a = termios.tcgetattr(self.fd); a[0] = 0; a[1] = 0
        a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL; a[3] = 0; a[4] = a[5] = termios.B115200
        termios.tcsetattr(self.fd, termios.TCSANOW, a)
        self.w(b"\n"); time.sleep(0.2); self.rd(0.3)
        for _ in range(25):
            self.w(b"\x00"); time.sleep(0.02)
            if b"BBIO1" in self.rd(0.05): break
        else:
            raise RuntimeError("Bus Pirate did not enter bit-bang mode")
        self.w(bytes([0x40])); self.rd(0.1)          # all 5 pins outputs
    def w(self, b): os.write(self.fd, b)
    def rd(self, t):
        end = time.time() + t; out = b""
        while time.time() < end:
            try: out += os.read(self.fd, 4096)
            except BlockingIOError: time.sleep(0.01)
        return out
    def set(self, mask):            # mask of PINS; power and pull-ups off
        self.w(bytes([0x80 | (mask & 0x1F)])); self.rd(0.05)
    def close(self):
        self.set(0); self.w(b"\x0f"); self.rd(0.2); os.close(self.fd)   # 0x0F = reset to terminal

# ---- SPI mode: a known clock on CLK (IO-3200 ch 0 in the wiring in docs/STATUS.md) ----
SPI_SPEEDS = {0: 30e3, 1: 125e3, 2: 250e3, 3: 1e6, 4: 2e6, 5: 2.6e6, 6: 4e6, 7: 8e6}

def spi_start(bb, speed=0):
    """From bit-bang mode into binary SPI: push-pull 3.3 V outputs, the given clock speed
    (0 = 30 kHz ... 7 = 8 MHz, see SPI_SPEEDS)."""
    bb.w(b"\x01")
    if b"SPI1" not in bb.rd(0.2):
        raise RuntimeError("Bus Pirate did not enter SPI mode")
    for cmd in (0x60 | speed, 0x8A, 0x48):   # speed; 3.3 V push-pull, idle low, edge; power off, CS high
        bb.w(bytes([cmd])); bb.rd(0.05)

def spi_burst(bb, data=b"\x55" * 16):
    """Clock out up to 16 bytes back to back (8 clocks per byte on CLK, data on MOSI)."""
    bb.w(bytes([0x10 | (len(data) - 1)]) + bytes(data))

def spi_stop(bb):
    """Back to bit-bang mode."""
    bb.w(b"\x00"); bb.rd(0.2)
    bb.w(bytes([0x40])); bb.rd(0.1)
