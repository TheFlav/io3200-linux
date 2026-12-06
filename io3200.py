"""Link Instruments IO-3200 (IO-3232B etc.) over libusb. Protocol in docs/protocol.md.
Work in progress."""
import array, sys, time
import usb.core

VID = 0x3195

class IO3200:
    def __init__(self):
        self.d = usb.core.find(idVendor=VID)
        if self.d is None:
            raise RuntimeError("no IO-3200 (USB 3195:xxxx) found")
        self.pid = self.d.idProduct

    # Register access: vendor request 0x04 (len > 1) or 0x0C (len 1),
    # wValue = register, wIndex = index.
    def wr(self, reg, data, index=0):
        data = bytes(data)
        self.d.ctrl_transfer(0x40, 0x04 if len(data) > 1 else 0x0C, reg, index, data, timeout=1000)

    def rd(self, reg, n=1, index=0):
        return self.d.ctrl_transfer(0xC0, 0x04 if n > 1 else 0x0C, reg, index, n, timeout=1000).tobytes()

    def cmd(self, *pairs):          # register 0x83: (opcode, data) byte pairs
        self.wr(0x83, bytes(b for p in pairs for b in p))

    def i2c_write(self, addr, data):
        """Write bytes to an I2C device behind opcode C0 (bit 1 = SCL, bit 0 = SDA), exactly
        framed as: START, each byte MSB first plus an ACK clock, STOP."""
        def byte(b):
            out = []
            for k in range(8):
                d = (b >> (7 - k)) & 1
                out += [0xC0, d, 0xC0, d | 2, 0xC0, d]
            return out + [0xC0, 0, 0xC0, 2, 0xC0, 0]          # ACK clock (SDA released low)
        self.wr(0x83, bytes([0xC0, 3, 0xC0, 2, 0xC0, 0]))     # START
        for i, b in enumerate([addr] + list(data)):
            tail = [0xC0, 2, 0xC0, 2, 0xC0, 3] if i == len(data) else []   # STOP after last
            self.wr(0x83, bytes(byte(b) + tail))

    def dac(self, addr, value, powerdown=0):
        """TI DACx571-style DAC: value 0..4095 (top bits used), powerdown 0 = normal."""
        self.i2c_write(addr, [((powerdown & 3) << 4) | ((value >> 8) & 0x0F), value & 0xFF])

    def threshold(self, value):
        """Input threshold DAC (I2C 0x9A). Volts per step: see docs/protocol.md."""
        self.dac(0x9A, value)

    sram_clean = -1      # deepest depth index whose pattern memory has outputs disabled

    def init(self):
        """Start-up sequence: returns (status 0x8E, version from 0x84)."""
        s = self.rd(0x8E)[0]
        self.wr(0x8C, [1], index=0x0F)
        self.wr(0x8C, [4], index=0x10)
        self.wr(0x83, [0xC2])
        ver = (self.rd(0x84)[0] >> 4) & 7
        self.dac(0x98, 0xFF0)   # second DAC, probably the pattern-generator level
        self.wr(0x89, [0x70])
        self.wr(0x8B, [0x10])
        time.sleep(0.2)
        self.wr(0x83, [0xC1])
        for v in (0x0F, 0x8F, 0x8B, 0x8F, 0x0F):
            self.wr(0x85, [v])
        return s, ver

    def flash_led(self, n=10):
        for _ in range(n):
            self.wr(0x8B, [0x20]); time.sleep(0.2)
            self.wr(0x8B, [0x10]); time.sleep(0.2)

    # ---- capture / status / read-out, 32-channel mode ----
    DEPTHS = [0x1000, 0x10000, 0x40000, 0x80000, 0x100000, 0x200000]
    MAX_DEPTH_IDX_32CH = 4      # 1M: in 32-channel mode index 5 (2M) returns the 1M twice;
                                # 2M (and 400 MS/s) are 16-channel modes, not decoded yet
    MASKS = [0xFFF000, 0xFF0000, 0xFC0000, 0xF80000, 0xF00000, 0xE00000]
    RATE_CODES = [0] * 8 + list(bytes.fromhex(
        "4080c041" "81c14282" "c24383c3" "4484c445" "85c54686" "c64787c7" "d7c8c9ca" "cb"))

    # Sample rate per index (S/s). 0-13 measured with a 1 MHz clock, 14-26 by timing the
    # pre-trigger fill; 27-31 follow the same 1-2-5 code pattern; 32-36 unknown (None).
    RATES = [200e6] * 8 + [100e6, 50e6, 20e6, 10e6, 5e6, 2e6, 1e6, 500e3, 200e3,
             100e3, 50e3, 20e3, 10e3, 5e3, 2e3, 1e3, 500, 200, 100, 50, 20, 10, 5, 2,
             None, None, None, None, None]

    # External clock (pins "Ext clk0" / "Ext clk1", white wires on connector 4): rate indexes
    # 33-36 (codes 0xC8-0xCB). Which index is which mode is assumed from the order of the
    # manual's clock modes: UNTESTED on hardware. A capture only
    # finishes after depth clock edges; abort() ends it early.
    EXT_CLOCK = {"clk0_rising": 33, "clk0_falling": 34,
                 "clk0_rising_clk1_falling": 35, "clk0_falling_clk1_rising": 36}

    @classmethod
    def rate_index(cls, hz):
        """Index of the slowest rate that is still >= hz."""
        ok = [i for i in range(8, 32) if cls.RATES[i] >= hz] or [0]
        return max(ok, key=lambda i: (cls.RATES[i] is not None, -cls.RATES[i]))

    @staticmethod
    def trigger(pattern):
        """Trigger text, channel 31 first, or shorter = the
        lowest channels, e.g. "1" = ch0 goes high, "0X" = ch1 goes low, "" = anything.
        Characters: 1, 0, X (don't care). Fires on a change into the pattern, about 5
        samples after the requested position. Returns arm()/capture() keyword args."""
        pattern = pattern.upper().rjust(32, "X")
        val = mask = 0
        for k, ch in enumerate(reversed(pattern)):
            if ch == "1": val |= 1 << k
            elif ch == "X": mask |= 1 << k
        return {"trig_val": val.to_bytes(4, "little"), "trig_mask": mask.to_bytes(4, "little")}

    def arm(self, depth_idx=0, rate_idx=20, pos=0x800, trig_val=b"\0\0\0\0",
            trig_mask=b"\0\0\0\0", edge=0):
        """Set up and start a capture (32-channel mode, depth index 0-4 = 4K-1M).
        pos = trigger position in samples (>= 0).
        Trigger, per channel (bit in trig_val, bit in trig_mask): (0,0) = don't care,
        (1,0) = must be 1. All zeros = trigger at once. Other codes not settled yet."""
        if depth_idx > self.MAX_DEPTH_IDX_32CH:
            raise ValueError("32-channel mode holds at most 1M samples (depth index 4)")
        if depth_idx > self.sram_clean:
            # The capture memory doubles as pattern memory, whose per-sample output-enable
            # bits otherwise replay old data onto the pins (junk that grows with 1s).
            self.write_sram(depth_idx)
            self.sram_clean = depth_idx
        rate = self.RATE_CODES[rate_idx]
        self.depth_idx = depth_idx
        self.cfg_b = (depth_idx << 5)                   # depth config byte
        c = (0x80 if edge else 0x00) | 0x20             # edge flag | "pos >= 0" flag
        count = ((pos | self.MASKS[depth_idx]) >> 1) + 2
        if rate_idx < 8:
            count += 1
        t = bytes(trig_val) + bytes(trig_mask)          # value word, mask word
        self.cmd((0xE2, 0xE0), (0xE1, 0x20),
                 (0xE8, t[3]), (0xE8, t[2]), (0xE8, t[1]), (0xE8, t[0]),
                 (0xE4, (count >> 16) & 0xFF), (0xE4, (count >> 8) & 0xFF), (0xE4, count & 0xFF),
                 (0xE2, self.cfg_b),
                 (0xE3, c | 9), (0xE3, c | 1), (0xE3, c | 5), (0xE3, c | 1),
                 (0xE4, t[7]), (0xE4, t[6]), (0xE4, t[5]), (0xE4, t[4]),
                 (0xE0, 0x09), (0xE1, rate), (0xE3, (c & ~0x20) | 2 | (0 if pos >= 0 else 0x10)))

    def write_sram(self, depth_idx=0, entries=None):
        """Load the pattern memory, 5 bytes per sample (output-enable byte,
        one bit per pod, then 32 data bits). Default: all zeros = every output disabled."""
        n = self.DEPTHS[depth_idx]
        data = bytes(5 * n) if entries is None else bytes(entries)
        self.wr(0x83, bytes([0xE2, 0xE0, 0xE0, 0x1A, 0xE3, 0x08, 0xE1, 0x30,
                             0xE2, depth_idx << 5, 0xE0, 0x12, 0xE8]))     # exactly 13 bytes
        for i in range(0, len(data), 0xFFFF):        # chunks of <= 0xFFFF bytes,
            chunk = data[i:i + 0xFFFF]               # each announced on register 0x82
            self.wr(0x82, bytes([1, 0, 0, 0]) + len(chunk).to_bytes(4, "little"))
            self.d.write(0x02, chunk, timeout=10000)
        self.cmd((0xE0, 0x18), (0xE1, 0x20), (0xE2, 0xE0))

    # ---- pattern generator: NOT RUN YET (docs/protocol.md) ----
    PG_SINGLE, PG_CONTINUOUS = 1, 2

    def pattern_load(self, depth_idx, words, enable=0xF):
        """Load the pattern memory: words = 32-bit values (bit k = channel k), one per sample,
        padded with zeros/disabled to the depth. enable = pods driving (bit k = pod k, guess),
        a single value or one per sample. Untested."""
        n = self.DEPTHS[depth_idx]
        out = bytearray(5 * n)
        for i, w in enumerate(words[:n]):
            e = enable[i] if isinstance(enable, (list, tuple, bytes, bytearray)) else enable
            out[5 * i:5 * i + 5] = bytes([e & 0xFF, (w >> 24) & 0xFF, (w >> 16) & 0xFF,
                                          (w >> 8) & 0xFF, w & 0xFF])
        self.write_sram(depth_idx, out)
        self.sram_clean = -1          # the next capture must clear it first

    def pattern_start(self, depth_idx, rate_idx, mode=PG_CONTINUOUS):
        """Play the loaded pattern (12-byte start). Untested."""
        b = (depth_idx << 5) | (0x10 if mode == self.PG_SINGLE else 0)
        m = 0x09 if mode == self.PG_SINGLE else 0x88
        self.depth_idx, self.cfg_b = depth_idx, depth_idx << 5
        self.cmd((0xE2, 0xE0), (0xE2, b), (0xE0, m), (0xE1, self.RATE_CODES[rate_idx]), (0xE3, 0x08))

    def pattern_stop(self):
        """Stop the pattern generator. Untested."""
        self.cmd((0xE0, 0x1C), (0xE1, 0x20), (0xE2, 0xE0))

    def power_off(self):
        """Power the pod's capture logic off, without closing the device."""
        self.dac(0x98, 0xFF0)
        self.wr(0x89, [0x70])
        self.wr(0x8B, [0x20])

    def abort(self):
        """Stop any capture (even a slow one still filling): power off + init(). Clears the
        pattern memory flag, so the next arm() rewrites it. Re-set the threshold after."""
        self.power_off()
        time.sleep(0.5)
        self.sram_clean = -1
        return self.init()

    def force_trigger(self):
        """Force the trigger."""
        self.cmd((0xE3, 0x80), (0xE3, 0x00), (0xE3, 0x80), (0xE3, 0x00))

    def status(self):
        """Raw status nibble of register 0x84 after (E0, 09)."""
        self.cmd((0xE0, 0x09))
        return self.rd(0x84)[0] & 0x0F

    def capture(self, depth_idx=0, rate_idx=20, pos=None, timeout=10.0, force=True, **trig):
        """Arm, wait, read. Status: 0 = filling the pre-trigger part, 1 = waiting for the
        trigger, 3 = filling after it, 7 = done. force=True triggers as soon as the
        pre-trigger part is full (the trigger fires on a change into its pattern, so with
        quiet inputs it may never fire). Returns samples, or None on timeout (aborted)."""
        n = self.DEPTHS[depth_idx]
        self.arm(depth_idx, rate_idx, n // 2 if pos is None else pos, **trig)
        t = time.time(); forced = False
        while time.time() - t < timeout:
            st = self.status()
            if st == 7:
                self.t_done = time.time()          # host time the capture finished
                return self.read()[0]
            if st == 1 and force and not forced:
                self.force_trigger(); forced = True
            time.sleep(0.005)
        self.abort()
        return None

    def read(self):
        """Read the capture: array of 32-bit samples (bit k = channel k), and the raw bytes."""
        n = self.DEPTHS[self.depth_idx]
        self.cmd((0xE0, 0x1C), (0xE1, 0x30), (0xE3, 0x08), (0xE2, self.cfg_b), (0xE0, 0x14))
        self.wr(0x82, bytes([0, 0, 0, 0]) + (n * 4).to_bytes(4, "little"))
        raw = self.d.read(0x81, n * 4, timeout=max(5000, n // 100)).tobytes()
        self.last_raw = raw
        a = array.array("I"); a.frombytes(raw[:len(raw) // 4 * 4])
        if sys.byteorder != "little":
            a.byteswap()
        return a, raw
