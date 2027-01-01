"""Shortlist x Tiny GPT. Only aggregate metrics and fictional fixtures belong in Git."""

import csv
import hashlib
import io
import os
from pathlib import Path
import re
import zipfile
from collections import Counter
from dataclasses import dataclass
from itertools import groupby
import numpy as np
from tiny_decoder import WIDTH, LENGTH, Trainer, forward

ARCHIVE = Path(
    os.getenv("MOVIELENS", Path.home() / ".reelshift/data/ml-latest-small.zip")
)
PIN = "696d65a3dfceac7c45750ad32df2c259311949efec81f0f144fdfb91ebc9e436"
VALID, TEST = 1420070400, 1451606400  # 2015, 2016 (UTC)
SIZE, MATRIX, SEED = 256, 2571, 31


def read_movies(path=ARCHIVE):
    if hashlib.sha256(path.read_bytes()).hexdigest() != PIN:
        raise ValueError("Expected the verified Project 1 ML-Latest-Small archive")
    with zipfile.ZipFile(path) as z:

        def read(file):
            return csv.DictReader(
                io.StringIO(z.read(f"ml-latest-small/{file}.csv").decode("utf-8-sig"))
            )

        movies = {
            int(r["movieId"]): (
                re.sub(r"^(.+), (The|An|A)(?= \() ", r"\2 \1 ", r["title"]),
                r["genres"].split("|"),
            )
            for r in read("movies")
        }
        rows = [
            (
                int(r["userId"]),
                int(r["timestamp"]),
                int(r["movieId"]),
                round(float(r["rating"]) * 2),
            )
            for r in read("ratings")
        ]
    return movies, rows


@dataclass
class Batch:
    items: np.ndarray
    stars: np.ndarray
    seen: np.ndarray
    target: np.ndarray
    user: np.ndarray
    time: np.ndarray
    prior_time: np.ndarray

    def take(self, idx):
        return Batch(*(v[idx] for v in vars(self).values()))


def samples(rows, index):
    """The next in-catalog event must be unambiguous and liked. Keep tied past events in item-ID order."""
    out = [[], [], []]
    for user, group in groupby(sorted(rows), lambda x: x[0]):
        hist = []
        seen = np.zeros(len(index), dtype=bool)
        for time, events in groupby(group, lambda x: x[1]):
            present = [(index[m], s, time) for _, _, m, s in events if m in index]
            if (
                len(hist) >= LENGTH
                and len(present) == 1
                and present[0][1] >= 8
                and not seen[present[0][0]]
                and (~seen).sum() >= 6
            ):
                ids, ratings, prev = zip(*hist[-LENGTH:])
                split = int(time >= VALID) + int(time >= TEST)
                out[split].append(
                    (ids, ratings, seen.copy(), present[0][0], user, time, prev)
                )
            for i, s, t in present:
                seen[i] = True
                hist.append((i, s, t))
    return tuple(Batch(*(np.asarray(v) for v in zip(*a))) for a in out)


def order(scores, seen):
    return np.argsort(-np.where(seen, -np.inf, scores), axis=1, kind="stable")


def ranks(scores, seen):
    return np.argsort(order(scores, seen), axis=1) + 1


def report(scores, b):
    positions = ranks(scores, b.seen)[np.arange(len(b.items)), b.target]
    return dict(
        hits=int(sum(positions <= 6)),
        total=len(positions),
        users=len(set(b.user)),
        hit=round(100 * float((positions <= 6).mean()), 3),
        mrr=round(float((1 / positions).mean()), 5),
    )


class Catalog:
    def __init__(self, movies, rows, size=SIZE):
        past = [(u, m, s) for u, t, m, s in rows if t < VALID]
        counts = Counter(m for u, m, s in past)
        self.keys = sorted(sorted(counts, key=lambda m: (-counts[m], m))[:size])
        self.index = {m: i for i, m in enumerate(self.keys)}
        self.names = [movies[m][0] for m in self.keys]
        self.train, self.val, self.test = samples(rows, self.index)
        # Project 1 Ranker.scores, expressed as a matrix for a batch of histories.
        users = sorted(set(u for u, _, _ in past))
        col = {u: i for i, u in enumerate(users)}
        likes = np.zeros((len(self.keys), len(users)), dtype=np.float32)
        for u, m, s in past:
            if m in self.index and s >= 8:
                likes[self.index[m], col[u]] = 1
        tags = sorted(set(t for m in self.keys for t in movies[m][1]))
        topics = np.array(
            [[t in movies[m][1] for t in tags] for m in self.keys], np.float32
        )
        topics /= np.maximum(1, np.linalg.norm(topics, axis=1, keepdims=True))
        support = likes.sum(axis=1)
        self.prior = 16 * np.log1p(support) / max(1, float(np.log1p(support.max())))
        shared = likes @ likes.T
        sim = shared / np.maximum(1, np.sqrt(support[:, None] * support[None, :]))
        self.pairs = 72 * sim * (shared / (shared + 3)) + 12 * (topics @ topics.T)
        self.raw = len(rows)
        self.people = len(set(u for u, t, m, s in rows))

    def shortlist(self, b):
        weights = (b.stars.astype(np.float32) - 6) / 4
        weights /= np.maximum(1, np.abs(weights).sum(axis=1, keepdims=True))
        return self.prior + (weights[:, :, None] * self.pairs[b.items]).sum(axis=1)


class Recommender(Trainer):
    def __init__(self, size):
        super().__init__(SEED)
        rng = np.random.default_rng(SEED + 1)
        self.w["word"] = rng.normal(0, 0.17, (size, WIDTH))
        self.w["stars"] = rng.normal(0, 0.05, (11, WIDTH))
        self.w["vocab"] = rng.normal(0, 0.12, (WIDTH, size))
        self.m, self.v = (
            {k: np.zeros_like(x) for k, x in self.w.items()} for _ in range(2)
        )

    def predict(self, b, mute=-1):
        p, a = forward(self.w, b.items, ratings=b.stars, seen=b.seen, mute=mute)
        return p[:, 0], a[:, :, -1]

    def epoch(self, train, rng):
        idx = rng.permutation(len(train.items))
        losses = []
        for i in range(0, len(idx), 128):
            b = train.take(idx[i : i + 128])
            loss, g = forward(
                self.w, b.items, b.target[:, None], ratings=b.stars, seen=b.seen
            )
            self.apply(g, 0.008)
            losses.append(loss * len(b.items))
        return sum(losses) / len(idx)


def fit(cat, epochs=14):
    net = Recommender(len(cat.keys))
    rng = np.random.default_rng(SEED)
    best = -1
    net.snapshots = [{k: x.copy() for k, x in net.w.items()}]
    trace = []
    for epoch in range(1, epochs + 1):
        loss = net.epoch(cat.train, rng)
        net.snapshots.append({k: x.copy() for k, x in net.w.items()})
        p, _ = net.predict(cat.val)
        quality = report(p, cat.val)
        trace.append(dict(epoch=epoch, loss=round(loss, 5), **quality))
        if quality["mrr"] > best:
            best = quality["mrr"]
            weights = {k: x.copy() for k, x in net.w.items()}
            winner = epoch
    net.w = weights
    return net, trace, winner


def policies(net, cat):
    b = cat.test
    p, _ = net.predict(b)
    rank = cat.shortlist(b)
    return {
        k: report(s, b)
        for k, s in dict(popular=cat.prior, shortlist=rank, transformer=p).items()
    }


if __name__ == "__main__":
    cat = Catalog(*read_movies())
    net, trace, winner = fit(cat)
    print(winner, len(cat.train.items), cat.names[cat.index[MATRIX]])
    print([q["mrr"] for q in trace], policies(net, cat))
