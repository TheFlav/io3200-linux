# Status (2026-11-29)

## Works
- Opening the device with pyusb (udev rule for non-root).
- The start-up sequence (`init()`), hardware version 3 on the owner's IO-3232B.
- `flash_led()` (LED seen blinking: not yet confirmed by the owner).
- Threshold: I2C DAC at 0x9A, `threshold(1600)` (0-4095). Clean lows from 768 up.
- Arming a 4K capture, status 0 -> 3 -> 7 (done), reading 4096 32-bit samples.
- Channel map with the Bus Pirate (owner's wiring, only 4 pins + ground wired):
  CLK -> ch 0, MISO -> ch 1, CS -> ch 2, MOSI -> ch 3.

## Fixed 2026-11-29
- **Junk samples:** the pattern memory (`write_sram`) must be written with outputs off,
  or the pod replays old data onto its own pins. With that, 4096 of 4096 samples are exact
  for every Bus Pirate pattern (sample 0 of the first capture after the write reads
  FFFFFFFF once). Unused channels read 0: no need to ground them.
- **Threshold:** I2C DAC (DAC7571-style) at 0x9A; `threshold(1600)`.
- **Stuck captures:** a slow-rate capture waits for its trigger and blocks later ones;
  `force_trigger()` ends it. (A USB reset or `init()` does not.)

- **All depths** 4K–1M samples at 32 channels: exact data, 1M in about 1.5–2 s including
  the read. (Index 5, "2M", returns the 1M twice in 32-channel mode: checked with changing
  data. 2M and 400 MS/s are 16-channel modes per Link's manual; not decoded.) Needs the chunked pattern-memory write (an unchunked 64K write wedged
  the pod and it dropped off USB; LED showed red and green; fixed by replugging).
- **Sample rates** measured (200 MS/s down to 100 S/s), `RATES`, `rate_index(hz)`.
- **Trigger:** change into a pattern of 1/0/X per channel, `trigger("1")`; position exact
  (+5 samples); `capture()` forces the trigger once the pre-trigger part is full unless
  `force=False`; `abort()` clears a stuck capture.

- **Capture tool** `tools/capture.py` → `.sr` (checked with sigrok-cli: Bus Pirate SPI
  bytes decode correctly), `.vcd`, raw; named triggers (`-t WR=0`).
- **Pattern generator**: start/stop sequences, data layout and modes worked out
  (docs/protocol.md); `pattern_load/start/stop` written but **not run yet**. Wait for a
  time the owner can replug the pod.
- **Capture loop** `tools/capture_loop.py`: repeated (triggered) captures, each saved, plus
  one joined bus log. Measured: 1M samples are read in 0.43 s over USB, about 0.5 s
  blind between captures (`read()` now returns an `array`, which saved 0.9 s per 1M).
- **8051 bus decoder** `tools/bus8051.py` + `maps/sniff8051.json`; synthetic test passes;
  2M samples / 150k cycles in about 6 s on the Pi. Not yet run on a real CPU.

## Not working yet
1. The `edge` flag, negative trigger positions, rate codes 0xD7 and 0xC8–0xCB, index 0–7
   (all 200 MS/s?), the 16-channel modes, the pattern generator.

## Next steps
1. Try external clock (rate index 33-36, `EXT_CLOCK`; decoded in protocol.md, untested):
   needs a signal on the white Ext clk0 wire, and the owner nearby to replug if it wedges.
2. The 16-channel modes (2M samples, 400 MS/s): decoded in outline only; same caution.

## Setup on the owner's Pi
A Raspberry Pi 4B, repo at `~/io3200-linux`. The IO-3200, a Bus Pirate v3
(`/dev/ttyUSB0`) and other USB devices share a hub.
