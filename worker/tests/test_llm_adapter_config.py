import pandas as pd
import pytest

from polygen_worker.trainer import TrainingAdapterError
from polygen_worker import trainer_llm
from polygen_worker.trainer_llm import _validated_config


def _context():
    return {
        "run": {
            "parameters": {
                "prompt_column": "prompt",
                "response_column": "response",
                "epochs": 1,
                "batch_size": 1,
                "gradient_accumulation_steps": 8,
                "max_length": 1024,
            },
        },
        "model": {
            "framework": "transformers",
            "task_type": "text-generation",
            "base_model": "Qwen/Qwen2.5-1.5B",
            "configuration": {},
        },
    }


def _frame():
    return pd.DataFrame({
        "prompt": ["Write a summary of sample " + str(i) for i in range(40)],
        "response": ["This is a short summary for sample " + str(i) for i in range(40)],
    })


def test_llm_adapter_validates_qlora_configuration():
    config = _validated_config(_context(), _frame())
    assert config["base_model"] == "Qwen/Qwen2.5-1.5B"
    assert config["prompt_column"] == "prompt"
    assert config["response_column"] == "response"
    assert config["epochs"] == 1
    assert config["lora_r"] == 8
    assert config["target_modules"] == ["q_proj", "v_proj"]


def test_llm_adapter_rejects_wrong_framework_and_missing_columns():
    context = _context()
    context["model"]["framework"] = "scikit-learn"
    with pytest.raises(TrainingAdapterError, match="transformers framework"):
        _validated_config(context, _frame())

    context = _context()
    context["run"]["parameters"]["response_column"] = "missing"
    with pytest.raises(TrainingAdapterError, match="response_column"):
        _validated_config(context, _frame())


def test_llm_adapter_rejects_unsafe_or_unbounded_parameters():
    context = _context()
    context["run"]["parameters"]["epochs"] = 99
    with pytest.raises(TrainingAdapterError, match="epochs"):
        _validated_config(context, _frame())

    context = _context()
    context["run"]["parameters"]["target_modules"] = ["arbitrary.custom.module"]
    with pytest.raises(TrainingAdapterError, match="unsupported module"):
        _validated_config(context, _frame())

    context = _context()
    context["run"]["parameters"]["shell_command"] = "echo unsafe"
    with pytest.raises(TrainingAdapterError, match="Unsupported LLM training parameters"):
        _validated_config(context, _frame())


def test_llm_adapter_has_training_split_dependency():
    assert callable(trainer_llm.train_test_split)
