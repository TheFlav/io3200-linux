"""Synthetic 8051 bus cycles through tools/bus8051.decode. Run: python3 tests/test_bus8051.py"""
import json, os, sys
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, root); sys.path.insert(0, os.path.join(root, "tools"))
import bus8051

names = {int(k): v for k, v in json.load(open(os.path.join(root, "maps/sniff8051.json"))).items()}
ALE, PSEN, RD, WR = 24, 25, 26, 27
IDLE = (1 << PSEN) | (1 << RD) | (1 << WR)

def cycle(addr, data, strobe, p1=0):
    """Samples for one MOVX-style cycle, 4 samples per phase."""
    base = IDLE | (p1 << 16)
    a_lo, a_hi = addr & 0xFF, addr >> 8
    out = [base | (1 << ALE) | a_lo | (a_hi << 8)] * 4            # ALE high, address on P0
    out += [base | a_lo | (a_hi << 8)] * 2                         # ALE falls
    out += [(base & ~(1 << strobe)) | 0xFF | (a_hi << 8)] * 2      # strobe low, P0 floating
    out += [(base & ~(1 << strobe)) | data | (a_hi << 8)] * 4      # data valid
    out += [base | data | (a_hi << 8)] * 2                         # strobe rises
    return out

s = cycle(0x6000, 0x3F, WR) + cycle(0x0000, 0xA5, RD, p1=0x81) + cycle(0x1234, 0x02, PSEN, p1=0x81)
ev = list(bus8051.decode(s, 1e6, names, fetch=True, ports=True))
got = [(k, a, d) for _, k, a, d in ev]
want = [("WR", 0x6000, 0x3F), ("P1", None, 0x81), ("RD", 0x0000, 0xA5), ("FETCH", 0x1234, 0x02)]
assert got == want, got
assert [(k, a, d) for _, k, a, d in bus8051.decode(s, 1e6, names, fetch=False, ports=False)] == \
    [("WR", 0x6000, 0x3F), ("RD", 0x0000, 0xA5)]
print("bus8051: ok", got)
