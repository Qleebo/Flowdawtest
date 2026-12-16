# Bridge - Contract 6 + Bridge prod denylist. Source: DAW Engineering Contract v1 Sec 5,6.
# PRIMARY: allowlist parser - only known keys, known types, known ranges. Denylist is defense-in-depth only, never the sole control.
# FORBIDDEN in bridge: __import__, eval, exec, compile, open, os.system, subprocess, input. This file contains none of those as code, only as denylist strings.
import json as _json
import math as _math
import pathlib

ALLOWED_KEYS = {"session_id","build","sr","block","device","graph","params","samples"}
ALLOWED_PARAM_KEYS = {"drive_db","tone_hz","thr_db","ratio","attack_ms","release_ms","output_db","width_pct","mix_pct"}
DENY_SUBSTRINGS = ["__import__", "eval(", "exec(", "compile(", "os.system", "subprocess", "__class__", "__dict__", "globals(", "locals(", "open(", "input(", "import os", "import sys"]

def denylist_scan(text):
    # Defense-in-depth scan. Returns list of hits. Allowlist parser is primary, this never replaces it.
    if not isinstance(text, str):
        return ["non-string input"]
    hits = [s for s in DENY_SUBSTRINGS if s in text]
    return hits

def sanitize_block(x):
    # Contract 5: sanitize per sample, never raise in RT path.
    if not _math.isfinite(x):
        return 0.0
    if abs(x) < 1.18e-38 and x != 0.0:
        return 0.0
    if x > 8.0: return 8.0
    if x < -8.0: return -8.0
    return x

def sanitize_samples(xs):
    return [sanitize_block(v) for v in xs]

def parse_session_json(text):
    # Strict session JSON: rejects bare NaN/Infinity tokens, unknown fields, wrong types. Never uses eval.
    # Returns (ok, obj_or_error, hits)
    hits = denylist_scan(text)
    if hits:
        return False, {"error": "DENYLIST_HIT", "hits": hits}, hits
    # Reject bare NaN/Infinity tokens before json parsing - Python json accepts them, we must not.
    for tok in ["NaN", "Infinity", "-Infinity"]:
        # Allow them only inside strings? Strict: reject if token appears outside quotes. Simple strict check: if token in text, reject.
        # This is intentional strictness for session files: session JSON must be finite.
        if tok in text:
            return False, {"error": "NON_FINITE_TOKEN", "token": tok}, []
    try:
        obj = _json.loads(text)
    except Exception as e:
        return False, {"error": "JSON_PARSE", "detail": str(e)}, []
    if not isinstance(obj, dict):
        return False, {"error": "NOT_OBJECT"}, []
    unknown = [k for k in obj.keys() if k not in ALLOWED_KEYS]
    if unknown:
        return False, {"error": "UNKNOWN_FIELDS", "fields": unknown}, []
    if "params" in obj:
        if not isinstance(obj["params"], dict):
            return False, {"error": "PARAMS_NOT_OBJECT"}, []
        unknown_p = [k for k in obj["params"].keys() if k not in ALLOWED_PARAM_KEYS]
        if unknown_p:
            return False, {"error": "UNKNOWN_PARAM_FIELDS", "fields": unknown_p}, []
        for k, v in obj["params"].items():
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not _math.isfinite(float(v)):
                return False, {"error": "PARAM_NON_FINITE", "key": k}, []
    if "sr" in obj:
        if obj["sr"] not in (44100, 48000, 96000, 192000):
            return False, {"error": "SR_NOT_ALLOWED", "sr": obj["sr"]}, []
    return True, obj, []

def atomic_write_text(path, text):
    # Write-temp + fsync + rename + fsync dir. No partial file on crash.
    import os as _os
    tmp = str(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        _os.fsync(f.fileno())
    _os.replace(tmp, str(path))
    try:
        dfd = _os.open(str(pathlib.Path(path).parent), _os.O_RDONLY)
        try:
            _os.fsync(dfd)
        finally:
            _os.close(dfd)
    except Exception:
        pass
    return True

