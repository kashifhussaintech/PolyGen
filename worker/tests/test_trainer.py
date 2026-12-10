from pathlib import Path

import joblib
import pandas as pd
import pytest

from polygen_worker.trainer import TrainingAdapterError, train_tabular


def _context(task_type="classification"):
    return {
        "run": {
            "id": "run-test",
            "model_id": "model-test",
            "parameters": {
                "target_column": "target",
                "random_state": 7,
                "n_estimators": 30,
            },
        },
        "model": {
            "framework": "scikit-learn",
            "task_type": task_type,
            "configuration": {},
        },
        "dataset": {"id": "dataset-test"},
    }


def test_classification_trains_and_persists_preprocessing_pipeline(tmp_path):
    frame = pd.DataFrame({
        "numeric_feature": list(range(80)),
        "category": ["north" if index % 2 else "south" for index in range(80)],
        "target": ["positive" if index >= 40 else "negative" for index in range(80)],
    })
    source = tmp_path / "classification.csv"
    frame.to_csv(source, index=False)
    output = tmp_path / "model.joblib"

    metrics, artifact = train_tabular(_context(), source, output)

    assert artifact == output
    assert output.is_file()
    assert 0.0 <= metrics["accuracy"] <= 1.0
    assert 0.0 <= metrics["f1_weighted"] <= 1.0
    assert metrics["training_rows"] + metrics["validation_rows"] == 80
    bundle = joblib.load(output)
    assert bundle["metadata"]["adapter"] == "polygen.sklearn.tabular.v1"
    assert bundle["metadata"]["target_column"] == "target"
    assert hasattr(bundle["pipeline"], "predict")


def test_regression_returns_numeric_validation_metrics(tmp_path):
    frame = pd.DataFrame({
        "x": list(range(60)),
        "offset": [index % 3 for index in range(60)],
        "target": [float(index * 2 + 5) for index in range(60)],
    })
    source = tmp_path / "regression.csv"
    frame.to_csv(source, index=False)

    metrics, _ = train_tabular(_context("regression"), source, tmp_path / "regression.joblib")

    assert metrics["rmse"] >= 0
    assert metrics["mae"] >= 0
    assert metrics["feature_count"] == 2


def test_worker_rejects_unsupported_framework_task_and_parameters(tmp_path):
    source = tmp_path / "data.csv"
    pd.DataFrame({"x": range(20), "target": range(20)}).to_csv(source, index=False)

    context = _context()
    context["model"]["framework"] = "transformers"
    with pytest.raises(TrainingAdapterError, match="only scikit-learn"):
        train_tabular(context, source, tmp_path / "bad.joblib")

    context = _context("text-generation")
    with pytest.raises(TrainingAdapterError, match="classification and regression"):
        train_tabular(context, source, tmp_path / "bad.joblib")

    context = _context()
    context["run"]["parameters"]["arbitrary_python"] = "import os"
    with pytest.raises(TrainingAdapterError, match="Unsupported training parameters"):
        train_tabular(context, source, tmp_path / "bad.joblib")


def test_worker_rejects_missing_target_and_small_dataset(tmp_path):
    source = tmp_path / "small.csv"
    pd.DataFrame({"feature": [1, 2, 3], "target": [0, 1, 0]}).to_csv(source, index=False)
    with pytest.raises(TrainingAdapterError, match="At least 10 rows"):
        train_tabular(_context(), source, tmp_path / "small.joblib")


@pytest.mark.parametrize("task", ["classification", "regression"])
def test_portable_model_records_numeric_rules(tmp_path, task):
    import json
    context = _context(task)
    context["run"]["parameters"] = {"target_column": "target", "serve_tree": True}
    csv = tmp_path / "training.csv"
    pd.DataFrame({"x": range(50), "target": [int(i >= 25) for i in range(50)]}).to_csv(csv, index=False)
    metrics, output = train_tabular(context, csv, tmp_path / "model.joblib")
    tree = json.loads(output.read_text())
    assert tree["features"] == ["x"]
    assert tree["format"] == "polygen.tree.v1"
    assert metrics["validation_rows"] == 10
