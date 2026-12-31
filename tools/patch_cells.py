"""Icarus does not drive the delayed_* nets of $setuphold. Write a copy of the
cell models that ties each delayed_X to X, for zero-delay gate-level simulation."""
import re,sys
t=open(sys.argv[1]).read()
def f(m):
    names=[n.strip() for n in m[1].split(',')]
    return m[0]+''.join(f' assign {n} = {n[8:]};' for n in names if n.startswith('delayed_'))
t=re.sub(r'wire (delayed_[^;]*);',f,t)
t=re.sub(r'reg notifier;','reg notifier; initial notifier = 1\'b0;',t)
open(sys.argv[2],'w').write(t)
