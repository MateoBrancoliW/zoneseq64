"""Example programs. Timing assumes 60 MHz: 1 clock = 2 ticks = 16.67 ns."""
UART_TX = """            ; 8N1, pin0, P0 = ticks per bit - 6
        .wrap_target
        PULL
        SET 1 0
        LDPX
        DLYX +0
bit:    OUT 0
        LDPX
        DLYX
        JMP OBITS bit
        SET 1 1
        LDPX
        DLYX
        NOP
        .wrap
"""
UART_RX = """            ; 8N1 on IN0, P0 = ticks per bit - 6, P1 = half bit
        .wrap_target
        WAIT 1 IN0
        WAIT 0 IN0
        LDX 0
        ADDX
        DLYX              ; middle of the start bit
bit:    LDPX
        DLYX
        IN 0
        JMP IBITS bit
        PUSH
        .wrap
"""
SPI_M0 = """            ; pin0 SCK, pin1 MOSI, pin2 CSn, IN0 MISO. 7.5 MHz SCK. Invert the SCK pad for mode 2
start:  PULL
        SET 4 0 +6
bit:    OUT 1 MSB SIDE0=0 +6
        SET 1 1 +2
        IN 0 MSB          ; sampled as late as possible: MISO may arrive up to 45 ns after SCK falls
        JMP OBITS bit
        SET 1 0
        PUSHB
        JMP TXNE next
        SET 4 4 +10
        JMP start
next:   PULL
        JMP bit
"""
SPI_M1 = """            ; the same with data changing on the first edge. Invert the SCK pad for mode 3
start:  PULL
        SET 4 0 +6
bit:    OUT 1 MSB SIDE0=1 +6
        SET 1 0 +2
        IN 0 MSB
        JMP OBITS bit
        PUSHB
        JMP TXNE next
        SET 4 4 +10
        JMP start
next:   PULL
        JMP bit
"""
I2C_W = """            ; pin0 SDA, pin1 SCL, open-drain pads. Bytes from TX, ACK bits to RX
start:  PULL
        SET 1 0           ; START: SDA falls while SCL is high
        LDY 70
        DLYY
        SET 2 0
byte:   OUT 0 MSB +31
        DLYY
        SET 2 2
        DLYY +0
        SET 2 0
        JMP OBITS byte
        SET 1 1 +31       ; release SDA for the ACK
        DLYY
        SET 2 2
        DLYY
        IN 0 MSB
        PUSH
        SET 2 0
        JMP TXNE more
        SET 1 0           ; STOP
        DLYY
        SET 2 2
        DLYY
        SET 1 1
        DLYY
        JMP start
more:   PULL
        JMP byte
"""
I2C = """               ; read and write, repeated START, clock stretching. pin0 SDA, pin1 SCL (open-drain), IN0 SDA, IN1 SCL
        LDPY              ; P0 = half bit in ticks: 125 for 400 kHz, 575 for 100 kHz
        .wrap_target      ; two bytes in: data (0xFF to read), then how to end, see I2C_MORE below
        PULL +31          ; two bytes out: data, then the ACK in bit 7
        SET 1 0           ; START if SCL is high, otherwise nothing to see
        DLYY
        SET 2 0 +31
bit:    OUT 0 MSB
        DLYY
        SET 2 2
        WAIT 1 IN1        ; a slow device may hold SCL low
        DLYY
        IN 0 MSB
        SET 2 0 +31
        JMP OBITS bit
        PUSHB
        PULL
        OUT 0             ; ACK slot
        DLYY
        SET 2 2
        WAIT 1 IN1
        DLYY
        IN 0
        SET 2 0 +31
        PUSHB
        OUT 0
        DLYY
        OUT 1
        DLYY
        OUT 0
        DLYY
        .wrap
"""
# second byte: {.., SDA, SCL, SDA, ack level}. ack level 1 when writing and on the last byte of a read
I2C_MORE, I2C_ACK, I2C_RESTART, I2C_STOP = 0x01, 0x00, 0x0F, 0x0D
JTAG = """              ; pin0 TCK, pin1 TMS, pin2 TDI, IN0 TDO. 5.5 MHz. Each byte: four pairs {TDI,TMS}, lowest first
        .wrap_target      ; one byte of TDO comes back for every two bytes in
        PULL
bit:    OUT 1 SIDE0=0
        OUT 2 +6
        SET 1 1 +4
        IN 0
        JMP IBITS more
        PUSHB
more:   JMP OBITS bit
        .wrap
"""
SWD = """               ; pin0 SWDIO (open-drain pad with pull-up), pin1 SWCLK, IN0 SWDIO. Send 0xFF to read
        LDPY              ; P0 = half bit in ticks: 54 for 1 MHz
        .wrap_target
        PULL
bit:    OUT 0 SIDE1=0
        DLYY
        SET 2 2
        IN 0              ; still sees the level from before this rising edge
        DLYY
        JMP OBITS bit
        PUSHB
        .wrap
"""
MANCHESTER_10M = """   ; 10BASE-T line code: 12 ticks per bit, LSB first, no gap between bytes
        .wrap_target
        PULL
bit:    OUTN 0 +4
        OUT 0
        JMP OBITS same
        .wrap
same:   JMP bit
"""
# ---- pulsed ODNMR on three engines, started together by the SYNC pin ----
ODNMR_LASER = """     ; pin0 laser gate. P0 = dark time in ticks
        WAIT 1 SYNC
again:  SET 1 1
        LDY 200
        LDYH 2
        DLYY              ; 712 ticks = 5.9 us of light
        SET 1 0
        WAIT 1 FLAG 3     ; host has taken the last counts
        FLAG 0            ; dark period starts
        WAIT 1 FLAG 1     ; microwave engine is done
        JMP again
"""
ODNMR_MW = """         ; pin0 microwave gate. pi/2 - tau - pi/2, P0 = first tau, P1 = tau step
        LDPX
shot:   WAIT 1 FLAG 0
        SET 1 1 +4        ; 6 ticks = 50 ns
        SET 1 0
        DLYX
        SET 1 1 +4
        SET 1 0
        ADDX
        FLAG 2            ; open the photon gate
        FLAG 1            ; laser back on
        JMP shot
"""
ODNMR_COUNT = """      ; counts IN0 rising edges for a 300-tick window, sends 16 bits
        FLAG 3
shot:   WAIT 1 FLAG 2
        CSTART
        LDY 0x2C
        LDYH 1
        DLYY
        CSTOP
        CLO
        PUSHB
        CHI
        PUSHB
        FLAG 3
        JMP shot
"""
