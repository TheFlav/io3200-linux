# io3200-linux

Linux driver for the **Link Instruments IO-3200** logic analyser / pattern generator
(IO-3208A, IO-3232A, IO-3232B). Link ships only Windows software, and nothing else
open source drives it (sigrok has no driver). This talks to it directly over libusb; the
protocol is in [docs/protocol.md](docs/protocol.md).

**Status: captures work.** All 32 channels, 200 MS/s down to 100 S/s, 4K to 1M samples (32 channels),
pattern triggers, exact data in tests; saves sigrok/PulseView and VCD files. No GUI of its
own (use PulseView on the saved files). See
[docs/STATUS.md](docs/STATUS.md).

## Hardware
- IO-3200 series, USB 2.0, vendor ID `0x3195` (Link Instruments). Tested: IO-3232B
  (`3195:0027`, bcdDevice 3.02) on a Raspberry Pi 4B (Debian 13, arm64).
- 32 inputs, -2 V to +10 V max; threshold adjustable 0 to 2.94 V; up to 200 MSa/s;
  4K to 1M samples (32 channels).
- The pod's LED is green when fine; red and green together = wedged (replug).
- The pod is USB powered. On a Pi 4 with other USB devices it once stopped the Pi booting;
  it booted the next time. Use a powered hub if that keeps happening.
- Optional: a **Bus Pirate v3** (FTDI, `/dev/ttyUSB*`) as a known signal source for tests.

## Setup (Debian / Raspberry Pi OS)
```sh
sudo apt-get install -y python3-usb sigrok-cli      # sigrok-cli optional, for decoding
sudo cp udev/60-link-io3200.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=usb --attr-match=idVendor=3195
lsusb | grep 3195          # should list "Link Instruments IO-3232B" (or similar)
```
The udev rule lets normal users open the analyser (otherwise only root can).

## Use
```python
import io3200
a = io3200.IO3200()
print(a.init())                     # start-up: (status, hardware version)
a.flash_led(3)                      # blinks the pod's LED
a.threshold(1600)                   # input threshold DAC, 0-4095 (1600 suits 3.3/5 V)
s = a.capture(depth_idx=1, rate_idx=a.rate_index(10e6))       # 64K samples at 10 MS/s
s = a.capture(0, 11, force=False, **a.trigger("1"))  # wait for ch0 to go high
# s = list of 32-bit ints, bit k = channel k (None on timeout)
```
From the command line (saves a file PulseView / sigrok-cli opens):
```sh
python3 tools/capture.py -r 10M -d 64K -o out.sr                        # trigger at once
python3 tools/capture.py -r 1M -d 1M -n 0=CLK,2=CS -t CS=0 -o spi.sr     # wait for CS low
sigrok-cli -i spi.sr -P spi:clk=CLK:cs=CS:mosi=D3 -A spi=mosi-data      # decode it
python3 tools/bus8051.py bus.sr --no-fetch > bus.txt                     # 8051 bus log
python3 tools/capture_loop.py -r 20M -d 1M -n maps/sniff8051.json --count 20 --bus -o run  # repeated captures + one log
```
`tools/pinmap.py` drives the Bus Pirate's pins one at a time and shows which channel each
lands on. Watching an 8051 CPU: [docs/sniff-8051.md](docs/sniff-8051.md).

## Files
| Path | What |
|---|---|
| `io3200.py` | the driver (pyusb) |
| `la_files.py` | save/load sigrok `.sr` (PulseView) and VCD files |
| `tools/capture.py` | capture from the command line to `.sr` / `.vcd` / raw |
| `tools/bus8051.py` | decode an 8051 external bus capture into a log |
| `tools/capture_loop.py` | repeat (triggered) captures, save each, one joined bus log; about 0.5 s blind between 1M captures (0.43 s of it is USB readout) |
| `maps/sniff8051.json` | channel names for the 8051 wiring in `docs/sniff-8051.md` |
| `tests/` | `python3 tests/test_bus8051.py` (no hardware needed) |
| `bp_bitbang.py` | Bus Pirate v3 raw bit-bang outputs, as a test signal source |
| `tools/pinmap.py` | channel-mapping test with the Bus Pirate |
| `udev/` | udev rule for non-root access |
| `docs/protocol.md` | everything known about the USB protocol |
| `docs/STATUS.md` | where things stand and what's next |
| `docs/devlog/` | dated notes per session |
| `CLAUDE.md` | instructions for an AI assistant picking this up |

## License
MIT, see [LICENSE](LICENSE).

This repo holds only our own code and notes; none of Link Instruments' software is included.
Not affiliated with Link Instruments.
