# Architecture - Tier 0..7 as implemented
Signal flow, exact order:
Tier 0 DC: y[n]=x[n]-x[n-1]+R*y[n-1], R=1-2*pi*fc/fs, fc=20 Hz. Attenuates DC; transients remain.
Tier 1 Repair: HP RBJ fc=30 Hz, Q=0.7071. Attenuates sub-sonic content.
Tier 2: LR4 fc=120 Hz, LP+HP summed (allpass) on a mono signal. Nothing mono-izes bass; there is no stereo path. Flat-sum measured at 120 Hz in Python (one RMS measurement).
Tier 3 EQ cut: RBJ LP fc=8000 Hz, cuts before nonlinearity.
Tier 4 Saturation: stateful ADAA1, y=(G(v)-G(v_prev))/(v-v_prev), G=log(cosh), v=clamp(drive*x,-8,8), fallback tanh((v+v_prev)/2) for |v-v_prev|<1e-7, first sample tanh(v). No oversampling in the render/engine path (Python 4x helpers exist, wired into nothing). Declared latency 0.5 sample.
Tier 5 Dynamics: Giannoulis knee, sidechain HPF 100 Hz, attack/release decoupled a=exp(-1/(tau*fs)). Lookahead 0; no delay line implemented, nonzero lookahead is rejected in Python.
Tier 6: no-op in this build (mono; MS helpers and Python FDN exist but are not in the chain). FDN canonical V1 impulse decay measured ~110 dB/s, RT60 approx 0.55 s.
Tier 7: smoothed gain (smoother initialised at target gain, range to +24 dB), K-weighted loudness sample at 48 kHz only (integrated/gated LKFS only in Python loudness_lkfs, unused in render), hard ceiling +-1.0 (not a true-peak limiter; true-peak measurement Python-only, unused in render), TPDF dither applied in the WAV writer only, clipped samples counted/reported.
Invariants as implemented: C++ process() has no explicit allocation, locks or I/O in source; it is not noexcept, and lock-freedom/worst-case timing are unproven (G12 open). Python allocates per sample. Processing is sample-by-sample; block size is declared but unused. Internal values are sanitize-clamped to +-8 at most stage inputs; RBJ output above 15.849 resets the filter and returns 0 for that sample. Guard failures return 0 for that sample; no bypass crossfade is implemented. Startup/fade-out is 240 samples in the renderers. Sub-1.18e-38 values are flushed in software at some state points; hardware FTZ/DAZ is not set.
Latency: ADAA1 declared 0.5 sample; IIR stages have frequency-dependent group delay, not zero latency; no total engine latency is computed or reported. Python 4x up+down FIR (256 taps) total delay 63.75 samples at 48 kHz, not in the chain.
Hierarchy L0-L5 is aspirational: only DSP primitives, engine and CLI exist.
