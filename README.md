# Zoneseq64: a protocol emulator with 64 timed zones

Entry in progress for the Jane Street / Tiny Tapeout protocol emulator competition (IHP CMOS5L, 8x4 tiles).

- Design notes, instruction set and SPI map: [docs/info.md](docs/info.md)
- Tests: `pip install -r test/requirements.txt`, then `cd test && make`
- Full-chain simulation with emitters, optics and detectors: `cd sim && make`, see [sim/README.md](sim/README.md)

Status: all RTL tests pass, and the same tests pass on the synthesised gates. This branch (32-instruction programs) goes through layout with 1.55 ns of setup spare in the slowest corner at 60 MHz, 0.08 ns of hold spare in the fastest, and no DRC, LVS or antenna errors. Tiny Tapeout's precheck and the gate-level test on the routed netlist have not passed yet.
