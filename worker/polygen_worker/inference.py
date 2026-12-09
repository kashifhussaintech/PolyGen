"""Local artifact loading and inference for supported PolyGen model adapters."""
from __future__ import annotations

import json
import math
import os
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

import joblib
import numpy as np
import pandas as pd


MAX_BATCH_SIZE = 100
MAX_TEXT_ITEMS = 64
MAX_TEXT_CHARS = 20_000
MAX_NEW_TOKENS = 256
MAX_EXTRACTED_BYTES = 1024 * 1024 * 1024


class InferenceAdapterError(ValueError):
    """Raised when an inference request is invalid or unsupported."""


def _finite(value):
    if isinstance(value, (np.floating, np.integer)):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _extract_bundle(archive_path: Path, destination: Path) -> Path:
    destination.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(archive_path) as archive:
            infos = archive.infolist()
            if not infos or len(infos) > 10_000:
                raise InferenceAdapterError("Model bundle contains an invalid number of files")
            total = 0
            for info in infos:
                name = PurePosixPath(info.filename)
                if name.is_absolute() or ".." in name.parts or not name.parts:
                    raise InferenceAdapterError("Model bundle contains an unsafe path")
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    raise InferenceAdapterError("Model bundle must not contain symbolic links")
                total += info.file_size
                if total > MAX_EXTRACTED_BYTES:
                    raise InferenceAdapterError("Extracted model bundle exceeds the 1 GB safety limit")
            archive.extractall(destination)
    except zipfile.BadZipFile as exc:
        raise InferenceAdapterError("Model artifact is not a valid ZIP bundle") from exc

    metadata_paths = list(destination.rglob("metadata.json"))
    if len(metadata_paths) != 1:
        raise InferenceAdapterError("Model bundle must contain exactly one metadata.json")
    return metadata_paths[0].parent


def _metadata(model_dir: Path) -> dict[str, Any]:
    try:
        data = json.loads((model_dir / "metadata.json").read_text(encoding="utf-8"))
    except Exception as exc:
        raise InferenceAdapterError("Model bundle metadata is unreadable") from exc
    if not isinstance(data, dict):
        raise InferenceAdapterError("Model bundle metadata must be an object")
    return data


def _sklearn(context: dict[str, Any], artifact_path: Path) -> dict[str, Any]:
    inputs = context.get("request", {}).get("inputs") or {}
    rows = inputs.get("rows")
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_BATCH_SIZE:
        raise InferenceAdapterError("Provide rows as an object or a list of 1 to 100 row objects")
    if any(not isinstance(row, dict) for row in rows):
        raise InferenceAdapterError("Each inference row must be a JSON object")
    try:
        bundle = joblib.load(artifact_path)
    except Exception as exc:
        raise InferenceAdapterError(f"Could not load sklearn model artifact: {type(exc).__name__}") from exc
    if not isinstance(bundle, dict) or "pipeline" not in bundle:
        raise InferenceAdapterError("sklearn artifact bundle is invalid")
    pipeline = bundle["pipeline"]
    try:
        frame = pd.DataFrame(rows)
        predictions = pipeline.predict(frame)
        output = {"predictions": [_finite(value) for value in predictions]}
        if hasattr(pipeline, "predict_proba"):
            probabilities = pipeline.predict_proba(frame)
            estimator = pipeline.named_steps.get("model")
            classes = getattr(estimator, "classes_", None)
            output["probabilities"] = [
                {
                    str(_finite(classes[index])): _finite(probability)
                    for index, probability in enumerate(row)
                } if classes is not None else [_finite(value) for value in row]
                for row in probabilities
            ]
        return output
    except Exception as exc:
        raise InferenceAdapterError(f"sklearn prediction failed: {type(exc).__name__}: {exc}") from exc


def _texts(inputs: dict[str, Any], field="texts") -> list[str]:
    values = inputs.get(field)
    if isinstance(values, str) and field == "texts":
        values = [values]
    if not isinstance(values, list) or not 1 <= len(values) <= MAX_TEXT_ITEMS:
        raise InferenceAdapterError(f"Provide {field} as a list of 1 to {MAX_TEXT_ITEMS} strings")
    if any(not isinstance(value, str) or not value.strip() or len(value) > MAX_TEXT_CHARS for value in values):
        raise InferenceAdapterError(f"Each {field} item must be a non-empty string of at most {MAX_TEXT_CHARS} characters")
    return values


def _transformer_classification(context: dict[str, Any], model_dir: Path) -> dict[str, Any]:
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    inputs = context.get("request", {}).get("inputs") or {}
    texts = _texts(inputs)
    model_path = model_dir / "model" if (model_dir / "model" / "config.json").is_file() else model_dir
    try:
        tokenizer = AutoTokenizer.from_pretrained(model_path, local_files_only=True, use_fast=True)
        model = AutoModelForSequenceClassification.from_pretrained(model_path, local_files_only=True)
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        model.to(device)
        model.eval()
        encoded = tokenizer(texts, padding=True, truncation=True, max_length=512, return_tensors="pt")
        encoded = {key: value.to(device) for key, value in encoded.items()}
        with torch.no_grad():
            logits = model(**encoded).logits
            probabilities = torch.softmax(logits, dim=-1).cpu().numpy()
        labels = model.config.id2label or {}
        return {
            "predictions": [
                {
                    "label": str(labels.get(int(np.argmax(row)), int(np.argmax(row)))),
                    "confidence": _finite(float(np.max(row))),
                }
                for row in probabilities
            ],
            "probabilities": [
                {str(labels.get(index, index)): _finite(float(score)) for index, score in enumerate(row)}
                for row in probabilities
            ],
            "device": device.type,
        }
    except InferenceAdapterError:
        raise
    except Exception as exc:
        raise InferenceAdapterError(f"Transformer classification failed: {type(exc).__name__}: {exc}") from exc


def _qlora_generation(context: dict[str, Any], model_dir: Path) -> dict[str, Any]:
    try:
        import torch
        from peft import PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    except ImportError as exc:
        raise InferenceAdapterError("QLoRA inference requires torch, transformers, peft and bitsandbytes") from exc
    if not torch.cuda.is_available():
        raise InferenceAdapterError("QLoRA generation requires a CUDA-enabled remote worker")

    inputs = context.get("request", {}).get("inputs") or {}
    prompts = inputs.get("prompts")
    if prompts is None and isinstance(inputs.get("prompt"), str):
        prompts = [inputs["prompt"]]
    if not isinstance(prompts, list) or not 1 <= len(prompts) <= MAX_TEXT_ITEMS:
        raise InferenceAdapterError(f"Provide prompts as a list of 1 to {MAX_TEXT_ITEMS} strings")
    if any(not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_TEXT_CHARS for prompt in prompts):
        raise InferenceAdapterError("Each prompt must be a non-empty string within the text size limit")
    settings = inputs.get("generation") or {}
    if not isinstance(settings, dict) or set(settings) - {"max_new_tokens", "temperature", "top_p"}:
        raise InferenceAdapterError("generation supports only max_new_tokens, temperature and top_p")
    max_new_tokens = settings.get("max_new_tokens", 128)
    temperature = settings.get("temperature", 0.7)
    top_p = settings.get("top_p", 0.9)
    if isinstance(max_new_tokens, bool) or not isinstance(max_new_tokens, int) or not 1 <= max_new_tokens <= MAX_NEW_TOKENS:
        raise InferenceAdapterError(f"max_new_tokens must be between 1 and {MAX_NEW_TOKENS}")
    if not isinstance(temperature, (int, float)) or not math.isfinite(temperature) or not 0 <= temperature <= 2:
        raise InferenceAdapterError("temperature must be between 0 and 2")
    if not isinstance(top_p, (int, float)) or not math.isfinite(top_p) or not 0.05 <= top_p <= 1:
        raise InferenceAdapterError("top_p must be between 0.05 and 1")

    metadata = _metadata(model_dir)
    base_model = metadata.get("base_model")
    if not isinstance(base_model, str) or not base_model:
        raise InferenceAdapterError("QLoRA adapter metadata is missing its base_model")
    token = os.getenv("HF_TOKEN") or None
    compute_dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    try:
        tokenizer = AutoTokenizer.from_pretrained(base_model, token=token, use_fast=True)
        if tokenizer.pad_token is None:
            tokenizer.pad_token = tokenizer.eos_token
        tokenizer.padding_side = "left"
        quantization = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=compute_dtype,
            bnb_4bit_use_double_quant=True,
        )
        model = AutoModelForCausalLM.from_pretrained(
            base_model,
            quantization_config=quantization,
            device_map="auto",
            torch_dtype=compute_dtype,
            token=token,
        )
        model = PeftModel.from_pretrained(model, model_dir, is_trainable=False)
        model.eval()
        encoded = tokenizer(prompts, padding=True, truncation=True, max_length=2048, return_tensors="pt")
        encoded = {key: value.to(model.device) for key, value in encoded.items()}
        kwargs = {
            "max_new_tokens": max_new_tokens,
            "do_sample": float(temperature) > 0,
            "top_p": float(top_p),
            "pad_token_id": tokenizer.pad_token_id,
        }
        if float(temperature) > 0:
            kwargs["temperature"] = float(temperature)
        with torch.no_grad():
            generated = model.generate(**encoded, **kwargs)
        decoded = []
        prompt_width = int(encoded["input_ids"].shape[1])
        for sequence in generated:
            decoded.append(tokenizer.decode(sequence[prompt_width:], skip_special_tokens=True))
        return {"generations": decoded, "device": "cuda", "base_model": base_model}
    except InferenceAdapterError:
        raise
    except Exception as exc:
        raise InferenceAdapterError(f"QLoRA generation failed: {type(exc).__name__}: {exc}") from exc


def run_inference(context: dict[str, Any], artifact_path: str | Path, work_dir: str | Path) -> dict[str, Any]:
    model = context.get("model") or {}
    framework = str(model.get("framework") or "").lower()
    task_type = str(model.get("task_type") or "").lower()
    path = Path(artifact_path)
    if framework == "scikit-learn" and task_type in {"classification", "regression"}:
        return _sklearn(context, path)
    if framework == "transformers" and task_type == "text-classification":
        model_dir = _extract_bundle(path, Path(work_dir) / "transformer-model")
        return _transformer_classification(context, model_dir)
    if framework == "transformers" and task_type == "text-generation":
        model_dir = _extract_bundle(path, Path(work_dir) / "qlora-adapter")
        return _qlora_generation(context, model_dir)
    raise InferenceAdapterError(f"Unsupported inference adapter: {framework}/{task_type}")
