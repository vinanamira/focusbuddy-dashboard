"""Model fokus dari tim ML (notebook "FocusBuddy AI — Sensor-Based Focus Classification").

Input satu bacaan sensor: suhu, kelembapan, LDR mentah, PIR, ditambah 3 fitur turunan yang sama dengan notebook.
Output focus_label LOW / MODERATE / HIGH (HIGH = fokus tinggi). Backend menebak setiap bacaan, lalu tiap WINDOW_S
detik mengirim rata-rata peluangnya sebagai satu prediksi lewat Ingestor (jalur yang sama dengan focusbuddy/prediction).

File model: models/focusbuddy_focus_classifier.joblib (FB_MODEL_PATH), hasil joblib.dump di notebook. Tanpa file,
backend tetap jalan tanpa tebakan. File joblib hanya pasti terbaca di versi scikit-learn yang sama dengan saat dilatih.
"""

from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Any

from focusbuddy.config import CLASSES, FOCUS_FEATURES

log = logging.getLogger("focusbuddy.model")

ADC_MAX = 4095.0  # LDR di ESP32: ADC 12-bit


def features(light: float | None, temperature: float | None, humidity: float | None, motion: int | None) -> dict:
    """Satu baris fitur, sama dengan bagian "Feature engineering" di notebook. Nilai kosong jadi NaN (diisi median)."""
    nan = math.nan
    temp = nan if temperature is None else float(temperature)
    hum = nan if humidity is None else float(humidity)
    raw = nan if light is None else float(light)
    mot = nan if motion is None else float(motion)
    return {
        "temperature": temp,
        "humidity": hum,
        "light_raw": raw,
        "motion": mot,
        "temp_humidity_interaction": temp * hum,
        "light_ratio": min(max(raw, 0.0), ADC_MAX) / ADC_MAX if not math.isnan(raw) else nan,
        "motion_active": 1 if mot > 0 else 0,  # NaN > 0 bernilai False, sama dengan pandas di notebook
    }


class FocusModel:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.estimator: Any = None
        self.error: str | None = None
        if not path.is_file():
            self.error = f"File model belum ada di {path}. Taruh focusbuddy_focus_classifier.joblib di sana."
            return
        try:
            import joblib

            self.estimator = joblib.load(path)
            missing = sorted(set(CLASSES) - {str(c) for c in self.estimator.classes_})
            if missing:
                raise ValueError(f"kelas model tidak lengkap, tidak ada {', '.join(missing)}")
        except Exception as exc:  # file rusak, versi scikit-learn beda, atau bukan model klasifikasi
            self.estimator = None
            self.error = (
                f"Model di {path} gagal dimuat: {exc}. Pastikan versi scikit-learn sama dengan di Colab "
                "(cek sklearn.__version__)."
            )
        if self.error:
            log.warning(self.error)
        else:
            log.info("Model fokus dimuat dari %s", path)

    @property
    def ready(self) -> bool:
        return self.estimator is not None

    def mean_proba(self, rows: list[dict]) -> dict[str, float]:
        """Rata-rata peluang tiap kelas untuk beberapa bacaan."""
        import pandas as pd

        proba = self.estimator.predict_proba(pd.DataFrame(rows, columns=FOCUS_FEATURES)).mean(axis=0)
        classes = [str(c) for c in self.estimator.classes_]
        return {cls: round(float(proba[classes.index(cls)]), 4) for cls in CLASSES}
