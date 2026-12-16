// Flow DAW EXE v2 - DAW ENGINEERING CONTRACT v1 + SYSTEM SPEC Tier 0-7
// Tier order in engine.h: 0 DC -> 1 HP repair -> 2 LR4 sum -> 3 EQ cut
// -> 4 ADAA saturation -> 5 dynamics -> 6 no-op (mono) -> 7 gain/ceiling.
// This file: pure DSP primitives, no I/O. No explicit allocation/locks/I/O
// in process() source; not noexcept, RT timing/lock-freedom unproven.
// Precision: filter state and accumulators in float64 (double). Source: Contract 3.2
// No fast-math: build with /fp:precise (MSVC) or -fno-fast-math (MinGW). Source: Contract 7
#pragma once
#include <cmath>
#include <algorithm>
#include <array>
#include <cstdint>
#include <limits>
namespace flow {
// 3.1 Levels: dB=20*log10(|a|/ref) amplitude, 10*log10(P/ref) power. Guard log10(max(x,1e-12)).
inline double db_amp(double a, double ref=1.0){ if(!std::isfinite(a)||!std::isfinite(ref)||ref<=0) return -240.0; return 20.0*std::log10(std::max(std::fabs(a)/ref, 1e-12)); }
inline double db_pow(double p, double ref=1.0){ if(!std::isfinite(p)||p<0||!std::isfinite(ref)||ref<=0) return -240.0; return 10.0*std::log10(std::max(p/ref, 1e-12)); }
// 3.18 Denormals: FTZ/DAZ. float32 smallest normal 1.18e-38. NaN/Inf never leave processor.
inline double ftz(double x){ if(!std::isfinite(x)) return 0.0; if(std::fabs(x)<1.18e-38 && x!=0.0) return 0.0; return x; }
inline double sanitize(double x){ if(!std::isfinite(x)) return 0.0; x=ftz(x); if(x>8.0) return 8.0; if(x<-8.0) return -8.0; return x; }
// 3.4 DC blocker Tier 0: y[n]=x[n]-x[n-1]+R*y[n-1], R=1-2*pi*fc/fs, fc 5..20 Hz. Source: Contract 3.4
struct DCBlocker { double R=0.0; double x_prev=0.0; double y_prev=0.0; bool valid=false;
  bool init(double fc,double sr){ valid=std::isfinite(fc)&&std::isfinite(sr)&&fc>=5.0&&fc<=20.0&&sr>0&&fc<0.49*sr; R=valid?1.0-2.0*3.141592653589793*fc/sr:0.0; reset(); return valid; }
  double process(double x){ if(!valid) return 0.0; x=sanitize(x); double y=x-x_prev+R*y_prev; if(!std::isfinite(y)){ reset(); return 0.0; } x_prev=x; y_prev=ftz(std::clamp(y,-8.0,8.0)); return sanitize(y); } void reset(){ x_prev=0; y_prev=0; } };
// 3.3 RBJ biquad: w0=2*pi*fc/fs, alpha=sin(w0)/(2Q), divide by a0. Stability |a2|<1, |a1|<1+a2. Source: RBJ Cookbook
struct RBJBiquad { double b0=0,b1=0,b2=0,a1=0,a2=0; double x1=0,x2=0,y1=0,y2=0; bool stable=false;
  bool params_ok(double fc,double Q,double sr){ return std::isfinite(fc)&&std::isfinite(Q)&&std::isfinite(sr)&&sr>0&&fc>0&&fc<0.49*sr&&Q>0&&Q<=50.0; }
  void init_lowpass(double fc,double Q,double sr){ if(!params_ok(fc,Q,sr)){ stable=false; reset(); return; } double w0=2*3.141592653589793*fc/sr; double alpha=std::sin(w0)/(2*Q); double cw=std::cos(w0); double a0=1+alpha; b0=(1-cw)/2/a0; b1=(1-cw)/a0; b2=(1-cw)/2/a0; a1=-2*cw/a0; a2=(1-alpha)/a0; stable=(std::fabs(a2)<1 && std::fabs(a1)<1+a2); }
  void init_highpass(double fc,double Q,double sr){ if(!params_ok(fc,Q,sr)){ stable=false; reset(); return; } double w0=2*3.141592653589793*fc/sr; double alpha=std::sin(w0)/(2*Q); double cw=std::cos(w0); double a0=1+alpha; b0=(1+cw)/2/a0; b1=-(1+cw)/a0; b2=(1+cw)/2/a0; a1=-2*cw/a0; a2=(1-alpha)/a0; stable=(std::fabs(a2)<1 && std::fabs(a1)<1+a2); }
  double process(double x){ if(!stable) return 0.0; x=sanitize(x); double y=b0*x+b1*x1+b2*x2-a1*y1-a2*y2; if(!std::isfinite(y)||std::fabs(y)>15.849){ reset(); return 0.0; } x2=x1; x1=x; y2=y1; y1=ftz(y); return sanitize(y); } void reset(){ x1=x2=y1=y2=0; } };
// 3.5 Smoothing: a=exp(-1/(tau*fs)), y+=(1-a)*(x-y). Source: Contract 3.5
struct Smoother { double a=0; double y=0; double limit=8.0; bool valid=false;
  bool init(double tau,double sr,double limit_=8.0){ valid=std::isfinite(tau)&&tau>0&&std::isfinite(sr)&&sr>0&&std::isfinite(limit_)&&limit_>0; limit=valid?limit_:8.0; a=valid?std::exp(-1.0/(tau*sr)):0.0; y=0; return valid; }
  double process(double t){ if(!valid) return 0.0; if(!std::isfinite(t)) return std::isfinite(y)?y:0.0; t=std::clamp(ftz(t),-limit,limit); if(!std::isfinite(y)||std::fabs(y)>limit) y=0; y=ftz(y+(1-a)*(t-y)); return std::isfinite(y)?y:0.0; }
  void reset(double v=0.0){ y=std::isfinite(v)?std::clamp(v,-limit,limit):0.0; } };
// 3.6 Pan constant-power: gL=cos(theta), gR=sin(theta), theta=(p+1)*pi/4. Centre -3.01 dB/ch. Source: Contract 3.6
inline void pan_gains(double p,double &gL,double &gR){ p=std::isfinite(p)?std::clamp(p,-1.0,1.0):0.0; double th=(p+1)*3.141592653589793/4; gL=std::cos(th); gR=std::sin(th); }
// 3.8 Mid/Side: M=(L+R)/2, S=(L-R)/2, L=M+S, R=M-S. Roundtrip null <=-140 dBFS float64.
inline void ms_encode(double L,double R,double &M,double &S){ L=sanitize(L); R=sanitize(R); M=(L+R)*0.5; S=(L-R)*0.5; } inline void ms_decode(double M,double S,double &L,double &R){ M=sanitize(M); S=sanitize(S); L=M+S; R=M-S; }
// 3.9 LR4: squared Butterworth, two cascaded Q=0.7071. Low+High sum flat magnitude.
struct LR4 { RBJBiquad lp1,lp2,hp1,hp2; void init(double fc,double sr){ lp1.init_lowpass(fc,0.7071,sr); lp2.init_lowpass(fc,0.7071,sr); hp1.init_highpass(fc,0.7071,sr); hp2.init_highpass(fc,0.7071,sr); } void process(double x,double &lp,double &hp){ lp=lp2.process(lp1.process(x)); hp=hp2.process(hp1.process(x)); } void reset(){ lp1.reset(); lp2.reset(); hp1.reset(); hp2.reset(); } };
// 3.11 Compressor Giannoulis/Massberg/Reiss JAES 2012: knee W, y=x if 2(x-T)<-W, y=x+(1/R-1)*(x-T+W/2)^2/(2W) if 2|x-T|<=W, y=T+(x-T)/R if 2(x-T)>W. Detector a=exp(-1/(tau*fs)), decoupled.
inline double comp_gain_db(double x_dB,double T,double R,double W){ if(!std::isfinite(x_dB)||!std::isfinite(T)||!std::isfinite(R)||!std::isfinite(W)||R<1.0||W<0.0) return x_dB; if(W==0.0) return x_dB<=T?x_dB:T+(x_dB-T)/R; if(2*(x_dB-T)<-W) return x_dB; if(2*std::fabs(x_dB-T)<=W) return x_dB+(1.0/R-1.0)*(x_dB-T+W/2)*(x_dB-T+W/2)/(2*W); return T+(x_dB-T)/R; }
struct Compressor { double thr=-18,R=4,W=6; double a_att=0,a_rel=0; double env_dB=-120; RBJBiquad hpf; int lookahead=0;   bool valid=false;
  bool init(double T,double ratio,double knee,double att_ms,double rel_ms,double sr){ valid=std::isfinite(T)&&std::isfinite(ratio)&&ratio>=1.0&&std::isfinite(knee)&&knee>=0&&std::isfinite(att_ms)&&att_ms>0&&std::isfinite(rel_ms)&&rel_ms>0&&std::isfinite(sr)&&sr>0; thr=T; R=ratio; W=knee; a_att=valid?std::exp(-1.0/((att_ms/1000)*sr)):0.0; a_rel=valid?std::exp(-1.0/((rel_ms/1000)*sr)):0.0; hpf.init_highpass(100,0.7071,sr); valid=valid&&hpf.stable; reset(); return valid; }   double process(double x){ if(!valid) return 0.0; x=sanitize(x); double det=hpf.process(x); double inst=db_amp(det); double a=(inst>env_dB)?a_att:a_rel; if(!std::isfinite(env_dB)) env_dB=-120.0; env_dB=std::clamp(env_dB+(1-a)*(inst-env_dB),-240.0,24.0); double y_dB=comp_gain_db(env_dB,thr,R,W); double gr=y_dB-env_dB; return sanitize(x*std::pow(10.0,gr/20.0)); } int latency() const { return lookahead; } void reset(){ env_dB=-120; hpf.reset(); } };
// 3.12 ADAA1 Parker/Zavalishin/Le Bivic 2016: y=(G(v)-G(v_prev))/(v-v_prev), G=log(cosh) even.
inline double adaa_antiderivative(double v){ double a=std::fabs(v); return a+std::log1p(std::exp(-2*a))-0.6931471805599453; }
struct ADAATanh { double drive=1.0; double x_prev=0.0; bool primed=false; static constexpr double latency_samples=0.5;
  void init(double d){ drive=(std::isfinite(d)&&d>=0)?d:0.0; primed=false; }
  void reset(){ primed=false; }
  double process(double x){ if(!std::isfinite(x)||!std::isfinite(drive)){ reset(); return 0.0; } double v=x*drive; if(!std::isfinite(v)){ reset(); return 0.0; } v=std::clamp(v,-8.0,8.0);
    if(!primed){ x_prev=v; primed=true; return std::tanh(v); }
    double d=v-x_prev; double y=(std::fabs(d)<1e-7)?std::tanh((v+x_prev)/2):(adaa_antiderivative(v)-adaa_antiderivative(x_prev))/d; x_prev=v;
    if(!std::isfinite(y)){ reset(); return 0.0; } return std::clamp(y,-1.0,1.0); } };
// 3.16 SRC: C++ has kaiser_beta only, no SRC implementation. Python taps measured:
 // passband 0-0.10 ripple <0.001 dB, stopband 0.15-0.5 max -105.8 dB (256 taps, cutoff 0.125).
inline double kaiser_beta(double A){ if(!std::isfinite(A)||A<0) return 0.0; if(A>50) return 0.1102*(A-8.7); if(A>=21) return 0.5842*std::pow(A-21,0.4)+0.07886*(A-21); return 0.0; }
// 3.13 Loudness ITU-R BS.1770-5 at 48k: pre-filter b,a + RLB b,a as given in Contract 3.13. Other SR: derive from analog prototype, never reuse 48k numbers.
struct Loudness { double pre_x1=0,pre_x2=0,pre_y1=0,pre_y2=0; double rlb_x1=0,rlb_x2=0,rlb_y1=0,rlb_y2=0;
  double process(double x){ x=sanitize(x);
    if(!std::isfinite(pre_x1+pre_x2+pre_y1+pre_y2+rlb_x1+rlb_x2+rlb_y1+rlb_y2)||std::fabs(pre_y1)>1e6||std::fabs(rlb_y1)>1e6) reset();
    double ypre=1.53512485958697*x-2.69169618940638*pre_x1+1.19839281085285*pre_x2+1.69065929318241*pre_y1-0.73248077421585*pre_y2;
    double y=ypre-2*rlb_x1+rlb_x2+1.99004745483398*rlb_y1-0.99007225036621*rlb_y2;
    if(!std::isfinite(ypre)||!std::isfinite(y)){ reset(); return 0.0; }
    pre_x2=pre_x1; pre_x1=x; pre_y2=pre_y1; pre_y1=ftz(ypre);
    rlb_x2=rlb_x1; rlb_x1=ftz(ypre); rlb_y2=rlb_y1; rlb_y1=ftz(y);
    return sanitize(y); }
  void reset(){ pre_x1=pre_x2=pre_y1=pre_y2=rlb_x1=rlb_x2=rlb_y1=rlb_y2=0; } };
// 3.15 Dither TPDF seeded: sum of two uniform [-0.5,+0.5] LSB, applied ONCE last only when reducing bit depth.
struct SeededRNG { uint64_t s=12345; double uniform(){ s=s*6364136223846793005ULL+1442695040888963407ULL; return double((s>>11)&((1ULL<<53)-1))/9007199254740992.0-0.5; } };
// 3.10 Comb: notches at f=(2k+1)/(2d), first notch 1/(2d). Parallel paths must be latency-compensated to sample, prove with null test.
// Latency: ADAA1 declared 0.5 sample; compressor lookahead 0 (no delay line);
 // IIR stages have frequency-dependent group delay, not zero latency. No total
 // engine latency is computed. Python 4x up+down FIR (256 taps) delay 63.75
 // samples at 48k, not in the chain.
} // namespace flow
