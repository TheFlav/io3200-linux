"""Which IO-3200 channel is each Bus Pirate pin wired to? Drives CS, MISO, CLK, MOSI, AUX
high one at a time (3.3 V) and prints the fraction of samples that read 1 per channel.
Run from the repo root: python3 tools/pinmap.py [threshold DAC value 0-4095, default 1600]"""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import io3200, bp_bitbang

thr = int(sys.argv[1], 0) if len(sys.argv) > 1 else 1600
bp = bp_bitbang.BitBang()
a = io3200.IO3200(); a.init()
a.threshold(thr)

def snap():
    a.arm(0, 20, 0x800)
    t = time.time()
    while a.status() != 7 and time.time() - t < 3:   # 7 = done
        time.sleep(0.02)
    s, _ = a.read()
    return [sum((x >> k) & 1 for x in s) / len(s) for k in range(32)]

try:
    print("pin   " + "".join(f"{k:>5}" for k in range(32)))
    for name, m in [("none", 0), ("all", 0x1F)] + list(bp_bitbang.PINS.items()):
        bp.set(m); time.sleep(0.05)
        print(f"{name:5} " + "".join(f"{v:5.2f}" for v in snap()))
finally:
    bp.close()
