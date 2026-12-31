# Zoneseq64: a protocol emulator with 64 timed zones

Entry in progress for the Jane Street / Tiny Tapeout protocol emulator competition (IHP CMOS5L, 8x4 tiles).

- Design notes, instruction set and SPI map: [docs/info.md](docs/info.md)
- Tests: `pip install -r test/requirements.txt`, then `cd test && make`
- Full-chain simulation with emitters, optics and detectors: `cd sim && make`, see [sim/README.md](sim/README.md)

Status: all RTL tests pass. Layout has not been run. Cell area is 0.65 mm2 with 64-instruction programs (65% of the slot) or 0.48 mm2 with 32.
