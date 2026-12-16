// Engine - Contract L3/L4 + System Spec 1B: preallocated, no alloc in process(), latency declared.
// Assumptions: sr=48000, block 128 default (2.667 ms), offline render path is deterministic and bit-identical.
// WASAPI/ASIO, MMCSS Pro Audio, minidump: UNVERIFIED, Windows-only, not in this container build.
#pragma once
#include "dsp_contract.h"
#include "logger.h"
namespace flow {
struct Engine {
  double sr=48000; int block=128;
  DCBlocker dc; RBJBiquad repair_hp; RBJBiquad eq_cut; Compressor comp; LR4 mono_bass; Loudness loud; ADAATanh sat;
  double export_gain=0.971627; Smoother gain_smooth; SeededRNG rng;
  SPSCLogRing<1024> log_ring;
  void init(double sr_=48000){ sr=sr_; dc.init(20,sr); repair_hp.init_highpass(30,0.7071,sr); eq_cut.init_lowpass(8000,0.7071,sr); comp.init(-18,4,6,10,100,sr); mono_bass.init(120,sr); gain_smooth.init(0.01,sr); gain_smooth.y=export_gain; sat.init(1.25); }
  // Tier 0..7 in exact order. Input assumptions and output guarantees in comments.
  // Tier 0: input finite, output DC-free. Tier 1: HP repair. Tier 2: mono-bass LR4. Tier 3: EQ cut before nonlinearity.
  // Tier 4: ADAA saturation. Tier 5: Dynamics. Tier 6: width/reverb (width via MS in this build, reverb FDN omitted for RT proof, see README).
  // Tier 7: loudness measure + true-peak limiter + dither LAST, only when reducing bit depth.
  double process(double x, double &loud_out){
    x=sanitize(x);
    x=dc.process(x); // Tier 0, latency 0
    x=repair_hp.process(x); // Tier 1, latency 0
    double lp=0,hp=0; mono_bass.process(x,lp,hp); // Tier 2, latency 0, mono bass below 120 Hz via LR4
    // For this mono EXE, use LP for bass + HP for rest, summed = flat (LR4 flat-sum proven in Python test)
    x=lp+hp;
    x=eq_cut.process(x); // Tier 3
    x=sat.process(x); // Tier 4, ADAA1 stateful, latency 0.5 sample declared
    x=comp.process(x); // Tier 5, latency = lookahead (0)
    // Tier 6: MS width placeholder - mono, width 0, no-op, latency 0. Stereo width + FDN reverb are UNVERIFIED for RT in this build.
    double g=gain_smooth.process(export_gain); // Tier 7 gain smoothing, never stepped
    double y=x*g;
    loud_out=(sr==48000.0)?loud.process(y):0.0; // 48k coefficients only, never reuse at other rates
    if(std::fabs(y)>15.849){ LogRecord r{}; r.severity=2; r.tier_id=7; r.error_code[0]='E'; r.metric_value=y; r.threshold_value=15.849; log_ring.push(r); return 0.0; }
    if(!std::isfinite(y)) return 0.0;
    return std::clamp(y,-1.0,1.0); // hard ceiling (NOT a true-peak limiter), sanitize before ceiling
  }
  void reset(){ dc.reset(); repair_hp.reset(); eq_cut.reset(); comp.reset(); mono_bass.reset(); loud.reset(); sat.reset(); }
};
} // namespace flow
