"""Make the cell models work in Icarus for zero-delay gate-level simulation.

The flops read their pins through delayed_* nets, which $setuphold and $recrem are meant to drive.
Icarus 12 does not drive them (every flop reads X). Icarus 13 does, and a second driver on top of
that is a loop that also stays X. So take those two checks out and tie each delayed_X to X ourselves:
that works in both."""
import re,sys
t=open(sys.argv[1]).read()
def f(m):
    names=[n.strip() for n in m[1].split(',')]
    return m[0]+''.join(f' assign {n} = {n[8:]};' for n in names if n.startswith('delayed_'))
t=re.sub(r'wire (delayed_[^;]*);',f,t)
t=re.sub(r'\$(setuphold|recrem)\s*\([^;]*\);','',t)
t=re.sub(r'reg notifier;','reg notifier; initial notifier = 1\'b0;',t)
open(sys.argv[2],'w').write(t)
