"""Capture with the IO-3200 and save a file.

Examples (run from the repo root):
  python3 tools/capture.py -r 10M -d 64K -o out.sr                 # PulseView file
  python3 tools/capture.py -r 1M -d 1M -t CLK=1 -o start.vcd -n 0=CLK  # wait for ch0 rising
  python3 tools/capture.py -r 20M -d 1M -t WR=0 --pos 10% -n names.json -o bus.sr

-r rate: 200M, 100M, 50M, 20M, 10M, 5M, 2M, 1M, 500k ... 100 (rounded up to one the pod has)
-d depth: 4K, 64K, 256K, 512K, 1M samples (2M needs the 16-channel mode: not supported yet)
-t trigger: names or channel numbers, e.g. "WR=0" or "27=0,ALE=1" (with -n names), or a
   pattern of 1 / 0 / X per channel, last character = channel 0; omitted = trigger at once.
   1 = the channel goes high, 0 = goes low (fires on the change into the pattern)
--pos: trigger position in samples or percent of the depth (default 50%)
-n names: "0=ALE,1=RD" or a JSON file {"0": "ALE"}
-o: .sr (sigrok/PulseView), .vcd, or .bin (raw 4 bytes per sample)
"""
import argparse, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import io3200, la_files

def num(text):
    t = text.strip().upper().replace("S", "")
    mult = {"K": 1e3, "M": 1e6, "G": 1e9}.get(t[-1:], 1)
    return float(t[:-1] if t[-1:] in "KMG" else t) * mult

def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-r", "--rate", default="10M")
    p.add_argument("-d", "--depth", default="64K")
    p.add_argument("-t", "--trigger", default=None)
    p.add_argument("--pos", default="50%")
    p.add_argument("--threshold", type=int, default=1600, help="DAC 0-4095 (default 1600)")
    p.add_argument("--timeout", type=float, default=30, help="seconds to wait for the trigger")
    p.add_argument("-n", "--names", default="")
    p.add_argument("-o", "--out", required=True)
    a = p.parse_args()

    d = a.depth.strip().upper()
    depth = int(float(d[:-1]) * {"K": 1024, "M": 1048576}[d[-1]]) if d[-1] in "KM" else int(d)
    sizes = {n: i for i, n in enumerate(io3200.IO3200.DEPTHS[:io3200.IO3200.MAX_DEPTH_IDX_32CH + 1])}
    want = min((n for n in sizes if n >= depth), default=max(sizes))
    depth_idx = sizes[want]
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
    print(f"capturing {want} samples at {rate:g} S/s ({want / rate:.6g} s), "
          f"trigger {a.trigger or 'immediate'} at sample {pos}", file=sys.stderr)
    t = time.time()
    s = dev.capture(depth_idx, rate_idx, pos=pos, timeout=a.timeout, force=not a.trigger, **trig)
    if s is None:
        sys.exit("no trigger within the timeout (capture aborted)")
    raw = dev.last_raw
    ext = os.path.splitext(a.out)[1].lower()
    if ext == ".sr":
        la_files.save_sr(a.out, raw, rate, names)
    elif ext == ".vcd":
        la_files.save_vcd(a.out, raw, rate, names)
    else:
        with open(a.out, "wb") as f:
            f.write(raw)
    print(f"saved {a.out} ({time.time() - t:.1f} s); trigger at sample {pos + 5} approx.",
          file=sys.stderr)

if __name__ == "__main__":
    main()
