## How it works

Four identical pin engines run small programs (64 instructions of 16 bits each; set `AW = 5` in `project.v` for 32). A host loads them over SPI. Any engine pin can drive any of 15 output pads, with optional inversion or open-drain, and any engine can read any input pad.

Every instruction takes one clock plus 0 to 31 half-clock **ticks** of delay. One tick is 8.33 ns at 60 MHz. A phase bit carries the odd tick, so delays add up exactly and output edges can fall on either clock edge. The output stage changes one flip-flop per edge, so it does not glitch by construction. Every output, including pin directions, appears two clocks after its instruction starts.

### Instructions

`[15:13] op | [12:8] delay ticks | [7:0] operand` (LD uses the delay field to pick its register.)

| Op | Assembler | Effect |
|---|---|---|
| 0 | `JMP [X-- / Y-- / IN0 / IN1 / OBITS / IBITS / TXNE] label` | Conditional jump, same time taken or not. Delay is 0 to 15 ticks |
| 1 | `WAIT 0/1 IN0 / IN1 / SYNC / FLAG n` | Stall, then re-align to the clock. Waiting for a set flag clears it |
| 2 | `OUT pin [MSB] [SIDEp=v]`, `OUTN` | Shift a bit out. `OUTN` drives the inverse and does not shift |
| 3 | `IN 0/1 [MSB] [SIDEp=v]` | Shift a bit in |
| 4, 5 | `SET mask value`, `DIR mask value` | Pin levels, pin directions |
| 6 | `LDX LDXH LDY LDYH n` | Load counters. The low-byte forms clear the high byte |
| 7 | `PULL PUSH PUSHB DLYX DLYY FLAG LDPX LDPY ADDX ADDY HALT CSTART CSTOP CLO CHI LOOPBACK ICLR NOP`, and the photon and zone operations below | FIFOs, long delays in ticks, flags, host parameters, 16-bit edge counter |

### Photon and zone operations

| Assembler | Effect |
|---|---|
| `GATE1`, `GATE0` | Open or close photon counting. Opening fixes which zone the counts go to |
| `ZINC`, `ZCLR`, `ZSET` | Next zone, zone 0, zone = X |
| `ZSEL`, `ZPAT p` | Send 64 zone selects in the background: only the current zone, or stored pattern p (0 to 3) |
| `TRIMX` | Add this zone's stored signed trim, in ticks, to X |
| `LDXC`, `LDXOVER` | X = photons in the last window, or the amount above Y (for branching) |

A load takes 0.8 us on four data lines and one clock. The board latches it from any engine pin, so all 64 selects swap on one 8.33 ns edge. Photon inputs `ui[5]` and `ui[6]` catch pulses shorter than a clock and tag them to one tick. The capture scheme comes from the earlier `zone-pulse-asic` design.

### SPI map (mode 0, MSB first, SCK at most about 7 MHz)

Byte 0 is `{write, space[2:0], 00, engine[1:0]}`, byte 1 is the address, then data with auto-increment.

| Space | Contents |
|---|---|
| 0 | Program memory, two bytes per instruction, low byte first (write only) |
| 1 | Write: TX FIFO. Read: RX FIFO |
| 2 | Write: P0 (0,1), P1 (2,3), input select (4), idle pin level and direction (5), wrap top (6), wrap bottom (7). Read: status `{ovf, halted, rx_full, rx_ready, tx_full, tx_ready}` |
| 3 | Pad map (0 to 15) `{zone line, invert, open_drain, enable, engine[1:0], pin[1:0]}`, run mask (16), clear counts and tags (17) |
| 4 | Read: 64 zone totals, 16 bits each, low byte first |
| 5 | Read: next tag from detector A (0 to 2) or B (4 to 6) as `{valid, 0, zone[5:0]}, tick[10:8], tick[7:0]`. Address 8: `{loading, lost B, lost A}` |
| 6 | Write: four 64-bit zone patterns, 8 bytes each |
| 7 | Write: 64 signed zone trims |

## How to test

`cd test && make`. Example programs are in `tools/programs.py`: UART, SPI master, I2C write, 10 Mbit/s Manchester, and a three-engine pulsed ODNMR sequence.

## External hardware

None for the digital protocols. Manchester output needs a transceiver to reach real 10BASE-T. The ODNMR demo needs a laser driver, a microwave switch and a photon counter.

## Known limits

- General inputs go through a two-stage synchroniser, so their pulses must be longer than one clock (16.7 ns). `ui[5]` and `ui[6]` also have the short-pulse photon path.
- `ui[5]` and `ui[6]` clock flip-flops directly. Layout needs timing constraints that treat them as asynchronous clocks.
- Two photons on one detector within about half a clock count as one or none.
- Two instructions have small fixed overheads. In the Ramsey example the dark gap is tau + 4 ticks.

## AI use

The first version of the RTL, assembler, tests and this page was written by Claude from Mateo Brancoli's concept. Update this section as the design changes.
