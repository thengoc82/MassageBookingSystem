"""5-Fold Stratified CV Confidence Calibration & ECE Analysis for Calibrated LinearSVC."""

import json
from pathlib import Path

import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC

from chatbot.conversation.nlu_classifier import preprocess_text

WORKSPACE = Path(__file__).resolve().parents[3]
OLD_EVAL = WORKSPACE / "docs/experiments/expanded_evaluation"
NLU_IMP = WORKSPACE / "docs/experiments/nlu_rag_improvement"
OUT_DIR = WORKSPACE / "docs/experiments/accuracy_optimization_v2"

INTENTS = [
    "book_massage", "modify_booking", "cancel_booking", "lookup_booking",
    "search_shops", "search_courses", "search_slots", "faq", "greeting", "unknown",
]


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def main():
    train_rows = (
        load_jsonl(OLD_EVAL / "nlu_regression_v2.jsonl")
        + load_jsonl(OLD_EVAL / "nlu_dataset_v2.jsonl")
        + load_jsonl(NLU_IMP / "nlu_train_dev_v3.jsonl")
    )
    texts = [r["text"] for r in train_rows]
    labels = [r["intent"] for r in train_rows]

    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    oof_probs = np.zeros((len(texts), len(INTENTS)), dtype=float)
    for tr_idx, va_idx in skf.split(texts, labels):
        pipe = Pipeline([
            ("features", FeatureUnion([
                ("word", TfidfVectorizer(preprocessor=preprocess_text, analyzer="word",
                                         token_pattern=r"(?u)\b\w+\b", ngram_range=(1, 2), min_df=1, sublinear_tf=True)),
                ("char", TfidfVectorizer(preprocessor=preprocess_text, analyzer="char_wb",
                                         ngram_range=(3, 5), min_df=2, sublinear_tf=True)),
            ])),
            ("clf", CalibratedClassifierCV(LinearSVC(C=8.0, class_weight="balanced", random_state=42), cv=3, method="sigmoid")),
        ])
        pipe.fit([texts[i] for i in tr_idx], [labels[i] for i in tr_idx])
        probs = pipe.predict_proba([texts[i] for i in va_idx])
        col_map = {lbl: idx for idx, lbl in enumerate(pipe.classes_)}
        for j, lbl in enumerate(INTENTS):
            if lbl in col_map:
                oof_probs[va_idx, j] = probs[:, col_map[lbl]]

    confs = oof_probs.max(axis=1)
    pred_idxs = oof_probs.argmax(axis=1)
    preds = [INTENTS[i] for i in pred_idxs]
    correct = np.array([p == g for p, g in zip(preds, labels)], dtype=float)

    bins = [(0.0, 0.35), (0.35, 0.50), (0.50, 0.70), (0.70, 0.85), (0.85, 1.01)]
    bin_stats = []
    ece = 0.0
    for lo, hi in bins:
        mask = (confs >= lo) & (confs < hi)
        cnt = int(mask.sum())
        if cnt == 0:
            bin_stats.append({"range": f"[{lo:.2f}, {hi:.2f})", "count": 0, "avg_conf": 0.0, "acc": 0.0})
            continue
        avg_c = float(confs[mask].mean())
        acc_b = float(correct[mask].mean())
        ece += (cnt / len(texts)) * abs(acc_b - avg_c)
        bin_stats.append({"range": f"[{lo:.2f}, {hi:.2f})", "count": cnt, "avg_conf": round(avg_c, 4), "acc": round(acc_b, 4)})

    thresh_sweep = []
    for th in (0.20, 0.25, 0.30, 0.35, 0.40, 0.45):
        th_preds = ["unknown" if c < th else p for p, c in zip(preds, confs)]
        thresh_sweep.append({
            "threshold": th,
            "accuracy": round(accuracy_score(labels, th_preds), 4),
            "macro_f1": round(f1_score(labels, th_preds, labels=INTENTS, average="macro", zero_division=0), 4),
            "unknown_rate": round(sum(1 for p in th_preds if p == "unknown") / len(th_preds), 4),
        })

    out = {"n_samples": len(texts), "ece_5bin": round(ece, 4), "bins": bin_stats, "threshold_sweep": thresh_sweep}
    (OUT_DIR / "nlu_calibration_cv.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("ECE (5-bin):", round(ece, 4))
    for b in bin_stats:
        print(" ", b)
    for t in thresh_sweep:
        print(" ", t)


if __name__ == "__main__":
    main()
