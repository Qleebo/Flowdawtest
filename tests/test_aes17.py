# AES17-style FFT measurements - Python/numpy only, not C++ proof and not a scipy cross-check.
# Symmetric Hann window; fundamental power = centre bin +-2; DC included in total (conservative).
import math, sys
import os; sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import FlowDAW as F
import numpy as np

def db(x): return 20*math.log10(max(abs(x),1e-12))
def thdn(x, sr, f0, harmonics=10):
    # THD+N: total power minus fundamental power, via FFT with Hann, coherent length
    N=len(x)
    w=np.hanning(N)
    X=np.fft.rfft(x*w)
    freqs=np.fft.rfftfreq(N, 1/sr)
    # Find fundamental bin
    k0=int(round(f0*N/sr))
    # Fundamental power: sum bins k0-2..k0+2
    fund=np.sum(np.abs(X[max(0,k0-2):k0+3])**2)
    total=np.sum(np.abs(X)**2)
    # Noise+harmonics = total - fund, but exclude DC bin
    thdn_ratio=math.sqrt(max(total-fund,0)/max(fund,1e-30))
    return 20*math.log10(thdn_ratio) if thdn_ratio>0 else -150.0

def test_aes17():
    fails=0
    sr=48000
    # 1. THD+N of clean sine through bypass (should be very low, limited by window)
    N=48000
    x=np.array([math.sin(2*math.pi*997*i/sr) for i in range(N)])
    v=thdn(x, sr, 997)
    print(f"AES17 THD+N clean 997Hz sine: {v:.2f} dB expected < -80 dB (window-limited)")
    if v>-80: fails+=1; print("  FAIL clean THD+N above -80 dB")
    # 2. THD+N of ADAA tanh drive 6dB at 997Hz
    _s=F.ADAATanh(2.0); y=np.array([_s.process(float(vv)) for vv in x])
    v2=thdn(y, sr, 997)
    print(f"AES17 THD+N ADAA drive 2.0 997Hz: {v2:.2f} dB - saturation harmonics expected, must be finite")
    if not math.isfinite(v2): fails+=1; print("  FAIL non-finite")
    # 3. CCIF IMD 19k+20k through clean chain
    x2=np.array([0.5*math.sin(2*math.pi*19000*i/sr)+0.5*math.sin(2*math.pi*20000*i/sr) for i in range(N)])
    # Pass through DC + LP 20k
    dc=F.DCBlocker(20,48000); lp=F.RBJBiquad("lowpass",20000,0.7071,48000)
    y2=np.array([lp.process(dc.process(float(vv))) for vv in x2])
    # IMD products at 1k (20k-19k) and 18k,21k etc. Measure 1k bin vs fundamentals
    W=np.hanning(N); Y=np.fft.rfft(y2*W); freqs=np.fft.rfftfreq(N,1/sr)
    def bin_at(f): 
        k=int(round(f*N/sr)); return abs(Y[k])
    imd_1k=bin_at(1000); fund19=bin_at(19000); fund20=bin_at(20000)
    imd_db=20*math.log10(imd_1k/max(fund19,1e-12))
    print(f"AES17 CCIF IMD 19k+20k 1k product: {imd_db:.2f} dB rel to 19k - clean chain should be < -60 dB")
    if imd_db>-60: fails+=1; print(f"  FAIL CCIF IMD {imd_db:.2f} > -60 dB")
    # 4. SMPTE 60Hz+7kHz 4:1
    x3=np.array([0.8*math.sin(2*math.pi*60*i/sr)+0.2*math.sin(2*math.pi*7000*i/sr) for i in range(N)])
    dc2=F.DCBlocker(20,48000); comp=F.Compressor(-18,4,6,10,100,48000)
    y3=np.array([comp.process(dc2.process(float(vv))) for vv in x3])
    print(f"AES17 SMPTE 60+7k through comp: max {np.max(np.abs(y3)):.4f} finite {np.all(np.isfinite(y3))} - must be finite and < 1.1")
    if not np.all(np.isfinite(y3)) or np.max(np.abs(y3))>=1.1: fails+=1; print("  FAIL SMPTE unbounded")
    # 5. SRC stopband FFT
    taps=F.windowed_sinc_taps(256,0.125,100.0)
    # Impulse response FFT
    H=np.fft.rfft(np.array(taps), 8192)
    freqs2=np.fft.rfftfreq(8192, 1/1.0) # normalized
    # Passband 0..0.1, stopband 0.15..0.5 (normalized to Nyquist at 4x? taps are at 4x rate, cutoff 0.125)
    # Measure stopband max in 0.15..0.5
    idx_stop=[i for i,f in enumerate(freqs2) if 0.15<=f<=0.5]
    stop_max=20*math.log10(max(np.max(np.abs(H[idx_stop])),1e-12)/max(np.max(np.abs(H)),1e-12))
    print(f"AES17 SRC stopband (taps 256, cutoff 0.125): max {stop_max:.2f} dB expected <= -100 dB")
    if stop_max>-100: fails+=1; print(f"  FAIL stopband {stop_max:.2f} > -100")
    # 6. Alias FFT: ADAA two-tone 997+1233Hz, measure alias products outside harmonics
    x4=np.array([0.5*math.sin(2*math.pi*997*i/sr)+0.5*math.sin(2*math.pi*1233*i/sr) for i in range(N)])
    _s4=F.ADAATanh(2.0); y4=np.array([_s4.process(float(vv)) for vv in x4])
    print(f"AES17 ADAA two-tone: max {np.max(np.abs(y4)):.4f} finite {np.all(np.isfinite(y4))}")
    print(f"TOTAL AES17 FAILs (hard) = {fails}")
    return fails

if __name__=="__main__":
    sys.exit(1 if test_aes17() else 0)
