"""A loadable Reelshift ranker. Only learned arrays and the catalog vocabulary travel with a model."""

import mlflow


class Shelf(mlflow.pyfunc.PythonModel):
    def __init__(self, models, arm):
        self.arm = arm
        self.keys = models.cat.keys
        self.prior = models.cat.prior
        self.pairs = models.cat.pairs
        self.weights = models.net.w if arm == "B" else None

    def rank(self, batch):
        from history_model import Catalog, order
        from history_lab import blend
        from tiny_decoder import LENGTH, forward

        scores = Catalog.shortlist(self, batch)
        if self.weights is not None and batch.items.shape[1] == LENGTH:
            p = forward(
                self.weights, batch.items, ratings=batch.stars, seen=batch.seen
            )[0]
            scores = blend(scores, p[:, 0], batch.seen, 0.2)
        return order(scores, batch.seen)

    def predict(self, context, model_input, params=None):
        import json
        from types import SimpleNamespace
        import numpy as np
        import pandas as pd
        from tiny_decoder import LENGTH

        index = {k: i for i, k in enumerate(self.keys)}

        def six(data):
            rows = json.loads(data)
            if not isinstance(rows, list) or len(rows) > len(index):
                raise ValueError("Expected a distinct, ordered rating history")
            seen = np.zeros((1, len(index)), dtype=bool)
            for key, stars in rows:
                if (
                    type(key) is not int
                    or key not in index
                    or seen[0, index[key]]
                    or type(stars) is not int
                    or not 1 <= stars <= 5
                ):
                    raise ValueError("Invalid movie or star value")
                seen[0, index[key]] = True
            count = min(6, len(index) - len(rows))
            if not count:
                return "[]"
            recent = rows[-LENGTH:]
            batch = SimpleNamespace(
                items=np.array([[index[k] for k, _ in recent]], int),
                stars=np.array([[2 * s for _, s in recent]], int),
                seen=seen,
            )
            return json.dumps([self.keys[i] for i in self.rank(batch)[0, :count]])

        return pd.DataFrame({"top_six": model_input["history"].map(six)})
