# Full-chain co-simulation

The chip's Verilog runs live. Its laser, microwave and zone pins drive simulated emitters, and detected photons return to its photon inputs.

## Results

- **Rabi sweep** (`cosim_rabi.csv`, 40 ms simulated): the chip's own counters give 9.98 +- 0.04 MHz for an emitter set to 10 MHz. Decay time is poorly constrained at this length (1.7 +- 1.4 us, set to 2.45 us).
- **64-zone scan** (`cosim_scan64.csv`, 16 ms): counts follow the hidden emitter brightness (correlation 0.995). Four dead zones read 13 to 23 counts, the dimmest live one 212.
- **Detector options** (`detector_options.csv`): a formula estimate, not a co-simulation.

## What is assumed

- Contrast is 30% so the run finishes in minutes. A measured bright hBN defect showed 2%, which the detector estimate uses.
- T2 2.45 us, T1 16.17 us and 25 MHz emission are from Nature Communications 14 (s41467-023-38672-6). Optical lifetime 5 ns.
- Guesses to replace: collection 20% (waveguide) and 5% (microscope), detector efficiency 25 / 35 / 80%, dark counts, 45 ns dead time, 1% light on neighbouring zones, 0.1 mW of pump reaching the waveguide.
- The spin is a two-level model. It leaves out the triplet structure, nuclear spins, heating and charge noise.
