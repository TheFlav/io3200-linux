"""Round trips for la_files (.sr, .vcd) and capture.py helpers. Run: python3 tests/test_la_files.py"""
import array, os, sys, tempfile
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, root); sys.path.insert(0, os.path.join(root, "tools"))
import la_files, capture, io3200

s = array.array("I", [0, 1, 1, 3, 0x80000000, 0x80000001, 0])
raw = s.tobytes()
names = {0: "CLK", 1: "DATA", 31: "TOP"}
with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "t.sr")
    for rate in (200e6, 10e6, 2e3, 100):
        la_files.save_sr(p, raw, rate, names)
        raw2, rate2, names2 = la_files.load_sr(p)
        assert raw2 == raw and rate2 == rate, (rate, rate2)
        assert names2[0] == "CLK" and names2[31] == "TOP" and names2[5] == "D5"
    v = os.path.join(d, "t.vcd")
    la_files.save_vcd(v, raw, 10e6, names)
    text = open(v).read()
    assert "$var wire 1 ! CLK $end" in text and "$timescale 1 ns $end" in text
    body = text.split("$enddefinitions $end\n")[1].split()
    assert body[:4] == ["#0", "0!", "0\"", "0#"], body[:4]       # all low at t=0
    assert "#100" in body and body[body.index("#100") + 1] == "1!"  # CLK high at sample 1
assert la_files.parse_names("0=ALE, 3=WR") == {0: "ALE", 3: "WR"}
assert capture.num("20M") == 20e6 and capture.num("500k") == 500e3 and capture.num("100") == 100
I = io3200.IO3200
assert I.RATES[I.rate_index(10e6)] == 10e6 and I.RATES[I.rate_index(3e6)] == 5e6
assert I.rate_index(1e9) == 0                       # fastest available
t = I.trigger("1X0")                                  # ch2 rises, ch1 any, ch0 falls
assert int.from_bytes(t["trig_mask"], "little") == 0xFFFFFFFA
assert int.from_bytes(t["trig_val"], "little") == 0x4
print("la_files / capture helpers: ok")
