"""Tiny assembler. One instruction per line: [label:] OP args [+ticks]
The +ticks suffix (0-31) adds half-clock delays, 8.33 ns each at 60 MHz."""
import re
CONDS={'':0,'X--':1,'Y--':2,'IN0':3,'IN1':4,'OBITS':5,'IBITS':6,'TXNE':7}
MISC={'PULL':0,'PUSH':1,'PUSHB':0x11,'DLYX':2,'DLYY':3,'FLAG':4,'LDPX':0x50,'LDPY':0x51,'ADDX':0x60,'ADDY':0x61,
      'HALT':7,'CSTART':8,'CSTOP':9,'CLO':0xA0,'CHI':0xA1,'LOOPBACK':11,'ICLR':12,'NOP':15,
      # photon and zone unit
      'GATE0':0xD0,'GATE1':0xD1,'ZINC':0xD2,'ZSEL':0xD3,'ZPAT':0xD4,'ZCLR':0xD8,
      'TRIMX':0xD9,'LDXC':0xDA,'LDXOVER':0xDB,'ZSET':0xDC}
def assemble(src, limit=32):           # limit: instructions per engine, 2**AW in src/project.v
    lines=[];labels={};wrap=[63,0]
    for raw in src.splitlines():
        s=raw.split(';')[0].strip()
        while (m:=re.match(r'(\w+):\s*',s)): labels[m[1]]=len(lines); s=s[m.end():]
        if s=='.wrap_target': wrap[1]=len(lines)
        elif s=='.wrap': wrap[0]=len(lines)-1
        elif s: lines.append(s)
    if len(lines)>limit: raise ValueError(f'{len(lines)} instructions, max {limit}')
    n=lambda t:int(t,0)
    out=[]
    for s in lines:
        d=0
        if (m:=re.search(r'\+(\d+)$',s)): d=int(m[1]); s=s[:m.start()].strip()
        if d>31: raise ValueError('delay over 31 ticks: '+s)
        t=s.split(); op=t[0].upper(); a=[q.upper() for q in t[1:]]
        def side(a):
            for q in a:
                if (m:=re.match(r'SIDE(\d)=([01])$',q)): return int(m[1])<<6|int(m[2])<<5|16
            return 0
        if op=='JMP':
            c=a[0] if len(a)>1 else ''; a_=labels[t[-1]]; w=0<<13|CONDS[c]<<5|(a_&31)|(a_>>5)<<12
            if d>15: raise ValueError('JMP delay over 15 ticks')
        elif op=='WAIT':                       # WAIT 1 IN0 | WAIT 1 FLAG 3
            k={'IN0':0,'IN1':1,'FLAG':2,'SYNC':3}[a[1]]
            w=1<<13|n(a[0])<<7|k<<5|(n(a[2]) if k==2 else 0)
        elif op in('OUT','OUTN'):              # OUTN = inverted, does not shift
            w=2<<13|n(a[0])|('MSB' in a)<<2|(op=='OUTN')<<3|side(a)
        elif op=='IN': w=3<<13|n(a[0])|('MSB' in a)<<2|side(a)
        elif op in('SET','DIR'): w=(4 if op=='SET' else 5)<<13|n(a[0])<<4|n(a[1])   # mask value
        elif op in('LDX','LDXH','LDY','LDYH'):
            if d: raise ValueError('LD takes no delay')
            w=6<<13|['LDX','LDXH','LDY','LDYH'].index(op)<<11|n(a[0])
        elif op in MISC:
            m_=MISC[op]; w=7<<13|(m_ if m_>15 else m_<<4)|(n(a[0]) if a else 0)
        else: raise ValueError('unknown op '+op)
        out.append(w|d<<8)
    return out,wrap
