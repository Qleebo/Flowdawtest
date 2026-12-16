#!/usr/bin/env python3
"""Hostile-input regression tests (2026-12-16 full error test).
Found: RBJ state poisoning after 1e308, Smoother NaN poisoning,
Python traceback on unwritable render path. All must stay fixed."""
import math, os, subprocess, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import FlowDAW as F

fails = 0
def ck(name, cond):
    global fails
    print(f"{name}: {'PASS' if cond else 'FAIL'}")
    if not cond: fails += 1

HOSTILE = [float("nan"), float("inf"), -float("inf"), 0.0, 1.0, -1.0,
           1e308, -1e308, 1e-320, 5e-324, 100.0]
for name, make in [("DC", F.DCBlocker), ("RBJlp", F.RBJBiquad),
                   ("Comp", F.Compressor), ("ADAA", lambda: F.ADAATanh(40)),
                   ("FDN", F.FDNReverbV1)]:
    p = make(); outs = [p.process(x) for x in HOSTILE * 20]
    ck(f"{name} hostile finite bounded", all(math.isfinite(o) and abs(o) <= 16 for o in outs))
    tail = [p.process(math.sin(2*math.pi*997*i/48000)*0.5) for i in range(4800)]
    ck(f"{name} recovers after hostile", max(abs(o) for o in tail[-1000:]) > 1e-4)

sm = F.Smoother(); sm.process(float("nan"))
ck("Smoother NaN does not poison", math.isfinite(sm.process(1.0)))
sm2 = F.Smoother(); sm2.process(1e308)
ck("Smoother 1e308 recovers", abs([sm2.process(0.5) for _ in range(48000)][-1] - 0.5) < 0.01)
ck("loudness silence/empty/NaN", F.loudness_lkfs([0.0]*48000) == -120.0
   and F.loudness_lkfs([]) == -120.0 and math.isfinite(F.loudness_lkfs([float("nan")]*100)))
ck("997Hz loudness -3.01", abs(F.loudness_lkfs(
    [math.sin(2*math.pi*997*i/48000) for i in range(96000)]) + 3.01) < 0.05)
root = os.path.join(os.path.dirname(__file__), "..")
r = subprocess.run([sys.executable, "FlowDAW.py", "--render", "/nonexistent_dir/x.wav"],
                   cwd=root, capture_output=True, text=True)
ck("bad render path clean error", r.returncode != 0 and "Traceback" not in r.stderr)
print(f"TOTAL HOSTILE FAILs={fails}")
sys.exit(1 if fails else 0)
