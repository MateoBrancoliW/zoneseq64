# Zoneseq64: a protocol emulator with 64 timed zones

Entry in progress for the Jane Street / Tiny Tapeout protocol emulator competition (IHP CMOS5L, 8x4 tiles).

- Design notes, instruction set and SPI map: [docs/info.md](docs/info.md)
- Check every instruction in Icarus Verilog and GTKWave: [sim/isa](sim/isa/README.md)
- Tests: `pip install -r test/requirements.txt`, then `cd test && make`
- Full-chain simulation with emitters, optics and detectors: `cd sim && make`, see [sim/README.md](sim/README.md)

Shown working: UART, SPI modes 0 to 3, I2C read and write with clock stretching, JTAG, SWD, 10 Mbit/s Manchester output and pulsed ODNMR, all as programs on the same chip. Four run at once.

Status: all 15 tests pass on the RTL. The ten older ones also pass on the routed gates (zero-delay); the five protocol tests run there next. This branch (32-instruction programs) passes Tiny Tapeout's layout and precheck, with 1.55 ns of setup spare in the slowest corner at 60 MHz, 0.08 ns of hold spare in the fastest, and no DRC, LVS or antenna errors.
