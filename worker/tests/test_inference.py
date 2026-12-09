import json
import zipfile

import joblib
import numpy as np
import pytest

from polygen_worker.inference import (
    InferenceAdapterError,
    _extract_bundle,
    _texts,
    run_inference,
)


class FakeEstimator:
    classes_ = np.array(["negative", "positive"])

    def predict(self, frame):
        return np.array(["positive" if value > 0 else "negative" for value in frame["feature"]])

    def predict_proba(self, frame):
        return np.array([
            [0.1, 0.9] if value > 0 else [0.8, 0.2]
            for value in frame["feature"]
        ])


class FakePipeline:
    named_steps = {"model": FakeEstimator()}

    def predict(self, frame):
        return self.named_steps["model"].predict(frame)

    def predict_proba(self, frame):
        return self.named_steps["model"].predict_proba(frame)


def test_sklearn_inference_returns_predictions_and_probabilities(tmp_path):
    artifact = tmp_path / "model.joblib"
    joblib.dump({"pipeline": FakePipeline()}, artifact)
    context = {
        "model": {"framework": "scikit-learn", "task_type": "classification"},
        "request": {"inputs": {"rows": [{"feature": 1}, {"feature": -1}]}},
    }
    result = run_inference(context, artifact, tmp_path / "work")
    assert result["predictions"] == ["positive", "negative"]
    assert result["probabilities"][0]["positive"] == pytest.approx(0.9)
    assert result["probabilities"][1]["negative"] == pytest.approx(0.8)


def test_sklearn_inference_rejects_invalid_rows(tmp_path):
    artifact = tmp_path / "model.joblib"
    joblib.dump({"pipeline": FakePipeline()}, artifact)
    context = {
        "model": {"framework": "scikit-learn", "task_type": "classification"},
        "request": {"inputs": {"rows": [{"feature": 1}, "not-a-row"]}},
    }
    with pytest.raises(InferenceAdapterError, match="row must be a JSON object"):
        run_inference(context, artifact, tmp_path / "work")


def test_text_inputs_are_bounded():
    assert _texts({"texts": ["hello", "world"]}) == ["hello", "world"]
    assert _texts({"texts": "hello"}) == ["hello"]
    with pytest.raises(InferenceAdapterError, match="1 to"):
        _texts({"texts": []})
    with pytest.raises(InferenceAdapterError, match="non-empty string"):
        _texts({"texts": [" "]})


def test_model_bundle_extraction_supports_nested_transformer_directory(tmp_path):
    archive_path = tmp_path / "bundle.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("metadata.json", json.dumps({"adapter": "polygen.transformers.text-classification.v1"}))
        archive.writestr("model/config.json", json.dumps({"model_type": "bert"}))
        archive.writestr("model/tokenizer.json", "{}")
    model_dir = _extract_bundle(archive_path, tmp_path / "extracted")
    assert (model_dir / "metadata.json").is_file()
    assert (model_dir / "model" / "config.json").is_file()


def test_model_bundle_rejects_zip_slip(tmp_path):
    archive_path = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("../escape.txt", "unsafe")
        archive.writestr("metadata.json", "{}")
    with pytest.raises(InferenceAdapterError, match="unsafe path"):
        _extract_bundle(archive_path, tmp_path / "unsafe")
