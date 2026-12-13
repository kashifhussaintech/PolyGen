"""Run the Foundry classifier on an Iris CSV without a remote worker."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from sklearn.datasets import load_iris

from polygen_worker.trainer import train_tabular


def main():
    context = {
        "model": {"framework": "scikit-learn", "task_type": "classification", "configuration": {}},
        "dataset": {"id": "iris"},
        "run": {"id": "demo", "model_id": "iris-forest", "parameters": {
            "target_column": "target", "random_state": 7, "n_estimators": 40,
        }},
    }
    with TemporaryDirectory() as folder:
        source = Path(folder) / "iris.csv"
        load_iris(as_frame=True).frame.to_csv(source, index=False)
        metrics, artifact = train_tabular(context, source, source.with_suffix(".joblib"))
        if not artifact.is_file() or metrics["validation_rows"] <= 0 or metrics["accuracy"] < 0.8:
            raise RuntimeError("Iris validation failed")
        print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
