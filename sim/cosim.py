"""Full-chain co-simulation: the chip's Verilog drives emitters, optics and
detectors, and the detected photons return to the chip's inputs.

Physics: each zone holds one two-level spin (Bloch vector) with an optical
readout. Laser on repolarises the spin and gives photons at a spin-dependent
rate. Microwaves rotate it. Photons are thinned by the collection and detector
efficiency, delayed by the optical lifetime and jitter, and lost in dead time.
All parameters are in PAR and are assumptions unless README.md says otherwise.
"""
import os, sys, json, math, random
H=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[H+'/../test',H+'/../tools']
import cocotb
from cocotb.triggers import Timer, Edge
from test_chip import Chip, now
PAR=dict(emission_MHz=25., contrast=0.30, rabi_MHz=10., detuning_MHz=0., T2_ns=2450., T1_ns=16170.,
         pol_ns=200., lifetime_ns=5., eta=0.20, dark_Hz=1000., dead_ns=45., jitter_ns=0.2, neighbour=0.01)
class Spin:
    def __init__(s,p,bright=1.): s.p=p; s.b=bright; s.v=[0,0,1.]; s.t=0.; s.L=0; s.M=0
    def to(s,t):
        dt=t-s.t; s.t=t
        if dt<=0: return
        p=s.p; x,y,z=s.v
        if s.M:
            W=2e-3*math.pi*p['rabi_MHz']; D=2e-3*math.pi*p['detuning_MHz']; G=math.hypot(W,D)
            a=G*dt; n=(W/G,0,D/G); c,q=math.cos(a),math.sin(a); d=n[0]*x+n[2]*z
            cx=-n[2]*y; cy=n[2]*x-n[0]*z; cz=n[0]*y
            x,y,z=x*c+cx*q+n[0]*d*(1-c), y*c+cy*q, z*c+cz*q+n[2]*d*(1-c)
            k=math.exp(-dt/p['T2_ns']); x*=k;y*=k;z*=k
        else:
            k=math.exp(-dt/p['T2_ns']); x*=k;y*=k; z*=math.exp(-dt/p['T1_ns'])
        if s.L: k=math.exp(-dt/p['pol_ns']); z=1+(z-1)*k; x=y=0.
        s.v=[x,y,z]
class World:
    """uo1 laser gate, uo7 microwave gate, uo2-6 zone register as in test_zones when scan=True."""
    def __init__(s,c,p,seed,bright=None,scan=False):
        s.c=c;s.p=p;s.r=random.Random(seed);s.scan=scan
        s.spins=[Spin(p,b) for b in (bright or [1.])]; s.sel=0 if scan else 1
        s.dead=[-1e9,-1e9]; s.nph=0; s.lost=0; s.gen=0
    def weight(s,i):
        w=float(s.sel>>i&1)
        if s.scan:
            for j,ok in((i-1,i%8),(i+1,i%8<7),(i-8,i>7),(i+8,i<56)):
                if ok and s.sel>>j&1: w+=s.p['neighbour']
        return w
    async def pulse(s,ch,delay):
        await Timer(max(1,int(delay*1000)),'ps'); t=now()
        if t-s.dead[ch]<s.p['dead_ns']: s.lost+=1; return
        s.dead[ch]=t; s.nph+=1
        s.c.pin(5+ch,1); await Timer(8,'ns'); s.c.pin(5+ch,0)
    async def light(s,i,w,gen):
        sp=s.spins[i]; rate=s.p['emission_MHz']*1e-3*s.p['eta']*sp.b*w
        while True:
            dt=s.r.expovariate(rate); await Timer(max(1,int(dt*1000)),'ps')
            if s.gen!=gen: return
            sp.to(now())
            if s.r.random() < 1-s.p['contrast']*(1-sp.v[2])/2:
                cocotb.start_soon(s.pulse(s.r.randrange(2), s.r.expovariate(1/s.p['lifetime_ns'])+abs(s.r.gauss(0,s.p['jitter_ns']))))
    async def dark(s,ch):
        while s.p['dark_Hz']>0:
            await Timer(int(s.r.expovariate(s.p['dark_Hz']/2*1e-9)*1000)+1,'ps'); await s.pulse(ch,0)
    async def go(s):
        for ch in(0,1): cocotb.start_soon(s.dark(ch))
        d=s.c.d; o=int(d.uo_out.value); sr=[0]*4
        while True:
            await Edge(d.uo_out); v=int(d.uo_out.value); ch=v^o; o=v
            if s.scan:
                if ch&2 and v&2:
                    for k in range(4): sr[k]=(sr[k]<<1|(v>>(2+k)&1))&0xFFFF
                if ch&64 and v&64: s.sel=sum(w<<(16*k) for k,w in enumerate(sr))
                L,M,cl,cm=v>>7&1,0,ch&128,0
            else: L,M,cl,cm=v>>1&1,v>>7&1,ch&2,ch&128
            if cl or cm:
                for i,sp in enumerate(s.spins): sp.to(now()); sp.M=M
            if cl:
                s.gen+=1
                for i,sp in enumerate(s.spins):
                    w=s.weight(i); sp.L=L if w>.5 else 0
                    if L and w>0: cocotb.start_soon(s.light(i,w,s.gen))
RABI_L="""
top:    ZCLR
        LDY 63
l:      SET 1 1
        GATE1
        NOP +31
        GATE0
        NOP +31
        NOP +31
        NOP +31
        NOP +31
        SET 1 0
        NOP +31
        FLAG 0
        WAIT 1 FLAG 1
        ZINC
        JMP Y-- l
        JMP top
"""
RABI_M="""             ; width = X + 4 ticks, X grows by P1 every shot
top:    LDX 0
        LDY 63
l:      WAIT 1 FLAG 0
        SET 1 1
        DLYX
        SET 1 0
        ADDX
        FLAG 1
        JMP Y-- l
        JMP top
"""
SCAN="""               ; pin0 laser, pin1 latch
        ZCLR
        ZSEL
        NOP +31
        NOP +31
        NOP +31
        NOP +31
top:    SET 2 2 +2        ; swap to the preloaded zone
        SET 2 0
        SET 1 1
        GATE1             ; counts go to this zone
        ZINC
        ZSEL              ; preload the next one meanwhile
        NOP +31
        NOP +31
        NOP +31
        NOP +31
        GATE0
        SET 1 0 +31       ; let the last photons arrive
        JMP top
"""
async def totals(c): 
    o=[]
    for z in range(64):
        a=await c.rd(4,0,2*z,2); o.append(a[0]|a[1]<<8)
    return o
OUT=os.environ.get('COSIM_OUT',H)
@cocotb.test()
async def rabi(dut):
    c=Chip(dut); await c.reset(); await c.pad(1,0,0); await c.pad(7,1,0); await c.wr(3,0,17,0)
    await c.load(0,RABI_L); await c.load(1,RABI_M,p1=2)
    w=World(c,PAR,1); cocotb.start_soon(w.go()); await c.run(3)
    ms=float(os.environ.get('RABI_MS','30')); await Timer(int(ms*1e6),'ns'); await c.run(0)
    json.dump(dict(par=PAR,counts=await totals(c),photons=w.nph,lost=w.lost,ms=ms),open(OUT+'/rabi.json','w'))
@cocotb.test()
async def scan64(dut):
    c=Chip(dut); await c.reset(); await c.pad(7,0,0); await c.pad(6,0,1)
    for i in range(5): await c.wr(3,0,1+i,0x90|i)
    await c.wr(3,0,17,0); r=random.Random(7); b=[r.uniform(.2,1) for _ in range(64)]
    for i in(5,18,42,60): b[i]=0.
    w=World(c,PAR,2,[max(x,1e-9) for x in b],scan=True); cocotb.start_soon(w.go()); await c.load(0,SCAN); await c.run(1)
    ms=float(os.environ.get('SCAN_MS','15')); await Timer(int(ms*1e6),'ns'); await c.run(0)
    json.dump(dict(par=PAR,bright=b,counts=await totals(c),photons=w.nph,lost=w.lost,ms=ms),open(OUT+'/scan.json','w'))
