"""Save and load captures: sigrok .sr (PulseView opens it), VCD, and a channel-name map.
A capture is (raw, rate, names): raw = 4 bytes little-endian per sample (bit k = channel
k), rate in samples/s, names = {channel: "name"}."""
import io, json, zipfile

def parse_names(spec):
    """"0=ALE,1=RD" or a JSON file {"0": "ALE"} -> {0: "ALE"}."""
    if not spec:
        return {}
    if spec.endswith(".json"):
        with open(spec) as f:
            return {int(k): v for k, v in json.load(f).items()}
    out = {}
    for part in spec.split(","):
        k, v = part.split("=", 1)
        out[int(k)] = v.strip()
    return out

def _rate_text(rate):
    for unit, div in (("GHz", 1e9), ("MHz", 1e6), ("kHz", 1e3)):
        if rate >= div and (rate / div) == int(rate / div):
            return f"{int(rate / div)} {unit}"
    return f"{int(rate)} Hz"

def save_sr(path, raw, rate, names=None, channels=32):
    """sigrok session file (format version 2), as PulseView and sigrok-cli read it."""
    names = names or {}
    meta = ["[global]", "sigrok version=0.5.2", "", "[device 1]",
            "capturefile=logic-1", f"total probes={channels}",
            f"samplerate={_rate_text(rate)}", "total analog=0", "unitsize=4"]
    meta += [f"probe{k + 1}={names.get(k, f'D{k}')}" for k in range(channels)]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("version", "2")
        z.writestr("metadata", "\n".join(meta) + "\n")
        z.writestr("logic-1-1", raw)

def load_sr(path):
    """-> (raw, rate, names). Reads files written by save_sr (unitsize 4)."""
    with zipfile.ZipFile(path) as z:
        meta = z.read("metadata").decode()
        chunks = sorted(n for n in z.namelist() if n.startswith("logic-1"))
        raw = b"".join(z.read(n) for n in chunks)
    rate, names, unit = 0, {}, 4
    for line in meta.splitlines():
        if line.startswith("samplerate="):
            num, _, u = line.split("=", 1)[1].partition(" ")
            rate = float(num) * {"GHz": 1e9, "MHz": 1e6, "kHz": 1e3, "Hz": 1}.get(u.strip(), 1)
        elif line.startswith("unitsize="):
            unit = int(line.split("=")[1])
        elif line.startswith("probe"):
            k, v = line[5:].split("=", 1)
            names[int(k) - 1] = v
    if unit != 4:
        raise ValueError("only unitsize=4 files are supported")
    return raw, rate, names

def samples(raw):
    """raw bytes -> list of 32-bit ints."""
    import array
    a = array.array("I")
    a.frombytes(raw[:len(raw) // 4 * 4])
    return a

def save_vcd(path, raw, rate, names=None, channels=None):
    """Value change dump; only the named channels (or all 32 if none are named)."""
    names = names or {}
    chans = channels or (sorted(names) if names else list(range(32)))
    ids = {c: chr(33 + i) for i, c in enumerate(chans)}
    ns = 1e9 / rate
    s = samples(raw)
    with open(path, "w") as f:
        f.write("$timescale 1 ns $end\n$scope module io3200 $end\n")
        for c in chans:
            f.write(f"$var wire 1 {ids[c]} {names.get(c, f'D{c}')} $end\n")
        f.write("$upscope $end\n$enddefinitions $end\n")
        prev = None
        for i, x in enumerate(s):
            if prev is None or x != prev:
                changed = [c for c in chans if prev is None or ((x ^ prev) >> c) & 1]
                if changed:
                    f.write(f"#{round(i * ns)}\n")
                    for c in changed:
                        f.write(f"{(x >> c) & 1}{ids[c]}\n")
                prev = x
        f.write(f"#{round(len(s) * ns)}\n")
