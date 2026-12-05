"""Phase 3 NLU Calibration Comparison (5-fold CV on Train+Dev n=350) & Frozen Holdout v4 Eval."""

import json
from pathlib import Path

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.special import softmax
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC

from chatbot.conversation.nlu_classifier import preprocess_text
from chatbot.scripts.evaluate_nlu import evaluate as evaluate_nlu

WORKSPACE = Path(__file__).resolve().parents[3]
OLD_EVAL = WORKSPACE / "docs/experiments/expanded_evaluation"
NLU_IMP = WORKSPACE / "docs/experiments/nlu_rag_improvement"
OPT_V2 = WORKSPACE / "docs/experiments/accuracy_optimization_v2"
P3_DIR = WORKSPACE / "docs/experiments/phase3_validation"

INTENTS_10 = [
    "book_massage", "modify_booking", "cancel_booking", "lookup_booking",
    "search_shops", "search_courses", "search_slots", "faq", "greeting", "unknown",
]


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def make_features():
    return FeatureUnion([
        ("word", TfidfVectorizer(preprocessor=preprocess_text, analyzer="word",
                                 token_pattern=r"(?u)\b\w+\b", ngram_range=(1, 2), min_df=1, sublinear_tf=True)),
        ("char", TfidfVectorizer(preprocessor=preprocess_text, analyzer="char_wb",
                                 ngram_range=(3, 5), min_df=2, sublinear_tf=True)),
    ])


def multiclass_brier_and_ece(probs: np.ndarray, y_idx: np.ndarray) -> tuple[float, float, list[dict]]:
    n, k = probs.shape
    one_hot = np.eye(k)[y_idx]
    brier = float(np.mean(np.sum((probs - one_hot) ** 2, axis=1)))
    confs = probs.max(axis=1)
    preds = probs.argmax(axis=1)
    correct = (preds == y_idx).astype(float)

    bins = [(0.0, 0.35), (0.35, 0.50), (0.50, 0.70), (0.70, 0.85), (0.85, 1.01)]
    ece = 0.0
    bin_stats = []
    for lo, hi in bins:
        mask = (confs >= lo) & (confs < hi)
        cnt = int(mask.sum())
        if cnt == 0:
            bin_stats.append({"range": f"[{lo:.2f}, {hi:.2f})", "count": 0, "avg_conf": 0.0, "acc": 0.0})
            continue
        avg_c = float(confs[mask].mean())
        acc_b = float(correct[mask].mean())
        ece += (cnt / n) * abs(acc_b - avg_c)
        bin_stats.append({"range": f"[{lo:.2f}, {hi:.2f})", "count": cnt, "avg_conf": round(avg_c, 4), "acc": round(acc_b, 4)})
    return round(brier, 4), round(ece, 4), bin_stats


def main():
    train_rows = (
        load_jsonl(OLD_EVAL / "nlu_regression_v2.jsonl")
        + load_jsonl(OLD_EVAL / "nlu_dataset_v2.jsonl")
        + load_jsonl(NLU_IMP / "nlu_train_dev_v3.jsonl")
    )
    texts = [r["text"] for r in train_rows]
    labels = [r["intent"] for r in train_rows]
    lbl_to_idx = {lbl: i for i, lbl in enumerate(INTENTS_10)}
    y_idx = np.array([lbl_to_idx[l] for l in labels])

    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    oof = {m: np.zeros((len(texts), len(INTENTS_10)), dtype=float) for m in ("uncalibrated_softmax", "sigmoid_platt", "isotonic")}

    for tr_idx, va_idx in skf.split(texts, labels):
        x_tr = [texts[i] for i in tr_idx]
        y_tr = [labels[i] for i in tr_idx]
        x_va = [texts[i] for i in va_idx]

        p_raw = Pipeline([("f", make_features()), ("c", LinearSVC(C=8.0, class_weight="balanced", random_state=42))])
        p_raw.fit(x_tr, y_tr)
        probs_raw = softmax(p_raw.decision_function(x_va), axis=1)
        for j, lbl in enumerate(p_raw.classes_):
            oof["uncalibrated_softmax"][va_idx, lbl_to_idx[lbl]] = probs_raw[:, j]

        for m_key, meth in (("sigmoid_platt", "sigmoid"), ("isotonic", "isotonic")):
            p_cal = Pipeline([
                ("f", make_features()),
                ("c", CalibratedClassifierCV(LinearSVC(C=8.0, class_weight="balanced", random_state=42), cv=3, method=meth)),
            ])
            p_cal.fit(x_tr, y_tr)
            pr = p_cal.predict_proba(x_va)
            for j, lbl in enumerate(p_cal.classes_):
                oof[m_key][va_idx, lbl_to_idx[lbl]] = pr[:, j]

    eps = 1e-12
    logits_sig = np.log(np.clip(oof["sigmoid_platt"], eps, 1.0))

    def nll(temp: float) -> float:
        p_t = softmax(logits_sig / temp, axis=1)
        return float(-np.mean(np.log(np.clip(p_t[np.arange(len(y_idx)), y_idx], eps, 1.0))))

    opt = minimize_scalar(nll, bounds=(0.2, 3.0), method="bounded")
    best_temp = float(opt.x)
    oof["temp_scaled_sigmoid"] = softmax(logits_sig / best_temp, axis=1)

    cal_summary = {}
    for name, probs in oof.items():
        brier, ece, bins = multiclass_brier_and_ece(probs, y_idx)
        preds = [INTENTS_10[i] if c >= 0.26 else "unknown" for i, c in zip(probs.argmax(axis=1), probs.max(axis=1))]
        acc = accuracy_score(labels, preds)
        mf1 = f1_score(labels, preds, labels=INTENTS_10, average="macro", zero_division=0)
        cal_summary[name] = {
            "brier_score": brier,
            "ece_5bin": ece,
            "cv_acc_at_0_26": round(acc, 4),
            "cv_macro_f1_at_0_26": round(mf1, 4),
            "bins": bins,
        }
        print(f"CAL {name:22s}: Brier={brier:.4f} ECE={ece:.4f} Acc@0.26={acc:.4f} MacroF1@0.26={mf1:.4f}")

    v4_res = evaluate_nlu(OPT_V2 / "nlu_holdout_v4.jsonl", split="holdout")
    v4_clean_summary = {
        "count": len(load_jsonl(OPT_V2 / "nlu_holdout_v4.jsonl")),
        "intent_accuracy": round(v4_res["intent_accuracy"], 4),
        "macro_f1_over_10_intents": round(
            sum(v4_res["per_intent"][k]["f1"] for k in INTENTS_10 if k in v4_res["per_intent"]) / len(INTENTS_10),
            4,
        ),
        "macro_f1_all_observed": round(v4_res["macro_f1"], 4),
        "full_turn_slot_accuracy": round(v4_res["full_turn_slot_accuracy"], 4),
        "entity_exact_pairs": {k: round(v, 4) if isinstance(v, float) else v for k, v in v4_res["entity_exact_pairs"].items()},
        "per_language": v4_res["per_language"],
    }

    out = {"cv_calibration": cal_summary, "best_temperature": round(best_temp, 4), "holdout_v4_frozen": v4_clean_summary}
    (P3_DIR / "nlu_phase3_results.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Frozen holdout_v4:", json.dumps({k: v for k, v in v4_clean_summary.items() if k != "per_language"}, indent=2))


if __name__ == "__main__":
    main()
