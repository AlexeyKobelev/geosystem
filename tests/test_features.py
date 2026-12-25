"""Численная проверка пересчёта на полностью известной истории 2025 года."""

import unittest

import numpy as np

import pandas as pd

from server.worker import Engine, MODEL


class Reconstruction(unittest.TestCase):
    def test_annual_replay(self):
        engine = Engine()
        ml = engine.ml
        annual = ml.build_forecast_features(
            engine.bundle, engine.history, engine.static, 2026, 2025
        )

        original = pd.read_parquet(MODEL / "forecast_features_2026.parquet").set_index(
            "cell_id"
        )
        rebuilt = annual.set_index("cell_id").loc[original.index]
        for k in ml.model_feature_columns(engine.bundle):
            np.testing.assert_allclose(
                rebuilt[k], original[k], equal_nan=True, atol=1e-8, err_msg=k
            )
        pred = ml.predict_seismic(engine.bundle, annual).set_index("cell_id")
        for k in pred.filter(regex="^p_|_q50$").columns:
            np.testing.assert_allclose(
                pred[k], engine.baseline[k], equal_nan=True, atol=1e-8, err_msg=k
            )
