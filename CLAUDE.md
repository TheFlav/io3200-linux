# io3200-linux: notes for AI assistants

Goal: a working Linux driver and capture tools for the Link Instruments IO-3200 logic
analyser. Read `README.md`, then **`docs/STATUS.md`** (state and next steps), then
`docs/protocol.md`. Update STATUS and add a devlog entry (`docs/devlog/`) after each session.

## Rules
- **Never commit Link's software** (installer, programs, DLLs, drivers, manual, images).
  Our own code and notes only; `vendor/` is git-ignored for local copies.
- The repo stands alone: no mentions of other projects or of what is being probed. State
  protocol facts only.
- Discuss new work before starting it. Commits end with the current model's
  `Co-Authored-By:` line.
- Hardware safety: the inputs take -2 V to +10 V. The pattern-generator outputs could fight
  whatever is wired to the pins, so don't enable pattern output (the `GOE` pin / PG modes)
  while a signal source is connected.
- Test with a Bus Pirate as a known source (`bp_bitbang.py`): it drives 3.3 V. The pin
  mapping used is in `docs/STATUS.md`.

## How to work on the protocol
1. Try things on the hardware with `io3200.py`, read-only first (registers 0x84, 0x8E).
2. Write what you learn into `docs/protocol.md` straight away.
