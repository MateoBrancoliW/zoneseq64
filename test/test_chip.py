import sys, random, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import Timer, RisingEdge, FallingEdge, Edge, ReadOnly, ClockCycles, First
from cocotb.utils import get_sim_time
from asm import assemble
import programs as P
TICK = 8.333
CLK_PS = 16666
now = lambda: get_sim_time('ps')/1000

class Chip:
    def __init__(s, dut): s.d=dut; s.ui=0x02
    def pin(s,n,v): s.ui=(s.ui&~(1<<n))|(v<<n); s.d.ui_in.value=s.ui
    async def reset(s):
        s.d.ena.value=1; s.d.uio_in.value=0xFF; s.d.ui_in.value=s.ui; s.d.rst_n.value=0
        cocotb.start_soon(Clock(s.d.clk,CLK_PS,'ps').start())
        await ClockCycles(s.d.clk,5); s.d.rst_n.value=1; await ClockCycles(s.d.clk,5)
    async def spi(s,data):
        r=[]; s.pin(1,0); await Timer(200,'ns')
        for b in data:
            v=0
            for i in range(7,-1,-1):
                s.pin(2,b>>i&1); await Timer(80,'ns')
                v=v<<1|(int(s.d.uo_out.value)&1)
                s.pin(0,1); await Timer(80,'ns'); s.pin(0,0)
            r.append(v)
        await Timer(80,'ns'); s.pin(1,1); await Timer(200,'ns'); return r
    async def wr(s,sp,e,a,*d): await s.spi([0x80|sp<<4|e,a,*d])
    async def rd(s,sp,e,a,n=1): return (await s.spi([sp<<4|e,a]+[0]*n))[2:]
    async def load(s,e,src,p0=0,p1=0,insel=0,init=0):
        code,(wt,wb)=assemble(src)
        await s.wr(0,e,0,*[b for w in code for b in(w&255,w>>8)])
        await s.wr(2,e,0,p0&255,p0>>8,p1&255,p1>>8,insel,init,wt,wb)
    async def pad(s,n,e,p,od=0,inv=0): await s.wr(3,0,n,inv<<6|od<<5|16|e<<2|p)
    async def run(s,m): await s.wr(3,0,16,m)
    async def get(s,e):
        while not (await s.rd(2,e,0))[0]&4: pass
        return (await s.rd(1,e,0))[0]

async def edges(sig,bit,log):
    old=(int(sig.value)>>bit)&1
    while True:
        await Edge(sig)
        v=(int(sig.value)>>bit)&1
        if v!=old: log.append((now(),v)); old=v

@cocotb.test()
async def uart_full_duplex(dut):
    c=Chip(dut); await c.reset()
    bit=round(120e6/921600)               # ticks per bit
    await c.load(0,P.UART_TX,p0=bit-6,init=0x11); await c.pad(1,0,0)
    await c.load(1,P.UART_RX,p0=bit-6,p1=bit//2,insel=3); c.pin(3,1)
    await c.run(3)
    async def link():
        while True:
            await Edge(dut.uo_out); c.pin(3,int(dut.uo_out.value)>>1&1)
    cocotb.start_soon(link())
    log=[]; cocotb.start_soon(edges(dut.uo_out,1,log))
    msg=[0x55,0x00,0xFF,0xA7,0x31,0x80]
    for b in msg:
        await c.wr(1,0,0,b); got=await c.get(1); assert got==b,(hex(got),hex(b))
    w=log[1][0]-log[0][0]                 # 0x55: start bit is one bit wide
    dut._log.info(f'bit time {w:.1f} ns, wanted {bit*TICK:.1f}')
    assert abs(w-bit*TICK)<1

@cocotb.test()
async def spi_master(dut):
    c=Chip(dut); await c.reset()
    await c.load(2,P.SPI_M0,insel=3,init=0xF4)
    for pad,pin in((1,0),(2,1),(3,2)): await c.pad(pad,2,pin)
    seen=[]; reply=0xC5
    async def slave():
        sh=0;n=0;q=reply; old=0
        c.pin(3,q>>7&1)
        while True:
            await Edge(dut.uo_out); v=int(dut.uo_out.value); sck=v>>1&1
            if sck and not old:
                sh=sh<<1|(v>>2&1); n+=1; assert not v>>3&1,'CS high during clock'
                if n%8==0: seen.append(sh&255)
            if old and not sck:
                q=(q<<1|q>>7)&255; c.pin(3,q>>7&1)
            old=sck
    cocotb.start_soon(slave()); await c.run(4)
    for b in(0x9F,0x00,0xE1):
        await c.wr(1,2,0,b); got=await c.get(2); assert got==reply,hex(got)
    assert seen==[0x9F,0x00,0xE1],seen

@cocotb.test()
async def i2c_write_ack(dut):
    c=Chip(dut); await c.reset()
    await c.load(0,P.I2C_W,insel=0x08,init=0x33)
    await c.pad(8,0,0,od=1); await c.pad(9,0,1,od=1)
    sl=[1]; ev=[]
    async def bus():
        while True:
            await First(Edge(dut.uio_oe),Edge(dut.uio_out),Timer(20,'ns'))
            oe=int(dut.uio_oe.value); assert int(dut.uio_out.value)&3==0
            dut.uio_in.value=0xFC|((~oe>>0&1)&sl[0])|((~oe>>1&1)<<1)
    async def slave():
        sda=scl=1;n=0;sh=0;act=False
        while True:
            await Edge(dut.uio_in); v=int(dut.uio_in.value); a,k=v&1,v>>1&1
            if scl and k and a!=sda: act=not a; ev.append('S' if act else 'P'); n=0
            elif act and k and not scl:
                n+=1
                if n<=8: sh=(sh<<1|a)&255
                if n==8: ev.append(sh)
                if n==9: n=0
            elif act and scl and not k: sl[0]=0 if n==8 else 1
            sda,scl=a,k
    cocotb.start_soon(bus()); cocotb.start_soon(slave()); await c.run(1)
    await c.wr(1,0,0,0xA0,0x12,0x3C)
    acks=[(await c.get(0))&1 for _ in range(3)]
    await Timer(5,'us')
    assert ev==['S',0xA0,0x12,0x3C,'P'],ev
    assert acks==[0,0,0],acks

@cocotb.test()
async def manchester_10mbit(dut):
    c=Chip(dut); await c.reset()
    await c.load(3,P.MANCHESTER_10M); await c.pad(4,3,0)
    data=[0x55,0xD5,0x3A,0x81]
    await c.wr(1,3,0,*data)
    log=[]; cocotb.start_soon(edges(dut.uo_out,4,log)); await c.run(8); await Timer(4,'us')
    # mid-bit edges are 100 ns apart; direction carries the bit
    t0=log[0][0]+0.0; bits=[]
    first_mid = t0+50 if log[0][1]==1 and data[0]&1==0 else t0
    ts={round((t-first_mid)/50):v for t,v in log}
    for t,v in log:
        k=(t-first_mid)/50; assert abs(k-round(k))<0.02,(t,k)
    bits=[ts[2*i] for i in range(32)]
    want=[d>>i&1 for d in data for i in range(8)]
    assert bits==want,(bits,want)

@cocotb.test()
async def odnmr_ramsey_sweep(dut):
    """Three engines, one trigger: tau grows by ONE 8.33 ns tick per shot."""
    c=Chip(dut); await c.reset()
    tau0=20
    await c.load(0,P.ODNMR_LASER); await c.load(1,P.ODNMR_MW,p0=tau0,p1=1)
    await c.load(2,P.ODNMR_COUNT,insel=4)
    await c.pad(1,0,0); await c.pad(2,1,0); await c.run(7)
    laser=[];mw=[]
    cocotb.start_soon(edges(dut.uo_out,1,laser)); cocotb.start_soon(edges(dut.uo_out,2,mw))
    async def photons():
        while True: c.pin(4,1); await Timer(50,'ns'); c.pin(4,0); await Timer(50,'ns')
    c.pin(7,1); await Timer(100,'ns'); cocotb.start_soon(photons())
    counts=[]
    for _ in range(3): lo=await c.get(2); hi=await c.get(2); counts.append(hi<<8|lo)
    await Timer(5,'us')
    n=len(mw)//4; assert n>=6
    for i in range(n):
        a,b,d,e=[t for t,_ in mw[4*i:4*i+4]]
        assert abs((b-a)/TICK-6)<.05 and abs((e-d)/TICK-6)<.05,(i,(b-a)/TICK,(e-d)/TICK)
        gap=(d-b)/TICK
        if i==0: g0=gap
        assert abs(gap-(g0+i))<.05,(i,gap,g0)
    dut._log.info(f'first gap {g0:.2f} ticks for tau0={tau0}; counts {counts}')
    assert all(24<=k<=26 for k in counts),counts   # 300 ticks = 2.5 us of 10 MHz pulses

@cocotb.test()
async def random_vs_model(dut):
    """Random pin/delay programs against an independent tick-level model."""
    c=Chip(dut); await c.reset()
    rng=random.Random(1); await c.pad(1,0,0); await c.pad(2,0,1); checked=0
    for trial in range(40):
        src=['WAIT 1 SYNC'];t=0;exp=[];pins=[0,0];x=0
        for _ in range(24):
            k=rng.choice(['SET','SET','SET','NOP','LDX','DLYX']); d=rng.randrange(32)
            if k=='SET':
                m=rng.randrange(1,4);v=rng.randrange(4);src.append(f'SET {m} {v&m} +{d}')
                for b in(0,1):
                    if m>>b&1 and pins[b]!=(v>>b&1): pins[b]=v>>b&1; exp.append((t,b,pins[b]))
                t+=2+d
            elif k=='NOP': src.append(f'NOP +{d}');t+=2+d
            elif k=='LDX': x=rng.randrange(256);src.append(f'LDX {x}');t+=2
            else: src.append('DLYX');t+=2+x
        src.append('HALT')
        c.pin(7,0); await c.run(0); await c.load(0,'\n'.join(src)); await c.run(1)
        logs=[[],[]]; ts=[cocotb.start_soon(edges(dut.uo_out,b+1,logs[b])) for b in(0,1)]
        c.pin(7,1); await Timer(int(t*TICK+400),'ns')
        for q in ts: q.cancel() if hasattr(q,'cancel') else q.kill()
        got=sorted((tm,b,v) for b in(0,1) for tm,v in logs[b])
        assert len(got)==len(exp),(trial,len(got),len(exp))
        if exp:
            off=got[0][0]-exp[0][0]*TICK
            for (tm,b,v),(te,be,ve) in zip(got,sorted(exp)):
                assert (b,v)==(be,ve) and abs(tm-off-te*TICK)<1,(trial,tm-off,te*TICK)
                checked+=1
    dut._log.info(f'{checked} edges matched the model')
