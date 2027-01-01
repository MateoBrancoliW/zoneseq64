#!/usr/bin/env python3
"""Every instruction in docs/info.md, one small program each, with the result that the page promises.
Writes isa_cases.vh for isa_tb.v.  The expected values are written by hand from the page, not taken from the Verilog."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
import asm
OP = dict(JMP=0, WAIT=1, OUT=2, OUTN=2, IN=3, SET=4, DIR=5, LDX=6, LDXH=6, LDY=6, LDYH=6)      # every other mnemonic is op 7
C, seen = [], set()
def case(title, prog, want=None, ticks=None, cfg="", stim="", after=""):
    """want: {register: value after HALT}; ticks: {instruction number: ticks until the next one starts}; stim: Verilog that runs beside the program"""
    C.append((title, [l.strip() for l in prog.strip().split("\n")], want or {}, ticks or {}, cfg, stim, after))
IN = lambda a, b: f"ui_in[3]={a}; ui_in[4]={b};"            # engine 0 sees ui[3] as IN0 and ui[4] as IN1
TX = lambda *b: " ".join(f"tx(8'h{v:02x});" for v in b)

# ---- timing: one clock (2 ticks) plus the delay, for every op ----
case("NOP, delays 0 1 2 31", "NOP\nNOP +1\nNOP +2\nNOP +31\nHALT", ticks={0:2,1:3,2:4,3:33})
case("every op takes 2 ticks + delay", "SET 1 1 +3\nDIR 1 1 +5\nOUT 0 +7\nIN 0 +9\nFLAG 1 +11\nICLR +13\nZCLR +15\nHALT", ticks={0:5,1:7,2:9,3:11,4:13,5:15,6:17})
case("LD takes 2 ticks", "LDX 1\nLDXH 1\nLDY 1\nLDYH 1\nHALT", ticks={0:2,1:2,2:2,3:2})
# ---- JMP: x and y mark which way it went ----
J = lambda c, pre="": f"{pre}JMP {c} T +3\nLDYH 0x11\nHALT\nT: LDYH 0x22\nHALT"
def jmp(c, pre, want, taken, cfg=""):
    n = pre.count("\n"); case(f"JMP {c or 'always'}: {'taken' if taken else 'not taken'}", J(c, pre), {**want, "y[15:8]": 0x22 if taken else 0x11}, {n:5}, cfg)
jmp("", "", {}, 1)
jmp("X--", "LDX 2\n", {"x":1}, 1); jmp("X--", "LDX 0\n", {"x":0}, 0)
case("JMP Y--: taken, then not", "LDY 1\nJMP Y-- A +3\nHALT\nA: JMP Y-- B +3\nLDX 0x11\nHALT\nB: LDX 0x22\nHALT", {"x":0x11,"y":0}, {1:5,3:5})
for v in (1,0): jmp("IN0", "", {}, v, IN(v, 1-v)); jmp("IN1", "", {}, v, IN(1-v, v))
jmp("OBITS", "PULL\n", {}, 1, TX(0x55)); jmp("OBITS", "", {}, 0)
jmp("IBITS", "IN 0\n", {}, 1); jmp("IBITS", "IN 0\n"*8, {}, 0)
jmp("TXNE", "", {}, 1, TX(0x55)); jmp("TXNE", "", {}, 0)
case("JMP X-- loop runs X+1 times", "LDX 5\nLDY 0\nL: ADDY\nJMP X-- L\nHALT", {"x":0,"y":6}, cfg="p1=1;")
case("JMP, longest delay 15", "JMP A +15\nA: HALT", ticks={0:17})
case("wrap back to the target", ".wrap_target\nADDX\n.wrap", {"x>":3}, cfg="p1=1; nohalt=1;")
# ---- WAIT ----
for pin, name in ((3,"IN0"),(4,"IN1"),(7,"SYNC")):
    for v in (1,0):
        case(f"WAIT {v} {name}", f"NOP +1\nWAIT {v} {name}\nLDX 7\nHALT", {"x":7,"phase":0}, cfg=f"ui_in[{pin}]={1-v};", stim=f"repeat(20) @(posedge clk); if (`E.pc!=1) fail(\"did not stall\"); #3 ui_in[{pin}]={v}; repeat(4) @(posedge clk); #1 if (`E.pc==1) fail(\"did not resume\");")
case("WAIT 1 FLAG clears the flag", "FLAG 3\nNOP\nWAIT 1 FLAG 3\nHALT", {"dut.flags":0})
case("WAIT 0 FLAG", "WAIT 0 FLAG 3\nFLAG 5\nNOP\nWAIT 0 FLAG 3\nHALT", {"dut.flags":0x20})
case("WAIT re-aligns to the clock", "NOP +1\nWAIT 0 FLAG 0\nHALT", {"phase":0}, {0:3,1:1})
# ---- OUT, IN.  pins are checked after each instruction ----
case("OUT, low bit first", "PULL\n"+"OUT 0\n"*8+"HALT", {"obits":0,"PINS":[0,0,1,1,0,0,1,0,1]}, cfg=TX(0b10100110)+" init=0;")
case("OUT MSB, high bit first", "PULL\n"+"OUT 2 MSB\n"*8+"HALT", {"obits":0,"PINS":[0,4,0,4,0,0,4,4,0]}, cfg=TX(0b10100110))
case("OUTN: inverse, no shift", "PULL\nOUTN 1\nOUT 1\nOUTN 1 MSB\nHALT", {"obits":7,"osr":0b01010011,"PINS":[0,2,0,2]}, cfg=TX(0b10100110))
case("OUT with SIDE", "PULL\nOUT 0 SIDE3=1\nOUT 0 SIDE3=0\nHALT", {"PINS":[0,8,1]}, cfg=TX(0b10100110))
case("IN, low bit first", "IN 0\nIN 1\nIN 0\nHALT", {"isr":0xA0,"ibits":3}, cfg=IN(1,0))
case("IN MSB, high bit first", "IN 0 MSB\nIN 1 MSB\nIN 0 MSB\nHALT", {"isr":0x05,"ibits":3}, cfg=IN(1,0))
case("IN with SIDE", "IN 0 SIDE2=1\nIN 0 SIDE2=0\nHALT", {"ibits":2,"PINS":[4,0]})
# ---- SET, DIR, LD ----
case("SET changes only masked pins", "SET 0b1111 0b1010\nSET 0b0011 0b0101\nHALT", {"PINS":[10,9]})
case("DIR changes only masked pins", "DIR 0b1111 0b0110\nDIR 0b0101 0b0001\nHALT", {"oe":0b0011})
case("LDX clears the high byte", "LDXH 0x12\nLDX 0x34\nHALT", {"x":0x34}); case("LDXH keeps the low byte", "LDX 0x34\nLDXH 0x12\nHALT", {"x":0x1234})
case("LDY clears the high byte", "LDYH 0x56\nLDY 0x78\nHALT", {"y":0x78}); case("LDYH keeps the low byte", "LDY 0x78\nLDYH 0x56\nHALT", {"y":0x5678})
# ---- FIFOs, parameters, delays, counter ----
case("PULL takes a byte", "PULL\nHALT", {"osr":0xC3,"obits":8}, cfg=TX(0xC3))
case("PULL waits for data", "PULL\nHALT", {"osr":0x3C}, stim="repeat(20) @(posedge clk); if (`E.pc!=0) fail(\"did not wait\"); tx(8'h3c);")
case("PUSH sends ISR, clears the count", "IN 0 MSB\nIN 0 MSB\nPUSH\nHALT", {"ibits":0,"RX":[3]}, cfg=IN(1,0))
case("PUSH to a full FIFO is lost", "IN 0 MSB\n"+"PUSH\n"*5+"HALT", {"RX":[1]*4,"dut.e[0].ovf":1}, cfg=IN(1,0))
case("PUSHB waits while full", "PUSHB\n"*5+"HALT", {"dut.e[0].ovf":0}, stim="repeat(20) @(posedge clk); if (`E.pc!=4) fail(\"did not wait\"); rxpop;")
case("DLYX waits X ticks", "LDX 77\nDLYX\nDLYX\nHALT", {"x":77}, {1:79,2:79}); case("DLYY waits Y ticks", "LDY 40\nDLYY\nHALT", {"y":40}, {1:42})
case("FLAG sets a flag", "FLAG 0\nFLAG 7\nNOP\nHALT", {"dut.flags":0x81})
case("LDPX, LDPY load P0", "LDPX\nLDPY\nHALT", {"x":0xBEEF,"y":0xBEEF}, cfg="p0=16'hBEEF;")
case("ADDX, ADDY add P1", "LDX 1\nLDY 2\nADDX\nADDY\nHALT", {"x":0x1235,"y":0x1236}, cfg="p1=16'h1234;")
case("HALT stops and reports", "HALT\nLDX 9", {"x":0,"pc":1,"dut.e[0].st_hlt":1})
case("LOOPBACK copies ISR to OSR", "IN 0\nLOOPBACK\nHALT", {"osr":0x80,"obits":8}, cfg=IN(1,0)); case("ICLR clears the bit count", "IN 0\nICLR\nHALT", {"ibits":0,"isr":0x80}, cfg=IN(1,0))
PULSE = lambda n: f"repeat(6) @(posedge clk); repeat({n}) begin ui_in[3]=1; repeat(2) @(posedge clk); ui_in[3]=0; repeat(2) @(posedge clk); end"
case("CSTART CSTOP CLO CHI count edges", "CSTART\nWAIT 1 SYNC\nCSTOP\nCLO\nPUSH\nCHI\nPUSH\nHALT", {"cnt":300,"RX":[300&255,300>>8]}, cfg=IN(0,0), stim=PULSE(300)+" repeat(6) @(posedge clk); ui_in[7]=1;")
case("CSTOP stops the count", "CSTART\nCSTOP\nWAIT 1 SYNC\nHALT", {"cnt":0}, cfg=IN(0,0), stim=PULSE(5)+" ui_in[7]=1;")
# ---- photon and zone operations ----
HIT = lambda n: f"repeat({n}) begin #40 ui_in[5]=1; #5 ui_in[5]=0; end"
case("GATE1, GATE0, LDXC count photons", "GATE1\nWAIT 1 SYNC\nGATE0\nNOP +31\nLDXC\nHALT", {"x":7,"dut.ph.cnt[0]":7}, stim="repeat(5) @(posedge clk); "+HIT(7)+" repeat(8) @(posedge clk); ui_in[7]=1;")
case("photons outside the gate do not count", "GATE0\nWAIT 1 SYNC\nLDXC\nHALT", {"x":0}, stim="repeat(5) @(posedge clk); "+HIT(4)+" repeat(8) @(posedge clk); ui_in[7]=1;")
case("GATE1 fixes the zone", "ZCLR\nZINC\nGATE1\nZINC\nWAIT 1 SYNC\nGATE0\nHALT", {"dut.ph.cnt[1]":3,"dut.ph.z":2}, stim="repeat(8) @(posedge clk); "+HIT(3)+" repeat(8) @(posedge clk); ui_in[7]=1;")
case("LDXOVER: amount above Y", "GATE1\nWAIT 1 SYNC\nLDY 4\nLDXOVER\nHALT", {"x":5}, stim="repeat(5) @(posedge clk); "+HIT(9)+" repeat(8) @(posedge clk); ui_in[7]=1;")
case("LDXOVER: zero when below Y", "GATE1\nWAIT 1 SYNC\nLDY 40\nLDXOVER\nHALT", {"x":0}, stim="repeat(5) @(posedge clk); "+HIT(9)+" repeat(8) @(posedge clk); ui_in[7]=1;")
case("ZINC: next zone", "ZINC\nZINC\nZINC\nNOP\nHALT", {"dut.ph.z":3}); case("ZCLR: zone 0", "ZINC\nZCLR\nNOP\nHALT", {"dut.ph.z":0}); case("ZSET: zone = X", "LDX 42\nZSET\nNOP\nHALT", {"dut.ph.z":42})
case("TRIMX adds a signed trim", "LDX 5\nZSET\nLDX 100\nTRIMX\nLDX 6\nZSET\nLDY 0\nTRIMX\nHALT", {"x":26}, cfg="dut.ph.tm[5]=-8'd30; dut.ph.tm[6]=8'd20;")
case("TRIMX, negative trim", "LDX 5\nZSET\nLDX 100\nTRIMX\nHALT", {"x":70}, cfg="dut.ph.tm[5]=-8'd30;")
SEL = "watch_sel; "
case("ZSEL sends only the current zone", "LDX 37\nZSET\nNOP\nZSEL\nHALT", {"SEL":1<<37}, stim=SEL)
PAT = [0x0123456789ABCDEF, 0xFEDCBA9876543210, 0xA5A55A5A0FF0C33C, 0x8000000000000001]
SETP = " ".join(f"dut.ph.pat[{8*p+b}]=8'h{PAT[p]>>8*b&255:02x};" for p in range(4) for b in range(8))
for p in range(4): case(f"ZPAT {p} sends stored pattern {p}", f"ZPAT {p}\nHALT", {"SEL":PAT[p]}, cfg=SETP, stim=SEL)

def emit():
    out, n, bad = [], 0, 0
    for k, (title, prog, want, ticks, cfg, stim, after) in enumerate(C):
        code, (wt, wb) = asm.assemble("\n".join(prog)); txt = [l.split(":")[-1].strip() for l in prog if not l.startswith(".")]
        for w, t in zip(code, txt):                         # op and delay fields against the page
            m = t.split()[0]; seen.add(m + (" "+t.split()[1] if m in ("JMP",) and len(t.split()) > 2 and not t.split()[1].startswith("+") and t.split()[2][0] != "+" else "")); d = int(t.split("+")[1]) if "+" in t else None
            assert w >> 13 == OP.get(m, 7), t
            if m[:2] != "LD" or m in ("LDPX","LDPY","LDXC","LDXOVER"): assert (w >> 8 & 31) == (d or 0), t
        o = [f'  start_case({k}, "{title}");', "    "+cfg] if cfg else [f'  start_case({k}, "{title}");']
        o += [f"    put({i}, 16'h{w:04x}, \"{t}\");" for i, (w, t) in enumerate(zip(code, txt))]; o.append(f"    wt={wt}; wb={wb}; launch;")
        o.append("    fork begin "+stim+" end wait_end; join"); n += len(ticks)
        for i, t in ticks.items(): o.append(f'    chk("ticks of {txt[i]}", t_at[{i}]>=0 ? t_next[{i}]-t_at[{i}] : -1, {t});')
        for r, v in want.items():
            if r == "PINS": o += [f'    chk("pins after {txt[i+len(txt)-1-len(v)]}", pin_after[{i+len(txt)-1-len(v)}], {p});' for i, p in enumerate(v)]
            elif r == "RX": o += [f'    chk("RX byte {i}", dut.e[0].rf[{i}], {p});' for i, p in enumerate(v)] + [f'    chk("RX bytes", dut.e[0].rw_, {len(v)});']
            elif r == "SEL": o += [f"    chk64(\"64 selects\", sel_got, 64'h{v:016x});", '    chk("select clocks", sel_n, 16);']
            elif r == "x>": o.append(f'    chk("X kept counting", `E.x>{v}, 1);')
            elif r == "dut.e[0].st_hlt": o.append('    chk("halted bit", dut.st[0][4], 1);')
            else: o.append(f'    chk("{r}", {r if r.startswith("dut") else "`E."+r}, {v});')
        o.append("  end_case;"); out.append("\n".join(o))
    open("isa_cases.vh", "w").write("\n".join(out)+"\n")
    every = {m for m in asm.MISC} | {"JMP "+c for c in asm.CONDS if c} | {"JMP","WAIT","OUT","OUTN","IN","SET","DIR","LDX","LDXH","LDY","LDYH"}
    print(len(C), "programs;", len(every & seen), "of", len(every), "assembler forms used; missing:", sorted(every-seen) or "none")
emit()
