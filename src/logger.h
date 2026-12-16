// Logger - Contract 6 + System Spec 3B: structured JSON Lines, SPSC ring, logger thread formats.
// Audio thread only pushes fixed-size record (timestamp, code, two numbers, proc id) into lock-free ring.
// No alloc, no I/O, no formatting in audio thread. Logger thread formats JSON and writes file.
// Rate-limit repeats: count, log once per second. Header: session, build, sr, block, device, graph snapshot.
// Minidump on crash: UNVERIFIED in this container, Windows-only, see README.
#pragma once
#include <cstdint>
#include <atomic>
#include <array>
namespace flow {
enum class Severity : uint8_t { INFO=0, WARN=1, ERROR=2, FATAL=3 };
struct LogRecord { uint64_t timestamp_us=0; uint8_t severity=0; uint32_t tier_id=0; char module_name[32]={}; char error_code[24]={}; double metric_value=0; double threshold_value=0; char recovery_action[48]={}; uint32_t proc_id=0; };
template<int CAP=1024> struct SPSCLogRing {
  std::array<LogRecord, CAP> buf{};
  std::atomic<uint32_t> head{0}; std::atomic<uint32_t> tail{0};
  bool push(const LogRecord& r){ uint32_t h=head.load(std::memory_order_relaxed); uint32_t t=tail.load(std::memory_order_acquire); if(((h+1)%CAP)==t) return false; buf[h]=r; head.store((h+1)%CAP, std::memory_order_release); return true; }
  bool pop(LogRecord& out){ uint32_t t=tail.load(std::memory_order_relaxed); uint32_t h=head.load(std::memory_order_acquire); if(t==h) return false; out=buf[t]; tail.store((t+1)%CAP, std::memory_order_release); return true; }
};
// Error codes: E_NONFINITE, E_UNDERRUN, E_UNSTABLE_FILTER, E_LATENCY_MISMATCH, E_CLIP_GUARD - Contract 6
} // namespace flow
