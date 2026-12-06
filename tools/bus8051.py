"""Decode an 8051-family external bus from a capture into a readable log.

Rebuilds each bus cycle: the low address byte is latched from P0 when ALE falls, the high
byte is P2; data is P0 just before /RD, /WR or /PSEN rises. Also logs changes on P1 and
on any other named single channels (e.g. RXD, INT0).

  python3 tools/bus8051.py capture.sr                    # names from the file
  python3 tools/bus8051.py capture.sr -n maps/sniff8051.json --no-fetch --ports

Channel names it looks for: AD0..AD7 (P0), A8..A15 (P2), ALE, PSEN, RD, WR, and
optionally P1.0..P1.7. Use the map in maps/sniff8051.json when wiring the pod as the
docs describe, or pass your own.
Output, one line per event:  time_us  kind  address  data
  kind: RD (MOVX read), WR (MOVX write), FETCH (code read via /PSEN), P1 (port 1 changed),
  or a channel name (that channel changed).
"""
import argparse, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import la_files

def find(names, label):
    for k, v in names.items():
        if v.upper() == label.upper():
            return k
    return None

def byte_getter(names, labels):
    chans = [find(names, l) for l in labels]
    if None in chans:
        return None
    def get(x):
        v = 0
        for i, c in enumerate(chans):
            v |= ((x >> c) & 1) << i
        return v
    return get

def decode(s, rate, names, fetch=True, ports=True, extra=()):
    """Yield (time_us, kind, address or None, data or None) for samples s."""
    p0 = byte_getter(names, [f"AD{i}" for i in range(8)])
    p2 = byte_getter(names, [f"A{i}" for i in range(8, 16)])
    p1 = byte_getter(names, [f"P1.{i}" for i in range(8)])
    ale, psen, rd, wr = (find(names, n) for n in ("ALE", "PSEN", "RD", "WR"))
    if None in (p0, p2) or ale is None:
        raise SystemExit("need AD0..AD7, A8..A15 and ALE in the channel names")
    strobes = [(c, k) for c, k in ((rd, "RD"), (wr, "WR"), (psen, "FETCH")) if c is not None]
    extra = [(find(names, n), n) for n in extra if find(names, n) is not None]
    us = 1e6 / rate
    addr = None
    prev = s[0]
    last_p1 = p1(prev) if p1 else None
    for i in range(1, len(s)):
        x = s[i]
        if x == prev:
            continue
        if (prev >> ale) & 1 and not (x >> ale) & 1:          # ALE falls: latch address
            addr = (p2(x) << 8) | p0(prev)
        for c, kind in strobes:
            if not (prev >> c) & 1 and (x >> c) & 1:          # strobe rises: data in P0
                if addr is not None and (fetch or kind != "FETCH"):
                    yield (i * us, kind, addr, p0(prev))
                if kind != "FETCH":
                    addr = None
        if p1:
            v = p1(x)
            if ports and v != last_p1:
                yield (i * us, "P1", None, v)
            last_p1 = v
        for c, n in extra:
            if ((x ^ prev) >> c) & 1:
                yield (i * us, n, None, (x >> c) & 1)
        prev = x

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", help=".sr capture (from tools/capture.py)")
    ap.add_argument("-n", "--names", help="channel map (JSON or 0=AD0,...); default: names in the file")
    ap.add_argument("--no-fetch", action="store_true", help="hide /PSEN code fetches")
    ap.add_argument("--ports", action="store_true", help="also log P1 changes")
    ap.add_argument("--extra", default="", help="other channels to log, e.g. RXD,INT0")
    ap.add_argument("--addr", help="only these addresses, e.g. 0000,6000-60FF")
    a = ap.parse_args()
    raw, rate, names = la_files.load_sr(a.file)
    if a.names:
        names = la_files.parse_names(a.names)
    keep = None
    if a.addr:
        keep = []
        for part in a.addr.split(","):
            lo, _, hi = part.partition("-")
            keep.append((int(lo, 16), int(hi or lo, 16)))
    extra = [e for e in a.extra.split(",") if e]
    for t, kind, addr, data in decode(la_files.samples(raw), rate, names, not a.no_fetch,
                                      a.ports, extra):
        if addr is not None and keep and not any(lo <= addr <= hi for lo, hi in keep):
            continue
        a_txt = f"{addr:04X}" if addr is not None else "    "
        d_txt = f"{data:02X}" if kind in ("RD", "WR", "FETCH", "P1") else str(data)
        print(f"{t:12.3f}  {kind:5}  {a_txt}  {d_txt}")

if __name__ == "__main__":
    main()
