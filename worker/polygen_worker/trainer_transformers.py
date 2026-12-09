"""Optional Hugging Face Transformers text-classification adapter.

Heavy dependencies are imported only when a compatible run is selected, keeping
the lightweight tabular worker install small.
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
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder

from .trainer import TrainingAdapterError, MAX_TRAINING_FILE_BYTES


ALLOWED_PARAMETERS = {
    "target_column",
    "text_column",
    "test_size",
    "random_state",
    "epochs",
    "batch_size",
    "max_length",
    "learning_rate",
    "weight_decay",
}


def _load_frame(path: Path) -> pd.DataFrame:
    if not path.is_file():
        raise TrainingAdapterError("Dataset file is missing")
    if path.stat().st_size > MAX_TRAINING_FILE_BYTES:
        raise TrainingAdapterError("Dataset exceeds the 20 MB worker safety limit")
    suffix = path.suffix.lower()
    try:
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
        raise TrainingAdapterError(f"Could not parse transformer dataset: {type(exc).__name__}") from exc
    if frame.empty or len(frame) < 20:
        raise TrainingAdapterError("Text classification requires at least 20 rows")
    if frame.columns.duplicated().any():
        raise TrainingAdapterError("Dataset contains duplicate column names")
    return frame


def _validated_config(context: dict[str, Any], frame: pd.DataFrame) -> dict[str, Any]:
    run = context.get("run") or {}
    model = context.get("model") or {}
    parameters = run.get("parameters") or {}
    if not isinstance(parameters, dict):
        raise TrainingAdapterError("Run parameters must be a JSON object")
    unknown = sorted(set(parameters) - ALLOWED_PARAMETERS)
    if unknown:
        raise TrainingAdapterError("Unsupported transformer parameters: " + ", ".join(unknown))

    if str(model.get("framework") or "").lower() != "transformers":
        raise TrainingAdapterError("This adapter only supports the transformers framework")
    if str(model.get("task_type") or "").lower() != "text-classification":
        raise TrainingAdapterError("This adapter only supports text-classification")
    base_model = model.get("base_model")
    if not isinstance(base_model, str) or not base_model.strip() or len(base_model) > 300:
        raise TrainingAdapterError("Set a Hugging Face base_model identifier on the model")

    configuration = model.get("configuration") or {}
    if not isinstance(configuration, dict):
        configuration = {}
    target_column = parameters.get("target_column") or configuration.get("target_column")
    text_column = parameters.get("text_column") or configuration.get("text_column") or "text"
    if not isinstance(target_column, str) or target_column not in frame.columns:
        raise TrainingAdapterError("Set target_column to an existing dataset column")
    if not isinstance(text_column, str) or text_column not in frame.columns:
        raise TrainingAdapterError("Set text_column to an existing dataset column")
    if target_column == text_column:
        raise TrainingAdapterError("Text and target columns must be different")

    config = {
        "base_model": base_model.strip(),
        "target_column": target_column,
        "text_column": text_column,
        "test_size": float(parameters.get("test_size", 0.2)),
        "random_state": int(parameters.get("random_state", 42)),
        "epochs": int(parameters.get("epochs", 2)),
        "batch_size": int(parameters.get("batch_size", 4)),
        "max_length": int(parameters.get("max_length", 256)),
        "learning_rate": float(parameters.get("learning_rate", 2e-5)),
        "weight_decay": float(parameters.get("weight_decay", 0.01)),
    }
    if not 0.1 <= config["test_size"] <= 0.4:
        raise TrainingAdapterError("test_size must be between 0.1 and 0.4")
    if not 1 <= config["epochs"] <= 10:
        raise TrainingAdapterError("epochs must be between 1 and 10")
    if not 1 <= config["batch_size"] <= 32:
        raise TrainingAdapterError("batch_size must be between 1 and 32")
    if not 32 <= config["max_length"] <= 2048:
        raise TrainingAdapterError("max_length must be between 32 and 2048")
    if not math.isfinite(config["learning_rate"]) or not 1e-6 <= config["learning_rate"] <= 1e-3:
        raise TrainingAdapterError("learning_rate must be between 0.000001 and 0.001")
    if not math.isfinite(config["weight_decay"]) or not 0 <= config["weight_decay"] <= 0.2:
        raise TrainingAdapterError("weight_decay must be between 0 and 0.2")
    return config


def train_text_classifier(
    context: dict[str, Any],
    dataset_path: str | Path,
    output_path: str | Path,
) -> tuple[dict[str, float], Path]:
    frame = _load_frame(Path(dataset_path))
    config = _validated_config(context, frame)

    data = frame[[config["text_column"], config["target_column"]]].dropna()
    data[config["text_column"]] = data[config["text_column"]].astype(str).str.strip()
    data[config["target_column"]] = data[config["target_column"]].astype(str)
    data = data[data[config["text_column"]].str.len() > 0]
    if len(data) < 20 or data[config["target_column"]].nunique() < 2:
        raise TrainingAdapterError("Text classification requires at least 20 usable rows and two target classes")

    labels = LabelEncoder()
    y = labels.fit_transform(data[config["target_column"]].tolist())
    if len(labels.classes_) > 100:
        raise TrainingAdapterError("This adapter supports at most 100 target classes")

    try:
        stratify = y if np.bincount(y).min() >= 2 else None
        train_idx, eval_idx = train_test_split(
            np.arange(len(data)),
            test_size=config["test_size"],
            random_state=config["random_state"],
            stratify=stratify,
        )
    except Exception as exc:
        raise TrainingAdapterError(f"Could not create a valid text classification split: {exc}") from exc

    # Optional dependencies are deliberately loaded only after compatibility
    # and dataset validation have succeeded.
    try:
        import torch
        from torch.utils.data import DataLoader, Dataset
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
    except ImportError as exc:
        raise TrainingAdapterError(
            "Transformers adapter dependencies are missing. Install worker/requirements-transformers.txt"
        ) from exc

    class TextDataset(Dataset):
        def __init__(self, texts, target_values):
            self.texts = list(texts)
            self.target_values = [int(item) for item in target_values]

        def __len__(self):
            return len(self.texts)

        def __getitem__(self, index):
            return self.texts[index], self.target_values[index]

    hf_token = os.getenv("HF_TOKEN") or None
    tokenizer = AutoTokenizer.from_pretrained(config["base_model"], use_fast=True, token=hf_token)
    if tokenizer.pad_token is None:
        if tokenizer.eos_token is None:
            raise TrainingAdapterError("Selected tokenizer has no padding or EOS token")
        tokenizer.pad_token = tokenizer.eos_token

    id2label = {index: str(label) for index, label in enumerate(labels.classes_)}
    label2id = {value: key for key, value in id2label.items()}
    model = AutoModelForSequenceClassification.from_pretrained(
        config["base_model"],
        num_labels=len(labels.classes_),
        id2label=id2label,
        label2id=label2id,
        ignore_mismatched_sizes=True,
        token=hf_token,
    )
    model.config.pad_token_id = tokenizer.pad_token_id

    texts = data[config["text_column"]].tolist()
    train_dataset = TextDataset([texts[index] for index in train_idx], y[train_idx])
    eval_dataset = TextDataset([texts[index] for index in eval_idx], y[eval_idx])

    def collate(batch):
        batch_texts, batch_labels = zip(*batch)
        encoded = tokenizer(
            list(batch_texts),
            padding=True,
            truncation=True,
            max_length=config["max_length"],
            return_tensors="pt",
        )
        encoded["labels"] = torch.tensor(batch_labels, dtype=torch.long)
        return encoded

    train_loader = DataLoader(
        train_dataset,
        batch_size=config["batch_size"],
        shuffle=True,
        collate_fn=collate,
    )
    eval_loader = DataLoader(
        eval_dataset,
        batch_size=config["batch_size"],
        shuffle=False,
        collate_fn=collate,
    )

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device)
    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=config["learning_rate"],
        weight_decay=config["weight_decay"],
    )

    total_steps = max(1, len(train_loader) * config["epochs"])
    scheduler = torch.optim.lr_scheduler.LinearLR(
        optimizer,
        start_factor=1.0,
        end_factor=0.2,
        total_iters=total_steps,
    )
    training_loss_values = []
    model.train()
    for _epoch in range(config["epochs"]):
        epoch_losses = []
        for batch in train_loader:
            optimizer.zero_grad(set_to_none=True)
            batch = {key: value.to(device) for key, value in batch.items()}
            output = model(**batch)
            loss = output.loss
            if loss is None or not torch.isfinite(loss):
                raise TrainingAdapterError("Transformer training produced a non-finite loss")
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            optimizer.step()
            scheduler.step()
            epoch_losses.append(float(loss.detach().cpu().item()))
        training_loss_values.append(float(np.mean(epoch_losses)) if epoch_losses else 0.0)

    model.eval()
    predictions, expected = [], []
    with torch.no_grad():
        for batch in eval_loader:
            labels_batch = batch["labels"].cpu().numpy().tolist()
            batch = {key: value.to(device) for key, value in batch.items()}
            logits = model(**{key: value for key, value in batch.items() if key != "labels"}).logits
            predictions.extend(torch.argmax(logits, dim=1).cpu().numpy().tolist())
            expected.extend(labels_batch)

    metrics = {
        "accuracy": float(accuracy_score(expected, predictions)),
        "f1_weighted": float(f1_score(expected, predictions, average="weighted", zero_division=0)),
        "training_loss": float(training_loss_values[-1] if training_loss_values else 0.0),
        "training_rows": float(len(train_dataset)),
        "validation_rows": float(len(eval_dataset)),
        "class_count": float(len(labels.classes_)),
        "epochs": float(config["epochs"]),
        "used_cuda": 1.0 if device.type == "cuda" else 0.0,
    }
    if not all(math.isfinite(value) for value in metrics.values()):
        raise TrainingAdapterError("Transformer training produced non-finite metrics")

    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="polygen-transformer-") as temp_dir:
        bundle_dir = Path(temp_dir)
        model_dir = bundle_dir / "model"
        model.save_pretrained(model_dir, safe_serialization=True)
        tokenizer.save_pretrained(model_dir)
        metadata = {
            "adapter": "polygen.transformers.text-classification.v1",
            "framework": "transformers",
            "task_type": "text-classification",
            "base_model": config["base_model"],
            "text_column": config["text_column"],
            "target_column": config["target_column"],
            "labels": id2label,
            "configuration": config,
            "metrics": metrics,
            "run_id": (context.get("run") or {}).get("id"),
            "dataset_id": (context.get("dataset") or {}).get("id"),
        }
        (bundle_dir / "metadata.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2, allow_nan=False),
            encoding="utf-8",
        )
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in bundle_dir.rglob("*"):
                if path.is_file():
                    archive.write(path, path.relative_to(bundle_dir).as_posix())
    return metrics, target
