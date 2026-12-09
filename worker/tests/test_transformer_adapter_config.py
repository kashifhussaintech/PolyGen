import pandas as pd
import pytest

from polygen_worker.trainer import TrainingAdapterError
from polygen_worker.trainer_transformers import _validated_config


def _context():
    return {
        "run": {
            "parameters": {
                "target_column": "label",
                "text_column": "text",
                "epochs": 2,
                "batch_size": 4,
                "max_length": 128,
            },
        },
        "model": {
            "framework": "transformers",
            "task_type": "text-classification",
            "base_model": "distilbert-base-uncased",
            "configuration": {},
        },
        "dataset": {"id": "dataset-text"},
    }


def _frame():
    return pd.DataFrame({
        "text": ["A useful sample sentence " + str(i) for i in range(40)],
        "label": ["positive" if i % 2 else "negative" for i in range(40)],
    })


def test_transformer_adapter_validates_text_classification_configuration():
    config = _validated_config(_context(), _frame())
    assert config["base_model"] == "distilbert-base-uncased"
    assert config["target_column"] == "label"
    assert config["text_column"] == "text"
    assert config["epochs"] == 2
    assert config["batch_size"] == 4


def test_transformer_adapter_rejects_wrong_model_family_and_missing_columns():
    context = _context()
    context["model"]["framework"] = "scikit-learn"
    with pytest.raises(TrainingAdapterError, match="transformers framework"):
        _validated_config(context, _frame())

    context = _context()
    context["run"]["parameters"]["text_column"] = "body"
    with pytest.raises(TrainingAdapterError, match="text_column"):
        _validated_config(context, _frame())


def test_transformer_adapter_rejects_unsafe_training_parameters():
    context = _context()
    context["run"]["parameters"]["epochs"] = 100
    with pytest.raises(TrainingAdapterError, match="epochs"):
        _validated_config(context, _frame())

    context = _context()
    context["run"]["parameters"]["shell_command"] = "echo unsafe"
    with pytest.raises(TrainingAdapterError, match="Unsupported transformer parameters"):
        _validated_config(context, _frame())
