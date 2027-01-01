"""Private SQLite-backed MLflow registry and per-trial telemetry for Reelshift."""

import hashlib
import json
from pathlib import Path
import time
import mlflow
from mlflow.tracking import MlflowClient
import numpy as np
import pandas as pd
import history_model
from stream_package import Shelf
from stream_model import initial, history

NAME = "Reelshift"
LABEL = {"A": "Shortlist", "B": "Transformer blend"}


def check(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def files():
    # Include the exact inference code, without the MovieLens data or viewer profiles.
    return [
        Path(__file__),
        Path(__file__).with_name("stream_package.py"),
        *[
            Path(history_model.__file__).with_name(m + ".py")
            for m in ("history_model", "history_lab", "tiny_decoder")
        ],
    ]


def fingerprint(models):
    digest = hashlib.sha256()
    for path in files():
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    for a in [
        np.array(models.cat.keys, dtype="<i8"),
        models.cat.prior,
        models.cat.pairs,
        *models.net.w.values(),
    ]:
        digest.update(a.tobytes())
    return digest.hexdigest()


class Registry:
    def __init__(self, root, models):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        uri = "sqlite:///" + (self.root / "registry.db").as_posix()
        mlflow.set_tracking_uri(uri)
        mlflow.set_registry_uri(uri)
        self.client = c = MlflowClient(tracking_uri=uri, registry_uri=uri)
        exp = c.get_experiment_by_name(NAME)
        self.exp = (
            exp.experiment_id
            if exp
            else c.create_experiment(
                NAME, artifact_location=(self.root / "models").as_uri()
            )
        )
        if not c.search_registered_models(filter_string="name = 'Reelshift'"):
            c.create_registered_model(NAME)
        self.identity = fingerprint(models)
        self.versions = {}
        self.packages = {}
        histories = [history(p) for p in initial(models)["profiles"].values()] + [
            [],
            [(2571, 5)],
        ]
        probe = pd.DataFrame({"history": [json.dumps(row) for row in histories]})
        expected = [models.recommend(row)[0] for row in histories]
        old = c.search_model_versions("name = 'Reelshift'")
        for arm in "AB":
            entry = next(
                (
                    e
                    for e in old
                    if e.tags.get("fingerprint") == self.identity
                    and e.tags.get("arm") == arm
                ),
                None,
            )
            if entry is None:
                package = Shelf(models, arm)
                with mlflow.start_run(
                    experiment_id=self.exp,
                    run_name=LABEL[arm],
                    tags={"kind": "model", "arm": arm},
                ):
                    mlflow.log_params(
                        dict(
                            epoch=models.epoch if arm == "B" else 0,
                            catalog=len(models.cat.keys),
                            transformer_share=0.2 if arm == "B" else 0,
                            source="movielens" if models.real else "fiction",
                        )
                    )
                    info = mlflow.pyfunc.log_model(
                        name="shelf",
                        python_model=package,
                        signature=mlflow.models.infer_signature(
                            probe, package.predict(None, probe)
                        ),
                        code_paths=[str(p) for p in files()[1:]],
                        pip_requirements=[
                            "numpy==" + np.__version__,
                            "pandas==" + pd.__version__,
                            "cloudpickle",
                        ],
                    )
                    entry = mlflow.register_model(
                        info.model_uri,
                        NAME,
                        tags={"arm": arm, "fingerprint": self.identity},
                    )
            version = int(entry.version)
            loaded = mlflow.pyfunc.load_model(f"models:/{NAME}/{version}")
            actual = [json.loads(val) for val in loaded.predict(probe).top_six]
            check(
                actual == [lists[arm] for lists in expected],
                "Registry reload changed the shelf",
            )
            self.versions[arm] = version
            self.packages[arm] = loaded.unwrap_python_model()
            check(self.packages[arm].arm == arm, "Wrong ranker in registry")
            self.switch(arm, "Stable" if arm == "A" else "Candidate")
        models.packages = self.packages

    def alias(self, key="Champion"):
        return int(self.client.get_model_version_by_alias(NAME, key).version)

    def switch(self, arm, key="Champion"):
        v = self.versions[arm]
        self.client.set_registered_model_alias(NAME, key, v)
        check(self.alias(key) == v, "MLflow alias readback failed")
        return v

    def begin(self, plan):
        c = self.client
        run = c.create_run(
            self.exp,
            run_name="Release · " + plan,
            tags={
                "kind": "release",
                "source": "profiles" if plan == "live" else "simulation",
            },
        )
        rid = run.info.run_id
        for key, value in dict(
            test=plan,
            version_a=self.versions["A"],
            version_b=self.versions["B"],
            min_lift_pp=3,
            loss_pp=8,
            loss_windows=2,
        ).items():
            c.log_param(rid, key, str(value))
        return rid

    def record(self, r, measures=None, terminal=False):
        rid = r["run"]
        stamp = int(time.time() * 1000)
        metrics = {
            "champion_version": r["champion"],
            "traffic_b_pct": r["share"],
            **(measures or {}),
        }
        self.client.log_batch(
            rid,
            metrics=[
                mlflow.entities.Metric(k, float(v), stamp, r["step"])
                for k, v in metrics.items()
                if v is not None
            ],
            tags=[mlflow.entities.RunTag("decision", r["status"])],
        )
        if terminal:
            self.client.set_terminated(
                rid, status="FAILED" if r["status"] == "error" else "FINISHED"
            )
