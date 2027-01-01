#!/bin/bash
# Checks every instruction in Icarus Verilog, then opens the waves in GTKWave.   ./run_isa.sh        (add --no-gui to skip GTKWave)
cd "$(dirname "$0")" || exit 1
for t in iverilog gtkwave; do command -v $t >/dev/null || { echo "$t is missing. Run:  sudo apt install -y iverilog gtkwave"; exit 1; }; done
python3 cases.py || exit 1
iverilog -g2012 -o isa.vvp -I. isa_tb.v ../../src/project.v ../../src/engine.v ../../src/photon.v || exit 1
vvp isa.vvp -fst | grep -v '^FST'
[ "$1" = "--no-gui" ] || gtkwave isa.fst isa.gtkw >/dev/null 2>&1 &
