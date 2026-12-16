# CONTRACT COMPLIANCE - Rules that cannot be met here
If a rule cannot be met, say which rule and why, and stop. Do NOT silently relax.
- Rule 4 RT worst-case timing, MMCSS Pro Audio, WASAPI/ASIO: CANNOT MEET here. Linux x86-64, g++ and CMake present, C++ offline --verify PASS; no Windows, MSVC, audio device, MMCSS or minidump. Status UNVERIFIED. Stop claiming RT VERIFIED.
- Rule 6 minidump on crash: CANNOT MEET here. Windows-only, needs Windows build + crash test. Status UNVERIFIED. Logger: SPSC ring + dropped counter only; no logger thread, JSON formatting, rate-limiting, session header, or consumer.
- Rule 8(g) AES17: THD+N, CCIF IMD, SMPTE and SRC stopband measured in Python/numpy and hard-gated in tests/test_aes17.py (SRC stopband -105.8 dB, band 0.15-0.5). ADAA alias level UNVERIFIED: no alias-product measurement exists. None of this is C++/Windows proof.
- Rule 8(h) worst-case C++ timing: CANNOT MEET here. Linux timing is not Windows RT evidence. Status UNVERIFIED.
- Rule 8(f) cross-check vs scipy/MATLAB/Julia: NOT DONE. RBJ freq-domain vs time-domain cross-check PASS; measurements are numpy FFT, no scipy cross-check.
- Rule 9 ML: no ML/AI code present. No model, weights, or training data. Status N/A, not claimed.
- Rule 3.13 loudness at other SR: Python loudness/true-peak raise for SR != 48000. C++ accepts SR >= 32000, recomputes filters, and returns loud_out=0 unless sr==48000 exactly. Coefficients are never reused at other rates; deriving from the analog prototype is not done.
- Rule 3.16 SRC: Python-only taps; passband 0-0.10 ripple <0.001 dB, stopband 0.15-0.5 max -105.8 dB measured, transition 0.10-0.15 unspecified. C++ has kaiser_beta only, no SRC implementation.
- Rule 3.12 ADAA alias level: UNVERIFIED (see 8(g)). ADAA1 boundedness and stateful equivalence PASS.
- Tier 6 FDN reverb RT: UNVERIFIED, Python-only, not in the render chain. Measured impulse decay ~110 dB/s (RT60 approx 0.55 s), not 1.9 s.
- Params-9: dict + validator only, wired to nothing; defaults differ from render constants. Provisional and unused.
- Bridge: allowlist parser + atomic write, imported by nothing, covered by tests/test_second_pass.py.
- G12 RT alloc, G13 loopback: NOT PROVEN.
- tests/evidence.txt is real rerun output with 0 FAILs, but includes formula-arithmetic checks, tautological null/bypass checks, and a true-peak tolerance of +0.5 dB in code vs +0.1 dB in its name. It is not full Contract 3.x coverage.
Python PASS does NOT equal C++ Windows VERIFIED.
