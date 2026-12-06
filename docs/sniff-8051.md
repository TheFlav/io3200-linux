# Watching an 8051-family CPU's bus with the IO-3200

For any 40-pin DIP 8051 / 8052 / AT89 in a socket. The map `maps/sniff8051.json` matches
this wiring; `tools/bus8051.py` decodes the result.

## Wiring (pod channel → CPU DIP-40 pin)
| Channels | Signal | DIP pins |
|---|---|---|
| 0–7 | P0.0–P0.7 = AD0–AD7 (multiplexed address low / data) | 39, 38, 37, 36, 35, 34, 33, 32 |
| 8–15 | P2.0–P2.7 = A8–A15 | 21, 22, 23, 24, 25, 26, 27, 28 |
| 16–23 | P1.0–P1.7 | 1, 2, 3, 4, 5, 6, 7, 8 |
| 24 | ALE | 30 |
| 25 | /PSEN | 29 |
| 26 | /RD (P3.7) | 17 |
| 27 | /WR (P3.6) | 16 |
| 28 | RXD (P3.0) | 10 |
| 29 | TXD (P3.1) | 11 |
| 30 | /INT0 (P3.2) | 12 |
| 31 | RST | 9 |
| GND | ground | 20 |

Not wired: INT1 (13), T0 (14), T1 (15), XTAL (18, 19), /EA (31), VCC (40). Channels go in
blocks of 8 on the pod (0–7, 8–15, 16–23, 24–31), so each port is one block. Connect at
least one pod ground to pin 20. A DIP-40 test clip on the CPU is easiest.

Inputs take -2 to +10 V, so 5 V logic is fine. Threshold 1600 (default) suits 5 V TTL/CMOS.

## Capturing
Rate: the bus cycle of a 12-clock 8051 at 11.0592 MHz is about 1 µs, with /RD and /WR
pulses of about 0.5 µs: **20 MS/s** is a safe choice. 1M samples (the 32-channel maximum) then holds about 52 ms.
For longer stretches, trigger on the moment of interest (e.g. /WR low) and repeat.

```sh
python3 tools/capture.py -r 20M -d 1M -n maps/sniff8051.json -o bus.sr
python3 tools/capture.py -r 20M -d 1M -n maps/sniff8051.json -t WR=0 --pos 10% -o write.sr
python3 tools/bus8051.py bus.sr --no-fetch --ports --extra RST,INT0 > bus.txt
# longer events: repeated captures, one joined log (gaps of about 0.5 s at 1M, less at 256K)
python3 tools/capture_loop.py -r 20M -d 1M -n maps/sniff8051.json -t WR=0 --count 20 --bus --no-fetch -o spin
```
`bus.txt` has one line per event: time (µs), RD / WR / FETCH / P1 / channel name, address,
data. `--addr 0000,6000-60FF` keeps only some addresses. The `.sr` file opens in PulseView
too (its UART decoder works on RXD/TXD).

A CPU with internal program memory (/EA high, like the AT89C51ED2) does no /PSEN fetches
for its own code: the bus only shows MOVX accesses to external I/O and RAM.
