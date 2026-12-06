# 2026-11-29: first captures on a Pi

- Searched for open-source support: none (sigrok only supports Link's MSO-19).
- The device needs only plain USB control and bulk transfers, so libusb can drive it.
- Mapped the register and `E`-code command interface, the `C0` bit-banged I2C for the
  threshold DACs, the capture set-up, the status poll and the read-out.
- On the Pi: start-up, LED, threshold, arm, status, read-out all run. With the Bus Pirate
  driving 3.3 V: CLK, MISO, CS, MOSI land on channels 0–3.
- The first threshold, 0x0FF (about 0.2 V), read noise; 0x600 gives clean lows. Waiting for
  status 7 (not 1) before reading fixed stale data.
- Open: corrupt samples on held-high inputs, status not resetting between captures.

## Later the same day: clean captures
- The threshold DACs are DAC7571-style; earlier values had been setting the DAC's
  power-down bits. Fixed: `threshold()`.
- Reading one capture 3 times gave identical data, so the junk was stored, not read wrong.
- The owner pointed out the pod worked under Windows without grounding unused inputs. The
  cause: the sample memory is also the pattern memory, with a per-sample output-enable byte.
  Writing it with outputs off before capturing made every capture exact (4096/4096).
- A slow-rate capture left armed blocks later ones; `force_trigger()` ends it.

## Evening: rates, trigger, depths, tools
- Rates: code 0x00 = 200 MS/s, then 1-2-5 steps (0x40 = 100 MS/s ... 0x46 = 100 S/s),
  checked against the Bus Pirate's 1 MHz SPI clock and by timing.
- Status: 0 pre-trigger filling, 1 waiting, 3 filling after trigger, 7 done. The earlier
  "stuck" captures were waiting for a trigger: it fires on a change into the pattern.
  `abort()` = power-off + init.
- Depths to 2M: the pattern-memory write must go in 0xFFFF-byte chunks. One unchunked 64K
  write wedged the pod (LED red + green), it dropped off USB, and the owner replugged it.
- `tools/capture.py` saves sigrok `.sr` / VCD; sigrok-cli decoded the Bus Pirate's SPI
  bytes from it. `tools/bus8051.py` rebuilds 8051 external-bus cycles.

## Late: limits found, modes outlined
- At 32 channels the memory holds 1M samples: the "2M" index returns the 1M twice (seen with
  changing data). The driver now stops at 1M. 2M and 400 MS/s are 16-channel modes.
- External-clock modes are rate indexes 33-36 (codes 0xC8-0xCB); the 16-channel modes use a
  separate config bit. Written up in protocol.md; not tried on the pod while the owner can't
  replug it.
- Tests: `tests/test_la_files.py` (file formats, helpers) and `tests/test_bus8051.py`.
