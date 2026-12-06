"""Repeat triggered captures to cover an event longer than one capture (1M samples is
52 ms at 20 MS/s). Each capture is saved as PREFIX_NNN.sr; with --bus, the 8051 bus decode of
all of them goes into one log PREFIX.txt (the format tools/bus8051.py prints), times in us
from the first capture.

  python3 tools/capture_loop.py -r 20M -d 1M -t WR=0 -n maps/sniff8051.json --count 20 --bus -o spin
  python3 tools/capture_loop.py -r 1M -d 1M --duration 30 -o idle      # back to back, 30 s

Gaps: the pod is blind while a capture is read out and re-armed (measured on the Pi: see
docs/STATUS.md). Each segment in the log starts with a "# segment" line giving its file,
start time and the gap before it. Segment start times come from the host clock (about
1 ms accuracy); times inside a segment are exact.
Options as in capture.py, plus --count, --duration, --bus, --no-fetch, --extra.
"""
import argparse, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import usb.core, usb.util
import io3200, la_files, bus8051
from capture import num

def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-r", "--rate", default="20M")
    p.add_argument("-d", "--depth", default="1M")
    p.add_argument("-t", "--trigger", default=None, help="as capture.py; omitted = back to back")
    p.add_argument("--pos", default="10%")
    p.add_argument("--threshold", type=int, default=1600)
    p.add_argument("--timeout", type=float, default=30, help="seconds to wait for each trigger")
    p.add_argument("-n", "--names", default="")
    p.add_argument("--count", type=int, default=0, help="number of captures (0 = until --duration)")
    p.add_argument("--duration", type=float, default=0, help="stop after this many seconds")
    p.add_argument("--bus", action="store_true", help="also write the decoded bus log PREFIX.txt")
    p.add_argument("--no-fetch", action="store_true")
    p.add_argument("--extra", default="")
    p.add_argument("-o", "--out", required=True, help="prefix for the files")
    a = p.parse_args()
    if not a.count and not a.duration:
        sys.exit("give --count or --duration")

    d = a.depth.strip().upper()
    depth = int(float(d[:-1]) * {"K": 1024, "M": 1048576}[d[-1]]) if d[-1] in "KM" else int(d)
    sizes = {n: i for i, n in enumerate(io3200.IO3200.DEPTHS[:io3200.IO3200.MAX_DEPTH_IDX_32CH + 1])}
    want = min((n for n in sizes if n >= depth), default=max(sizes))
    rate_idx = io3200.IO3200.rate_index(num(a.rate))
    rate = io3200.IO3200.RATES[rate_idx]
    pos = int(want * float(a.pos[:-1]) / 100) if a.pos.endswith("%") else int(a.pos)
    pos = max(16, min(want - 16, pos))
    names = la_files.parse_names(a.names)

    dev = io3200.IO3200()
    dev.init()
    dev.threshold(a.threshold)
    pattern = a.trigger
    if pattern and "=" in pattern:
        chars = ["X"] * 32
        for part in pattern.split(","):
            key, val = part.split("=")
            ch = int(key) if key.isdigit() else next((k for k, v in names.items() if v.upper() == key.upper()), None)
            if ch is None:
                sys.exit(f"unknown channel name in trigger: {key}")
            chars[31 - ch] = val.strip()
        pattern = "".join(chars)
    trig = dev.trigger(pattern) if pattern else {}
    span = want / rate
    print(f"{want} samples at {rate:g} S/s = {span * 1000:.3g} ms per capture, "
          f"trigger {a.trigger or 'immediate'}", file=sys.stderr)
    segs, errors = [], 0
    t0, prev_end, k, start = None, None, 0, time.time()
    try:
        while (not a.count or k < a.count) and (not a.duration or time.time() - start < a.duration):
            try:
                s = dev.capture(sizes[want], rate_idx, pos=pos, timeout=a.timeout, force=not a.trigger, **trig)
            except usb.core.USBError as e:      # 2026-12-04: one I/O error ended a live session's loop
                errors += 1
                print(f"capture {k}: USB error ({e}), re-initialising ({errors})", file=sys.stderr)
                if errors > 3:
                    break
                usb.util.dispose_resources(dev.d)
                time.sleep(0.5)
                dev = io3200.IO3200(); dev.init(); dev.threshold(a.threshold)
                trig = dev.trigger(pattern) if pattern else {}
                continue
            if s is None:
                print(f"capture {k}: no trigger within {a.timeout} s", file=sys.stderr)
                continue
            seg_start = dev.t_done - span
            t0 = seg_start if t0 is None else t0
            gap = "" if prev_end is None else f", gap {(seg_start - prev_end) * 1000:.0f} ms"
            prev_end = dev.t_done
            path = f"{a.out}_{k:03}.sr"
            la_files.save_sr(path, dev.last_raw, rate, names)
            off = (seg_start - t0) * 1e6
            print(f"{path}: starts {off / 1000:.1f} ms{gap}", file=sys.stderr)
            segs.append((k, path, off, gap))
            k += 1
    except KeyboardInterrupt:
        pass
    print(f"{k} captures", file=sys.stderr)
    usb.util.dispose_resources(dev.d)   # free the pod before decoding, so another capture can start
    if a.bus:                       # decode after the loop, so the gaps stay short
        with open(a.out + ".txt", "w") as log:
            for k, path, off, gap in segs:
                raw, _, _ = la_files.load_sr(path)
                log.write(f"# segment {k} {path} start {off:.0f} us{gap}\n")
                for t, kind, addr, data in bus8051.decode(la_files.samples(raw), rate, names,
                                                          not a.no_fetch, True,
                                                          [e for e in a.extra.split(",") if e]):
                    a_txt = f"{addr:04X}" if addr is not None else "    "
                    d_txt = f"{data:02X}" if kind in ("RD", "WR", "FETCH", "P1") else str(data)
                    log.write(f"{off + t:12.3f}  {kind:5}  {a_txt}  {d_txt}\n")
        print(f"bus log: {a.out}.txt", file=sys.stderr)

if __name__ == "__main__":
    main()
