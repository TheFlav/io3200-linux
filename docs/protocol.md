# IO-3200 USB protocol

Everything known so far. What works on real hardware: [STATUS.md](STATUS.md). The driver `io3200.py` follows this file.

## Voltages (Link's product page, logana32.html)
- Inputs: max -2 V to +10 V, so 3.3 V and 5 V logic are both safe to probe.
- Threshold: adjustable 0.00 V to 2.94 V. About 1.4 V reads both 3.3 V and 5 V (TTL) logic.
- Pattern generator outputs: high 1.20 V to 3.25 V (adjustable), 100 ohm. Fine for TTL-level
  inputs (needs about 2.0 V), not enough for 5 V CMOS (74HC needs about 3.5 V).
- 200 MSa/s, 200 MHz bandwidth, external clock and trigger in, trigger out.

## USB
- Vendor ID `0x3195` (Link Instruments). Product IDs: `0x0025` IO-3208A, `0x0026` IO-3232A,
  `0x0027` IO-3232B, plus `0x0425`–`0x0827` variants (same last byte, first byte 4–8:
  probably hardware revisions).
- Under Windows the device uses Microsoft's generic still-image driver, so it needs only
  plain control and bulk transfers: libusb can do the same.
- Register write: vendor OUT control request (bmRequestType 0x40), **bRequest 0x04 if
  length > 1, else 0x0C**, wValue = register, wIndex = index.
- Register read: the same as an IN request (0xC0).
- Data: bulk IN 0x81 / bulk OUT 0x02.

## Registers seen so far (wValue)
| Reg | Dir | Len | Use (so far) |
|---|---|---|---|
| 0x82 | write | 8 | before a bulk transfer: bytes 0–1 = direction (0 read, 1 write), byte 2 = flag (0), bytes 4–7 = length |
| 0x83 | write | n | command stream of (opcode, data) byte pairs, see below |
| 0x85, 0x89, 0x8B | write | 1 | single-byte controls (0x8B = 0x10 after a pipe reset) |
| 0x8C | write | 1 | byte, with wIndex = a sub-address |
| 0x84 | read | 1 | status byte |
| 0x8E | read | 1 | status; bit 3 tested (trigger?) |

Command stream on 0x83 (pairs):
- `E0`–`E9 xx`: look like writes to the capture logic's registers (E0/E1/E2/E3 most used).
- `C0 xx`: **I2C, bit-banged**: bit 1 = SCL, bit 0 = SDA. `C0 03, C0 02, C0 00` = START;
  each byte = 8 × (`C0 d`, `C0 d|2`, `C0 d`) MSB first, then an ACK clock (`C0 00, C0 02,
  C0 00`); `C0 02, C0 02, C0 03` = STOP. One USB write per byte. See
  `IO3200.i2c_write()`.
- I2C devices at 0x9A and 0x98 (7-bit 0x4D, 0x4C): DACs that behave like TI's DAC7571
  family: two bytes, `0 0 PD1 PD0 D11 D10 D9 D8`, then `D7..D0`. PD = 0 is normal; the other
  three PD values power the output down (that is what the earlier "periodic" sweeps were
  hitting). **0x9A = input threshold.** 0x98: set to D = 0xFF0 at start-up and power-off;
  probably the pattern-generator output level.
- Threshold on the owner's IO-3232B with 3.3 V Bus Pirate signals: lows read clean from
  D = 768 up, highs start failing above about D = 3300. **Default D = 1600.** Volts per step
  not measured.

Bulk reads come in chunks of up to 16 MB; writes in chunks of up to 0xFFFF bytes. Capture
depth choices: 4K, 64K, 256K, 512K, 1M samples at 32 channels (the 2M index returns the
1M twice; per Link's manual 2M, like 400 MS/s, is a 16-channel mode); samples come back as 4 bytes (32
channels) per sample.

## Start-up
Read 0x8E; write 0x8C index 0x0F = 1; 0x8C index 0x10 = 4; 0x83 = C2; read 0x84 (bits 4–6 =
hardware version); threshold 0x98 = 0x0FF; 0x89 = 0x70; 0x8B = 0x10; wait 200 ms; 0x83 = C1;
0x85 = 0F, 8F, 8B, 8F, 0F. The LED: 0x8B = 0x20 (on?) / 0x10.

## Capture (32-channel mode)
One write to 0x83 of 21 pairs:
`E2 E0`, `E1 20`, `E8 t3`, `E8 t2`, `E8 t1`, `E8 t0` (trigger value), `E4` × 3 = count
(24-bit, high byte first), `E2 cfg` (depth index << 5), `E3 c|9`, `E3 c|1`, `E3 c|5`,
`E3 c|1`, `E4 m3`…`E4 m0` (second trigger word, probably the mask), `E0 09`, `E1 rate`,
`E3 c'|2`.
- count = ((pos | depth_mask) >> 1) + 2 (+1 for rate index < 8), pos = trigger position in
  samples; depth_mask = 0xFFF000 for 4K … 0xE00000 for 2M.
- c = edge flag (0x00 or 0x80) | 0x20 when pos >= 0; c' = the same without 0x20, | 0x10
  when pos < 0.
- rate codes by index: 0–7 → 0x00; 8… → 40 80 C0 41 81 C1 42 82 C2 43 83 C3 44 84 C4 45 85
  C5 46 86 C6 47 87 C7 D7 C8 C9 CA CB. **Measured:** code 0x00 = 200 MS/s; otherwise the
  sample period = {0x4_: 1, 0x8_: 2, 0xC_: 5} × 10^(low nibble) × 10 ns, so 0x40 = 100 MS/s,
  0x80 = 50 MS/s, 0xC0 = 20 MS/s, 0x41 = 10 MS/s … 0x44 = 10 kS/s … 0x46 = 100 S/s.
  Index 0–13 checked against a 1 MHz clock, 14–26 by timing; 0xD7 and 0xC8–0xCB unknown.
  `IO3200.RATES` holds the table.

## Pattern memory — must be written before capturing
The sample memory doubles as the pattern-generator memory, 5 bytes per sample: an
output-enable byte (one bit per pod, ANDed with the mask of pods in pattern mode), then the
32 data bits. **If it is not written, the pod drives its own pins with whatever is in it**
(old captures), which showed up as junk that grows with the number of 1s. Write it
before captures with outputs off. Sequence: 0x83 ← `E2 E0 E0 1A E3 08 E1 30
E2 (depth<<5) E0 12 E8` (13 bytes, exactly), 0x82 ← (1, 0, 0, 0, length), bulk OUT 0x02 with
5 × depth bytes **in chunks of at most 0xFFFF bytes, each announced on 0x82 first** (one
big write timed out at 64K and the pod later dropped off USB), then `E0 18 E1 20 E2 E0`. `IO3200.arm()` does this once per depth.

## Pattern generator (untested)
- **Data** (mode 0): 5 bytes per sample = `enable[i] & pod_mask`, then the pods' bytes in
  the order pod 3, pod 2, pod 1, pod 0 (most likely ch24-31 first, ch0-7 last). `pod_mask` =
  the pods set to output. The bit order of the enable byte isn't confirmed; bit k = pod k
  is the guess. The **enable is per sample**, so a pod can be switched to high impedance
  sample by sample: on a pod with one channel in use, `enable 1 + data 0` / `enable 0` acts
  like an open-drain output. A non-zero mode packs the data differently, with XOR between
  neighbouring bytes, probably for the 16-channel mode.
- **Start** (12 bytes to 0x83 instead of the 42-byte capture arm): `E2 E0, E2 b, E0 m, E1 rate, E3 08`, where b = depth<<5 (+0x10 for mode 1) and
  m = `09` for mode 1 or `88` for mode 2, +0x20 in the 16-channel mode. The two modes are
  probably **single (with trigger)** = 1 and **continuous** = 2. The rate is limited to
  100 MHz in pattern mode.
- **Stop**: `E0 1C E1 20 E2 E0` (`E0 3C` in the 16-channel mode).
- **Output level:** probably DAC 0x98, next to the threshold DAC. The code-to-voltage
  mapping is unknown (outputs 1.2-3.25 V).
- **Already seen working by accident:** before `write_sram()` existed, old data in this
  memory came out on the pins during normal captures, so enable bits are enough for the pod
  to drive its pins.
- Driver: `IO3200.pattern_load()`, `pattern_start()`, `pattern_stop()`. **Not run yet.** Try
  them with the owner at hand (in case of a replug), on a pod with nothing else connected.

## Trigger
Two words of 32 bits (bit k = channel k): word 1 (value) sent with `E8`, word 2 (mask) with
`E4`, byte 3 first. Built from a text pattern, one character per channel: `X` →
mask bit 1, `1` → value bit 1, `0` → neither (a global polarity flag can swap 1 and 0).
On the hardware the trigger seems to fire on a *change into* the pattern: all-X never
fires, and with static inputs nothing fires; all zeros (every channel "0") fired at once in
tests. Not settled yet; use `force_trigger()` (`E3 80 E3 00` × 2) to end a wait.

## Status
Write `E0 09`, read 0x84, low nibble: **0** = filling the pre-trigger part, **1** = waiting
for the trigger, **3** = triggered, filling the rest, **7** = done. A capture waiting for a
trigger blocks new ones; `init()` alone doesn't clear it, power-off (DAC 0x98 = 0xFF0, 0x89 = 0x70, 0x8B = 0x20) followed by `init()` does (`IO3200.abort()`).

## Read-out
Write `E0 1C`, `E1 30`, `E3 08`, `E2 cfg`, `E0 14`; then register 0x82 (read, n × 4 bytes);
then bulk IN 0x81, n × 4 bytes. Sample = 4 bytes little-endian, bit k = channel k. (After a pattern-generator run a
20- or 24-byte header may come first: not understood yet.)

## Clock source and memory modes (untested)
- **Memory modes:** depth index 0–4 at 32 channels, or the same indexes in a 16-channel
  mode. Link's manual lists the IO-3232B's memory modes as 32 ch 4K/64K/256K/512K/1M and 16 ch
  8K/128K/512K/1M/2M, and 400 MS/s only at 16 channels. In 16-channel mode the rate code
  gets 0x10 ORed in for rate index >= 7, the pattern memory is packed differently, and the
  read-out header is 20 bytes instead of 24. **Not implemented**: a wrong bulk length
  can wedge the pod (red + green LED) until it is replugged.
- **Clock:** internal = rate index 6–32 (6 = 400 MS/s at 16 ch, 7 = 200 MS/s). External
  clock = rate index 33–36, codes 0xC8–0xCB. The manual's IO-3232B clock modes, in order: Ext clock[0] rising, [0] falling,
  [0] rising & [1] falling, [0] falling & [1] rising. Mapping assumed in that order
  (`IO3200.EXT_CLOCK`). Code 0xD7 (index 32) is then the slowest internal rate, probably
  1 S/s (the manual's "1 Sa (1 s)").
- Ext clk0 and Ext clk1 are on connector 4 (white wires); Ext clk1 can instead be a trigger
  output ("Trigger out enabled"). An external-clock capture only finishes after as many
  clock edges as the depth.

### For watching an 8051
Sample on /WR rising (Ext clk0 = /WR, clk0 rising): each sample = one write, with P2 = high
address and P0 = data (the low address byte is gone by then; often P2 alone is enough to tell
the I/O devices apart). A second capture on /RD rising gives the reads. 1M
writes would cover minutes of machine time.
