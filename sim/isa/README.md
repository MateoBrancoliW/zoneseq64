# Instruction check

`./run_isa.sh` runs every instruction on the whole chip in Icarus Verilog and compares the result with [docs/info.md](../../docs/info.md). Then it opens GTKWave with the test name and the running instruction shown as text. It needs `sudo apt install iverilog gtkwave`.

- 75 small programs, 300 checks. All 46 forms that the assembler knows are used: every op, every `JMP` condition, every photon and zone operation.
- Checked: registers, pins after each step, FIFOs, flags, time in half-clock ticks, pad edges two clocks after the instruction starts, and a full program load over SPI for all four engines.
- The expected values in `cases.py` are written by hand from the page, not taken from the Verilog.
- Programs are placed straight into program memory so that the waves stay short. Only the SPI test loads them as a host would.
- Only engine 1 runs the programs. All four engines are copies of the same module.
