import random, cocotb
from cocotb.triggers import Timer, Edge
from test_chip import Chip, edges, now, TICK
class Board:
    """64-bit double-buffered shift register: D0-3 on uo2-5, SCK uo1, latch uo6."""
    def __init__(s,d): s.d=d; s.sr=[0]*4; s.sel=0; s.log=[]; s.nclk=0
    async def go(s):
        o=int(s.d.uo_out.value)
        while True:
            await Edge(s.d.uo_out); v=int(s.d.uo_out.value)
            if v&2 and not o&2:
                s.nclk+=1
                for k in range(4): s.sr[k]=(s.sr[k]<<1|(v>>(2+k)&1))&0xFFFF
            if v&64 and not o&64:
                s.sel=sum(w<<(16*k) for k,w in enumerate(s.sr)); s.log.append((now(),s.sel))
            o=v
async def zpads(c):
    for i in range(5): await c.wr(3,0,1+i,0x90|i)     # uo1 SCK, uo2-5 D0-3

@cocotb.test()
async def pattern_swap(dut):
    c=Chip(dut); await c.reset(); await zpads(c); await c.pad(6,0,0); await c.pad(7,0,1)
    rng=random.Random(3); pats=[rng.getrandbits(64) for _ in range(4)]
    await c.wr(6,0,0,*[p>>(8*i)&255 for p in pats for i in range(8)])
    b=Board(dut); cocotb.start_soon(b.go()); busy=[]
    src='WAIT 1 SYNC\nZSET\nZSEL\nLDY 255\nDLYY\nSET 1 1 +1\nSET 1 0\n'   # 255 ticks: longer than a load
    for p in range(4): src+=f'ZPAT {p}\nDLYY\nSET 1 1 +1\nSET 1 0\n'
    await c.load(0,src+'HALT'); await c.run(1); c.pin(7,1); await Timer(12,'us')
    got=[s for _,s in b.log]; dut._log.info(f'loads {[hex(g) for g in got]}')
    assert got==[1]+pats, [hex(x) for x in pats]
    gaps=[round((y[0]-x[0])/TICK,2) for x,y in zip(b.log,b.log[1:])]
    assert all(g==int(g) for g in gaps),gaps; dut._log.info(f'swap spacing in ticks {gaps}')

@cocotb.test()
async def load_time(dut):
    c=Chip(dut); await c.reset(); await zpads(c); await c.wr(3,0,6,0x95)   # busy on uo6
    log=[]; cocotb.start_soon(edges(dut.uo_out,6,log))
    await c.load(0,'ZSEL\nHALT'); await c.run(1); await Timer(4,'us')
    dut._log.info(f'64-zone load takes {log[1][0]-log[0][0]:.0f} ns'); assert len(log)==2

@cocotb.test()
async def short_photon_tags(dut):
    """3 ns pulses at random times on both detectors: every tag and total checked."""
    c=Chip(dut); await c.reset(); await c.pad(1,0,0); rng=random.Random(5); tot=0; offs=set()
    log=[]; cocotb.start_soon(edges(dut.uo_out,1,log))
    await c.load(0,'WAIT 1 SYNC\nLDX 37\nZSET\nGATE1\nSET 1 1\nLDY 0\nLDYH 4\nDLYY\nGATE0\nHALT')
    await c.wr(3,0,17,0)
    for trial in range(12):
        c.pin(7,0); await c.run(0); await c.run(1); log.clear(); c.pin(7,1)
        while not log: await Timer(1,'ns')
        t0=log[0][0]; sent=[[],[]]
        async def det(ch):
            r=random.Random(trial*2+ch)
            for _ in range(6):
                await Timer(r.randrange(40000,900000),'ps')
                if now()-t0>8000: break
                sent[ch].append(now()-t0); c.pin(5+ch,1); await Timer(3,'ns'); c.pin(5+ch,0)
        a=cocotb.start_soon(det(0)); b=cocotb.start_soon(det(1)); await a; await b; await Timer(9,'us')
        for ch in(0,1):
            tot+=len(sent[ch])
            for t in sent[ch]:
                r=await c.rd(5,0,4*ch,3); assert r[0]==0x80|37,(trial,ch,r)
                offs.add(round(((r[1]<<8|r[2])*TICK-t)/TICK,2))
            assert (await c.rd(5,0,4*ch,1))[0]==0
    n=await c.rd(4,0,74,2); assert n[0]|n[1]<<8==tot,(n,tot)
    assert max(offs)-min(offs)<1.02,(min(offs),max(offs))
    dut._log.info(f'{tot} photons, tag error spread {max(offs)-min(offs):.2f} ticks')

@cocotb.test()
async def trim_and_threshold(dut):
    c=Chip(dut); await c.reset(); await c.pad(1,0,0); await c.pad(2,0,1)
    await c.wr(7,0,9,0xFB); await c.wr(7,0,10,12)           # zone 9: -5 ticks, zone 10: +12
    log=[]; cocotb.start_soon(edges(dut.uo_out,1,log))
    p='LDX 9\nZSET\nLDPX\nTRIMX\nSET 1 1\nDLYX\nSET 1 0\nZINC\nLDPX\nTRIMX\nSET 1 1\nDLYX\nSET 1 0\nHALT'
    await c.load(0,p,p0=100); await c.run(1); await Timer(4,'us')
    w=[round((log[i+1][0]-log[i][0])/TICK,2) for i in(0,2)]; assert w==[99,116],w
    for n,want in((3,0),(4,1)):
        await c.run(0); await c.wr(3,0,17,0)
        await c.load(0,'GATE1\nLDX 200\nDLYX\nGATE0 +20\nLDY 3\nLDXOVER\nJMP X-- hi\nHALT\nhi: SET 2 2\nHALT')
        await c.run(1); await Timer(150,'ns')
        for _ in range(n): c.pin(5,1); await Timer(10,'ns'); c.pin(5,0); await Timer(60,'ns')
        await Timer(3,'us'); assert int(dut.uo_out.value)>>2&1==want,(n,want)
