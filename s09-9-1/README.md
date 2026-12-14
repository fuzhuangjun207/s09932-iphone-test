# S09.9.1 全国方言词级数据入库
Reproduce from repo root:
```bash
python3 s09-9-1/scripts/download_and_clean.py
python3 s09-9-1/scripts/validate.py
```
Validation asserts exact row counts (18059/4302/2789, total 25150), forms.csv SHA256, license presence, JSONL fields. Failure exits non-zero.
