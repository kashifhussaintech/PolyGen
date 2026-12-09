"""AI-assisted declarative workflow proposals for PolyGen.

The language model can propose a workflow definition, but cannot run it, save it,
choose credentials, or emit arbitrary code. Every response is schema-validated
against the automation engine's allowlisted actions.
"""
import json
import os
import re

import httpx

from app.services.foundry_automations import validate_definition

DEFAULT_MODEL = os.getenv("POLYGEN_AUTOMATION_LLM_MODEL", "qwen2.5:1.5b").strip()
MAX_OUTPUT_TOKENS = 1200

SYSTEM_PROMPT = """You are the PolyGen AI Automation Planner.
Return exactly one JSON object with these fields:
name, description, trigger_type, trigger_config, steps.
Do not use markdown or code fences.
Triggers:
- manual: trigger_config must be {}
- event: trigger_config must be {"event_type":"dataset.ready"|"experiment.succeeded"|"experiment.failed"}
- schedule: trigger_config must be {"every_seconds": integer from 300 to 2592000}
Allowed steps only:
- {"id":"step_id","action":"dataset.assert_ready","inputs":{"dataset_id":"...","expected_format":"csv|json|jsonl optional"}}
- {"id":"step_id","action":"experiment.enqueue","inputs":{"model_id":"...","dataset_id":"...","parameters":{} optional}}
- {"id":"step_id","action":"notification.emit","inputs":{"message":"...","level":"info|warning|error optional"}}
Do not invent project, model or dataset IDs. If IDs are missing, use clear placeholders such as REPLACE_WITH_DATASET_ID and REPLACE_WITH_MODEL_ID; the user must replace them before saving. Do not include SQL, shell commands, Python, scripts, HTTP requests, external connectors or arbitrary tool calls. Workflows have 1 to 20 ordered steps. Keep descriptions concise. Only generate a proposal; never claim it has been saved or executed."""


def _content_from_response(payload):
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise RuntimeError("Automation model returned no completion choices")
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("Automation model returned an empty proposal")
    return content.strip()


def _parse_json(content):
    lines = content.strip().splitlines()
    if lines and lines[0].strip().startswith(chr(96) * 3):
        lines = lines[1:]
    if lines and lines[-1].strip().startswith(chr(96) * 3):
        lines = lines[:-1]
    try:
        value = json.loads("\n".join(lines))
    except json.JSONDecodeError as exc:
        raise RuntimeError("Automation model did not return valid JSON") from exc
    if not isinstance(value, dict):
        raise RuntimeError("Automation model proposal must be a JSON object")
    return value


def propose_workflow(project_id: str, prompt: str):
    del project_id  # IDs must be supplied by the user, not guessed by the model.
    prompt = (prompt or "").strip()
    if not 8 <= len(prompt) <= 2000:
        raise ValueError("Automation prompt must contain 8 to 2000 characters")

    base_url = os.getenv("POLYGEN_AUTOMATION_LLM_BASE_URL", os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1")).strip().rstrip("/")
    api_key = os.getenv("POLYGEN_AUTOMATION_LLM_API_KEY", "").strip()
    model = os.getenv("POLYGEN_AUTOMATION_LLM_MODEL", DEFAULT_MODEL).strip()
    if not base_url:
        raise RuntimeError(
            "AI automation planning is not configured. Set POLYGEN_AUTOMATION_LLM_BASE_URL "
            "to an OpenAI-compatible model endpoint. The default is local Ollama at "
            "http://127.0.0.1:11434/v1."
        )
    if not base_url.startswith(("https://", "http://")) or len(base_url) > 500:
        raise RuntimeError("Automation model base URL must be a valid HTTP(S) endpoint")
    if not model or len(model) > 120:
        raise RuntimeError("Automation model name must contain 1 to 120 characters")

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    request_body = {
        "model": model,
        "temperature": 0.1,
        "max_tokens": MAX_OUTPUT_TOKENS,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
    }
    try:
        response = httpx.post(
            base_url + "/chat/completions",
            headers=headers,
            json=request_body,
            timeout=httpx.Timeout(45, connect=10),
        )
        response.raise_for_status()
        raw_content = _content_from_response(response.json())
        proposed = _parse_json(raw_content)
    except httpx.TimeoutException as exc:
        raise RuntimeError("Automation model request timed out") from exc
    except httpx.HTTPStatusError as exc:
        raise RuntimeError(
            f"Automation model endpoint returned HTTP {exc.response.status_code}"
        ) from exc
    except httpx.RequestError as exc:
        raise RuntimeError("Could not reach the configured automation model endpoint") from exc

    expected = {"name", "description", "trigger_type", "trigger_config", "steps"}
    if set(proposed) != expected:
        raise RuntimeError("Automation model response does not match the required proposal schema")
    name, description, steps = validate_definition(
        proposed["name"],
        proposed["description"],
        proposed["trigger_type"],
        proposed["trigger_config"],
        proposed["steps"],
    )
    proposed.update({"name": name, "description": description, "steps": steps})
    return proposed
