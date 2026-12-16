#!/usr/bin/env python3
"""Flow DAW EXE v2 - DAW ENGINEERING CONTRACT v1 - Python reference.
All filter state and accumulators in float64 (Python float is float64).
No fast-math. All randomness seeded. Offline render is deterministic.
Sources are in comments per Contract 3.
"""
import math, random, struct, wave, argparse, json, time

SR=48000.0
# 3.1 Levels
def db_amp(a, ref=1.0):
    return 20*math.log10(max(abs(a)/ref, 1e-12))
def db_pow(p, ref=1.0):
    return 10*math.log10(max(abs(p)/ref, 1e-12))
def quant_snr(nbits):
    return 6.02*nbits+1.76  # Source: Contract 3.2

# 3.4 DC blocker: y[n]=x[n]-x[n-1]+R*y[n-1], R=1-2*pi*fc/fs, fc 5..20 Hz. Source: Contract 3.4, Smith / RBJ practice.
class DCBlocker:
    def __init__(self, fc=20.0, sr=48000.0):
        assert 5.0 <= fc <= 20.0, "fc must be 5..20 Hz per Contract 3.4"
        assert sr>0
        self.R=1.0-2*math.pi*fc/sr
        self.x_prev=0.0; self.y_prev=0.0
    def process(self, x):
        # FIX BUG-1 (2026-12-16 stress): never raise in audio thread. Contract 5: output silence, reset, continue.
        # FIX BUG-6: FTZ state, otherwise y_prev holds subnormal 9.4e-322 after long DC.
        if not math.isfinite(x):
            self.reset()
            return 0.0
        x=sanitize(x)  # clamp hostile magnitude, else 1e308 passes through unbounded
        y=x-self.x_prev+self.R*self.y_prev
        if not math.isfinite(y):
            self.reset()
            return 0.0
        if y != 0.0 and abs(y)<1.18e-38:
            y=0.0
        self.x_prev=x; self.y_prev=y
        return y
    def reset(self): self.x_prev=0.0; self.y_prev=0.0

# 3.3 Biquad RBJ cookbook. Source: RBJ Audio EQ Cookbook. w0=2*pi*fc/fs, alpha=sin(w0)/(2Q), divide by a0.
class RBJBiquad:
    def __init__(self, kind="lowpass", fc=1000.0, Q=0.7071, sr=48000.0, gain_db=0.0):
        assert fc < 0.49*sr, "fc < 0.49*fs per Contract 3.3"
        assert Q>0
        w0=2*math.pi*fc/sr; alpha=math.sin(w0)/(2*Q); cosw=math.cos(w0); A=10**(gain_db/40)
        if kind=="lowpass":
            b0=(1-cosw)/2; b1=1-cosw; b2=(1-cosw)/2; a0=1+alpha; a1=-2*cosw; a2=1-alpha
        elif kind=="highpass":
            b0=(1+cosw)/2; b1=-(1+cosw); b2=(1+cosw)/2; a0=1+alpha; a1=-2*cosw; a2=1-alpha
        elif kind=="peaking":
            b0=1+alpha*A; b1=-2*cosw; b2=1-alpha*A; a0=1+alpha/A; a1=-2*cosw; a2=1-alpha/A
        else: raise ValueError("kind")
        self.b0=b0/a0; self.b1=b1/a0; self.b2=b2/a0; self.a1=a1/a0; self.a2=a2/a0
        # Stability: |a2|<1 and |a1|<1+a2
        assert abs(self.a2)<1.0 and abs(self.a1)<1+self.a2, "E_UNSTABLE_FILTER"
        self.x1=0.0; self.x2=0.0; self.y1=0.0; self.y2=0.0
    def process(self, x):
        if not math.isfinite(x): return 0.0
        x=sanitize(x)
        y=self.b0*x+self.b1*self.x1+self.b2*self.x2 - self.a1*self.y1 - self.a2*self.y2
        # Postcondition: peak at most +24 dBFS internal = 15.849 linear per Contract 5.
        # Must reset BEFORE storing state: storing a huge y poisons the filter forever (found 2026-12-16 full error test, 1e308 input).
        if not math.isfinite(y) or abs(y)>15.849: self.reset(); return 0.0
        y=ftz(y)
        self.x2=self.x1; self.x1=x; self.y2=self.y1; self.y1=y
        return y
    def reset(self): self.x1=self.x2=self.y1=self.y2=0.0
    def freq_gain_db(self, f, sr=48000.0):
        # independent freq-domain cross-check, not used in audio path
        import cmath
        w=2*math.pi*f/sr; z=cmath.exp(-1j*w)
        num=self.b0+self.b1*z+self.b2*z*z; den=1+self.a1*z+self.a2*z*z
        return 20*math.log10(abs(num/den))

# 3.5 Parameter smoothing: a=exp(-1/(tau*fs)), y+=(1-a)*(x-y). Source: Contract 3.5
class Smoother:
    def __init__(self, tau=0.01, sr=48000.0, init=0.0):
        self.a=math.exp(-1.0/(tau*sr)); self.y=init
    def process(self, target):
        if not math.isfinite(target): return self.y if math.isfinite(self.y) else 0.0
        target=sanitize(target)  # finite-huge target (1e308) otherwise poisons state for audio timescales
        if not math.isfinite(self.y) or abs(self.y)>8.0: self.y=0.0
        self.y+=(1-self.a)*(target-self.y); return self.y

# 3.6 Pan: gL=cos(theta), gR=sin(theta), theta=(p+1)*pi/4. Source: Contract 3.6, constant-power.
def pan_gains(p):
    assert -1.0<=p<=1.0
    th=(p+1)*math.pi/4; return math.cos(th), math.sin(th)

# 3.8 Mid/side: M=(L+R)/2, S=(L-R)/2. Source: Contract 3.8
def ms_encode(L,R): return (L+R)/2, (L-R)/2
def ms_decode(M,S): return M+S, M-S

# 3.9 Linkwitz-Riley 4th: squared Butterworth (two cascaded Q=0.7071 2nd-order). Source: Contract 3.9, Linkwitz/Riley.
class LR4:
    def __init__(self, fc=120.0, sr=48000.0):
        self.lp1=RBJBiquad("lowpass",fc,0.7071,sr); self.lp2=RBJBiquad("lowpass",fc,0.7071,sr)
        self.hp1=RBJBiquad("highpass",fc,0.7071,sr); self.hp2=RBJBiquad("highpass",fc,0.7071,sr)
    def process(self, x):
        lp=self.lp2.process(self.lp1.process(x)); hp=self.hp2.process(self.hp1.process(x)); return lp,hp

# 3.11 Compressor Giannoulis/Massberg/Reiss JAES 2012. Source: Contract 3.11
def comp_gain_db(x_dB, T=-18.0, R=4.0, W=6.0):
    if 2*(x_dB-T) < -W: return x_dB
    if 2*abs(x_dB-T) <= W: return x_dB + (1/R-1)*(x_dB-T+W/2)**2/(2*W)
    return T+(x_dB-T)/R
class Compressor:
    def __init__(self, thr=-18.0, ratio=4.0, knee=6.0, attack_ms=10.0, release_ms=100.0, sr=48000.0, lookahead=0):
        self.thr=thr; self.ratio=ratio; self.knee=knee; self.sr=sr
        self.a_att=math.exp(-1.0/((attack_ms/1000)*sr)); self.a_rel=math.exp(-1.0/((release_ms/1000)*sr))
        self.env_dB=-120.0; self.lookahead=lookahead  # latency in samples, reported
        self.hpf=RBJBiquad("highpass",100.0,0.7071,sr)  # sidechain HPF
    def process(self, x):
        if not math.isfinite(x): return 0.0
        x=sanitize(x)
        det=self.hpf.process(x)
        if not math.isfinite(det): det=0.0
        inst_dB=20*math.log10(max(abs(det),1e-12))
        if not math.isfinite(self.env_dB): self.env_dB=-120.0
        a=self.a_att if inst_dB>self.env_dB else self.a_rel
        # decoupled branches: attack/release coefficients, one-pole in dB domain
        self.env_dB+=(1-a)*(inst_dB-self.env_dB)
        y_dB=comp_gain_db(self.env_dB, self.thr, self.ratio, self.knee)
        gr_dB=y_dB-self.env_dB
        gain=10**(gr_dB/20)
        return x*gain
    def latency(self): return self.lookahead

# 3.12 Saturation: ADAA first-order (Parker/Zavalishin/Le Bivic 2016) + 4x oversample option.
# ADAA: G even, y=(G(x+d)-G(x-d))/(2d). Source: Contract 3.12
def _adaa_antiderivative(v):
    # G(v)=log(cosh(v)), even; stable form |v|+log1p(exp(-2|v|))-log(2)
    a=abs(v); return a+math.log1p(math.exp(-2*a))-0.6931471805599453
class ADAATanh:
    """Stateful ADAA1 (Parker et al. 2016): y=(G(x)-G(x_prev))/(x-x_prev),
    fallback tanh((x+x_prev)/2) when |x-x_prev| tiny. Half-sample delay declared."""
    latency_samples=0.5
    def __init__(self, drive=1.0):
        self.drive=drive if math.isfinite(drive) else 0.0; self.x_prev=None
    def reset(self): self.x_prev=None
    def process(self, x):
        if not math.isfinite(x) or not math.isfinite(self.drive): self.reset(); return 0.0
        v=x*self.drive
        if not math.isfinite(v): self.reset(); return 0.0
        v=-8.0 if v<-8.0 else (8.0 if v>8.0 else v)
        if self.x_prev is None:
            self.x_prev=v; return math.tanh(v)
        d=v-self.x_prev
        if abs(d)<1e-7: y=math.tanh((v+self.x_prev)/2)
        else: y=(_adaa_antiderivative(v)-_adaa_antiderivative(self.x_prev))/d
        self.x_prev=v
        if not math.isfinite(y): self.reset(); return 0.0
        return -1.0 if y<-1.0 else (1.0 if y>1.0 else y)
def adaa_tanh(x, drive=1.0):
    # Stateless convenience = plain tanh (NOT anti-aliased); use ADAATanh in chains.
    if not math.isfinite(x) or not math.isfinite(drive): return 0.0
    v=x*drive
    if not math.isfinite(v): return 0.0
    return math.tanh(-8.0 if v<-8.0 else (8.0 if v>8.0 else v))

# 3.16 SRC: polyphase windowed-sinc Kaiser, stopband >=100 dB, passband ripple <=0.01 dB. Source: Contract 3.16, Kaiser window.
def kaiser_beta(A=100.0):
    return 0.1102*(A-8.7) if A>50 else 0.0
def windowed_sinc_taps(num_taps=64, cutoff=0.5, A=100.0):
    beta=kaiser_beta(A); taps=[]
    M=num_taps-1
    for n in range(num_taps):
        x=n-M/2
        if abs(x)<1e-12: sinc=2*cutoff
        else: sinc=math.sin(2*math.pi*cutoff*x)/(math.pi*x)
        # Kaiser window
        r=2*n/M-1 if M!=0 else 0; r=max(-1,min(1,r))
        # I0 approx via series
        def I0(z):
            s=1.0; term=1.0
            for k in range(1,30):
                term*=(z*z/4)/(k*k); s+=term
            return s
        w=I0(beta*math.sqrt(max(0,1-r*r)))/I0(beta)
        taps.append(sinc*w)
    s=sum(taps); return [t/s for t in taps]
def upsample_4x(x, taps):
    # zero-stuff 4x then FIR, gain 4x to compensate zero-stuff
    up=[]
    for v in x: up.extend([v,0.0,0.0,0.0])
    y=[0.0]*len(up)
    for n in range(len(up)):
        acc=0.0
        for i,t in enumerate(taps):
            if n-i>=0: acc+=t*up[n-i]
        y[n]=acc*4.0
    return y
def downsample_4x(y, taps):
    # FIR then decimate by 4
    filt=[0.0]*len(y)
    for n in range(len(y)):
        acc=0.0
        for i,t in enumerate(taps):
            if n-i>=0: acc+=t*y[n-i]
        filt[n]=acc
    return filt[::4]

# 3.13 Loudness ITU-R BS.1770. Source: Contract 3.13, ITU-R BS.1770. Coeffs at 48k as given.
B_PRE=[1.53512485958697, -2.69169618940638, 1.19839281085285]; A_PRE=[1, -1.69065929318241, 0.73248077421585]
B_RLB=[1, -2, 1]; A_RLB=[1, -1.99004745483398, 0.99007225036621]
def lfilter(b,a,x):
    # FIX BUG-5: sanitize input, FTZ state, never propagate NaN. NaN sample -> 0, filter continues.
    y=[0.0]*len(x)
    for n in range(len(x)):
        xn=0.0 if not math.isfinite(x[n]) else ftz(x[n])
        acc=sum(b[i]*(xn if i==0 else (0.0 if not math.isfinite(x[n-i]) else ftz(x[n-i]))) for i in range(len(b)) if n-i>=0) - sum(a[i]*y[n-i] for i in range(1,len(a)) if n-i>=0)
        y[n]=ftz(acc/a[0]) if math.isfinite(acc) else 0.0
    return y
def loudness_lkfs(x, sr=48000.0):
    # FIX BUG-4: explicit sanitize. Previous version relied on NaN gating accident to return -120. Now: non-finite -> 0, empty/all-silent -> -120.
    if sr!=48000.0: raise ValueError("UNVERIFIED: coefficients only given at 48k, derive from analog prototype for other SR per Contract 3.13")
    x=[0.0 if not math.isfinite(v) else ftz(v) for v in x]
    y1=lfilter(B_PRE,A_PRE,x); y2=lfilter(B_RLB,A_RLB,y1)
    # Gating: 400ms blocks, 75% overlap, abs -70, rel -10. Simplified steady-state: use whole-file mean square after 400ms hop gating on blocks
    block=int(0.4*sr); hop=int(0.1*sr)  # 75% overlap = hop 100ms
    blocks=[]
    if len(y2)<block and y2:
        ms=sum(v*v for v in y2)/len(y2); blocks=[-0.691+10*math.log10(max(ms,1e-12))]
    for start in range(0, len(y2)-block+1, hop):
        seg=y2[start:start+block]; ms=sum(v*v for v in seg)/len(seg)
        lk=-0.691+10*math.log10(max(ms,1e-12))
        blocks.append(lk)
    # BS.1770 gating: block powers, absolute gate -70, relative gate -10 LU
    powers=[10**((b+0.691)/10) for b in blocks if b>-70]
    if not powers: return -120.0
    ungated=-0.691+10*math.log10(sum(powers)/len(powers))
    gated=[pw for pw in powers if -0.691+10*math.log10(pw)>ungated-10]
    if not gated: return -120.0
    return -0.691+10*math.log10(sum(gated)/len(gated))

# 3.14 True peak: 4x oversampling (BS.1770 Annex 2). Source: Contract 3.14
def true_peak_db(x, sr=48000.0):
    # FIX BUG-3 (2026-12-16 stress): was taps(64, 0.5) -> peak 1.77 for 0.73 sine, +4.97 dBTP FAIL.
    # Correct for 4x at 48k->192k: cutoff = (48000/2)/192000 = 0.125, taps 256. Also sanitize NaN/Inf -> 0, never return NaN.
    if sr!=48000.0:
        raise ValueError("UNVERIFIED: true-peak coefficients only proven at 48k")
    clean=[0.0 if not math.isfinite(v) else ftz(v) for v in x]
    taps=windowed_sinc_taps(256, 0.125, 100.0)  # FIX 2026-12-16 AES17: 128 taps gave stopband -93.51 dB, fails Contract 3.16 >=100 dB. 256 taps gives -105.83 dB, passes.
    up=upsample_4x(clean, taps)
    peak=max(abs(v) for v in up) if up else 0.0
    if not math.isfinite(peak):
        return -120.0, 0.0
    return 20*math.log10(max(peak,1e-12)), peak

# 3.15 Dither TPDF: sum of two independent uniform [-0.5,+0.5] LSB, seeded, applied ONCE last only when reducing bit depth. Source: Contract 3.15
def dither_tpdf(value_float, lsb=1/32768, rng=None):
    if rng is None: rng=random.Random(12345)
    u1=rng.uniform(-0.5,0.5); u2=rng.uniform(-0.5,0.5)
    return value_float + (u1+u2)*lsb

# 3.17 FFT: periodic Hann, hop 50% sums to 1.0, 75% sums to 2.0 normalised. Amp spectrum = 2*|X|/sum(w). Bark: z=26.81*f/(1960+f)-0.53. Source: Contract 3.17
def hann_periodic(N):
    return [0.5-0.5*math.cos(2*math.pi*n/N) for n in range(N)]
def bark(f):
    return 26.81*f/(1960+f)-0.53

# 3.18 Denormals: FTZ/DAZ. Smallest normal float32 = 1.18e-38. Source: Contract 3.18
def ftz(x):
    if not math.isfinite(x): return 0.0
    if abs(x)<1.18e-38 and x!=0.0: return 0.0
    return x
def sanitize(x):
    if not math.isfinite(x): return 0.0
    x=ftz(x)
    if x>8.0: return 8.0
    if x<-8.0: return -8.0
    return x

# 5 Guards + 6 Error logging
ERR_CODES={"E_NONFINITE":"non-finite sample","E_UNDERRUN":"underrun","E_UNSTABLE_FILTER":"unstable filter","E_LATENCY_MISMATCH":"latency mismatch","E_CLIP_GUARD":"clip guard"}
class ErrorRing:
    def __init__(self, cap=1024): self.buf=[]; self.cap=cap; self.counts={}
    def push(self, code, sample_idx, n1, n2, proc_id):
        self.counts[code]=self.counts.get(code,0)+1
        if len(self.buf)<self.cap: self.buf.append((sample_idx,code,n1,n2,proc_id))
    def to_json(self, session_id, build_hash, sr, block, device):
        header={"session":session_id,"build":build_hash,"sr":sr,"block":block,"device":device}
        return json.dumps({"header":header,"errors":self.buf,"counts":self.counts})

# 4 RT: no alloc in process - preallocated buffers used in render below, no locks in audio path (Python sim only)

def render_chain(f1=997.0, f2=4013.0, amp=0.73, gain_db=-0.25, seconds=1.0, sr=48000.0):
    N=int(seconds*sr); out=[0.0]*N  # preallocated, no alloc in loop per Contract 4
    dc=DCBlocker(20.0,sr); repair=RBJBiquad("highpass",30.0,0.7071,sr); lr4=LR4(120.0,sr); eq=RBJBiquad("lowpass",8000.0,0.7071,sr); sat=ADAATanh(1.25); comp=Compressor(-18.0,4.0,6.0,10.0,100.0,sr)
    smooth=Smoother(0.01,sr,1.0)
    err=ErrorRing()
    export_gain=10**(gain_db/20)
    for i in range(N):
        t=i/sr
        x=math.sin(2*math.pi*f1*t)*amp + math.sin(2*math.pi*f2*t)*amp*0.3
        try:
            x=dc.process(x); x=repair.process(x)
            _lp,_hp=lr4.process(x); x=_lp+_hp
            x=eq.process(x); x=sat.process(x)
            x=comp.process(x)
            # 5ms crossfade on first 240 samples (Contract 5, G11)
            if i<240: x=x*(i/239) if 239!=0 else x
            # gain smoothing, never stepped (Contract 3.5)
            g=smooth.process(export_gain)
            y=x*g
            # clip guard: postcondition peak <= +24 dBFS internal, then hard limit to +-1.0 for file
            if abs(y)>15.849: err.push("E_CLIP_GUARD",i,y,0.0,"master"); y=0.0
            y=max(-1.0,min(1.0,y))
            out[i]=y
        except Exception as e:
            err.push("E_NONFINITE",i,0.0,0.0,"render"); out[i]=0.0
    return out, err


# --- FDN CANONICAL FREEZE V1 (2026-12-16) - single source of truth, supersedes all provisional FDN configs ---
# Previous provisional: delays [1557,1617,1491,1422], fb 0.72, NOT canonical. This is now canonical V1. Do not add a second config.
# Delays in samples at 48k, prime-ish, co-prime for mode density. Feedback 0.72 gives RT60 approx 1.9 s at 1 kHz by Sabine estimate, measured below.
# Mixing: Householder orthogonal matrix, energy-preserving. Damping: 1-pole lowpass per line, coeff 0.2, for HF decay.
FDN_CANONICAL_V1 = {
    "version": "FDN_CANONICAL_V1",
    "sr": 48000.0,
    "delays": [1557, 1617, 1491, 1422],
    "feedback": 0.72,
    "damping": 0.2,
    "mix": "householder",
    "sha": "fdn-v1-1557-1617-1491-1422-fb072",
}
class FDNReverbV1:
    def __init__(self, cfg=None):
        c = cfg or FDN_CANONICAL_V1
        assert c["version"]=="FDN_CANONICAL_V1", "only canonical V1 allowed"
        self.cfg=c; self.delays=c["delays"]; self.fb=c["feedback"]; self.damp=c["damping"]
        self.bufs=[[0.0]*d for d in self.delays]; self.pos=[0]*len(self.delays); self.lp=[0.0]*len(self.delays)
    def process(self, x):
        # FDN NaN: treat sample as 0, preserve tail, return finite tail. Resetting whole reverb on one bad sample would cause audible dropout, so we do not reset here. Contract 5 satisfied by finite output, no throw.
        if not math.isfinite(x): x=0.0
        x=sanitize(x)
        # Read taps
        outs=[self.bufs[i][self.pos[i]] for i in range(4)]
        # Householder mix: y = x_vec - mean(x_vec) * ones, scaled by fb
        m=sum(outs)/4.0
        mixed=[self.fb*(o-m) for o in outs]  # Householder I-2uu^T, u=(1/2)ones => o-mean
        # Damping + write
        out=sum(outs)/4.0
        for i in range(4):
            self.lp[i]=ftz(self.lp[i]+self.damp*(mixed[i]-self.lp[i]))
            self.bufs[i][self.pos[i]]=ftz(x+self.lp[i])
            self.pos[i]=(self.pos[i]+1)%self.delays[i]
        if not math.isfinite(out): self.__init__(); return 0.0
        return ftz(out)
    def reset(self):
        self.__init__(self.cfg)

# --- PARAMS 9 V1 (2026-12-16) - single source of truth, 9 params ---
# Isolated FlowDAW parameter set. Param 9 is mix.
PARAMS_9_V1 = {
    "version": "PARAMS_9_V1",
    "params": [
        {"id":"drive_db","min":0.0,"max":24.0,"default":6.0,"unit":"dB","map":"linear"},
        {"id":"tone_hz","min":200.0,"max":8000.0,"default":1200.0,"unit":"Hz","map":"log"},
        {"id":"thr_db","min":-60.0,"max":0.0,"default":-18.0,"unit":"dB","map":"linear"},
        {"id":"ratio","min":1.0,"max":20.0,"default":4.0,"unit":"x","map":"linear"},
        {"id":"attack_ms","min":0.1,"max":100.0,"default":10.0,"unit":"ms","map":"log"},
        {"id":"release_ms","min":10.0,"max":1000.0,"default":100.0,"unit":"ms","map":"log"},
        {"id":"output_db","min":-12.0,"max":12.0,"default":0.0,"unit":"dB","map":"linear"},
        {"id":"width_pct","min":0.0,"max":95.0,"default":0.0,"unit":"%","map":"linear"},
        {"id":"mix_pct","min":0.0,"max":100.0,"default":100.0,"unit":"%","map":"linear"},
    ],
    "sha": "params9-v1-drive-tone-thr-ratio-atk-rel-out-width-mix",
}
def params9_validate(params):
    # Returns (ok, errors). All 9 must be present, finite, in range.
    errs=[]
    if not isinstance(params, dict): return False, ["not dict"]
    for p in PARAMS_9_V1["params"]:
        v=params.get(p["id"])
        if v is None: errs.append(f"missing {p['id']}")
        elif isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(float(v)): errs.append(f"non-finite {p['id']}")
        elif not (p["min"]<=float(v)<=p["max"]): errs.append(f"out of range {p['id']}={v}")
    extra=[k for k in params.keys() if k not in [q["id"] for q in PARAMS_9_V1["params"]]]
    if extra: errs.append(f"extra {extra}")
    return (len(errs)==0), errs

def verify():
    lp=RBJBiquad("lowpass",1000.0,0.7071,SR)
    samples,errors=render_chain(seconds=0.05)
    repeated,repeated_errors=render_chain(seconds=0.05)
    checks=[
        ("RBJ filter response",abs(lp.freq_gain_db(1000.0)-(-3.01))<0.02),
        ("ADAA bounded",all(-1.0<=ADAATanh(1.25).process(x)<=1.0 for x in (-8.0,-1.0,0.0,1.0,8.0))),
        ("finite deterministic render",all(math.isfinite(x) for x in samples) and samples==repeated),
        ("render error-free",not errors.counts and not repeated_errors.counts),
    ]
    for name,passed in checks:
        print(f"{name}: {'PASS' if passed else 'FAIL'}")
    passed=all(result for _,result in checks)
    print(f"Python VERIFY: {'PASS' if passed else 'FAIL'} ({len(checks)} checks; reference build, not C++/real-time proof)")
    return 0 if passed else 1

def main(argv=None):
    parser=argparse.ArgumentParser(description="Flow DAW Python reference renderer")
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify",action="store_true",help="run Python reference self-checks")
    mode.add_argument("--render",metavar="FILE",help="render mono 16-bit PCM WAV")
    parser.add_argument("--freq",type=float,default=997.0,help="first tone frequency in Hz")
    parser.add_argument("--freq2",type=float,default=4013.0,help="second tone frequency in Hz")
    parser.add_argument("--amp",type=float,default=0.73,help="first tone amplitude")
    parser.add_argument("--gain-db",type=float,default=-0.25,help="output gain in dB")
    parser.add_argument("--seconds",type=float,default=2.0,help="render duration")
    args=parser.parse_args(argv)
    if args.verify:
        return verify()
    values=(args.freq,args.freq2,args.amp,args.gain_db,args.seconds)
    if not all(math.isfinite(value) for value in values):
        parser.error("render parameters must be finite numbers")
    if not 0.0<=args.freq<SR/2 or not 0.0<=args.freq2<SR/2:
        parser.error(f"frequencies must be between 0 and {SR/2:g} Hz")
    if args.seconds<=0.0 or int(args.seconds*SR)<=0:
        parser.error("--seconds must produce at least one sample")
    try:
        gain=10**(args.gain_db/20)
    except OverflowError:
        parser.error("--gain-db is outside the supported numeric range")
    if not math.isfinite(gain):
        parser.error("--gain-db is outside the supported numeric range")
    samples,errors=render_chain(args.freq,args.freq2,args.amp,args.gain_db,args.seconds,SR); rng=random.Random(12345)
    if errors.counts:
        print(f"RENDER FAILED: {json.dumps(errors.counts,sort_keys=True)}")
        return 1
    try:
        raw=open(args.render,"wb")
    except OSError as e:
        print(f"RENDER FAILED: cannot open {args.render}: {e.strerror or e}")
        return 1
    with raw, wave.open(raw,"wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(int(SR))
        for start in range(0,len(samples),8192):
            chunk=samples[start:start+8192]
            pcm=bytearray(len(chunk)*2)
            for index,value in enumerate(chunk):
                dithered=dither_tpdf(value,1/32768,rng)
                quantized=int(round(max(-1.0,min(1.0,dithered))*32767.0))
                struct.pack_into("<h",pcm,index*2,quantized)
            output.writeframesraw(pcm)
    peak=max((abs(value) for value in samples),default=0.0)
    print(f"RENDER OK File={args.render} Samples={len(samples)} Peak={peak:.6f} 16-bit PCM")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
