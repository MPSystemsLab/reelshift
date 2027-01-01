"""Portable definitions from notebook 06. test_actions checks their syntax trees match."""
import random

import mlflow


class MovieRanker(mlflow.pyfunc.PythonModel):
    def __init__(self, profiles, popularity):
        self.profiles = profiles
        self.popularity = popularity

    def predict(self, context, model_input, params=None):
        import pandas as pd
        results = []
        for movie, stars in model_input[["movie_id", "stars"]].itertuples(index=False, name=None):
            if self.profiles:
                results.append(self.profiles[movie, stars])
            else:
                results.append([m for m in self.popularity if m != movie][:6])
        return pd.DataFrame(results, columns=[f"rank_{i}" for i in range(1, 7)])


def route(share, wins, losses, delta, invalid):
    if invalid:
        return 0, 0, 0, "rollback"
    if share < 100:
        if delta < 5:
            return 0, 0, 0, "rollback"
        return (100, 2, 0, "promote") if wins == 1 else (50, 1, 0, "expand")
    losses = losses + 1 if delta <= -8 else 0
    if losses >= 2:
        return 0, 0, 0, "rollback"
    return 100, wins, losses, "warning" if losses else "monitor"


def requests(step, keys):
    regular = (318, 296, 356, 593, 260, 2571, 2959, 1, 50, 1196, 1210, 858)
    family = (6377, 4886, 4306, 588, 364, 68954, 3114, 81847)
    for j in range(1000):
        rng = random.Random(30000 + step * 1000 + j)
        movie, stars = rng.choice(keys)
        pool = family if rng.random() < (0.65 if step <= 5 else 0.10) else regular
        target = rng.choice([m for m in pool if m != movie])
        yield movie, stars, target, (j * 37 + step * 11) % 100


def valid(movie, picks):
    return len(picks) == len(set(picks)) == 6 and movie not in picks
