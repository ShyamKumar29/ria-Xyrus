import os
import sys
import tempfile
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["LLM_PROVIDER"] = "none"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
import yaml  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def personas():
    return {p["id"]: p for p in yaml.safe_load((ROOT / "eval" / "personas.yaml").read_text())["personas"]}


@pytest.fixture(scope="session")
def api():
    from app.main import app
    from fastapi.testclient import TestClient

    with TestClient(app) as c:
        yield c
