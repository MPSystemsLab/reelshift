"""Interactive ranking experiments. All comparisons use the same unseen titles."""

import numpy as np
from copy import copy
from history_model import (
    Catalog,
    MATRIX,
    read_movies,
    fit,
    policies,
    report,
    ranks,
    order,
)
from tiny_decoder import LENGTH

METHODS = ("transformer", "shortlist", "blend")
WEIGHTS = (0, 0.2, 0.4, 0.6, 0.8, 1)


def blend(first, second, seen, weight):
    return (1 - weight) / (10 + ranks(first, seen)) + weight / (
        10 + ranks(second, seen)
    )


def sweep(b, first, second):
    results = [report(blend(first, second, b.seen, w), b)["hits"] for w in WEIGHTS]
    return WEIGHTS[int(np.argmax(results))], results


def invented():
    """A separate world of invented histories for the shareable offline tour."""
    rng = np.random.default_rng(19)
    names = [
        "The Matrix",
        "The Signal",
        "Star Harbor",
        "Zero Gravity",
        "Glitch City",
        "Night Sector",
        "The Portal",
        "Orbital",
        "Windfall",
        "Cherry Street",
        "June Parade",
        "Four Letters",
        "Walk Home",
        "The Acorn",
        "Good Morning",
        "Sundays",
        "North Cliff",
        "Cold Harbor",
        "Night Road",
        "Grey Room",
        "Six Bells",
        "Long Shadows",
        "Blind Curve",
        "Rainfall",
        "Long Voyage",
        "Sun Compass",
        "Deep Water",
        "Firepeak",
        "Big Sky",
        "Wild Ridge",
        "The Canyon",
        "South Wind",
    ]
    keys = [MATRIX] + list(range(9001, 9032))
    movies = {k: (names[i], ["Genre " + str(i // 8)]) for i, k in enumerate(keys)}
    rows = []
    for user in range(300):
        era = (0, 1420070400, 1451606400)[0 if user < 210 else 1 if user < 250 else 2]
        first = user % 4
        p = np.where(np.arange(32) // 8 == first, 5.0, 1.0)
        for j, idx in enumerate(rng.choice(32, 18, replace=False, p=p / p.sum())):
            s = int(
                rng.choice([6, 8, 9, 10] if idx // 8 == first else [3, 5, 6, 8, 10])
            )
            rows.append((user, era + 86400 * j, keys[idx], s))
    return movies, rows


class Study:
    def __init__(self, real=True):
        self.real = real
        self.cat = c = Catalog(*(read_movies() if real else invented()))
        self.net, self.trace, winner = fit(c)
        v = c.val
        self.weight, scores = sweep(v, c.shortlist(v), self.net.predict(v)[0])
        t = c.test
        outputs = policies(self.net, c)
        p, att = self.net.predict(t)
        outputs["blend"] = report(blend(c.shortlist(t), p, t.seen, self.weight), t)
        self.matrix = c.index[MATRIX]
        # One per viewer. Choose illustrative high-attention cases without using the hidden answer.
        eligible = np.flatnonzero(
            ((t.items == self.matrix).any(1))
            & (np.diff(t.prior_time, axis=1) > 0).all(1)
        )
        chosen = []
        used = set()
        for i in eligible:
            if t.user[i] not in used:
                chosen.append(int(i))
                used.add(t.user[i])
        self.examples = sorted(
            chosen, key=lambda i: -att[i, :, t.items[i] == self.matrix].max()
        )[: 8 if real else 3]
        self.summary = dict(
            real=real,
            examples=len(self.examples),
            records=c.raw,
            viewers=c.people,
            catalog=len(c.keys),
            train=len(c.train.items),
            valid=len(v.items),
            epochs=self.trace,
            winner=winner,
            weight=self.weight,
            validationHits=scores,
            metrics=outputs,
            parameters=sum(a.size for a in self.net.w.values()),
        )

    def run(self, case, stars=0, omit=-1, epoch=None):
        if not (
            0 <= case < len(self.examples) and 0 <= stars <= 5 and -1 <= omit < LENGTH
        ):
            raise ValueError("Unknown experiment")
        c = self.cat
        b = c.test.take([self.examples[case]])
        matrix = int(np.flatnonzero(b.items[0] == self.matrix)[0])
        original = b.stars[0, matrix] / 2
        if stars:
            b.stars[0, matrix] = stars * 2
        history = [
            dict(
                name=c.names[i],
                stars=float(s) / 2,
                year=1970
                + int(np.datetime64(int(time), "s").astype("datetime64[Y]").astype(int))
                if self.real
                else None,
            )
            for i, s, time in zip(b.items[0], b.stars[0], b.prior_time[0])
        ]
        keep = np.arange(LENGTH) != omit
        b.items = b.items[:, keep]
        b.stars = b.stars[:, keep]
        net = copy(self.net)
        if epoch is not None:
            if epoch < 0 or epoch >= len(self.net.snapshots):
                raise ValueError("Unknown epoch")
            net.w = self.net.snapshots[epoch]
        p, heads = net.predict(b)
        a = c.shortlist(b)
        mix = blend(a, p, b.seen, self.weight)
        attention = np.zeros((2, LENGTH))
        attention[:, keep] = heads[0]
        target = int(b.target[0])
        result = dict(
            matrix=matrix,
            original=original,
            history=history,
            heads=attention.round(6).tolist(),
            target=c.names[target],
            eligible=int((~b.seen).sum()),
            query=int(np.flatnonzero(keep)[-1]),
            policies={},
        )
        for name, score in zip(METHODS, (p, a, mix)):
            listing = order(score, b.seen)[0]
            result["policies"][name] = dict(
                top=[c.names[i] for i in listing[:6]],
                rank=int(np.flatnonzero(listing == target)[0] + 1),
            )
        return result

    def experiment(self, case, stars, epoch=None):
        # Compute all interventions together, so scrubbing a tower needs no network traffic.
        variants = [self.run(case, stars, i, epoch) for i in range(-1, LENGTH)]
        for name in METHODS:
            leader = variants[0]["policies"][name]["top"][0]
            for omit, record in enumerate(variants):
                top = record["policies"][name]["top"]
                record["policies"][name]["leaderRank"] = (
                    top.index(leader) + 1 if leader in top else None
                )
        return variants


if __name__ == "__main__":
    import json
    from pathlib import Path

    demo = Study(real=False)
    out = dict(
        summary=demo.summary,
        cases=[
            [demo.experiment(case, s) for s in range(6)]
            for case in range(len(demo.examples))
        ],
    )
    Path("p1/history-demo.js").write_text(
        "window.FILM_TOUR=" + json.dumps(out, separators=(",", ":")) + ";\n",
        encoding="utf8",
        newline="\n",
    )
