"""Optional QLoRA supervised fine-tuning for causal language models.

Requires a CUDA-enabled remote worker. Heavy dependencies are optional and are
loaded only when this exact framework/task capability is claimed.
"""
from __future__ import annotations

import json
import math
import os
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

from .trainer import TrainingAdapterError, MAX_TRAINING_FILE_BYTES


ALLOWED_PARAMETERS = {
    "text_column",
    "prompt_column",
    "response_column",
    "test_size",
    "random_state",
    "epochs",
    "batch_size",
    "gradient_accumulation_steps",
    "max_length",
    "learning_rate",
    "lora_r",
    "lora_alpha",
    "lora_dropout",
    "target_modules",
}
ALLOWED_TARGET_MODULES = {
    "q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj",
    "query_key_value", "dense", "c_attn", "c_proj",
}


def _read_frame(path: Path) -> pd.DataFrame:
    if not path.is_file():
        raise TrainingAdapterError("Dataset file is missing")
    if path.stat().st_size > MAX_TRAINING_FILE_BYTES:
        raise TrainingAdapterError("LLM dataset exceeds the 20 MB worker safety limit")
    try:
        suffix = path.suffix.lower()
        if suffix == ".csv":
            frame = pd.read_csv(path)
        elif suffix == ".jsonl":
            frame = pd.read_json(path, lines=True)
        elif suffix == ".json":
            payload = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(payload, dict) and isinstance(payload.get("data"), list):
                payload = payload["data"]
            if not isinstance(payload, list) or not all(isinstance(item, dict) for item in payload):
                raise TrainingAdapterError("JSON dataset must contain an array of row objects")
            frame = pd.DataFrame(payload)
        else:
            raise TrainingAdapterError("Only CSV, JSON and JSONL datasets are supported")
    except TrainingAdapterError:
        raise
    except Exception as exc:
        raise TrainingAdapterError(f"Could not parse LLM dataset: {type(exc).__name__}") from exc
    if frame.empty or len(frame) < 20:
        raise TrainingAdapterError("LLM fine-tuning requires at least 20 rows")
    if frame.columns.duplicated().any():
        raise TrainingAdapterError("Dataset contains duplicate column names")
    return frame


def _validated_config(context: dict[str, Any], frame: pd.DataFrame) -> dict[str, Any]:
    run = context.get("run") or {}
    model = context.get("model") or {}
    params = run.get("parameters") or {}
    if not isinstance(params, dict):
        raise TrainingAdapterError("Run parameters must be a JSON object")
    unknown = sorted(set(params) - ALLOWED_PARAMETERS)
    if unknown:
        raise TrainingAdapterError("Unsupported LLM training parameters: " + ", ".join(unknown))
    if str(model.get("framework") or "").lower() != "transformers":
        raise TrainingAdapterError("This adapter only supports the transformers framework")
    if str(model.get("task_type") or "").lower() != "text-generation":
        raise TrainingAdapterError("This adapter only supports text-generation")
    base_model = model.get("base_model")
    if not isinstance(base_model, str) or not base_model.strip() or len(base_model) > 300:
        raise TrainingAdapterError("Set a Hugging Face base_model identifier on the model")

    config = model.get("configuration") or {}
    if not isinstance(config, dict):
        config = {}
    prompt_column = params.get("prompt_column") or config.get("prompt_column")
    response_column = params.get("response_column") or config.get("response_column")
    text_column = params.get("text_column") or config.get("text_column")
    if not text_column and not (prompt_column and response_column):
        raise TrainingAdapterError("Set text_column or both prompt_column and response_column")
    for label, column in (("text_column", text_column), ("prompt_column", prompt_column), ("response_column", response_column)):
        if column is not None and (not isinstance(column, str) or column not in frame.columns):
            raise TrainingAdapterError(f"{label} must name an existing dataset column")
    if prompt_column and response_column and prompt_column == response_column:
        raise TrainingAdapterError("Prompt and response columns must be different")

    target_modules = params.get("target_modules", config.get("target_modules", ["q_proj", "v_proj"]))
    if isinstance(target_modules, str):
        target_modules = [item.strip() for item in target_modules.split(",") if item.strip()]
    if not isinstance(target_modules, (list, tuple)) or not 1 <= len(target_modules) <= 12:
        raise TrainingAdapterError("target_modules must be a list of 1 to 12 supported module names")
    if any(item not in ALLOWED_TARGET_MODULES for item in target_modules):
        raise TrainingAdapterError("target_modules contains an unsupported module name")

    result = {
        "base_model": base_model.strip(),
        "text_column": text_column,
        "prompt_column": prompt_column,
        "response_column": response_column,
        "test_size": float(params.get("test_size", 0.1)),
        "random_state": int(params.get("random_state", 42)),
        "epochs": int(params.get("epochs", 1)),
        "batch_size": int(params.get("batch_size", 1)),
        "gradient_accumulation_steps": int(params.get("gradient_accumulation_steps", 8)),
        "max_length": int(params.get("max_length", 1024)),
        "learning_rate": float(params.get("learning_rate", 2e-4)),
        "lora_r": int(params.get("lora_r", 8)),
        "lora_alpha": int(params.get("lora_alpha", 16)),
        "lora_dropout": float(params.get("lora_dropout", 0.05)),
        "target_modules": list(target_modules),
    }
    if not 0.1 <= result["test_size"] <= 0.3:
        raise TrainingAdapterError("test_size must be between 0.1 and 0.3")
    if not 1 <= result["epochs"] <= 5:
        raise TrainingAdapterError("epochs must be between 1 and 5")
    if not 1 <= result["batch_size"] <= 4:
        raise TrainingAdapterError("batch_size must be between 1 and 4")
    if not 1 <= result["gradient_accumulation_steps"] <= 32:
        raise TrainingAdapterError("gradient_accumulation_steps must be between 1 and 32")
    if not 128 <= result["max_length"] <= 4096:
        raise TrainingAdapterError("max_length must be between 128 and 4096")
    if not math.isfinite(result["learning_rate"]) or not 1e-6 <= result["learning_rate"] <= 5e-4:
        raise TrainingAdapterError("learning_rate must be between 0.000001 and 0.0005")
    if not 1 <= result["lora_r"] <= 64 or not 1 <= result["lora_alpha"] <= 128:
        raise TrainingAdapterError("LoRA rank must be 1–64 and alpha 1–128")
    if not math.isfinite(result["lora_dropout"]) or not 0 <= result["lora_dropout"] <= 0.3:
        raise TrainingAdapterError("lora_dropout must be between 0 and 0.3")
    return result


def train_llm_lora(
    context: dict[str, Any],
    dataset_path: str | Path,
    output_path: str | Path,
) -> tuple[dict[str, float], Path]:
    frame = _read_frame(Path(dataset_path))
    config = _validated_config(context, frame)

    if config["text_column"]:
        data = frame[[config["text_column"]]].dropna()
        texts = data[config["text_column"]].astype(str).str.strip().tolist()
        prompts = None
    else:
        data = frame[[config["prompt_column"], config["response_column"]]].dropna()
        prompts = data[config["prompt_column"]].astype(str).tolist()
        responses = data[config["response_column"]].astype(str).tolist()
        texts = [prompt + "\n" + response for prompt, response in zip(prompts, responses)]

    valid = [(text, prompt if prompts is not None else None) for text, prompt in zip(texts, prompts or [None] * len(texts)) if text.strip()]
    if len(valid) < 20:
        raise TrainingAdapterError("LLM fine-tuning requires at least 20 non-empty training examples")
    texts = [item[0] for item in valid]
    prompt_texts = [item[1] for item in valid] if prompts is not None else None

    try:
        import torch
        from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
        from torch.utils.data import Dataset
        from transformers import (
            AutoModelForCausalLM,
            AutoTokenizer,
            BitsAndBytesConfig,
            DataCollatorForSeq2Seq,
            Trainer,
            TrainingArguments,
        )
    except ImportError as exc:
        raise TrainingAdapterError(
            "QLoRA adapter dependencies are missing. Install worker/requirements-llm.txt"
        ) from exc

    if not torch.cuda.is_available():
        raise TrainingAdapterError("QLoRA text-generation training requires a CUDA-enabled remote GPU worker")

    try:
        train_texts, eval_texts, train_prompts, eval_prompts = train_test_split(
            texts,
            prompt_texts if prompt_texts is not None else [None] * len(texts),
            test_size=config["test_size"],
            random_state=config["random_state"],
        )
    except Exception as exc:
        raise TrainingAdapterError(f"Could not split LLM dataset: {exc}") from exc

    hf_token = os.getenv("HF_TOKEN") or None
    tokenizer = AutoTokenizer.from_pretrained(config["base_model"], use_fast=True, token=hf_token)
    if tokenizer.pad_token is None:
        if tokenizer.eos_token is None:
            raise TrainingAdapterError("Selected tokenizer has no pad or EOS token")
        tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = "right"

    use_bf16 = bool(torch.cuda.is_bf16_supported())
    compute_dtype = torch.bfloat16 if use_bf16 else torch.float16
    quantization = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=compute_dtype,
        bnb_4bit_use_double_quant=True,
    )
    model = AutoModelForCausalLM.from_pretrained(
        config["base_model"],
        quantization_config=quantization,
        device_map="auto",
        torch_dtype=compute_dtype,
        token=hf_token,
    )
    model.config.use_cache = False
    model.config.pad_token_id = tokenizer.pad_token_id
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    lora = LoraConfig(
        r=config["lora_r"],
        lora_alpha=config["lora_alpha"],
        lora_dropout=config["lora_dropout"],
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=config["target_modules"],
    )
    model = get_peft_model(model, lora)

    class CausalTextDataset(Dataset):
        def __init__(self, examples, prompts_for_examples):
            self.examples = examples
            self.prompts = prompts_for_examples
            self.rows = []
            for text, prompt in zip(self.examples, self.prompts):
                encoded = tokenizer(
                    text,
                    truncation=True,
                    max_length=config["max_length"],
                    add_special_tokens=True,
                )
                input_ids = encoded["input_ids"]
                labels = input_ids.copy()
                if prompt is not None:
                    prompt_ids = tokenizer(
                        prompt + "\n",
                        truncation=True,
                        max_length=config["max_length"],
                        add_special_tokens=True,
                    )["input_ids"]
                    mask_count = min(len(prompt_ids), len(labels))
                    labels[:mask_count] = [-100] * mask_count
                if not any(label != -100 for label in labels):
                    continue
                self.rows.append({
                    "input_ids": input_ids,
                    "attention_mask": encoded["attention_mask"],
                    "labels": labels,
                })

        def __len__(self):
            return len(self.rows)

        def __getitem__(self, index):
            return self.rows[index]

    train_dataset = CausalTextDataset(train_texts, train_prompts)
    eval_dataset = CausalTextDataset(eval_texts, eval_prompts)
    if len(train_dataset) < 10 or len(eval_dataset) < 2:
        raise TrainingAdapterError("Too few tokenized examples remain after prompt masking and sequence truncation")

    with tempfile.TemporaryDirectory(prefix="polygen-qlora-") as temp_dir:
        output_dir = Path(temp_dir) / "trainer"
        training_args = TrainingArguments(
            output_dir=str(output_dir),
            num_train_epochs=config["epochs"],
            per_device_train_batch_size=config["batch_size"],
            per_device_eval_batch_size=config["batch_size"],
            gradient_accumulation_steps=config["gradient_accumulation_steps"],
            learning_rate=config["learning_rate"],
            logging_steps=10,
            logging_strategy="steps",
            save_strategy="no",
            report_to=[],
            fp16=not use_bf16,
            bf16=use_bf16,
            gradient_checkpointing=True,
            optim="paged_adamw_8bit",
            remove_unused_columns=False,
            dataloader_pin_memory=True,
        )
        trainer = Trainer(
            model=model,
            args=training_args,
            train_dataset=train_dataset,
            eval_dataset=eval_dataset,
            data_collator=DataCollatorForSeq2Seq(
                tokenizer=tokenizer,
                model=model,
                padding=True,
                label_pad_token_id=-100,
            ),
        )
        try:
            train_result = trainer.train()
            eval_result = trainer.evaluate()
        except Exception as exc:
            raise TrainingAdapterError(f"QLoRA fine-tuning failed: {type(exc).__name__}: {exc}") from exc

        train_loss = float(getattr(train_result, "training_loss", 0.0))
        eval_loss = float(eval_result.get("eval_loss", float("nan")))
        if not math.isfinite(train_loss) or not math.isfinite(eval_loss):
            raise TrainingAdapterError("QLoRA training produced non-finite loss metrics")
        metrics = {
            "train_loss": train_loss,
            "eval_loss": eval_loss,
            "perplexity": float(math.exp(min(eval_loss, 50.0))),
            "training_examples": float(len(train_dataset)),
            "validation_examples": float(len(eval_dataset)),
            "epochs": float(config["epochs"]),
            "used_cuda": 1.0,
            "lora_rank": float(config["lora_r"]),
        }
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        adapter_dir = Path(temp_dir) / "adapter"
        trainer.model.save_pretrained(adapter_dir, safe_serialization=True)
        tokenizer.save_pretrained(adapter_dir)
        metadata = {
            "adapter": "polygen.transformers.qlora.text-generation.v1",
            "framework": "transformers",
            "task_type": "text-generation",
            "base_model": config["base_model"],
            "configuration": config,
            "metrics": metrics,
            "run_id": (context.get("run") or {}).get("id"),
            "dataset_id": (context.get("dataset") or {}).get("id"),
        }
        (adapter_dir / "metadata.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2, allow_nan=False),
            encoding="utf-8",
        )
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in adapter_dir.rglob("*"):
                if path.is_file():
                    archive.write(path, path.relative_to(adapter_dir).as_posix())
    return metrics, target
