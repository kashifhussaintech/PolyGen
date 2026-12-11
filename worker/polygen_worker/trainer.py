"""First-party scikit-learn tabular training adapter for the PolyGen worker."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    accuracy_score,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
)
from sklearn.model_selection import train_test_split
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.impute import SimpleImputer as Imputer


MAX_TRAINING_FILE_BYTES = 20 * 1024 * 1024
ALLOWED_PARAMETERS = {
    "target_column",
    "serve_tree",
    "test_size",
    "random_state",
    "n_estimators",
    "max_depth",
    "min_samples_leaf",
}


class TrainingAdapterError(ValueError):
    """Raised when a run cannot be handled safely by this adapter."""


def _read_frame(path: Path) -> pd.DataFrame:
    if not path.is_file():
        raise TrainingAdapterError("Dataset file is missing")
    if path.stat().st_size > MAX_TRAINING_FILE_BYTES:
        raise TrainingAdapterError("Dataset is larger than this worker adapter's 20 MB safety limit")
    suffix = path.suffix.lower()
    try:
        if suffix == ".csv":
            frame = pd.read_csv(path)
        elif suffix == ".jsonl":
            frame = pd.read_json(path, lines=True)
        elif suffix == ".json":
            with path.open("r", encoding="utf-8") as stream:
                payload = json.load(stream)
            if isinstance(payload, dict) and isinstance(payload.get("data"), list):
                payload = payload["data"]
            if not isinstance(payload, list) or not all(isinstance(row, dict) for row in payload):
                raise TrainingAdapterError("JSON dataset must contain an array of row objects")
            frame = pd.DataFrame(payload)
        else:
            raise TrainingAdapterError("Only CSV, JSON and JSONL datasets are supported by the tabular worker")
    except TrainingAdapterError:
        raise
    except Exception as exc:
        raise TrainingAdapterError(f"Could not parse dataset: {type(exc).__name__}") from exc

    if frame.empty or len(frame.columns) < 2:
        raise TrainingAdapterError("Dataset must contain at least one row, a target and one feature")
    if frame.columns.duplicated().any():
        raise TrainingAdapterError("Dataset contains duplicate column names")
    if len(frame) < 10:
        raise TrainingAdapterError("At least 10 rows are required for a train/test split")
    if len(frame.columns) > 100:
        raise TrainingAdapterError("This adapter supports at most 100 columns")
    return frame


def train_tabular(
    context: dict[str, Any],
    dataset_path: str | Path,
    output_path: str | Path,
) -> tuple[dict[str, float], Path]:
    run = context.get("run") or {}
    model = context.get("model") or {}
    dataset = context.get("dataset") or {}
    framework = str(model.get("framework") or "").lower()
    task_type = str(model.get("task_type") or "").lower()
    if framework not in {"scikit-learn", "sklearn"}:
        raise TrainingAdapterError("The built-in worker currently supports only scikit-learn models")
    if task_type not in {"classification", "regression"}:
        raise TrainingAdapterError("The built-in worker currently supports classification and regression only")

    parameters = run.get("parameters") or {}
    if not isinstance(parameters, dict):
        raise TrainingAdapterError("Run parameters must be a JSON object")
    unknown = sorted(set(parameters) - ALLOWED_PARAMETERS)
    if unknown:
        raise TrainingAdapterError("Unsupported training parameters: " + ", ".join(unknown))

    configuration = model.get("configuration") or {}
    if not isinstance(configuration, dict):
        configuration = {}
    target_column = parameters.get("target_column") or configuration.get("target_column")
    if not isinstance(target_column, str) or not target_column.strip():
        raise TrainingAdapterError("Set target_column in experiment parameters or model configuration")
    test_size = float(parameters.get("test_size", 0.2))
    random_state = int(parameters.get("random_state", 42))
    n_estimators = int(parameters.get("n_estimators", 200))
    max_depth = parameters.get("max_depth")
    max_depth = int(max_depth) if max_depth is not None else None
    min_samples_leaf = int(parameters.get("min_samples_leaf", 1))
    if not 0.1 <= test_size <= 0.4:
        raise TrainingAdapterError("test_size must be between 0.1 and 0.4")
    if not 10 <= n_estimators <= 1000:
        raise TrainingAdapterError("n_estimators must be between 10 and 1000")
    if max_depth is not None and not 1 <= max_depth <= 80:
        raise TrainingAdapterError("max_depth must be between 1 and 80")
    if not 1 <= min_samples_leaf <= 100:
        raise TrainingAdapterError("min_samples_leaf must be between 1 and 100")

    frame = _read_frame(Path(dataset_path))
    if target_column not in frame.columns:
        raise TrainingAdapterError(f"Target column '{target_column}' was not found in the dataset")
    frame = frame.dropna(subset=[target_column])
    if len(frame) < 10:
        raise TrainingAdapterError("At least 10 rows with a target value are required")

    y = frame[target_column]
    X = frame.drop(columns=[target_column])
    if X.empty:
        raise TrainingAdapterError("At least one feature column is required")
    if task_type == "regression":
        y = pd.to_numeric(y, errors="coerce")
        valid = y.notna()
        X, y = X.loc[valid], y.loc[valid]
        if len(y) < 10:
            raise TrainingAdapterError("Regression needs at least 10 rows with numeric target values")
    else:
        if y.nunique(dropna=True) < 2:
            raise TrainingAdapterError("Classification requires at least two target classes")

    numeric_columns = X.select_dtypes(include=["number", "bool"]).columns.tolist()
    categorical_columns = [column for column in X.columns if column not in numeric_columns]
    transformers = []
    if numeric_columns:
        numeric_pipeline = Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scale", StandardScaler()),
        ])
        transformers.append(("numeric", numeric_pipeline, numeric_columns))
    if categorical_columns:
        categorical_pipeline = Pipeline([
            ("imputer", Imputer(strategy="most_frequent")),
            ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=True)),
        ])
        transformers.append(("categorical", categorical_pipeline, categorical_columns))
    preprocessing = ColumnTransformer(transformers=transformers, remainder="drop")

    try:
        stratify = y if task_type == "classification" and y.value_counts().min() >= 2 else None
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=test_size, random_state=random_state, stratify=stratify,
        )
    except Exception as exc:
        raise TrainingAdapterError(f"Could not create a valid train/test split: {exc}") from exc

    if task_type == "classification":
        estimator = RandomForestClassifier(
            n_estimators=n_estimators, max_depth=max_depth,
            min_samples_leaf=min_samples_leaf, random_state=random_state,
            n_jobs=-1, class_weight="balanced_subsample",
        )
    else:
        estimator = RandomForestRegressor(
            n_estimators=n_estimators, max_depth=max_depth,
            min_samples_leaf=min_samples_leaf, random_state=random_state,
            n_jobs=-1,
        )

    serve_tree = parameters.get("serve_tree", False)
    if not isinstance(serve_tree, bool):
        raise TrainingAdapterError("serve_tree must be true or false")
    if serve_tree:
        if X.shape[1] > 100 or any(not isinstance(name, str) or not name for name in X.columns):
            raise TrainingAdapterError("Serving supports at most 100 named features")
        if categorical_columns or not (np.abs(X.to_numpy(dtype=float)) <= np.finfo(np.float32).max).all():
            raise TrainingAdapterError("Serving requires complete numeric features within the float32 range")
        if "n_estimators" in parameters:
            raise TrainingAdapterError("n_estimators applies only to random forests")
        if max_depth and max_depth > 10:
            raise TrainingAdapterError("Served trees support a maximum depth of 10")
        tree_type = DecisionTreeClassifier if task_type == "classification" else DecisionTreeRegressor
        estimator = tree_type(max_depth=max_depth or 6, min_samples_leaf=min_samples_leaf, random_state=random_state)
        preprocessing = "passthrough"

    pipeline = Pipeline([("preprocess", preprocessing), ("model", estimator)])
    try:
        pipeline.fit(X_train, y_train)
        predictions = pipeline.predict(X_test)
    except Exception as exc:
        raise TrainingAdapterError(f"Model fitting failed: {type(exc).__name__}: {exc}") from exc

    if task_type == "classification":
        metrics = {
            "accuracy": float(accuracy_score(y_test, predictions)),
            "precision_weighted": float(precision_score(y_test, predictions, average="weighted", zero_division=0)),
            "recall_weighted": float(recall_score(y_test, predictions, average="weighted", zero_division=0)),
            "f1_weighted": float(f1_score(y_test, predictions, average="weighted", zero_division=0)),
        }
    else:
        mse = float(mean_squared_error(y_test, predictions))
        metrics = {
            "mae": float(mean_absolute_error(y_test, predictions)),
            "rmse": float(np.sqrt(mse)),
            "r2": float(r2_score(y_test, predictions)),
        }

    metrics.update({
        "training_rows": float(len(X_train)),
        "validation_rows": float(len(X_test)),
        "feature_count": float(X.shape[1]),
        "dataset_rows": float(len(X)),
    })
    if not all(np.isfinite(value) for value in metrics.values()):
        raise TrainingAdapterError("Training produced a non-finite evaluation metric")

    artifact_path = Path(output_path)
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    if serve_tree:
        tree = estimator.tree_
        values = tree.value[:, 0, :]
        outputs = estimator.classes_[values.argmax(axis=1)] if task_type == "classification" else values[:, 0]
        artifact_path = artifact_path.with_name("served-tree.json")
        artifact_path.write_text(json.dumps({
            "format": "polygen.tree.v1", "features": list(X.columns),
            "left": tree.children_left.tolist(), "right": tree.children_right.tolist(),
            "feature": tree.feature.tolist(), "threshold": tree.threshold.tolist(),
            "output": outputs.tolist(),
        }, allow_nan=False), encoding="utf-8")
        return metrics, artifact_path

    bundle = {
        "pipeline": pipeline,
        "metadata": {
            "adapter": "polygen.sklearn.tabular.v1",
            "task_type": task_type,
            "framework": "scikit-learn",
            "model_id": run.get("model_id"),
            "run_id": run.get("id"),
            "dataset_id": dataset.get("id"),
            "target_column": target_column,
            "metrics": metrics,
        },
    }
    joblib.dump(bundle, artifact_path, compress=3)
    return metrics, artifact_path
