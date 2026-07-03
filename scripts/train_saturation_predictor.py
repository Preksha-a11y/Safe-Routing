"""
train_saturation_predictor.py -- Fix 3: Predictive Saturation
CRISP v1.0

Trains a logistic regression to predict P(sigma > adaptive_thresh)
BEFORE running NAMOA*, allowing early skip to safety-priority routing
for predictably saturated queries.

Features:
  - traffic_mult, r_weather (dynamic factors)
  - tod_encoded  (day=0, twilight=1, night=2)
  - mode_encoded (pedestrian=0, twowheeler=1, auto=2, car=3)
  - od_dist_m    (Haversine source-target distance)

Usage:
  python scripts/train_saturation_predictor.py
  # Reads: data/tsa_saturation_analysis.json
  # Writes: data/saturation_predictor.pkl
"""

import os, sys, json, pickle
import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "src"))

try:
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.model_selection import train_test_split
    from sklearn.metrics import classification_report, roc_auc_score
    HAS_SKLEARN = True
except ImportError:
    HAS_SKLEARN = False
    print("sklearn not found. Install: pip install scikit-learn")
    sys.exit(1)

# ── Encodings ────────────────────────────────────────────────────────────────
TOD_ENC  = {"day": 0, "twilight": 1, "night": 2}
MODE_ENC = {"pedestrian": 0, "twowheeler": 1, "auto": 2, "car": 3}

# ── Load saturation log ───────────────────────────────────────────────────────
sat_path = os.path.join(_ROOT, "data/tsa_saturation_analysis.json")
res_path = os.path.join(_ROOT, "data/tsa_evaluation_results.json")

print(f"Loading saturation log: {sat_path}")
with open(sat_path) as f:
    sat_log = json.load(f)

print(f"Loading evaluation results: {res_path}")
with open(res_path) as f:
    eval_res = json.load(f)

# Build lookup: query_id -> result row
res_map = {r["query_id"]: r for r in eval_res}

# ── Build feature matrix ──────────────────────────────────────────────────────
X_rows, y_labels = [], []

for s in sat_log:
    qid  = s["query_id"]
    row  = res_map.get(qid, {})
    
    tod   = s.get("tod",  "day")
    mode  = s.get("mode", "auto")
    sigma = s.get("sigma", 0.0)
    fallback = int(row.get("fallback_triggered", False))   # from eval results, not sat log
    
    dist_m = row.get("dist_m", 2000)
    
    # Dynamic factors stored in saturation log
    traffic_mult = s.get("traffic_mult", 1.05)
    r_weather    = s.get("r_weather",    0.0)
    
    feat = [
        TOD_ENC.get(tod, 0),
        MODE_ENC.get(mode, 2),
        float(traffic_mult),
        float(r_weather),
        float(dist_m) / 1000.0,   # km
    ]
    X_rows.append(feat)
    y_labels.append(fallback)

X = np.array(X_rows, dtype=float)
y = np.array(y_labels, dtype=int)

print(f"\nDataset: {len(X)} queries | Saturated: {y.sum()} ({y.mean()*100:.1f}%)")

if len(X) < 20:
    print("Too few samples to train. Run full evaluate_tsa.py first.")
    sys.exit(0)

# ── Train / eval ──────────────────────────────────────────────────────────────
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y
)

scaler = StandardScaler()
X_train_s = scaler.fit_transform(X_train)
X_test_s  = scaler.transform(X_test)

clf = LogisticRegression(C=1.0, max_iter=500, class_weight="balanced")
clf.fit(X_train_s, y_train)

y_pred = clf.predict(X_test_s)
y_prob = clf.predict_proba(X_test_s)[:, 1]

print("\nClassification Report:")
print(classification_report(y_test, y_pred, target_names=["Not Saturated", "Saturated"]))
print(f"ROC-AUC: {roc_auc_score(y_test, y_prob):.3f}")

# Feature importances
feat_names = ["tod", "mode", "traffic_mult", "r_weather", "dist_km"]
coefs = clf.coef_[0]
print("\nFeature importances (logistic coefficients):")
for name, coef in sorted(zip(feat_names, coefs), key=lambda x: abs(x[1]), reverse=True):
    print(f"  {name:15s}: {coef:+.4f}")

# ── Save model ────────────────────────────────────────────────────────────────
out_path = os.path.join(_ROOT, "data/saturation_predictor.pkl")
with open(out_path, "wb") as f:
    pickle.dump({"scaler": scaler, "clf": clf, "feature_names": feat_names}, f)
print(f"\nModel saved: {out_path}")
print("Next: predictions used in pareto_saturation.predict_saturation()")
