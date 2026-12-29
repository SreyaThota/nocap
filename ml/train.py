"""Phase H experiment: rules vs logistic regression vs MiniLM + a small PyTorch head.

    ml/.venv/Scripts/python ml/train.py            # needs ml/data/index.csv (ml/dataset.py)

Everything is measured on the same held-out test groups (split by origin, ml/dataset.py). Writes
ml/results.json and logs every run to MLflow (ml/mlruns, git-ignored, a local file store). Nothing
here is invented: the numbers in docs/EVAL.md are copied from ml/results.json, which this script writes.

What each method sees:
- rules: nocap.formats.detect on the file's bytes, the production code, mapped to the labels.
- logistic regression and MiniLM: the same short text per file (describe): for XML the first 2,000
  characters; for a PDF the names of its embedded files, the first 1,500 characters of an embedded
  XML if there is one, and the first 800 characters of page 1's text.
"""

from __future__ import annotations

import csv
import io
import json
import os
import random
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")  # mlflow-skinny has no SQL store
os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")

import mlflow  # type: ignore[import-not-found]  # noqa: E402  # only in ml/.venv (ml/requirements.txt), not the backend venv
import numpy as np  # type: ignore[import-not-found]  # noqa: E402  # only in ml/.venv (ml/requirements.txt), not the backend venv
import torch  # type: ignore[import-not-found]  # noqa: E402  # only in ml/.venv (ml/requirements.txt), not the backend venv
from pypdf import PdfReader  # noqa: E402
from sklearn.feature_extraction.text import TfidfVectorizer  # type: ignore[import-not-found]  # noqa: E402  # only in ml/.venv (ml/requirements.txt), not the backend venv
from sklearn.linear_model import LogisticRegression  # type: ignore[import-not-found]  # noqa: E402  # only in ml/.venv (ml/requirements.txt), not the backend venv
from sklearn.metrics import confusion_matrix, f1_score, recall_score  # type: ignore[import-not-found]  # noqa: E402  # only in ml/.venv (ml/requirements.txt), not the backend venv
from torch import nn  # noqa: E402  (mypy already reported torch above)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "ml"))

from dataset import CLASSES, split  # noqa: E402

INDEX = ROOT / "ml" / "data" / "index.csv"
RESULTS = ROOT / "ml" / "results.json"
ENCODER = "sentence-transformers/all-MiniLM-L6-v2"
SEEDS = (0, 1, 2)
BOOTSTRAP = 2000


# ---- data -------------------------------------------------------------------------------------


def load() -> list[dict[str, str]]:
    with INDEX.open(encoding="utf-8") as file:
        return list(csv.DictReader(file))


def describe(path: Path) -> str:
    data = path.read_bytes()
    if not data.lstrip()[:5].startswith(b"%PDF"):
        return "XML " + data[:2000].decode("utf-8", "replace")
    try:
        reader = PdfReader(io.BytesIO(data))
        attachments = reader.attachments
        names = sorted(attachments)
        xml = next((attachments[n][0] for n in names if n.lower().endswith(".xml")), b"")
        page = (reader.pages[0].extract_text() or "")[:800] if reader.pages else ""
    except Exception as exc:  # noqa: BLE001 - an unreadable PDF is a data point, not a crash
        return f"PDF unreadable {type(exc).__name__}"
    return f"PDF files: {' '.join(names) or 'none'} XML: {xml[:1500].decode('utf-8', 'replace')} PAGE: {page}"


# ---- rules --------------------------------------------------------------------------------------


def rules_label(path: Path) -> str:
    from nocap.formats import detect

    found = detect(path.read_bytes())
    if found.container == "pdf":
        if found.problem in ("no_embedded_xml",):
            return "pdf-invoice-without-xml"  # the rules can't tell a PDF invoice from any other PDF
        if found.problem == "unreadable_pdf" or found.profile is None:
            return "not-an-invoice"
        return {
            "MINIMUM": "zugferd-minimum",
            "BASIC-WL": "zugferd-basic-wl",
            "BASIC": "zugferd-basic",
            "EN16931": "zugferd-en16931",
            "EXTENDED": "zugferd-extended",
        }[found.profile]
    if found.syntax == "ubl":
        return "xrechnung-ubl"
    if found.syntax == "cii":
        return "xrechnung-cii"
    return "not-an-invoice"


# ---- metrics ------------------------------------------------------------------------------------


def scores(y_true: list[str], y_pred: list[str], seed: int = 0) -> dict[str, Any]:
    present = [c for c in CLASSES if c in y_true]
    macro = f1_score(y_true, y_pred, labels=present, average="macro", zero_division=0)
    rng = np.random.default_rng(seed)
    n = len(y_true)
    t, p = np.array(y_true), np.array(y_pred)
    boot = []
    for _ in range(BOOTSTRAP):
        idx = rng.integers(0, n, n)
        labels = [c for c in present if c in t[idx]]
        boot.append(f1_score(t[idx], p[idx], labels=labels, average="macro", zero_division=0))
    recall = recall_score(y_true, y_pred, labels=present, average=None, zero_division=0)
    return {
        "macro_f1": round(float(macro), 4),
        "macro_f1_ci95": [round(float(np.percentile(boot, 2.5)), 4), round(float(np.percentile(boot, 97.5)), 4)],
        "recall": {c: round(float(r), 4) for c, r in zip(present, recall, strict=True)},
        "support": {c: int(sum(1 for y in y_true if y == c)) for c in present},
        "confusion": {
            "labels": present + sorted({p for p in y_pred if p not in present}),
            "matrix": confusion_matrix(
                y_true, y_pred, labels=present + sorted({p for p in y_pred if p not in present})
            ).tolist(),
        },
    }


# ---- MiniLM + head ------------------------------------------------------------------------------


def embed(texts: list[str]) -> np.ndarray:
    """Frozen MiniLM, mean pooling over tokens (the sentence-transformers recipe), 384 numbers each."""
    from transformers import AutoModel, AutoTokenizer  # type: ignore[import-not-found]  # only in ml/.venv

    tokenizer = AutoTokenizer.from_pretrained(ENCODER)
    model = AutoModel.from_pretrained(ENCODER).eval()
    out = []
    with torch.no_grad():
        for start in range(0, len(texts), 16):
            batch = tokenizer(
                texts[start : start + 16], padding=True, truncation=True, max_length=256, return_tensors="pt"
            )
            hidden = model(**batch).last_hidden_state
            mask = batch["attention_mask"].unsqueeze(-1).float()
            pooled = (hidden * mask).sum(1) / mask.sum(1)
            out.append(torch.nn.functional.normalize(pooled, dim=1).numpy())
    return np.concatenate(out)


class Head(nn.Module):  # type: ignore[misc]  # nn is Any where torch is not installed (backend venv)
    def __init__(self, classes: int) -> None:
        super().__init__()
        self.net = nn.Sequential(nn.Linear(384, 64), nn.ReLU(), nn.Dropout(0.3), nn.Linear(64, classes))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out: torch.Tensor = self.net(x)
        return out


def train_head(x: np.ndarray, y: np.ndarray, groups: list[str], seed: int, classes: int) -> tuple[Head, dict[str, Any]]:
    """Hand-written loop: AdamW (weight decay 1e-2), class-weighted loss, early stopping on a
    validation set of whole groups taken from the training side (patience 15 epochs)."""
    torch.manual_seed(seed)
    random.seed(seed)
    names = sorted(set(groups))
    random.Random(seed).shuffle(names)
    val_groups = set(names[: max(1, len(names) // 5)])
    val = np.array([g in val_groups for g in groups])
    xt, yt = torch.tensor(x[~val], dtype=torch.float32), torch.tensor(y[~val])
    xv, yv = torch.tensor(x[val], dtype=torch.float32), torch.tensor(y[val])
    counts = np.bincount(y[~val], minlength=classes).astype(float)
    weights = torch.tensor(
        np.where(counts > 0, counts.sum() / np.maximum(counts, 1) / classes, 0.0), dtype=torch.float32
    )
    head = Head(classes)
    optimizer = torch.optim.AdamW(head.parameters(), lr=3e-3, weight_decay=1e-2)
    loss_fn = nn.CrossEntropyLoss(weight=weights)
    best, best_state, best_epoch, waited, history = float("inf"), None, 0, 0, []
    for epoch in range(300):
        head.train()
        order = torch.randperm(len(xt))
        for start in range(0, len(xt), 32):
            batch = order[start : start + 32]
            optimizer.zero_grad()
            loss = loss_fn(head(xt[batch]), yt[batch])
            loss.backward()
            optimizer.step()
        head.eval()
        with torch.no_grad():
            train_loss = float(loss_fn(head(xt), yt))
            val_loss = float(nn.CrossEntropyLoss()(head(xv), yv)) if len(xv) else train_loss
        history.append((train_loss, val_loss))
        if val_loss < best - 1e-4:
            best, best_state, best_epoch, waited = (
                val_loss,
                {k: v.clone() for k, v in head.state_dict().items()},
                epoch,
                0,
            )
        else:
            waited += 1
            if waited >= 15:
                break
    assert best_state is not None
    head.load_state_dict(best_state)
    return head, {"best_epoch": best_epoch, "epochs_run": len(history), "best_val_loss": round(best, 4),
                  "final_train_loss": round(history[-1][0], 4)}  # fmt: skip


# ---- the experiment -----------------------------------------------------------------------------


def main() -> int:
    rows = load()
    paths = [ROOT / r["path"] for r in rows]
    labels = [r["label"] for r in rows]
    groups = [r["group"] for r in rows]
    train, test = split(rows)
    y_test = [labels[i] for i in test]
    print(f"{len(rows)} files, train {len(train)} / test {len(test)}, test groups {len({groups[i] for i in test})}")
    print("test per class:", dict(Counter(y_test)))
    texts = [describe(p) for p in paths]
    mlflow.set_tracking_uri((ROOT / "ml" / "mlruns").as_uri())
    mlflow.set_experiment("nocap-upload-classifier")
    results: dict[str, Any] = {
        "files": len(rows),
        "train": len(train),
        "test": len(test),
        "test_groups": len({groups[i] for i in test}),
        "test_per_class": dict(Counter(y_test)),
        "train_per_class": dict(Counter(labels[i] for i in train)),
    }

    started = time.monotonic()
    rule_pred = [rules_label(paths[i]) for i in test]
    results["rules"] = scores(y_test, rule_pred)
    results["rules"]["errors"] = [
        {"path": rows[i]["path"], "label": labels[i], "predicted": p}
        for i, p in zip(test, rule_pred, strict=True)
        if p != labels[i]
    ]
    with mlflow.start_run(run_name="rules"):
        mlflow.log_metric("macro_f1", results["rules"]["macro_f1"])
    print("rules", results["rules"]["macro_f1"], f"{time.monotonic() - started:.1f}s")

    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2, sublinear_tf=True)
    x_train = vectorizer.fit_transform([texts[i] for i in train])
    x_test = vectorizer.transform([texts[i] for i in test])
    results["logreg"] = {"seeds": {}}
    for seed in SEEDS:
        clf = LogisticRegression(C=1.0, max_iter=2000, class_weight="balanced", random_state=seed)
        clf.fit(x_train, [labels[i] for i in train])
        pred = list(clf.predict(x_test))
        results["logreg"]["seeds"][seed] = scores(y_test, pred, seed)
        with mlflow.start_run(run_name=f"logreg-seed{seed}"):
            mlflow.log_params({"features": "tfidf char_wb 3-5", "C": 1.0, "seed": seed})
            mlflow.log_metric("macro_f1", results["logreg"]["seeds"][seed]["macro_f1"])
    print("logreg", [results["logreg"]["seeds"][s]["macro_f1"] for s in SEEDS])

    started = time.monotonic()
    emb = embed(texts)
    print(f"embedded {len(texts)} texts in {time.monotonic() - started:.1f}s")
    index = {c: n for n, c in enumerate(CLASSES)}
    y_all = np.array([index[label] for label in labels])
    results["minilm"] = {"encoder": ENCODER, "seeds": {}}
    errors_of_seed0: list[dict[str, str]] = []
    for seed in SEEDS:
        head, info = train_head(emb[train], y_all[train], [groups[i] for i in train], seed, len(CLASSES))
        with torch.no_grad():
            logits = head(torch.tensor(emb[test], dtype=torch.float32))
        pred = [CLASSES[int(k)] for k in logits.argmax(1)]
        results["minilm"]["seeds"][seed] = scores(y_test, pred, seed) | {"training": info}
        if seed == 0:
            errors_of_seed0 = [
                {"path": rows[i]["path"], "label": labels[i], "predicted": p}
                for i, p in zip(test, pred, strict=True)
                if p != labels[i]
            ]
        with mlflow.start_run(run_name=f"minilm-seed{seed}"):
            mlflow.log_params(
                {"encoder": ENCODER, "head": "384-64-C dropout 0.3", "weight_decay": 0.01, "lr": 3e-3, "seed": seed}
            )
            mlflow.log_params(info)
            mlflow.log_metric("macro_f1", results["minilm"]["seeds"][seed]["macro_f1"])
    results["minilm"]["errors_seed0"] = errors_of_seed0
    print("minilm", [results["minilm"]["seeds"][s]["macro_f1"] for s in SEEDS])
    RESULTS.write_text(json.dumps(results, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {RESULTS.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
