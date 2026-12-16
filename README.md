# Flow DAW EXE v2 - Contract v1 + System Spec Tier 0..7
## Honest status
- Python contract tests: TOTAL FAILs=0, see tests/evidence.txt. C++ compiles warning-clean (g++ C++20 -Wall -Wextra -Werror) and --verify PASS offline on Linux 2026-12-16; Windows/MSVC/WASAPI proof still UNVERIFIED.
- C++ EXE: Windows build UNVERIFIED. Build on Windows with build_windows.bat.
- Merge: BLOCKED until Verify 0 FAIL in C++ on Windows, plus RT alloc proof, loopback latency, WASAPI/ASIO, MMCSS, minidump. Tier 7 ceiling is a hard clip, NOT a true-peak limiter. ADAA1 is stateful (half-sample delay). Archive .venv/build/dist/exe excluded from repo.
- Rules that cannot be met here, why, and stop: see CONTRACT_COMPLIANCE.md - WASAPI/ASIO, MMCSS, worst-case C++ timing, minidump, full AES17 THD+N/IMD/alias FFT, SRC stopband FFT, ML components (none, AI OFF). Those are UNVERIFIED, not relaxed.
## Build Windows
Double-click build_windows.bat. Or: cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build --config Release
## Windows CI
`.github/workflows/windows-build.yml` (prepared 2026-12-16, pending GitHub App workflow permission to land): windows-latest MSVC Release build with static CRT, exe `--verify`, `--render` smoke with RIFF/WAVE check, Python contract/hostile/AES17 tests, `FlowDAW-windows-x64` artifact (exe + smoke.wav). Until that workflow lands and a run passes, the Windows exe remains UNVERIFIED.
## Build Python EXE (no C++ compiler)
pip install pyinstaller; pyinstaller --onefile --name FlowDAW FlowDAW.py; dist/FlowDAW.exe --verify (Python version)
The Python executable provides the documented `--verify` and `--render` commands as an offline reference build. It is not a real-time audio engine or proof of the C++ Windows build.
## Run
FlowDAW.exe --help; FlowDAW.exe --verify; FlowDAW.exe --render out.wav --freq 997 --freq2 4013 --amp 0.73 --gain-db -0.25 --seconds 2
## Files
src/dsp_contract.h - Tier 0..7 DSP, float64, formulas with sources
src/logger.h - SPSC ring, JSON Lines, severity, codes, rate-limit
src/engine.h - Preallocated engine, Tier chain, latency declared
src/main.cpp - Offline render + real C++ verify (offline checks)
FlowDAW.py - Python reference CLI and offline renderer, same formulas
tests/test_contract.py + tests/evidence.txt - Real test output, 0 FAILs in Python
ARCHITECTURE.md - Math first, signal flow, invariants
