# Bridge - Contract 6 session JSON allowlist parser + atomic text write.
# Allowlist: top-level and param keys, param ranges (PARAMS_9_V1), field
# types/ranges below, sr membership. Denylist is defense-in-depth only,
# substring-based, and rejects some benign strings; it never replaces the
# allowlist. atomic_write_text uses os.open/os.replace/fsync (that is its job).
import json as _json
import math as _math
import os as _os
import pathlib
import stat as _stat
import tempfile as _tempfile

ALLOWED_KEYS = {"session_id", "build", "sr", "block", "device", "graph", "params", "samples"}
PARAM_RANGES = {
    "drive_db": (0.0, 24.0), "tone_hz": (200.0, 8000.0), "thr_db": (-60.0, 0.0),
    "ratio": (1.0, 20.0), "attack_ms": (0.1, 100.0), "release_ms": (10.0, 1000.0),
    "output_db": (-12.0, 12.0), "width_pct": (0.0, 95.0), "mix_pct": (0.0, 100.0),
}
ALLOWED_PARAM_KEYS = set(PARAM_RANGES)
ALLOWED_SR = (44100, 48000, 96000, 192000)
MAX_SAMPLES = 1000000
DENY_SUBSTRINGS = ["__import__", "eval(", "exec(", "compile(", "os.system",
                   "subprocess", "__class__", "__dict__", "globals(", "locals(",
                   "open(", "input(", "import os", "import sys"]

def _finite_float(x):
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    try:
        v = float(x)
    except (OverflowError, ValueError):
        return None
    return v if _math.isfinite(v) else None

def denylist_scan(text):
    if not isinstance(text, str):
        return ["non-string input"]
    return [s for s in DENY_SUBSTRINGS if s in text]

def sanitize_block(x):
    v = _finite_float(x)
    if v is None:
        return 0.0
    if abs(v) < 1.18e-38 and v != 0.0:
        return 0.0
    return max(-8.0, min(8.0, v))

def sanitize_samples(xs):
    if isinstance(xs, (str, bytes)) or not hasattr(xs, "__iter__"):
        raise TypeError("samples must be an iterable of numbers")
    return [sanitize_block(v) for v in xs]

def _no_duplicates(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError(f"duplicate key {k!r}")
        obj[k] = v
    return obj

def parse_session_json(text):
    """Strict session JSON. Returns (ok, obj_or_error, hits). Never raises
    on hostile input; never uses eval."""
    hits = denylist_scan(text)
    if hits:
        return False, {"error": "DENYLIST_HIT", "hits": hits}, hits
    if not isinstance(text, str):
        return False, {"error": "NON_STRING_INPUT"}, []
    for tok in ["NaN", "Infinity"]:
        if tok in text:
            return False, {"error": "NON_FINITE_TOKEN", "token": tok}, []
    try:
        obj = _json.loads(text, object_pairs_hook=_no_duplicates)
    except Exception as e:
        return False, {"error": "JSON_PARSE", "detail": str(e)}, []
    if not isinstance(obj, dict):
        return False, {"error": "NOT_OBJECT"}, []
    unknown = [k for k in obj if k not in ALLOWED_KEYS]
    if unknown:
        return False, {"error": "UNKNOWN_FIELDS", "fields": unknown}, []
    for key in ("session_id", "build", "device"):
        if key in obj and (not isinstance(obj[key], str) or len(obj[key]) > 256):
            return False, {"error": "FIELD_NOT_STRING", "key": key}, []
    if "sr" in obj:
        if isinstance(obj["sr"], bool) or not isinstance(obj["sr"], int) or obj["sr"] not in ALLOWED_SR:
            return False, {"error": "SR_NOT_ALLOWED", "sr": obj["sr"]}, []
    if "block" in obj:
        if isinstance(obj["block"], bool) or not isinstance(obj["block"], int) or not 1 <= obj["block"] <= 8192:
            return False, {"error": "BLOCK_NOT_ALLOWED", "block": obj["block"]}, []
    if "graph" in obj and not isinstance(obj["graph"], dict):
        return False, {"error": "GRAPH_NOT_OBJECT"}, []
    if "samples" in obj:
        s = obj["samples"]
        if not isinstance(s, list) or len(s) > MAX_SAMPLES:
            return False, {"error": "SAMPLES_NOT_LIST"}, []
        for v in s:
            if _finite_float(v) is None:
                return False, {"error": "SAMPLE_NON_FINITE"}, []
    if "params" in obj:
        if not isinstance(obj["params"], dict):
            return False, {"error": "PARAMS_NOT_OBJECT"}, []
        unknown_p = [k for k in obj["params"] if k not in ALLOWED_PARAM_KEYS]
        if unknown_p:
            return False, {"error": "UNKNOWN_PARAM_FIELDS", "fields": unknown_p}, []
        for k, v in obj["params"].items():
            fv = _finite_float(v)
            if fv is None:
                return False, {"error": "PARAM_NON_FINITE", "key": k}, []
            lo, hi = PARAM_RANGES[k]
            if not lo <= fv <= hi:
                return False, {"error": "PARAM_OUT_OF_RANGE", "key": k, "value": fv}, []
    return True, obj, []

def atomic_write_text(path, text):
    """Write-temp (O_EXCL, unpredictable name) + fsync + rename + fsync dir.
    Preserves existing file mode; refuses non-regular-file/symlink targets;
    cleans up the temp file on failure. No partial file on crash."""
    if not isinstance(path, (str, pathlib.Path)) or not isinstance(text, str):
        raise TypeError("path must be str/Path and text must be str")
    target = pathlib.Path(path)
    if target.is_symlink() or (target.exists() and not target.is_file()):
        raise ValueError(f"{path} exists and is not a regular file")
    mode = _stat.S_IMODE(target.stat().st_mode) if target.exists() else 0o600
    fd, tmp = _tempfile.mkstemp(dir=str(target.parent), prefix=".bridge-", suffix=".tmp")
    try:
        with _os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            _os.fsync(f.fileno())
        _os.chmod(tmp, mode)
        _os.replace(tmp, target)
    except BaseException:
        try:
            _os.unlink(tmp)
        except OSError:
            pass
        raise
    try:
        dfd = _os.open(str(target.parent), _os.O_RDONLY)
        try:
            _os.fsync(dfd)
        finally:
            _os.close(dfd)
    except OSError:
        pass
    return True
