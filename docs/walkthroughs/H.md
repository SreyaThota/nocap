# Phase H: your own upload classifier

Built on 29 Dec 2026 while Sreya was away, on branch `phase/h-model` (stacked on `phase/g-agent`,
PR #136). Trained and measured locally on CPU. **Result: the learned models do not beat the rules
where the rules decide, and the data is too small to trust. Nothing is switched on.**

## How the pieces fit

```
public samples + broken files + stripped PDFs → ml/dataset.py → index.csv (label, origin group)
   → split by group (27 test templates) → rules | TF-IDF + logistic regression | MiniLM + PyTorch head
   → ml/results.json + MLflow runs → docs/EVAL.md section 4 (checked by tests/test_ml.py)
```

## What was built

### 1. Dataset and datasheet
315 files from 97 origin groups: KoSIT samples, NoCap's broken files, FeRD and corpus ZUGFeRD PDFs,
FeRD validation reports and attachments as non-invoices, and FeRD invoices with their XML removed
as "PDF invoice without XML". Labels come from where a file was published, never from the rules,
and ml/DATASHEET.md lists sources, licences, counts and weaknesses.

### 2. Split by template, and why
Whole origin groups go to test, picked by a hash of the group name, so the split is the same on
every run. The UBL and CII twins of one KoSIT case, a broken copy and its sample, or a FeRD invoice
and its stripped copy are near-duplicates; split by file, one would sit in training and its twin in
test, and the score would measure memory, not skill.

### 3. Baselines
The rules are the production `nocap.formats.detect`, mapped to the labels. Logistic regression
reads TF-IDF character 3–5-grams of a short description of each file (start of the XML, embedded
file names, start of page 1).

### 4. MiniLM + a small PyTorch head
The frozen all-MiniLM-L6-v2 encoder turns the same description into 384 numbers; a 384→64→9 head
with dropout 0.3 is trained by a hand-written loop with AdamW (weight decay 0.01) and class weights.
Early stopping watches the loss on whole training groups held out as validation (patience 15), so
the head stops before it memorises the 209 training files.

### 5. Measurement
Three seeds each, macro-F1 with a bootstrap 95 % interval, recall per class, confusion matrices in
`ml/results.json`, every run in MLflow. `tests/test_ml.py` fails if EVAL.md shows a number that
`results.json` does not hold.

## How to run it

See ml/README.md (fetch the FeRD samples, make `ml/.venv`, run `dataset.py` and `train.py`).

## Checks, with the real output

`ml/.venv/Scripts/python ml/train.py` (29 Dec, run twice with the same numbers; 3 min 59 s the
first time, of which 79 s for MiniLM):

```
315 files, train 209 / test 106, test groups 27
test per class: {'xrechnung-ubl': 42, 'xrechnung-cii': 28, 'zugferd-en16931': 10, 'not-an-invoice': 11, 'pdf-invoice-without-xml': 10, 'zugferd-extended': 5}
rules 0.8014
logreg [0.9149, 0.9149, 0.9149]
minilm [0.879, 0.879, 0.8]
```

| Method | Macro-F1 | 95 % CI |
|---|---|---|
| rules | 0.801 | 0.745–0.865 |
| logistic regression (all 3 seeds) | 0.915 | about 0.84–0.97 |
| MiniLM + head, seeds 0 / 1 / 2 | 0.879 / 0.879 / 0.800 | 0.78–0.96, 0.76–0.83 |

The full table with recall per class is in docs/EVAL.md section 4.

## Ten mistakes, looked at

1–5. Rules: `E01_01…`, `E09_01…`, `E13_01…`, `E14_01…` validation reports (and six more like them)
   called "PDF invoice without XML". The rules never read the page, so any PDF without XML gets that
   label; this is a design choice, not a bug.
6. Rules: `data/broken/ubl-truncated.xml` called "not an invoice". It is not well-formed, so no root
   element can be read; production still sends it to KoSIT, which reports the parser error.
7. MiniLM seed 0: `data/broken/not-an-invoice.xml` called UBL. It is a small XML file, and to an
   encoder that reads "XML with tags" it looks like the UBL files.
8. MiniLM seed 0: `E01_01_1_Teilrechnung_fx.pdf` (EN 16931) called EXTENDED. The profile is one
   URN in the XML; everything else looks the same as an EXTENDED file.
9. MiniLM seed 0: `E20_01_Rechnungskorrektur_fx.pdf`, same mistake, and 3 more EN 16931 files.
10. Logistic regression: 5 of 10 EN 16931 PDFs called "CII XML". The description of such a PDF is
   mostly its embedded CII XML, so the n-grams look like a bare CII file; the rules check the
   container first and never make this mistake.

## Is the data enough? No.

- 106 test files, but only 27 templates: files of one template are alike, so the real sample is
  closer to 27, and the bootstrap interval (over files) is too narrow.
- MINIMUM, BASIC-WL and BASIC have 2, 2 and 3 files and no test file at all.
- The non-invoice class is almost all FeRD validation reports, and the "PDF without XML" class is
  made by stripping FeRD PDFs. The one place the models beat the rules rests on these two.

## Choices I made that you did not decide

- Labels from the source; split by template, not stratified (see DECISIONS.md).
- Stripped FeRD PDFs as the "PDF invoice without XML" class.
- A separate `ml/.venv` with torch CPU, transformers, scikit-learn, mlflow-skinny and numpy;
  nothing added to the backend. MiniLM was downloaded from Hugging Face (88 MB).
- MLflow uses a local folder store (`MLFLOW_ALLOW_FILE_STORE`), since mlflow-skinny has no SQL store.
- **Not served in the worker**: the brief's condition (beat the rules on held-out files) is not
  met, so I built no flag and added no torch to the worker image.

## Not done

- Serving in the worker (step 6 of the brief): not built, on purpose, see above.
- No real uploads; nothing about real-world files can be said from this.
- Not tested: the training code itself has no unit tests (tests/test_ml.py covers the data, the
  split and the reported numbers, in the backend venv without torch). CI does not run training.

## Interview questions

1. Your logistic regression scores 0.915 and the rules 0.801, yet you kept the rules. Defend that.
2. Why split by template instead of by file, and what number would you have reported if you had
   split by file?
3. MiniLM's seed decides whether EN 16931 or EXTENDED fails. What does that tell you about the
   model, and what would you change first?
4. Your bootstrap interval resamples files, not templates. Why is it too narrow, and how would you
   compute a better one?
5. What data would you need before a model in the worker is worth its size and risk, and how would
   you get it without real customer invoices?
