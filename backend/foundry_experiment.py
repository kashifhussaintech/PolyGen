#!/usr/bin/env python
"""Run a complete Foundry experiment via API: project, model, dataset, run, worker."""
import pyotp
import httpx
import json
import csv
import io
import tempfile
import os
import sys
sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent / "worker"))

API_BASE = "http://127.0.0.1:8002/api"
EMAIL = "test@polygen.local"
PASSWORD = "TestPassphrase123456"
TOTP_SEED = "56ETRKFDR4CPKXL2MVDXMTMBN472ICDB"

def get_totp_code():
    return pyotp.TOTP(TOTP_SEED).now()

def login():
    """Login and return access token."""
    code = get_totp_code()
    print(f"Using TOTP code: {code}")
    resp = httpx.post(f"{API_BASE}/auth/login",
                      json={'email': EMAIL, 'password': PASSWORD, 'code': code},
                      timeout=10)
    print(f"Login status: {resp.status_code}")
    if resp.status_code != 200:
        print(f"Login failed: {resp.text}")
        sys.exit(1)
    data = resp.json()
    print(f"Logged in as: {data['user']['email']}")
    return data['access_token']

def create_project(token):
    """Create a Foundry project."""
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    payload = {"name": "Test Project", "description": "Test project for Foundry experiment"}
    resp = httpx.post(f"{API_BASE}/foundry/projects", headers=headers, json=payload, timeout=10)
    print(f"Create project status: {resp.status_code}")
    if resp.status_code != 201:
        print(f"Failed: {resp.text}")
        sys.exit(1)
    project = resp.json()
    print(f"Created project: {project['id']} - {project['name']}")
    return project['id']

def create_model(token, project_id):
    """Create a scikit-learn classification model."""
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    payload = {
        "name": "Iris Classifier",
        "task_type": "classification",
        "framework": "scikit-learn",
        "project_id": project_id,
        "description": "Test scikit-learn RandomForest classifier",
        "configuration": {"n_estimators": 10, "max_depth": 3, "random_state": 42, "target_column": "species"}
    }
    resp = httpx.post(f"{API_BASE}/foundry/models", headers=headers, json=payload, timeout=10)
    print(f"Create model status: {resp.status_code}")
    if resp.status_code != 201:
        print(f"Failed: {resp.text}")
        sys.exit(1)
    model = resp.json()
    print(f"Created model: {model['id']} - {model['name']}")
    return model['id']

def create_dataset_csv():
    """Create a small CSV dataset (Iris-like)."""
    # Simple synthetic dataset for classification
    rows = [
        ["sepal_length", "sepal_width", "petal_length", "petal_width", "species"],
        [5.1, 3.5, 1.4, 0.2, "setosa"],
        [4.9, 3.0, 1.4, 0.2, "setosa"],
        [4.7, 3.2, 1.3, 0.2, "setosa"],
        [4.6, 3.1, 1.5, 0.2, "setosa"],
        [5.0, 3.6, 1.4, 0.2, "setosa"],
        [7.0, 3.2, 4.7, 1.4, "versicolor"],
        [6.4, 3.2, 4.5, 1.5, "versicolor"],
        [6.9, 3.1, 4.9, 1.5, "versicolor"],
        [5.5, 2.3, 4.0, 1.3, "versicolor"],
        [6.5, 2.8, 4.6, 1.5, "versicolor"],
        [6.3, 3.3, 6.0, 2.5, "virginica"],
        [5.8, 2.7, 5.1, 1.9, "virginica"],
        [7.1, 3.0, 5.9, 2.1, "virginica"],
        [6.3, 2.9, 5.6, 1.8, "virginica"],
        [6.5, 3.0, 5.8, 2.2, "virginica"],
    ]
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerows(rows)
    return output.getvalue().encode('utf-8')

def upload_dataset(token, project_id, model_id):
    """Upload a CSV dataset."""
    headers = {"Authorization": f"Bearer {token}"}
    csv_data = create_dataset_csv()
    files = {"file": ("iris_test.csv", csv_data, "text/csv")}
    data = {"project_id": project_id, "model_id": model_id}
    resp = httpx.post(f"{API_BASE}/foundry/datasets", headers=headers, files=files, data=data, timeout=30)
    print(f"Upload dataset status: {resp.status_code}")
    if resp.status_code != 201:
        print(f"Failed: {resp.text}")
        sys.exit(1)
    dataset = resp.json()
    print(f"Uploaded dataset: {dataset['id']} - {dataset.get('original_filename')} - status: {dataset.get('status')}")
    return dataset['id']

def create_run(token, model_id, dataset_id):
    """Create a training run."""
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    payload = {"model_id": model_id, "dataset_id": dataset_id, "parameters": {"serve_tree": True}}
    resp = httpx.post(f"{API_BASE}/foundry/runs", headers=headers, json=payload, timeout=10)
    print(f"Create run status: {resp.status_code}")
    if resp.status_code != 202:
        print(f"Failed: {resp.text}")
        sys.exit(1)
    run = resp.json()
    print(f"Created run: {run['id']} - status: {run.get('status')}")
    return run['id']

def check_run_status(token, run_id):
    """Check run status."""
    headers = {"Authorization": f"Bearer {token}"}
    resp = httpx.get(f"{API_BASE}/foundry/runs/{run_id}", headers=headers, timeout=10)
    print(f"Run status check: {resp.status_code}")
    if resp.status_code == 200:
        run = resp.json()
        print(f"Run {run_id}: status={run.get('status')}, metrics={run.get('metrics')}, artifact={run.get('artifact_id')}")
        return run
    return None

def run_worker_once():
    """Run the worker once to pick up the run."""
    print("\n--- Running worker ---")
    import subprocess
    from pathlib import Path
    base_dir = Path(__file__).parent
    project_root = base_dir.parent
    env = os.environ.copy()
    env["PYTHONPATH"] = str(project_root / "worker")
    env["POLYGEN_API_BASE_URL"] = API_BASE
    env["POLYGEN_WORKER_TOKEN"] = "gVW2V_Kc99zUBIUHNpiZVAdulpcibVTZJE81jGr5Ew_I1nTftmDW4A_pYC7weldOaUnl85mS5dwbvXmQM0R_Mw"

    python_exe = base_dir / ".venv311" / "Scripts" / "python.exe"
    result = subprocess.run([
        str(python_exe), "-m", "polygen_worker", "--once"
    ], cwd=project_root, env=env, capture_output=True, text=True, timeout=120)

    print(f"Worker stdout:\n{result.stdout}")
    if result.stderr:
        print(f"Worker stderr:\n{result.stderr}")
    print(f"Worker exited with code: {result.returncode}")
    return result.returncode

def main():
    print("=== PolyGen Foundry Experiment ===\n")

    # Login
    token = login()

    # Create project
    project_id = create_project(token)

    # Create model
    model_id = create_model(token, project_id)

    # Upload dataset
    dataset_id = upload_dataset(token, project_id, model_id)

    # Create run
    run_id = create_run(token, model_id, dataset_id)

    # Check initial run status
    check_run_status(token, run_id)

    # Run worker
    print()
    worker_result = run_worker_once()
    print(f"Worker exited with code: {worker_result}")

    # Check final run status
    print()
    check_run_status(token, run_id)

    print("\n=== Experiment Complete ===")

if __name__ == "__main__":
    main()
