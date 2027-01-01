"""Protocols that need nothing but a program: SPI modes 0-3, full I2C, JTAG, SWD, and four at once.
Each device below is written from the protocol, not from our programs."""
import random, cocotb
from cocotb.triggers import Timer, Edge, First, FallingEdge, RisingEdge
from test_chip import Chip, now
import programs as P

async def talk(c, e, tx, nrx):
    """Feed tx and collect nrx bytes through the 4-deep FIFOs."""
    tx=list(tx); rx=[]
    for _ in range(4000):
        if not tx and len(rx)>=nrx: return rx
        st=(await c.rd(2,e,0))[0]
        if tx and not st&2: await c.wr(1,e,0,tx.pop(0))
        if st&4: rx.append((await c.rd(1,e,0))[0])
    raise AssertionError(f'stuck: {len(tx)} left to send, {len(rx)} of {nrx} received')
def stop(t): t.cancel() if hasattr(t,'cancel') else t.kill()
def out(dut,bit): return int(dut.uo_out.value)>>bit&1
async def late(c,pin,v,ns):
    await Timer(ns,'ns'); c.pin(pin,v)

class SpiDevice:
    """Full-duplex device for any mode. Answers each byte with the byte before it, inverted. tv: output delay in ns"""
    def __init__(s,c,mode,sck,mosi,cs,miso,tv): s.c,s.m,s.p,s.tv=c,mode,(sck,mosi,cs,miso),tv; s.got=[]
    async def go(s):
        d=s.c.d; sck,mosi,cs,miso=s.p; cpol,cpha=s.m>>1,s.m&1; prev=0xFF; ok,oc=out(d,sck),out(d,cs)
        while True:
            await Edge(d.uo_out); k,cc=out(d,sck),out(d,cs)
            if oc and not cc:
                assert k==cpol,'SCK not at its idle level when CS falls'
                n=sh=0; q=prev^0xFF
                if not cpha: cocotb.start_soon(late(s.c,miso,q>>7,s.tv))
            elif not cc and k!=ok:
                if (k!=cpol)!=bool(cpha):                            # sampling edge
                    sh=(sh<<1|out(d,mosi))&255; n+=1
                    if n==8: s.got.append(sh); prev=sh; n=0; q=prev^0xFF
                else:                                                # shifting edge
                    if cpha: b=7-n
                    else: b=7-n if n else 7
                    cocotb.start_soon(late(s.c,miso,q>>b&1,s.tv))
            ok,oc=k,cc

async def spi_start(c,e,mode,pads,miso):
    await c.load(e,P.SPI_M1 if mode&1 else P.SPI_M0,insel=miso,init=0xF4)
    for pad,pin in zip(pads,(0,1,2)): await c.pad(pad,e,pin,inv=(mode>>1 if pin==0 else 0))

@cocotb.test()
async def spi_all_modes(dut):
    """Modes 0-3, with a device that answers 1 ns and 45 ns after the clock edge."""
    c=Chip(dut); await c.reset(); rng=random.Random(11)
    for mode in range(4):
        for tv in (1,45):
            await c.run(0); await spi_start(c,0,mode,(1,2,3),3); await Timer(300,'ns')
            dev=SpiDevice(c,mode,1,2,3,3,tv); t=cocotb.start_soon(dev.go()); await c.run(1)
            data=[rng.randrange(256) for _ in range(6)]; rx=await talk(c,0,data,6)
            assert dev.got==data,(mode,tv,dev.got,data)
            assert rx==[(b^0xFF) for b in [0xFF]+data[:-1]],(mode,tv,rx,data)
            stop(t)
        dut._log.info(f'SPI mode {mode}: 12 bytes each way')

class I2cDevice:
    """256-byte memory at address 0x50. Checks bus timing and can stretch the clock."""
    def __init__(s,d,stretch=0): s.d=d; s.mem=[(i*7+3)&255 for i in range(256)]; s.sda=1; s.scl=1; s.st=stretch; s.ev=[]; s.t={k:[] for k in('low','high','hd_sta','su_sta','su_sto','buf','su_dat')}
    def drive(s):
        oe=int(s.d.uio_oe.value); assert int(s.d.uio_out.value)&3==0,'an open-drain pin was driven high'
        s.d.uio_in.value=0xFC|((~oe&1)&s.sda)|((~oe>>1&1)&s.scl)<<1
    async def bus(s):
        while True: s.drive(); await Edge(s.d.uio_oe)
    async def release(s): await Timer(s.st,'ns'); s.scl=1; s.drive()
    async def go(s):
        a0=k0=1; n=0; sh=0; st='idle'; ptr=0; t_f=t_r=t_sta=t_sto=t_d=-1e9
        while True:
            await Edge(s.d.uio_in); v=int(s.d.uio_in.value); a,k=v&1,v>>1&1; t=now()
            if k and k0 and a!=a0:
                if not a:
                    s.ev.append('S'); s.t['su_sta'].append(t-t_r); s.t['buf'].append(t-t_sto); t_sta=t; st='addr'; n=0; s.sda=1
                else: s.ev.append('P'); s.t['su_sto'].append(t-t_r); t_sto=t; st='idle'
            elif k and not k0:
                t_r=t; s.t['low'].append(t-t_f); s.t['su_dat'].append(t-t_d)
                if n<8: sh=(sh<<1|a)&255
                elif st=='read' and a: st='done'
                n+=1
            elif k0 and not k:
                s.t['hd_sta' if t_sta>t_r else 'high'].append(t-max(t_r,t_sta)); t_f=t
                if s.st and st not in('idle',) and n==8: s.scl=0; cocotb.start_soon(s.release())
                if n==8:                                   # the ACK slot starts
                    if st=='addr':
                        ok=sh>>1==0x50; s.ev.append(('R' if sh&1 else 'W') if ok else 'miss'); s.sda=0 if ok else 1; nxt=('read' if sh&1 else 'ptr') if ok else 'idle'
                    elif st=='ptr': ptr=sh; s.sda=0; nxt='write'
                    elif st=='write': s.mem[ptr]=sh; ptr=ptr+1&255; s.sda=0; nxt='write'
                    else: s.sda=1; nxt=st
                elif n==9 or (n==0 and st=='read'):
                    n=0; st=nxt if st!='done' else st; s.sda=1
                if st=='read' and n<8:
                    if n==0: q=s.mem[ptr]; ptr=ptr+1&255
                    s.sda=q>>(7-n)&1
                s.drive()
            if a!=a0: t_d=t
            a0,k0=a,k

async def i2c_start(c,e,half):
    await c.load(e,P.I2C,p0=half,insel=0x98,init=0x33); await c.pad(8,e,0,od=1); await c.pad(9,e,1,od=1)
async def i2c_xfer(c,e,parts):
    """parts: [(address byte, data to write or number of bytes to read)], joined by repeated STARTs. Returns the read bytes and ACK levels"""
    tx=[]
    for i,(ad,d) in enumerate(parts):
        end=P.I2C_STOP if i==len(parts)-1 else P.I2C_RESTART; rd=isinstance(d,int); body=[0xFF]*d if rd else d
        tx+=[ad,P.I2C_MORE if body else end]
        for j,b in enumerate(body): last=j==len(body)-1; tx+=[b,end if last else P.I2C_ACK if rd else P.I2C_MORE]
    r=await talk(c,e,tx,len(tx)); return r[0::2],[b>>7 for b in r[1::2]]

@cocotb.test()
async def i2c_read_write(dut):
    """400 kHz and 100 kHz against the bus limits in the I2C specification, with and without stretching."""
    lim={400:dict(low=1300,high=600,hd_sta=600,su_sta=600,su_sto=600,buf=1300,su_dat=100),100:dict(low=4700,high=4000,hd_sta=4000,su_sta=4700,su_sto=4000,buf=4700,su_dat=250)}
    c=Chip(dut); await c.reset()
    for khz,half,stretch in((400,125,0),(400,125,3000),(100,575,0)):
        dev=I2cDevice(dut,stretch); await c.run(0); await i2c_start(c,0,half)
        ts=[cocotb.start_soon(dev.bus()),cocotb.start_soon(dev.go())]; await c.run(1)
        _,ak=await i2c_xfer(c,0,[(0xA0,[0x20,0xDE,0xAD,0x42])]); assert ak==[0]*5,ak
        r,ak=await i2c_xfer(c,0,[(0xA0,[0x1F]),(0xA1,5)])
        assert r[3:]==[(0x1F*7+3)&255,0xDE,0xAD,0x42,(0x23*7+3)&255],[hex(x) for x in r]
        _,ak=await i2c_xfer(c,0,[(0x62,[])]); assert ak==[1],'nobody lives at 0x31'
        await Timer(20,'us'); assert dev.ev==['S','W','P','S','W','S','R','P','S','miss','P'],dev.ev
        worst={k:min(v) for k,v in dev.t.items() if v}
        for k,v in lim[khz].items(): assert worst[k]>=v-1,(khz,k,worst[k],v)
        T=min(dev.t['low'])+min(dev.t['high']); assert 1e6/T<=khz*1.005,(khz,1e6/T)
        dut._log.info(f'I2C {khz} kHz, stretch {stretch} ns: {1e6/T:.1f} kHz, shortest times in ns {({k:round(v) for k,v in worst.items()})}')
        for t in ts: stop(t)

class Tap:
    """IEEE 1149.1 TAP with a 4-bit instruction register, IDCODE and BYPASS."""
    N={'tlr':('rti','tlr'),'rti':('rti','sdr'),'sdr':('cdr','sir'),'cdr':('shdr','e1d'),'shdr':('shdr','e1d'),'e1d':('pdr','udr'),'pdr':('pdr','e2d'),'e2d':('shdr','udr'),'udr':('rti','sdr'),
       'sir':('cir','tlr'),'cir':('shir','e1i'),'shir':('shir','e1i'),'e1i':('pir','uir'),'pir':('pir','e2i'),'e2i':('shir','uir'),'uir':('rti','sdr')}
    def __init__(s,c,tck,tms,tdi,tdo,tv=25): s.c=c; s.p=(tck,tms,tdi,tdo); s.tv=tv; s.id=0x2BA01477; s.seen=[]
    async def go(s):
        d=s.c.d; tck,tms,tdi,tdo=s.p; st='shdr'; ir=14; r=0; L=1; ir_sh=0; o=out(d,tck)
        while True:
            await Edge(d.uo_out); k=out(d,tck)
            if k and not o:
                i=out(d,tdi)
                if st=='cdr': r,L=(s.id,32) if ir==14 else (0,1)
                if st=='cir': ir_sh=1
                if st=='shdr': r=r>>1|i<<(L-1)
                if st=='shir': ir_sh=ir_sh>>1|i<<3
                st=s.N[st][out(d,tms)]
                if st=='tlr': ir=14
                if st=='uir': ir=ir_sh; s.seen.append(ir)
            if o and not k: cocotb.start_soon(late(s.c,tdo,(r if st=='shdr' else ir_sh if st=='shir' else 1)&1,s.tv))
            o=k
def jtag_bytes(steps):
    steps=steps+[(0,0)]*(-len(steps)%8); return [sum((m|i<<1)<<(2*j) for j,(m,i) in enumerate(steps[k:k+4])) for k in range(0,len(steps),4)]
async def jtag_run(c,e,steps):
    tx=jtag_bytes(steps); rx=await talk(c,e,tx,len(tx)//2); return [b>>i&1 for b in rx for i in range(8)]
val=lambda b: sum(x<<i for i,x in enumerate(b))
async def jtag_start(c,e,pads,tdo):
    await c.load(e,P.JTAG,insel=tdo,init=0xF2)
    for pad,pin in zip(pads,(0,1,2)): await c.pad(pad,e,pin)
async def jtag_check(c,e,tap):
    head=[(1,1)]*5+[(0,1)]+[(1,1),(0,1),(0,1)]                                  # reset, idle, select DR, capture, shift
    b=await jtag_run(c,e,head+[(0,1)]*31+[(1,1)]+[(1,1),(0,1)]); got=val(b[9:41]); assert got==tap.id,hex(got)
    ir=[(1,1),(1,1),(0,1),(0,1)]+[(0,1),(0,1),(0,1),(1,1)]+[(1,1),(0,1)]          # IR = 1111, BYPASS
    b=await jtag_run(c,e,ir); assert val(b[4:8])==1,b; assert tap.seen[-1]==15
    data=[random.Random(4).randrange(2) for _ in range(24)]
    b=await jtag_run(c,e,[(1,1),(0,1),(0,1)]+[(0,x) for x in data]+[(1,0),(1,1),(0,1)]); assert b[4:28]==data,(b,data)   # one bit late
    return got

@cocotb.test()
async def jtag_idcode_bypass(dut):
    c=Chip(dut); await c.reset(); tap=Tap(c,1,2,3,3); await jtag_start(c,0,(1,2,3),3)
    cocotb.start_soon(tap.go()); await c.run(1); got=await jtag_check(c,0,tap)
    dut._log.info(f'JTAG IDCODE {got:#010x}, BYPASS passes 24 random bits one clock late')

class SwdTarget:
    """ADIv5 debug port: line reset, JTAG-to-SWD switch, DPIDR read, one writable register (SELECT, readable here)."""
    def __init__(s,d): s.d=d; s.o=1; s.idr=0x0BC11477; s.sel=0; s.ok=False
    def drive(s):
        oe=int(s.d.uio_oe.value); s.d.uio_in.value=0xFE|((~oe&1)&s.o)
    async def bus(s):
        while True: s.drive(); await Edge(s.d.uio_oe)
    async def go(s):
        ones=0; hist=0; st='off'; sh=[]; old=out(s.d,1)
        while True:
            await Edge(s.d.uo_out); k=out(s.d,1)
            if k and not old:
                b=int(s.d.uio_in.value)&1; ones=ones+1 if b else 0; hist=(hist>>1|b<<15)&0xFFFF
                if ones==0 and prev>=50: st='idle' if s.ok else 'off'
                elif hist==0xE79E: s.ok=True; st='off'
                elif st=='idle' and b: st='req'; sh=[1]
                elif st=='req':
                    sh.append(b)
                    if len(sh)==8:
                        _,ap,rd,a2,a3,par,stp,park=sh; assert par==(ap^rd^a2^a3) and not stp and park,sh; reg=a2|a3<<1; st='trn'
                elif st=='trn': w=s.idr if reg==0 else s.sel; w|=(bin(w).count('1')&1)<<32; q=[1,0,0]+([w>>i&1 for i in range(33)] if rd else []); st='send'; s.o=q.pop(0); s.drive()
                elif st=='send':
                    if q: s.o=q.pop(0)
                    else: s.o=1; st='rtrn' if rd else 'wtrn'
                    s.drive()
                elif st=='rtrn': st='idle'
                elif st=='wtrn': st='data'; sh=[]
                elif st=='data':
                    sh.append(b)
                    if len(sh)==33: v=val(sh[:32]); assert sum(sh)%2==0,'write parity'; s.sel=v; st='idle'
                prev=ones
            old=k
def swd_req(rd,a): a2,a3=a>>2&1,a>>3&1; return [1,0,rd,a2,a3,rd^a2^a3,0,1]
def pack(b): b=b+[0]*(-len(b)%8); return [val(b[i:i+8]) for i in range(0,len(b),8)]

@cocotb.test()
async def swd_read_write(dut):
    c=Chip(dut); await c.reset(); t=SwdTarget(dut); cocotb.start_soon(t.bus()); cocotb.start_soon(t.go())
    await c.load(0,P.SWD,p0=54,insel=8,init=0x33); await c.pad(8,0,0,od=1); await c.pad(1,0,1); await c.run(1)
    async def bits(b): tx=pack(b); rx=await talk(c,0,tx,len(tx)); return [x>>i&1 for x in rx for i in range(8)]
    await bits([1]*56+[0xE79E>>i&1 for i in range(16)]+[1]*56+[0]*8)
    async def read(a):
        b=await bits(swd_req(1,a)+[1]*38+[0]*2); assert b[9:12]==[1,0,0],b; w=b[12:45]; assert sum(w)%2==0; return val(w[:32])
    async def write(a,v): w=[v>>i&1 for i in range(32)]; b=await bits(swd_req(0,a)+[1]*5+w+[sum(w)&1]+[0]*2); assert b[9:12]==[1,0,0],b
    got=await read(0); assert got==t.idr,hex(got)
    for v in(0xF00000F1,0x12345678,0): await write(8,v); assert t.sel==v; r=await read(8); assert r==v,hex(r)
    dut._log.info(f'SWD DPIDR {got:#010x}, three writes read back')

@cocotb.test()
async def four_protocols_at_once(dut):
    """UART, SPI, I2C and JTAG run together on the four engines, then must match their solo behaviour."""
    c=Chip(dut); await c.reset(); rng=random.Random(8)
    bit=round(120e6/921600); await c.load(0,P.UART_TX,p0=bit-6,init=0x11); await c.pad(1,0,0)
    await spi_start(c,1,0,(2,3,4),3); await i2c_start(c,2,125); await jtag_start(c,3,(5,6,7),4)
    dev=SpiDevice(c,0,2,3,4,3,20); ee=I2cDevice(dut); tap=Tap(c,5,6,7,4); uart=[]
    async def listen():
        while True:
            while out(dut,1)==0: await Edge(dut.uo_out)
            while out(dut,1)==1: await Edge(dut.uo_out)
            await Timer(round(1.5e12/921600),'ps'); v=0
            for i in range(8): v|=out(dut,1)<<i; await Timer(round(1e12/921600),'ps')
            assert out(dut,1)==1,'stop bit'; uart.append(v)
    for g in(dev.go(),ee.bus(),ee.go(),tap.go(),listen()): cocotb.start_soon(g)
    u=[rng.randrange(256) for _ in range(12)]; s=[rng.randrange(256) for _ in range(12)]
    i2=[0xA0,0x01,0x30,0x01]+[x for k in range(4) for x in(0xC0+k,0x01 if k<3 else P.I2C_STOP)]
    steps=[(1,1)]*5+[(0,1)]+[(1,1),(0,1),(0,1)]+[(0,1)]*31+[(1,1)]+[(1,1),(0,1)]; j=jtag_bytes(steps)
    tx=[list(u),list(s),list(i2),list(j)]; want=[0,12,len(i2),len(j)//2]; rx=[[],[],[],[]]; await c.run(15); busy=0
    for _ in range(1500):
        for e in range(4):
            st=(await c.rd(2,e,0))[0]
            while tx[e] and not st&2: await c.wr(1,e,0,tx[e].pop(0)); st=(await c.rd(2,e,0))[0]
            if st&4: rx[e].append((await c.rd(1,e,0))[0])
        if not any(tx) and all(len(r)>=w for r,w in zip(rx,want)) and len(uart)==12: break
    assert uart==u,(uart,u); assert dev.got==s and rx[1]==[b^255 for b in[0xFF]+s[:-1]]
    assert ee.mem[0x30:0x34]==[0xC0,0xC1,0xC2,0xC3] and all(b>>7==0 for b in rx[2][1::2])
    b=[x>>i&1 for x in rx[3] for i in range(8)]; assert val(b[9:41])==tap.id
    dut._log.info('UART 12 bytes, SPI 12 bytes, I2C 4 bytes written, JTAG IDCODE, all at the same time')
