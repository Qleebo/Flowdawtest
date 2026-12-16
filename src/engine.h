// Engine: sample-by-sample Tier 0..7 chain, preallocated state, no explicit
// allocation/locks/I/O in process() source. Block size declared but unused.
// WASAPI/ASIO, MMCSS, minidump, RT timing: UNVERIFIED, Windows-only.
#pragma once
#include "dsp_contract.h"
#include "logger.h"
#include <cstring>
namespace flow {
struct Engine {
  double sr=48000; int block=128;
  DCBlocker dc; RBJBiquad repair_hp; RBJBiquad eq_cut; Compressor comp; LR4 mono_bass; Loudness loud; ADAATanh sat;
  double export_gain=0.971627; Smoother gain_smooth; SeededRNG rng;
  SPSCLogRing<1024> log_ring;
  bool initialized=false;
  uint64_t clipped_samples=0;
  bool init(double sr_=48000){
    initialized=false;
    if(!std::isfinite(sr_)||sr_<32000.0) return false; // fixed 8 kHz EQ needs sr>16.3k; 32k floor declared
    sr=sr_;
    bool ok=dc.init(20,sr);
    repair_hp.init_highpass(30,0.7071,sr); ok=ok&&repair_hp.stable;
    eq_cut.init_lowpass(8000,0.7071,sr); ok=ok&&eq_cut.stable;
    ok=comp.init(-18,4,6,10,100,sr)&&ok;
    mono_bass.init(120,sr); ok=ok&&mono_bass.lp1.stable&&mono_bass.hp1.stable;
    ok=gain_smooth.init(0.01,sr,16.0)&&ok; // gain range to +24 dB, not audio +-8
    sat.init(1.25);
    export_gain=0.971627;
    reset();
    initialized=ok;
    return ok;
  }
  // Tier 0 DC, 1 HP repair, 2 LR4 lp+hp sum (mono; nothing mono-izes bass,
  // no stereo path), 3 EQ cut before nonlinearity, 4 ADAA1 (0.5 sample
  // declared), 5 dynamics (lookahead 0), 6 no-op in this build,
  // 7 smoothed gain + hard ceiling +-1.0 (NOT a true-peak limiter).
  // loud_out: K-weighted sample at 48 kHz only; 0.0 at other rates
  // (coefficients never reused). Integrated/gated LKFS is Python-only.
  double process(double x, double &loud_out){
    loud_out=0.0;
    if(!initialized) return 0.0;
    x=sanitize(x);
    x=dc.process(x);
    x=repair_hp.process(x);
    double lp=0,hp=0; mono_bass.process(x,lp,hp);
    x=lp+hp;
    x=eq_cut.process(x);
    x=sat.process(x);
    x=comp.process(x);
    double g=gain_smooth.process(export_gain);
    double y=x*g;
    if(!std::isfinite(y)) return 0.0;
    loud_out=(sr==48000.0)?loud.process(std::clamp(y,-1.0,1.0)):0.0;
    if(std::fabs(y)>1.0){
      clipped_samples++;
      if(clipped_samples==1){
        LogRecord r{}; r.severity=2; r.tier_id=7;
        std::strncpy(r.module_name,"master",sizeof(r.module_name)-1);
        std::strncpy(r.error_code,"E_CLIP_GUARD",sizeof(r.error_code)-1);
        std::strncpy(r.recovery_action,"hard_ceiling",sizeof(r.recovery_action)-1);
        r.metric_value=y; r.threshold_value=1.0;
        log_ring.push(r); // overflow counted in log_ring.dropped
      }
    }
    if(std::fabs(y)>15.849) return 0.0;
    return std::clamp(y,-1.0,1.0);
  }
  void reset(){
    dc.reset(); repair_hp.reset(); eq_cut.reset(); comp.reset();
    mono_bass.reset(); loud.reset(); sat.reset();
    gain_smooth.reset(export_gain);
    rng.s=12345; log_ring.clear(); clipped_samples=0;
  }
};
} // namespace flow
