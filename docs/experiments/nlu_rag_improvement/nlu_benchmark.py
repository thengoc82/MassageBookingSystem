"""NLU Intent Classification Benchmark: Keyword Baseline vs. TF-IDF + LogisticRegression vs. TF-IDF + LinearSVM.

Trains and tunes hyperparameters strictly via 5-fold Stratified CV on Train+Dev (350 samples),
then evaluates once on two independent blind holdouts:
  1) nlu_holdout_v2.jsonl (100 samples, same benchmark as 29% baseline)
  2) nlu_final_holdout_v3.jsonl (100 fresh samples)
"""

from __future__ import annotations

import json
import time
import unicodedata
from collections import Counter
from pathlib import Path

import joblib
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC

from chatbot.app.chat_endpoint import ChatEndpoint
from chatbot.conversation.nlu_classifier import fold_vi, preprocess_text
from chatbot.scripts.evaluate_nlu import evaluate as evaluate_nlu_slots

WORKSPACE = Path(__file__).resolve().parents[3]
OLD_EVAL = WORKSPACE / "docs/experiments/expanded_evaluation"
OUT_DIR = WORKSPACE / "docs/experiments/nlu_rag_improvement"
MODEL_PATH = WORKSPACE / "chatbot/conversation/nlu_intent_model.joblib"

INTENTS = [
    "book_massage",
    "modify_booking",
    "cancel_booking",
    "lookup_booking",
    "search_shops",
    "search_courses",
    "search_slots",
    "faq",
    "greeting",
    "unknown",
]


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def build_pipeline(classifier) -> Pipeline:
    features = FeatureUnion([
        ("word", TfidfVectorizer(
            preprocessor=preprocess_text,
            analyzer="word",
            token_pattern=r"(?u)\b\w+\b",
            ngram_range=(1, 2),
            min_df=1,
            sublinear_tf=True,
        )),
        ("char", TfidfVectorizer(
            preprocessor=preprocess_text,
            analyzer="char_wb",
            ngram_range=(3, 5),
            min_df=2,
            sublinear_tf=True,
        )),
    ])
    return Pipeline([("features", features), ("clf", classifier)])


def tune_via_cv(texts: list[str], labels: list[str], model_kind: str) -> dict:
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    best = {"cv_macro_f1": -1.0}
    for c_val in (0.5, 1.0, 2.0, 4.0, 8.0):
        oof_probs = np.zeros((len(texts), len(INTENTS)), dtype=float)
        for tr_idx, va_idx in skf.split(texts, labels):
            x_tr = [texts[i] for i in tr_idx]
            y_tr = [labels[i] for i in tr_idx]
            x_va = [texts[i] for i in va_idx]
            if model_kind == "logreg":
                clf = LogisticRegression(C=c_val, max_iter=2000, class_weight="balanced", random_state=42)
            else:
                base_svc = LinearSVC(C=c_val, class_weight="balanced", random_state=42)
                clf = CalibratedClassifierCV(base_svc, cv=3, method="sigmoid")
            pipe = build_pipeline(clf)
            pipe.fit(x_tr, y_tr)
            probs = pipe.predict_proba(x_va)
            # Align columns to INTENTS order
            col_map = {lbl: idx for idx, lbl in enumerate(pipe.classes_)}
            for j, lbl in enumerate(INTENTS):
                if lbl in col_map:
                    oof_probs[va_idx, j] = probs[:, col_map[lbl]]

        for thresh in (0.0, 0.22, 0.26, 0.30, 0.35):
            preds = []
            for row in oof_probs:
                top_idx = int(np.argmax(row))
                if thresh > 0.0 and row[top_idx] < thresh:
                    preds.append("unknown")
                else:
                    preds.append(INTENTS[top_idx])
            f1 = f1_score(labels, preds, labels=INTENTS, average="macro", zero_division=0)
            acc = accuracy_score(labels, preds)
            if f1 > best["cv_macro_f1"]:
                best = {"C": c_val, "threshold": thresh, "cv_macro_f1": round(f1, 4), "cv_accuracy": round(acc, 4)}
    return best


def eval_predictions(rows: list[dict], preds: list[str], latencies_ms: list[float]) -> dict:
    gold = [r["intent"] for r in rows]
    acc = accuracy_score(gold, preds)
    macro_f1 = f1_score(gold, preds, labels=INTENTS, average="macro", zero_division=0)
    macro_p = precision_score(gold, preds, labels=INTENTS, average="macro", zero_division=0)
    macro_r = recall_score(gold, preds, labels=INTENTS, average="macro", zero_division=0)
    cm = confusion_matrix(gold, preds, labels=INTENTS).tolist()
    report = classification_report(gold, preds, labels=INTENTS, output_dict=True, zero_division=0)

    by_lang = {}
    for lang in sorted({r["language"] for r in rows}):
        idxs = [i for i, r in enumerate(rows) if r["language"] == lang]
        by_lang[lang] = {
            "count": len(idxs),
            "accuracy": round(accuracy_score([gold[i] for i in idxs], [preds[i] for i in idxs]), 4),
            "macro_f1": round(f1_score([gold[i] for i in idxs], [preds[i] for i in idxs], labels=INTENTS, average="macro", zero_division=0), 4),
        }

    errors = [
        {"id": r["id"], "language": r["language"], "text": r["text"], "gold": g, "pred": p}
        for r, g, p in zip(rows, gold, preds)
        if g != p
    ]
    lats = sorted(latencies_ms)
    return {
        "count": len(rows),
        "accuracy": round(acc, 4),
        "macro_f1": round(macro_f1, 4),
        "macro_precision": round(macro_p, 4),
        "macro_recall": round(macro_r, 4),
        "per_intent": {
            k: {m: round(v[m], 4) for m in ("precision", "recall", "f1-score")} | {"support": int(v["support"])}
            for k, v in report.items()
            if k in INTENTS
        },
        "confusion_matrix_labels": INTENTS,
        "confusion_matrix": cm,
        "per_language": by_lang,
        "p50_ms": round(lats[int(0.50 * len(lats))], 3),
        "p95_ms": round(lats[int(0.95 * len(lats))], 3),
        "error_count": len(errors),
        "errors": errors,
    }


def predict_with_model(pipe: Pipeline, rows: list[dict], threshold: float) -> tuple[list[str], list[float]]:
    preds, lats = [], []
    classes = list(pipe.classes_)
    for r in rows:
        t0 = time.perf_counter()
        probs = pipe.predict_proba([r["text"]])[0]
        dt = (time.perf_counter() - t0) * 1000
        top_idx = int(np.argmax(probs))
        pred = "unknown" if (threshold > 0.0 and probs[top_idx] < threshold) else classes[top_idx]
        preds.append(pred)
        lats.append(dt)
    return preds, lats


def predict_baseline(rows: list[dict]) -> tuple[list[str], list[float]]:
    endpoint = ChatEndpoint()
    preds, lats = [], []
    for r in rows:
        t0 = time.perf_counter()
        pred = endpoint._classify_intent(r["text"]).intent.value
        dt = (time.perf_counter() - t0) * 1000
        preds.append(pred)
        lats.append(dt)
    return preds, lats


def main():
    train_rows = (
        load_jsonl(OLD_EVAL / "nlu_regression_v2.jsonl")
        + load_jsonl(OLD_EVAL / "nlu_dataset_v2.jsonl")
        + load_jsonl(OUT_DIR / "nlu_train_dev_v3.jsonl")
    )
    train_texts = [r["text"] for r in train_rows]
    train_labels = [r["intent"] for r in train_rows]

    holdout_v2 = load_jsonl(OLD_EVAL / "nlu_holdout_v2.jsonl")
    holdout_v3 = load_jsonl(OUT_DIR / "nlu_final_holdout_v3.jsonl")

    print(f"Train+Dev pool: {len(train_rows)} samples, distribution={dict(Counter(train_labels))}")
    logreg_cv = tune_via_cv(train_texts, train_labels, "logreg")
    svm_cv = tune_via_cv(train_texts, train_labels, "svm")
    print("CV LogReg:", logreg_cv)
    print("CV LinearSVM:", svm_cv)

    logreg_pipe = build_pipeline(
        LogisticRegression(C=logreg_cv["C"], max_iter=2000, class_weight="balanced", random_state=42)
    )
    logreg_pipe.fit(train_texts, train_labels)

    svm_pipe = build_pipeline(
        CalibratedClassifierCV(
            LinearSVC(C=svm_cv["C"], class_weight="balanced", random_state=42),
            cv=3,
            method="sigmoid",
        )
    )
    svm_pipe.fit(train_texts, train_labels)

    results = {
        "train_dev_size": len(train_rows),
        "cv_tuning": {"logreg": logreg_cv, "linear_svm": svm_cv},
        "evaluations": {},
    }

    for ds_name, rows in (("holdout_v2", holdout_v2), ("holdout_v3", holdout_v3)):
        b_preds, b_lats = predict_baseline(rows)
        l_preds, l_lats = predict_with_model(logreg_pipe, rows, logreg_cv["threshold"])
        s_preds, s_lats = predict_with_model(svm_pipe, rows, svm_cv["threshold"])

        results["evaluations"][ds_name] = {
            "baseline_keyword": eval_predictions(rows, b_preds, b_lats),
            "tfidf_logreg": eval_predictions(rows, l_preds, l_lats),
            "tfidf_linear_svm": eval_predictions(rows, s_preds, s_lats),
        }

    # Independent slot extraction evaluation
    slot_v2 = evaluate_nlu_slots(OLD_EVAL / "nlu_holdout_v2.jsonl", split="holdout")
    slot_v3 = evaluate_nlu_slots(OUT_DIR / "nlu_final_holdout_v3.jsonl", split="holdout")
    results["independent_slot_extraction"] = {
        "holdout_v2": {
            "full_turn_slot_accuracy": round(slot_v2["full_turn_slot_accuracy"], 4),
            "entity_exact_pairs": slot_v2["entity_exact_pairs"],
        },
        "holdout_v3": {
            "full_turn_slot_accuracy": round(slot_v3["full_turn_slot_accuracy"], 4),
            "entity_exact_pairs": slot_v3["entity_exact_pairs"],
        },
    }

    # Select winning model strictly by CV macro-F1
    if svm_cv["cv_macro_f1"] >= logreg_cv["cv_macro_f1"]:
        winner_name, winner_pipe, winner_cfg = "tfidf_linear_svm", svm_pipe, svm_cv
    else:
        winner_name, winner_pipe, winner_cfg = "tfidf_logreg", logreg_pipe, logreg_cv

    joblib.dump(
        {"pipeline": winner_pipe, "threshold": winner_cfg["threshold"], "model_name": winner_name},
        MODEL_PATH,
    )
    (OUT_DIR / "nlu_model_config.json").write_text(
        json.dumps({"winner": winner_name, "cv_params": winner_cfg, "intents": INTENTS}, indent=2),
        encoding="utf-8",
    )
    (OUT_DIR / "nlu_benchmark_results.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    for ds_name in ("holdout_v2", "holdout_v3"):
        print(f"\n=== {ds_name} ===")
        for m_name, m_res in results["evaluations"][ds_name].items():
            print(
                f"  {m_name:18s}: acc={m_res['accuracy']:.4f} macro_f1={m_res['macro_f1']:.4f} "
                f"P={m_res['macro_precision']:.4f} R={m_res['macro_recall']:.4f} p50={m_res['p50_ms']}ms"
            )
    print(f"\nSaved winning model ({winner_name}) to {MODEL_PATH}")


if __name__ == "__main__":
    main()
