# Serving a numeric tabular model

Register a scikit-learn classification or regression model and upload a validated dataset. Use at least ten rows, a target column, and finite numeric input features. In Experiments, select the model and dataset, enable **Train a serving tree**, and enter the target column name. A connected tabular worker fits a decision tree, evaluates a held-out split and uploads its JSON artifact to the configured object store. The default depth is six and the maximum is ten.

When the run succeeds, promote its verified artifact. In **Serving**, select the model and version. A workspace admin or owner can deploy it. Enter one number for each feature and click **Predict**. A viewer can request predictions. Administrators can withdraw a deployment and redeploy that promoted version.

## Persistence and recovery

The API checks the artifact size and digest at deployment, validates its tree structure and saves the model snapshot in SQLite. Each prediction uses the selected immutable version. Deployment and withdrawal update the deployment audit history in the same transaction. Each event records its actor, version, timestamp and artifact digest.

To snapshot a running installation, use the SQLite backup API through the included script. Supply the configured metadata database and a new destination file. To rehearse recovery, restore into a separate path and start an isolated API instance with that database.

```powershell
python scripts/sqlite_snapshot.py backend/data/polygen.db backup.db
python scripts/sqlite_snapshot.py backup.db restored.db
```

Snapshots contain authentication and project metadata. Store them with restricted access. Dataset files, generated assets and cloud artifact objects require separate storage backups.

## API

| Method | Version endpoint suffix | Required project role |
| --- | --- | --- |
| GET | /deployment | Viewer |
| POST | /deploy | Admin |
| POST | /predict | Viewer |
| DELETE | /deployment | Admin |

The prefix is `/api/foundry/models/{model_id}/versions/{version_id}`. Prediction takes a JSON object mapping every feature name to a finite number. It returns the version identifier and predicted class label or regression value.
