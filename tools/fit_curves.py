"""Подготовить таблицы соответствия шкал по методике ноутбука GeoSystem v4."""

import json
import sys
from pathlib import Path

import pandas as pd


def fit(source):
    data = pd.read_csv(
        source,
        usecols=["year", "magType", "magAgency", "value", "magnitude"],
        low_memory=False,
    )
    pairs = data.loc[
        data["magAgency"].astype("string").str.strip().str.lower().eq("comcat")
        & data.year.between(1980, 2023)
    ].dropna()
    curves = {}
    for kind, group in pairs.groupby(pairs.magType.str.strip().str.lower()):
        if len(group) < 100:
            continue
        curve = group.groupby(group.value.round(2)).magnitude.median().sort_index()
        if len(curve) >= 3:
            curves[kind] = [curve.index.tolist(), curve.tolist()]
    return curves


if __name__ == "__main__":
    result = fit(sys.argv[1])
    print({k: len(v[0]) for k, v in result.items()})
    Path("assets/curves.json").write_text(json.dumps(result), encoding="utf-8")
