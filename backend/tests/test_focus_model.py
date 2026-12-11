"""Model fokus tim ML yang dijalankan di backend (iot/focus_model.py).

File model asli belum ada di repo, jadi tes ini melatih model pengganti dengan struktur Pipeline yang sama dengan
notebook (imputer median + scaler + Extra Trees, 7 fitur): cukup untuk menguji jalurnya, bukan kualitas modelnya.
"""

from __future__ import annotations

import math
from pathlib import Path

import joblib
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from backend.iot.focus_model import FocusModel, features
from backend.main import create_app
from focusbuddy.config import FOCUS_FEATURES

from .helpers import DEVICE, FakeClock, make_settings, sensor, start_session


def _train(path: Path) -> Path:
    """Terang & sejuk = fokus tinggi, gelap = rendah, sisanya sedang (aturan contoh, bukan data tim)."""
    rows, labels = [], []
    for light in range(0, 4096, 128):
        for temp in (20, 23, 26, 29):
            rows.append(features(light, temp, 55, 0))
            labels.append("HIGH" if light >= 2500 and temp <= 25 else "LOW" if light < 1000 else "MODERATE")
    pipe = Pipeline(
        [
            ("preprocessor", ColumnTransformer([("numeric", Pipeline([
                ("imputer", SimpleImputer(strategy="median")), ("scaler", StandardScaler()),
            ]), FOCUS_FEATURES)])),
            ("model", ExtraTreesClassifier(n_estimators=30, random_state=42)),
        ]
    )
    pipe.fit(pd.DataFrame(rows, columns=FOCUS_FEATURES), labels)
    joblib.dump(pipe, path)
    return path


def _register(client: TestClient) -> dict[str, str]:
    r = client.post("/api/auth/register", json={"name": "Uji", "email": "uji@contoh.com", "password": "rahasia123"})
    return {"Authorization": f"Bearer {r.json()['accessToken']}"}


@pytest.fixture(scope="module")
def model_file(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _train(tmp_path_factory.mktemp("model") / "focusbuddy_focus_classifier.joblib")


class TestFeatures:
    def test_same_as_notebook(self) -> None:
        assert features(2500, 24.0, 55.0, 0) == {
            "temperature": 24.0,
            "humidity": 55.0,
            "light_raw": 2500.0,
            "motion": 0.0,
            "temp_humidity_interaction": 1320.0,
            "light_ratio": 2500 / 4095,
            "motion_active": 0,
        }
        assert features(5000, 24, 55, 1)["light_ratio"] == 1.0 and features(5000, 24, 55, 1)["motion_active"] == 1

    def test_missing_values_become_nan(self) -> None:
        row = features(None, None, 60, None)
        assert math.isnan(row["temperature"]) and math.isnan(row["temp_humidity_interaction"])
        assert math.isnan(row["light_ratio"]) and row["motion_active"] == 0


class TestLoad:
    def test_missing_file(self, tmp_path: Path) -> None:
        m = FocusModel(tmp_path / "tidak-ada.joblib")
        assert not m.ready and "belum ada" in (m.error or "")

    def test_broken_file(self, tmp_path: Path) -> None:
        bad = tmp_path / "rusak.joblib"
        bad.write_bytes(b"bukan model")
        m = FocusModel(bad)
        assert not m.ready and "gagal dimuat" in (m.error or "") and "scikit-learn" in (m.error or "")

    def test_mean_proba(self, model_file: Path) -> None:
        m = FocusModel(model_file)
        bright = m.mean_proba([features(3500, 22, 55, 0)] * 3)
        dark = m.mean_proba([features(300, 22, 55, 0), features(None, 22, None, 0)])
        assert set(bright) == {"LOW", "MODERATE", "HIGH"} and abs(sum(bright.values()) - 1) < 0.01
        assert max(bright, key=bright.get) == "HIGH" and max(dark, key=dark.get) == "LOW"


class TestBackend:
    def _client(self, tmp_path: Path, model_file: Path, clock: FakeClock) -> TestClient:
        settings = make_settings(tmp_path, model_enabled=True, model_path=model_file)
        return TestClient(create_app(settings, clock=clock))

    def test_prediction_every_window(self, tmp_path: Path, model_file: Path, clock: FakeClock) -> None:
        with self._client(tmp_path, model_file, clock) as client:
            auth = _register(client)
            assert client.get("/api/health").json()["modelReady"] is True
            sid = start_session(client, auth)["id"]
            for _ in range(11):  # 11 bacaan, 1 per detik: satu window 10 detik
                reading = sensor(light=3600, temperature=22.0, humidity=55.0, timer_state="idle")
                client.post("/api/iot/sensor", json=reading, headers=DEVICE)
                clock.advance(1)
            live = client.get("/api/live", headers=auth).json()
            assert live["modelReady"] is True and live["prediction"]["label"] == "HIGH"
            assert {d["key"]: d["state"] for d in live["devices"]}["model"] == "ok"
            clock.advance(60)
            out = client.post(f"/api/sessions/{sid}/end", headers=auth).json()
            assert out["level"] == "HIGH" and out["score"] is not None and out["score"] >= 50

    def test_without_model_no_prediction(self, tmp_path: Path, clock: FakeClock) -> None:
        settings = make_settings(tmp_path, model_enabled=True, model_path=tmp_path / "tidak-ada.joblib")
        with TestClient(create_app(settings, clock=clock)) as client:
            auth = _register(client)
            for _ in range(12):
                client.post("/api/iot/sensor", json=sensor(timer_state="idle"), headers=DEVICE)
                clock.advance(1)
            live = client.get("/api/live", headers=auth).json()
            assert live["modelReady"] is False and "belum ada" in live["modelError"] and live["prediction"] is None
