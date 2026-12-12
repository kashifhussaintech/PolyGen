# Serving a numeric tabular model

Register a scikit-learn classification or regression model and upload a validated dataset. Use at least ten rows, a target column, and up to 100 complete, finite numeric input features. In Experiments, select the model and dataset, enable **Train a serving tree**, and enter the target column name. A connected tabular worker fits a decision tree, evaluates a held-out split and uploads its JSON artifact. The default depth is six and the maximum is ten.

When the run succeeds, promote its verified artifact. In **Serving**, select the model and version. A workspace admin or owner can deploy it. Enter one number for each feature and click **Predict**. A viewer can request predictions. Administrators can withdraw a deployment and redeploy that promoted version.

## Run locally

Copy `.env.example` to `.env`, set `POLYGEN_FOUNDRY_LOCAL_TREES=true` and generate separate random values for `POLYGEN_FOUNDRY_WORKER_TOKEN` and `POLYGEN_AUTH_JWT_SECRET`. Start the API and CPU worker with `docker compose up --build`, then run `npm ci` and `npm run dev` from `frontend`. Open `http://localhost:5173` and select **AI Model Foundry**. For a native worker, see the [worker setup](../../worker/README.md).

With this option enabled, new `served-tree.json` artifacts up to 1 MiB are stored in SQLite. The worker sends bytes to the API using its active run lease. The registry verifies their size and SHA-256. R2 continues to serve existing R2 artifacts and handle new artifacts in other formats.

## Persistence and recovery

The API checks the artifact size and digest at deployment, validates its tree structure and saves the model snapshot in SQLite. Each prediction uses the selected immutable version. Deployment and withdrawal update the deployment audit history in the same transaction. Each event records its actor, version, timestamp and artifact digest.

To snapshot a running installation, use the SQLite backup API through the included script. Supply the configured metadata database and a new destination file. To rehearse recovery, restore into a separate path and start an isolated API instance with that database.

```powershell
python scripts/sqlite_snapshot.py backend/data/polygen.db backup.db
python scripts/sqlite_snapshot.py backup.db restored.db
```

Snapshots contain authentication and project metadata, together with locally stored serving-tree artifacts. Store them with restricted access. Dataset files, generated assets and cloud artifact objects require separate storage backups.

## API

| Method | Version endpoint suffix | Required project role |
| --- | --- | --- |
| GET | /deployment | Viewer |
| POST | /deploy | Admin |
| POST | /predict | Viewer |
| DELETE | /deployment | Admin |

The prefix is `/api/foundry/models/{model_id}/versions/{version_id}`. Prediction takes a JSON object mapping every feature name to a finite number. It returns the version identifier and predicted class label or regression value.
