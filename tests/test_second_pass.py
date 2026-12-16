#!/usr/bin/env python3
"""Second-pass regression tests (2026-12-16 deep error hunt).
Each check pins a defect found measured in that hunt."""
import math, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import FlowDAW as F
import bridge

fails = 0
def ck(name, cond):
    global fails
    print(f"{name}: {'PASS' if cond else 'FAIL'}")
    if not cond: fails += 1
def raises(fn):
    try:
        fn(); return False
    except (ValueError, TypeError):
        return True

# Gain smoother starts at target: -60 dB render must be quiet from sample 0
out, _ = F.render_chain(gain_db=-60.0, seconds=0.5)
ck("gain -60dB quiet", max(abs(v) for v in out) < 0.01)
out, err = F.render_chain(gain_db=24.0, seconds=0.5)
ck("gain +24dB clips counted", err.counts.get("E_CLIP_GUARD", 0) > 0 and max(abs(v) for v in out) <= 1.0)
# render_chain validation
ck("render nan freq raises", raises(lambda: F.render_chain(f1=float("nan"))))
ck("render huge seconds raises", raises(lambda: F.render_chain(seconds=1e9)))
ck("render amp>1 raises", raises(lambda: F.render_chain(amp=2.0)))
ck("render gain>24 raises", raises(lambda: F.render_chain(gain_db=60.0)))
# Constructors / primitives
ck("comp ratio0 raises", raises(lambda: F.Compressor(ratio=0)))
ck("comp knee0 hard knee ok", F.comp_gain_db(0, -18, 4, 0) == -13.5)
ck("smoother tau0 raises", raises(lambda: F.Smoother(tau=0)))
ck("dc fc/sr raises", raises(lambda: F.DCBlocker(20, sr=10)))
ck("rbj Q inf raises", raises(lambda: F.RBJBiquad("lowpass", 1000, float("inf"))))
ck("pan nan centred", F.pan_gains(float("nan"))[0] == F.pan_gains(0)[0])
ck("sanitize huge int/str/bool", F.sanitize(10**400) == 0.0 and F.sanitize("x") == 0.0 and F.sanitize(True) == 0.0)
ck("db_amp bad ref raises", raises(lambda: F.db_amp(1, 0)))
ck("bark negative raises", raises(lambda: F.bark(-1960)))
ck("taps invalid raises", raises(lambda: F.windowed_sinc_taps(0)) and raises(lambda: F.windowed_sinc_taps(8, cutoff=0)))
ck("loudness huge not silence-lie", F.loudness_lkfs([1e308]*48000) > -70)
ck("true peak huge bounded", F.true_peak_db([1e308]*100)[1] < 100)
ck("true peak empty floor", F.true_peak_db([]) == (-120.0, 0.0))
ck("dither default rng advances", F.dither_tpdf(0.0) != F.dither_tpdf(0.0))
ck("LR4 reset exists", F.LR4().reset() is None)
# ErrorRing
e = F.ErrorRing(cap=3)
for _ in range(10): e.push("E_CLIP_GUARD", 0, float("inf"), float("nan"), "m")
import json as _json
ck("error ring json strict", _json.loads(e.to_json("s", "b", 48000, 128, "d"))["counts"]["E_CLIP_GUARD"] == 10)
ck("error ring bad code raises", raises(lambda: e.push("BOGUS", 0, 0, 0, "m")))
# FDN canonical freeze + Householder decay (measured RT60 ~0.55 s, not 1.9 s)
ck("fdn spoofed cfg raises", raises(lambda: F.FDNReverbV1({"version": "FDN_CANONICAL_V1", "sr": 48000.0,
    "delays": [0, 1, 1, 1], "feedback": 0.72, "damping": 0.2, "mix": "householder",
    "sha": "fdn-v1-1557-1617-1491-1422-fb072"})))
f = F.FDNReverbV1()
imp = [f.process(1.0 if i == 0 else 0.0) for i in range(48000)]
def rms_db(seg):
    return 20*math.log10(max(math.sqrt(sum(v*v for v in seg)/len(seg)), 1e-12))
ck("fdn tail alive at 0.5s", rms_db(imp[24000:48000]) > -130)
ck("params9 huge int no crash", F.params9_validate({"ratio": 10**400})[0] is False)
# Bridge
ck("bridge param range", bridge.parse_session_json('{"params":{"drive_db":99999}}')[0] is False)
ck("bridge samples junk", bridge.parse_session_json('{"samples":[1,"a"]}')[0] is False)
ck("bridge block type", bridge.parse_session_json('{"block":"x"}')[0] is False)
ck("bridge sr float rejected", bridge.parse_session_json('{"sr":48000.0}')[0] is False)
ck("bridge duplicate keys", bridge.parse_session_json('{"sr":48000,"sr":44100}')[0] is False)
ck("bridge huge int no crash", bridge.parse_session_json('{"params":{"ratio":' + "9"*400 + '}}')[0] is False)
ck("bridge overflow sample", bridge.parse_session_json('{"samples":[1e999]}')[0] is False)
ck("bridge valid ok", bridge.parse_session_json('{"sr":48000,"block":128,"params":{"ratio":4}}')[0] is True)
with tempfile.TemporaryDirectory() as d:
    victim = os.path.join(d, "victim.txt"); open(victim, "w").write("keep")
    target = os.path.join(d, "c.txt"); open(target + ".tmp", "w").write("stale")
    os.symlink(victim, os.path.join(d, "link.txt"))
    bridge.atomic_write_text(target, "new")
    ck("atomic write content", open(target).read() == "new" and open(victim).read() == "keep")
    ck("atomic write symlink refused", raises(lambda: bridge.atomic_write_text(os.path.join(d, "link.txt"), "x"))
       and open(victim).read() == "keep")
    os.chmod(target, 0o600); bridge.atomic_write_text(target, "new2")
    ck("atomic write preserves mode", (os.stat(target).st_mode & 0o777) == 0o600)
# CLI
root = os.path.join(os.path.dirname(__file__), "..")
def cli(*args):
    return subprocess.run([sys.executable, "FlowDAW.py", *args], cwd=root,
                          capture_output=True, text=True, timeout=30)
r = cli("--render", "/tmp/fd2.wav", "--seconds", "1e9")
ck("cli huge seconds clean", r.returncode == 2 and "Traceback" not in r.stderr)
r = cli("--render", "/tmp/fd2.wav", "--amp", "5")
ck("cli amp range clean", r.returncode == 2 and "Traceback" not in r.stderr)
r = cli("--ver")
ck("cli no abbreviations", r.returncode == 2)
r = cli("--verify", "--seconds", "5")
ck("cli verify+params rejected", r.returncode == 2)
print(f"TOTAL SECOND-PASS FAILs={fails}")
sys.exit(1 if fails else 0)
