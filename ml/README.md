# ml/: the Phase H upload-classifier experiment

Not part of NoCap's backend, images or CI install. It answers one question: does a small learned
model sort uploads better than the rules in `backend/nocap/formats.py`? The answer, with numbers,
is in [docs/EVAL.md](../docs/EVAL.md) section 4. The data is described in [DATASHEET.md](DATASHEET.md).

## Run it (Windows, from the repo root)

```powershell
python data/samples/zugferd/fetch.py
uv venv ml/.venv --python 3.12
uv pip install --python ml/.venv/Scripts/python.exe --index-strategy unsafe-best-match -r ml/requirements.txt
ml/.venv/Scripts/python ml/dataset.py
ml/.venv/Scripts/python ml/train.py
```

The first `train.py` run downloads `sentence-transformers/all-MiniLM-L6-v2` (88 MB in the cache after the 29 Dec run) from
Hugging Face into your user cache. A run took about 4 minutes on CPU on 29 Dec 2026.

- `dataset.py` writes `ml/data/index.csv` (committed: paths, labels, groups, hashes) and the
  stripped PDFs in `ml/data/generated/` (git-ignored: made from FeRD files that may not be shared).
- `train.py` writes `ml/results.json` (committed) and MLflow runs in `ml/mlruns/` (git-ignored).
  To look at them: `ml/.venv/Scripts/mlflow ui --backend-store-uri ml/mlruns`.
- `tests/test_ml.py` (backend venv, no torch) checks the index, the split and that EVAL.md shows
  exactly the numbers in `results.json`.
