## How it works

Four identical pin engines run small programs (32 instructions of 16 bits each; set `AW = 6` in `project.v` for 64). A host loads them over SPI. Any engine pin can drive any of 15 output pads, with optional inversion or open-drain, and any engine can read any input pad.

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

`cd test && make`. Example programs are in `tools/programs.py`. None of them needs special hardware on the chip, only a different program.

| Protocol | Program | Tested against |
|---|---|---|
| UART | `UART_TX`, `UART_RX` | Loopback at 921,600 baud |
| SPI modes 0 to 3, 7.5 MHz | `SPI_M0`, `SPI_M1`. Invert the clock pad for modes 2 and 3 | A device that answers 1 ns and 45 ns after the clock edge |
| I2C controller, 100 and 400 kHz | `I2C`: read, write, repeated START, clock stretching | A 256-byte memory that checks seven bus timing limits |
| JTAG, 5.5 MHz | `JTAG` | A full TAP state machine: IDCODE, instruction load, BYPASS |
| SWD, 1 MHz | `SWD` | A debug port: switch from JTAG, DPIDR, register write and read back |
| Manchester at 10 Mbit/s, send only | `MANCHESTER_10M` | Edge times and bit values |
| Pulsed ODNMR | `ODNMR_LASER`, `ODNMR_MW`, `ODNMR_COUNT` | Three engines, gap growing by one tick per shot |

`four_protocols_at_once` runs UART, SPI, I2C and JTAG together, one per engine.

### Host bytes for I2C, JTAG and SWD

- **I2C:** send two bytes per bus byte. First the data (0xFF to read), then what follows: `I2C_MORE` (0x01) after a write, `I2C_ACK` (0x00) to keep reading, `I2C_RESTART` (0x0F) or `I2C_STOP` (0x0D). Two bytes come back: the data, then the ACK level in bit 7.
- **JTAG:** each byte holds four clocks as `{TDI,TMS}` pairs, lowest pair first. One byte of TDO comes back for every two sent.
- **SWD:** bits go out lowest first. Send ones while the target is talking. The data pad is open-drain, so the two sides can never fight.

## External hardware

I2C and SWD need pull-up resistors on their open-drain pins. Manchester output needs a transceiver to reach real 10BASE-T. The ODNMR demo needs a laser driver, a microwave switch and a photon counter.

## Known limits

- General inputs go through a two-stage synchroniser, so their pulses must be longer than one clock (16.7 ns). `ui[5]` and `ui[6]` also have the short-pulse photon path.
- `ui[5]` and `ui[6]` clock flip-flops directly. Layout needs timing constraints that treat them as asynchronous clocks.
- Two photons on one detector within about half a clock count as one or none.
- Two instructions have small fixed overheads. In the Ramsey example the dark gap is tau + 4 ticks.

## AI use

The first version of the RTL, assembler, tests and this page was written by Claude from Mateo Brancoli's concept. Update this section as the design changes.
