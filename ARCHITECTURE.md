# Architecture - Tier 0..7, Math First
Signal flow, exact order, no deviation without measurement:
Tier 0 DC: y[n]=x[n]-x[n-1]+R*y[n-1], R=1-2*pi*fc/fs, fc=20 Hz. Input: finite. Output: DC-free. Latency 0.
Tier 1 Repair: HP RBJ fc=30 Hz, Q=0.7071. Removes sub-sonic, protects saturator/compressor from pumping.
Tier 2 Phase/Stereo: LR4 mono-bass fc=120 Hz, two cascaded Butterworth. LP+HP sum flat (proven -0.00016 dB in test). Latency 0 (IIR).
Tier 3 EQ cut: RBJ LP fc=8000 Hz in EXE demo, cuts before nonlinearity. Real EQ must cut before saturator per hierarchy.
Tier 4 Saturation: ADAA tanh, G even, y=(G(x+d)-G(x-d))/(2d), evaluated by the equivalent closed form atanh(tanh(x)*tanh(d))/d to avoid repeated exp/log calls; d=1e-3. Optional 4x oversample with Kaiser FIR cutoff 0.125. Latency: ADAA1 0.5 sample, 4x FIR (taps-1)/2 at 192k.
Tier 5 Dynamics: Giannoulis knee, sidechain HPF 100 Hz, attack/release decoupled a=exp(-1/(tau*fs)). Latency = lookahead (0 in this build, reported).
Tier 6 Width/Reverb: MS encode/decode, width 0 in mono demo. FDN reverb UNVERIFIED for RT in this build, omitted from RT path.
Tier 7 Master: gain smoothing a=exp(-1/(tau*fs)), never stepped, loudness BS.1770-5 K-weighting, true-peak measurement 4x (cutoff 0.125), hard ceiling +-1.0 (not a true-peak limiter), dither TPDF seeded LAST only when reducing bit depth.
Invariants: No alloc/locks/IO/syscalls in process(). All state preallocated. Float64 state. NaN/Inf never leave processor. Peak <= +24 dBFS internal (15.849 linear). On guard fail: silence/bypass with >=5ms crossfade, reset, error code, continue.
Hierarchy: L0 platform < L1 DSP primitives < L2 processors < L3 graph < L4 engine < L5 UI. Audio thread never calls upward.
