# CONTRACT COMPLIANCE - Rules that cannot be met here
If a rule cannot be met, say which rule and why, and stop. Do NOT silently relax.
- Rule 4 RT worst-case timing, MMCSS Pro Audio, WASAPI/ASIO: CANNOT MEET here. Why: Linux container, no Windows, no compiler, no audio device. Status UNVERIFIED. Stop claiming RT VERIFIED.
- Rule 6 minidump on crash: CANNOT MEET here. Why: Windows-only, needs Windows build + crash test. Status UNVERIFIED.
- Rule 8(g) full AES17 THD+N, SMPTE/CCIF IMD, alias FFT with scipy cross-check: CANNOT MEET fully here. Why: no scipy FFT measurement in this run, only time-domain + freq-domain RBJ cross-check. ADAA alias and SRC stopband marked UNVERIFIED. Stop claiming full AES17 VERIFIED.
- Rule 8(h) worst-case C++ timing: CANNOT MEET here. Why: no C++ compiler, Python timing is NOT C++ RT evidence. Status UNVERIFIED.
- Rule 8(f) cross-check vs scipy/MATLAB/Julia: PARTIAL. RBJ freq-domain vs time-domain cross-check PASS. Full scipy cross-check UNVERIFIED.
- Rule 9 ML: No ML in this build. AI OFF by default. No model, no weights, no training data. Status N/A, not claimed.
- Rule 3.13 loudness at other SR: CANNOT MEET here. Why: coefficients only given at 48k, deriving from analog prototype not done. Code raises UNVERIFIED for SR != 48000. Stop reusing 48k numbers.
- Rule 3.16 SRC stopband 100 dB FFT: UNVERIFIED, needs FFT measurement. Taps sum 1.0 PASS, swept 997 Hz corr 0.9994 PASS, stopband FFT UNVERIFIED.
- Rule 3.12 ADAA alias level: UNVERIFIED for full AES17 two-tone. Bounded PASS, alias FFT UNVERIFIED.
- Tier 6 FDN reverb RT: UNVERIFIED, omitted from RT path in engine.h. Do NOT claim reverb VERIFIED.
- QLEEBO 9 canonical mapping: PROVISIONAL, NOT canonical freeze. Do NOT claim frozen.
- G12 RT alloc, G13 loopback: NOT PROVEN, see evidence.txt note.
All other Contract 3.x formulas listed in tests/evidence.txt are PASS in Python sim with real output. That does NOT equal C++ Windows VERIFIED.
