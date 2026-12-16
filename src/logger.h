// SPSC ring of fixed-size records only. NO logger thread, JSON formatting,
// rate-limiting, session header, or consumer is implemented; overflow drops
// are counted in `dropped`. Usable capacity is CAP-1. Minidump UNVERIFIED.
#pragma once
#include <cstdint>
#include <atomic>
#include <array>
namespace flow {
enum class Severity : uint8_t { INFO=0, WARN=1, ERROR=2, FATAL=3 };
struct LogRecord { uint64_t timestamp_us=0; uint8_t severity=0; uint32_t tier_id=0; char module_name[32]={}; char error_code[24]={}; double metric_value=0; double threshold_value=0; char recovery_action[48]={}; uint32_t proc_id=0; };
template<int CAP=1024> struct SPSCLogRing {
  static_assert(CAP>=2, "SPSCLogRing capacity must be >= 2");
  std::array<LogRecord, CAP> buf{};
  alignas(64) std::atomic<uint32_t> head{0};
  alignas(64) std::atomic<uint32_t> tail{0};
  std::atomic<uint64_t> dropped{0};
  bool push(const LogRecord& r){ uint32_t h=head.load(std::memory_order_relaxed); uint32_t t=tail.load(std::memory_order_acquire); if(((h+1)%CAP)==t){ dropped.fetch_add(1,std::memory_order_relaxed); return false; } buf[h]=r; head.store((h+1)%CAP, std::memory_order_release); return true; }
  bool pop(LogRecord& out){ uint32_t t=tail.load(std::memory_order_relaxed); uint32_t h=head.load(std::memory_order_acquire); if(t==h) return false; out=buf[t]; tail.store((t+1)%CAP, std::memory_order_release); return true; }
  void clear(){ head.store(0); tail.store(0); dropped.store(0); }
};
// Error codes: E_NONFINITE, E_UNDERRUN, E_UNSTABLE_FILTER, E_LATENCY_MISMATCH, E_CLIP_GUARD - Contract 6
} // namespace flow
