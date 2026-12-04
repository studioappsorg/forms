# Forms server

The Forms API and background worker: Python 3.12, FastAPI and SQLite.

```sh
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/forms serve           # http://localhost:8080, API docs at /api/docs
.venv/bin/pytest -q
.venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/mypy
```

Data lives in `FORMS_DATA_DIR` (default `./data`): the database, uploaded files and backups.
See the repository README for the whole picture.
