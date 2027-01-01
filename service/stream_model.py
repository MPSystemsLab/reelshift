"""One local household with independent profiles, a fixed-horizon trial and a separate rehearsal."""

import json
from contextlib import closing, contextmanager
import math
import random
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from history_lab import blend, invented
from history_model import ARCHIVE, Catalog, fit, order, read_movies
from tiny_decoder import LENGTH

LIVE_N = 40
WAVES = 20
PER_WAVE = 100
SECONDS = 0.7
RATES = {"win": 0.44, "tie": 0.32, "loss": 0.20}
GENRES = ["Sci-Fi", "Romance", "Thriller", "Adventure"]
# Hand-authored examples, never imported user histories.
SEEDS = [
    ("Ava", [539, 357, 39, 597, 1307, 17], [9008, 9009, 9010, 9011, 9012, 9013]),
    ("Milo", [1196, 1240, 1214, 589, 32, 1527], [9001, 9002, 9003, 9004, 9005, 9006]),
    ("Jules", [50, 593, 47, 608, 1089, 293], [9016, 9017, 9018, 9019, 9020, 9021]),
]


class Conflict(ValueError):
    pass


def profile(name, ids=()):
    return dict(
        name=name,
        seed=list(zip(ids, [5, 4, 3, 4, 4, 5])),
        edits=[],
        previous=None,
        note="",
    )


def history(p):
    # Editing a title moves its latest value to the end. Undo restores the previous order.
    latest = {}
    for key, stars in p["seed"] + p["edits"]:
        latest.pop(key, None)
        latest[key] = stars
    return list(latest.items())


def taste(rows, films):
    """Describe the recent positive ratings. This summary is not a model weight."""
    weights = {}
    for movie, stars in rows[-LENGTH:]:
        tags = films[movie]["tags"]
        for tag in tags:
            weights[tag] = weights.get(tag, 0) + max(stars - 3, 0) / len(tags)
    total = sum(weights.values())
    return {
        k: round(100 * v / total, 1)
        for k, v in sorted(weights.items(), key=lambda t: -t[1])
        if v
    }


def wilson(hits, n):
    z = 1.95996398454
    p = hits / n
    centre = p + z * z / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((centre - half) / (1 + z * z / n), (centre + half) / (1 + z * z / n))


def result(points, goal, invalid=0):
    """Newcombe score interval for independent proportions. Only decide once, at the planned N."""
    a, b, x, y = points[-1] if points else (0, 0, 0, 0)
    lift = interval = None
    decision = "collect"
    if a and b:
        pa, pb = x / a, y / b
        lift = 100 * (pb - pa)
        if a + b == goal:
            la, ua = wilson(x, a)
            lb, ub = wilson(y, b)
            low = lift - 100 * math.hypot(pb - lb, ua - pa)
            high = lift + 100 * math.hypot(ub - pb, pa - la)
            interval = [round(low, 2), round(high, 2)]
            decision = (
                "promote" if not invalid and low > 0 and lift >= 3 - 1e-10 else "keep"
            )
    return dict(
        points=points,
        goal=goal,
        invalid=invalid,
        lift=None if lift is None else round(lift, 2),
        interval=interval,
        decision=decision,
    )


class Models:
    def __init__(self, real):
        self.real = real
        movies, rows = read_movies() if real else invented()
        self.cat = c = Catalog(movies, rows)
        self.films = {
            k: dict(
                id=k, name=movies[k][0], tags=movies[k][1] if real else [GENRES[i // 8]]
            )
            for i, k in enumerate(c.keys)
        }
        self.net, _, self.epoch = fit(c)
        self.scenarios = self.rehearse()

    def rank(self, b):
        if hasattr(self, "packages"):
            return tuple(self.packages[k].rank(b) for k in "AB")
        return self.reference(b)

    def reference(self, b):
        a = self.cat.shortlist(b)
        b_scores = (
            blend(a, self.net.predict(b)[0], b.seen, 0.2)
            if b.items.shape[1] == LENGTH
            else a
        )
        return order(a, b.seen), order(b_scores, b.seen)

    def recommend(self, rows):
        c = self.cat
        remaining = min(6, len(c.keys) - len(rows))
        if not remaining:
            return {"A": [], "B": []}, {}
        recent = rows[-LENGTH:]
        seen = np.zeros((1, len(c.keys)), dtype=bool)
        seen[0, [c.index[k] for k, s in rows]] = True
        batch = SimpleNamespace(
            items=np.array([[c.index[k] for k, s in recent]], dtype=int),
            stars=np.array([[s * 2 for k, s in recent]], dtype=int),
            seen=seen,
        )
        # The first row is real. Each extra row sets just one rating to three stars,
        # preserving title, order, window length and candidate exclusions.
        n = len(recent)
        for field, arr in vars(batch).items():
            setattr(batch, field, np.repeat(arr, n + 1, axis=0))
        batch.stars[np.arange(n) + 1, np.arange(n)] = 6
        lists, probes = {}, {}
        for arm, scores in zip("AB", self.rank(batch)):
            top = scores[0, :remaining]
            lists[arm] = [c.keys[i] for i in top]
            probes[arm] = (np.argsort(scores[1:], axis=1)[:, top].T + 1).tolist()
        return lists, probes

    def rehearse(self):
        # Same fictional viewers, assignment and draws in all scenarios. Only B's response rate changes.
        n = WAVES * PER_WAVE
        rng = np.random.default_rng(220)
        size = len(self.cat.keys)
        items = np.array([rng.choice(size, LENGTH, replace=False) for _ in range(n)])
        seen = np.zeros((n, size), bool)
        np.put_along_axis(seen, items, True, axis=1)
        a, b = self.rank(
            SimpleNamespace(
                items=items, stars=rng.integers(1, 6, items.shape) * 2, seen=seen
            )
        )
        a, b = a[:, :6], b[:, :6]
        group = rng.permutation(n) % 2
        served = np.where(group[:, None], b, a)
        invalid = np.logical_or(
            np.take_along_axis(seen, served, axis=1).any(1),
            (np.diff(np.sort(served, axis=1), axis=1) == 0).any(1),
        )
        changed = (a != b).any(axis=1)
        draws = rng.random(n)
        runs = {}
        for mode, rate in RATES.items():
            conversions = (draws < np.where(group, rate, 0.32)) & ~invalid
            cumulative = np.stack(
                [1 - group, group, (1 - group) * conversions, group * conversions],
                axis=1,
            ).cumsum(axis=0)
            runs[mode] = [
                dict(
                    **result(
                        cumulative[PER_WAVE - 1 : i : PER_WAVE].tolist(),
                        n,
                        int(invalid[:i].sum()),
                    ),
                    changed=int(changed[:i].sum()),
                )
                for i in range(0, n + 1, PER_WAVE)
            ]
        return runs


def experiment(test, models, now):
    mode = test["mode"]
    if mode in RATES:
        step = max(
            0, min(WAVES, int((test.get("ended", now) - test["started"]) / SECONDS))
        )
        stats = models.scenarios[mode][step]
    else:
        counts = [0] * 4
        points = []
        for event in test["entries"].values():
            if event["pick"] is not None:
                i = "AB".index(event["arm"])
                counts[i] += 1
                counts[i + 2] += int(event["pick"] != 0)
                points.append(counts.copy())
        stats = result(points, LIVE_N)
    return dict(mode=mode, phase=test["phase"], enrolled=len(test["entries"]), **stats)


def initial(models):
    profiles = {
        str(i + 1): profile(name, real if models.real else fiction)
        for i, (name, real, fiction) in enumerate(SEEDS)
    }
    return dict(
        profiles=profiles,
        active="A",
        trial=dict(mode="idle", phase="idle", entries={}),
        log=[],
    )


def arm(state, viewer):
    t = state["trial"]
    if t["phase"] == "running" and viewer in t["entries"]:
        return t["entries"][viewer]["arm"]
    return state["active"]


def snapshot(models, state, rev, viewer, now):
    p = state["profiles"].get(viewer)
    if not p:
        raise ValueError("Choose a profile.")
    rows = history(p)
    ranks, probes = models.recommend(rows)
    current = arm(state, viewer)
    t = state["trial"]
    entry = t["entries"].get(viewer) if t["phase"] == "running" else None
    pending = entry is not None and entry["pick"] is None
    return dict(
        rev=rev,
        real=models.real,
        epoch=models.epoch,
        viewer=viewer,
        profiles={key: p["name"] for key, p in state["profiles"].items()},
        history=rows,
        undo=bool(p["edits"]),
        mix=taste(rows, models.films),
        lists=ranks,
        probes=probes,
        arm=current,
        active=state["active"],
        previous=p["previous"],
        note=p["note"],
        trial=experiment(t, models, now),
        registry=getattr(models, "registry_info", None),
        deployment={
            key: val
            for key, val in state.get("release", {}).items()
            if key not in ("seen", "due", "identity")
        },
        entry=entry,
        locked=pending,
        eligible=len(rows) >= LENGTH and len(ranks[current]) == 6,
        log=state["log"],
    )


def act(models, state, rev, viewer, op, value, stars, now):
    snap = snapshot(models, state, rev, viewer, now)
    p = state["profiles"][viewer]
    t = state["trial"]
    exp = snap["trial"]
    running = t["phase"] == "running"
    name = p["name"]
    if op in ("rate", "undo"):
        if snap["locked"]:
            raise ValueError("Choose a title or pass on the test row first.")
        if op == "rate":
            if (
                type(value) is not int
                or value not in models.films
                or type(stars) is not int
                or not 1 <= stars <= 5
            ):
                raise ValueError("Choose a catalog film and one to five stars.")
            if p["edits"] and p["edits"][-1] == [value, stars]:
                raise ValueError("That rating is already saved.")
            p["edits"].append([value, stars])
            note = f"{name} rated {models.films[value]['name']} {stars}★"
        else:
            if not p["edits"]:
                raise ValueError("Nothing to undo.")
            value, _ = p["edits"].pop()
            note = f"{name} undid a rating for {models.films[value]['name']}"
        p["previous"] = dict(
            ids=snap["lists"][snap["arm"]], mix=snap["mix"], arm=snap["arm"]
        )
        p["note"] = note
    elif op == "create":
        if (
            not isinstance(value, str)
            or not 1 <= len(value.strip()) <= 20
            or not value.isprintable()
        ):
            raise ValueError("Use a display name of 1–20 characters.")
        if any(
            value.strip().casefold() == n.casefold() for n in snap["profiles"].values()
        ):
            raise ValueError("Choose a different display name.")
        if len(state["profiles"]) >= 120:
            raise ValueError("This lab supports up to 120 local profiles.")
        viewer = str(len(state["profiles"]) + 1)
        state["profiles"][viewer] = profile(value.strip())
        note = f"{value.strip()} joined with an empty history"
    elif op == "start":
        if running or state["active"] != "A" or value not in ("live", *RATES):
            raise ValueError("Finish this test or restore A before starting another.")
        # Allocate in random pairs so the final two groups have exactly 20 viewers each.
        allocation = []
        for _ in range(LIVE_N // 2):
            allocation.extend(random.SystemRandom().sample("AB", 2))
        state["trial"] = dict(
            mode=value, phase="running", entries={}, allocation=allocation, started=now
        )
        note = (
            "Started a local choice test"
            if value == "live"
            else f"Simulation started · {value}"
        )
    elif op == "join":
        entries = t["entries"]
        if (
            not running
            or t["mode"] != "live"
            or not snap["eligible"]
            or viewer in entries
            or len(entries) >= LIVE_N
        ):
            raise ValueError("Only new eligible viewers can join this test.")
        group = t["allocation"][len(entries)]
        ids = snap["lists"][group]
        if len(set(ids)) != 6 or set(ids).intersection(dict(snap["history"])):
            raise ValueError("Invalid recommendation list. Stop this test.")
        entries[viewer] = dict(arm=group, ids=ids, pick=None)
        note = f"{name} received six test picks"
    elif op == "pick":
        if (
            not snap["locked"]
            or type(value) is not int
            or value not in [0, *snap["entry"]["ids"]]
        ):
            raise ValueError("Only one choice from the original six is allowed.")
        t["entries"][viewer]["pick"] = value
        note = f"{name} " + ("selected a test pick" if value else "passed on the six")
    elif op in ("promote", "stop", "rollback"):
        if op == "rollback" and state["active"] == "B":
            state["active"] = "A"
            t["phase"] = "restored"
            note = "Restored A for every profile"
        elif op == "promote" and running and exp["decision"] == "promote":
            state["active"] = "B"
            t["phase"] = "promoted"
            note = (
                "Rehearsal" if t["mode"] in RATES else "Local test"
            ) + " · switched to B"
        elif op == "stop" and running:
            t["phase"] = "closed"
            t["ended"] = now
            note = "Ended the test · kept A"
        else:
            raise ValueError("This release action is unavailable.")
    else:
        raise ValueError("Unknown action.")
    state["log"] = [dict(rev=rev + 1, text=note, time=int(now * 1000)), *state["log"]][
        :10
    ]
    return viewer, note


class Studio:
    """Serialize edits and the append-only audit trail in a single SQLite transaction."""

    def __init__(self, models, path):
        self.models = models
        self.path = path
        with self.connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS room (id INTEGER PRIMARY KEY, rev INTEGER, state TEXT)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS events (rev INTEGER PRIMARY KEY, time REAL, viewer TEXT, op TEXT, detail TEXT)"
            )
            db.execute(
                "INSERT OR IGNORE INTO room VALUES(1,0,?)",
                (json.dumps(initial(models)),),
            )

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            yield db

    def read(self, viewer="1", now=None):
        with self.connect() as db:
            rev, data = db.execute("SELECT rev,state FROM room WHERE id=1").fetchone()
        return snapshot(
            self.models,
            json.loads(data),
            rev,
            viewer,
            time.time() if now is None else now,
        )

    def apply(self, state, rev, viewer, op, value, stars, now):
        return act(self.models, state, rev, viewer, op, value, stars, now)

    def change(self, viewer, rev, op, value=None, stars=None, now=None):
        now = time.time() if now is None else now
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            version, data = db.execute(
                "SELECT rev,state FROM room WHERE id=1"
            ).fetchone()
            if rev != version:
                raise Conflict(
                    "This room changed. Review the latest picks and try again."
                )
            state = json.loads(data)
            viewer, note = self.apply(state, rev, viewer, op, value, stars, now)
            detail = dict(
                note=note,
                value=value,
                stars=stars,
                mode=state["trial"]["mode"],
                active=state["active"],
            )
            if op in ("join", "pick"):
                detail["exposure"] = state["trial"]["entries"][viewer]
            db.execute(
                "INSERT INTO events VALUES(?,?,?,?,?)",
                (rev + 1, now, viewer, op, json.dumps(detail)),
            )
            db.execute(
                "UPDATE room SET rev=?,state=? WHERE id=1", (rev + 1, json.dumps(state))
            )
            return snapshot(self.models, state, rev + 1, viewer, now)


def open_studio():
    real = ARCHIVE.is_file()
    folder = Path.home() / ".reelshift" / "stream"
    folder.mkdir(parents=True, exist_ok=True)
    from stream_release import ReleaseStudio

    edition = "movielens" if real else "fiction"
    return ReleaseStudio(Models(real), folder / (edition + ".db"), folder / edition)
