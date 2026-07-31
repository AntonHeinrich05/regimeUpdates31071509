"""Schneller Sanity-Test für services.regime_truth (synthetische Daten)."""
import sys, time
sys.path.insert(0, "/app/backend")
import numpy as np
from services import regime_engine as eng
from services import regime_truth as rt

rng = np.random.default_rng(3)

# 360 Tage: 90d up (+0.8%/d), 90d seitwärts (mean-reverting), 90d down, 90d up
def make_ou(days, vol, bpd=96):
    # mean-reverting Range (echtes Seitwärts), um Anker startend
    global price_state, ts_state
    out = []
    anchor = np.log(price_state)
    lp = anchor
    for _ in range(int(days * bpd)):
        lp += -0.08 / bpd * (lp - anchor) * bpd + rng.normal(0, vol / np.sqrt(bpd))
        out.append({"timestamp": ts_state, "open": np.exp(lp), "high": np.exp(lp) * 1.001,
                    "low": np.exp(lp) * 0.999, "close": np.exp(lp), "volume": 1.0})
        ts_state += 15 * 60 * 1000
    price_state = np.exp(lp)
    return out

price_state, ts_state = 100.0, 1600000000000

def make_trend(days, drift, vol, bpd=96):
    global price_state, ts_state
    out = []
    for _ in range(int(days * bpd)):
        r = drift / bpd + rng.normal(0, vol / np.sqrt(bpd))
        price_state *= np.exp(r)
        out.append({"timestamp": ts_state, "open": price_state, "high": price_state * 1.001,
                    "low": price_state * 0.999, "close": price_state, "volume": 1.0})
        ts_state += 15 * 60 * 1000
    return out

candles = (make_trend(90, 0.008, 0.02) + make_ou(90, 0.02)
           + make_trend(90, -0.008, 0.02) + make_trend(90, 0.008, 0.02))
cfg = eng.resolve_config({"regime_mode": 3}, "15m", len(candles))
bpd = cfg["bars_per_day"]
n = len(candles)

def check(labels, name):
    tr = rt._trend_arr(labels, 3)
    q = n // 4
    expect = [2, 1, 0, 2]
    ok = True
    for k in range(4):
        seg = tr[k * q + q // 4: k * q + 3 * q // 4]  # Mitte der Phase
        seg = seg[seg >= 0]
        maj = np.bincount(seg, minlength=3).argmax() if len(seg) else -1
        hit = (seg == expect[k]).mean() * 100 if len(seg) else 0
        print(f"{name} Phase {k}: erwartet {expect[k]}, mehrheit {maj}, treffer {hit:.0f}%")
        if maj != expect[k] or hit < 60:
            ok = False
    print(f"{name}: {'PASS' if ok else 'FAIL'}")
    return ok

t0 = time.time()
cen = rt.centered_labels(candles, cfg, 3)
print(f"centered: {time.time()-t0:.1f}s")
ok1 = check(cen, "centered")

t0 = time.time()
hm = rt.hmm_labels(candles, cfg, 3)
print(f"hmm: {time.time()-t0:.1f}s")
ok2 = check(hm, "hmm")

# ideal_labels über model
model = eng.build_model({"X": candles}, "15m", {"regime_mode": 3})
t0 = time.time()
ideal = eng.ideal_labels(model, candles)
print(f"ideal_labels: {time.time()-t0:.1f}s")
ok3 = check(ideal, "ideal")

# Kalibrierung (klein)
t0 = time.time()
rep = rt.calibrate({"X": candles}, "15m", {"regime_mode": 3}, "centered",
                   progress=lambda p, ph: None)
print(f"calibrate: {time.time()-t0:.1f}s, evals={rep['evals']}")
print("baseline:", rep["baseline"])
print("best:    ", rep["best"])
print("best_config:", {k: v for k, v in rep["best_config"].items() if k not in ("horizons_days",)})
ok4 = rep["best"]["balanced_direction_pct"] >= rep["baseline"]["balanced_direction_pct"]
print("calibrate improve:", "PASS" if ok4 else "FAIL")
sys.exit(0 if (ok1 and ok2 and ok3 and ok4) else 1)
