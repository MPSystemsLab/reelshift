"""Drive the same Release Desk rule as the fleet with feedback from Reelshift."""

import json
import logging
import time
from types import SimpleNamespace

import numpy as np
from release_model import route
from stream_model import Studio, act, experiment, history, SECONDS, WAVES, LENGTH
from stream_registry import Registry, check

PACE = 2.6
LIVE_WINDOW = 25
WINDOW = 1000
LOG = logging.getLogger(__name__)


def drill(models, number, shift, share):
    """A deliberately favorable or adverse synthetic audience, independent of local votes."""
    rng = np.random.default_rng(900 + number)
    size = len(models.cat.keys)
    items = np.array([rng.choice(size, LENGTH, replace=False) for _ in range(WINDOW)])
    seen = np.zeros((WINDOW, size), bool)
    np.put_along_axis(seen, items, True, axis=1)
    batch = SimpleNamespace(
        items=items, stars=rng.integers(1, 6, items.shape) * 2, seen=seen
    )
    # Generate synthetic next likes from reference lists. The loaded artifacts are
    # then scored against those fixed labels. This is a routing test, not validation.
    ref_a, ref_b = models.reference(batch)
    labels = []
    for a, b in zip(ref_a, ref_b):
        favored, other = (a, b) if shift else (b, a)
        if rng.random() < 0.47:
            target = next((k for k in favored[:6] if k not in other[:6]), favored[0])
        else:
            target = next(k for k in favored[6:] if k not in other[:6])
        labels.append(target)
    labels = np.array(labels)[:, None]
    a, b = [ids[:, :6] for ids in models.rank(batch)]
    invalid = 0
    for ids in (a, b):
        invalid += int(
            np.count_nonzero(
                np.take_along_axis(seen, ids, axis=1).any(1)
                | (np.diff(np.sort(ids, axis=1), axis=1) == 0).any(1)
            )
        )
    to_b = rng.permutation(WINDOW) < share * WINDOW // 100
    served = np.where(to_b[:, None], b, a)

    def hits(ranks):
        return int((ranks == labels).any(1).sum())

    return dict(
        n=WINDOW,
        a=hits(a),
        b=hits(b),
        routed=int(to_b.sum()),
        served=hits(served),
        invalid=invalid,
    )


def update_policy(r, window):
    """Consume one completed window, with the share at its start preserved in the trace."""
    delta = round(100 * (window["b"] - window["a"]) / window["n"], 4)
    before = r["share"]
    share, wins, losses, decision = route(
        before, r["wins"], r["losses"], delta, window["invalid"]
    )
    r.update(share=share, wins=wins, losses=losses)
    return dict(**window, delta=delta, before=before, after=share, decision=decision)


class ReleaseStudio(Studio):
    def __init__(self, models, path, registry_dir, registry=None):
        super().__init__(models, path)
        self.registry = reg = registry or Registry(registry_dir, models)
        models.registry_info = dict(versions=reg.versions, experiment=reg.exp)
        self.next_check = 0
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rev, data = db.execute("SELECT rev,state FROM room WHERE id=1").fetchone()
            state = json.loads(data)
            release = state.get("release")
            # Committed state wins if the process stopped between alias write and SQLite commit.
            if release and release["identity"] != reg.identity:
                self.fail(state)
                self.save_event(
                    db, rev, state, "Model files changed. Restored A.", time.time()
                )
            else:
                reg.switch(state["active"])

    def switch(self, state, arm):
        version = self.registry.switch(arm)
        state["active"] = arm
        state["release"]["champion"] = version

    def fail(self, state):
        r = state["release"]
        r.update(status="error", share=0, due=None)
        state["active"] = "A"
        state["trial"]["phase"] = "closed"
        r["champion"] = None
        try:
            self.switch(state, "A")
            self.registry.record(r, terminal=True)
        except Exception:
            LOG.exception("Could not confirm registry recovery. Locally serving A.")

    def begin(self, state, plan, now):
        reg = self.registry
        check(reg.alias() == reg.versions["A"], "Unexpected starting alias")
        state["release"] = dict(
            plan=plan,
            run=reg.begin(plan),
            identity=reg.identity,
            status="testing",
            champion=reg.versions["A"],
            step=0,
            share=0,
            wins=0,
            losses=0,
            windows=[],
            seen=[],
            partial=[0, 0, 0],
            due=None if plan == "live" else now + WAVES * SECONDS,
        )
        reg.record(state["release"])

    def apply(self, state, rev, viewer, op, value, stars, now):
        r = state.get("release")
        if op == "promote" and r:
            raise ValueError("Release Desk owns this rollout.")
        if op == "start" and r and r["status"] == "recovering":
            raise ValueError("Wait for the recovery check.")
        # Measure a new like against the two lists available BEFORE the rating.
        observe = op == "rate" and r and r["plan"] == "live" and state["active"] == "B"
        if observe:
            rows = history(state["profiles"][viewer])
        plan = value
        if op == "start" and value == "steady":
            value = "win"
        viewer, note = act(self.models, state, rev, viewer, op, value, stars, now)
        try:
            if op == "start":
                self.begin(state, plan, now)
            elif not r and op in ("promote", "rollback"):
                self.registry.switch(state["active"])
            elif r and op in ("stop", "rollback"):
                self.switch(state, "A")
                r.update(
                    status="manual" if op == "rollback" else "stopped",
                    share=0,
                    due=None,
                )
                self.registry.record(r, terminal=True)
            elif (
                r
                and op == "pick"
                and r["plan"] == "live"
                and experiment(state["trial"], self.models, now)["decision"]
                != "collect"
            ):
                note += " · " + self.advance(state, now)
            elif (
                observe
                and stars >= 4
                and len(rows) >= LENGTH
                and value not in dict(rows)
                and len(self.models.films) - len(rows) >= 6
            ):
                key = f"{viewer}/{value}"
                if key not in r["seen"]:
                    r["seen"].append(key)
                    ranks, _ = self.models.recommend(rows)
                    n, a, b = r["partial"]
                    a += int(value in ranks["A"])
                    b += int(value in ranks["B"])
                    r["partial"] = [n + 1, a, b]
                    if n + 1 == LIVE_WINDOW:
                        r["partial"] = [0, 0, 0]
                        note += " · " + self.measure(
                            state,
                            dict(
                                n=LIVE_WINDOW,
                                a=a,
                                b=b,
                                routed=LIVE_WINDOW,
                                served=b,
                                invalid=0,
                            ),
                            now,
                        )
        except Exception as exc:
            LOG.exception("Release operation failed")
            if not r or (op == "start" and state.get("release") is r):
                raise ValueError(
                    "MLflow is unavailable. Check the registry before starting."
                ) from exc
            self.fail(state)
            note = "Release halted · serving A locally"
        state["log"][0]["text"] = note
        return viewer, note

    def advance(self, state, now):
        r = state["release"]
        t = state["trial"]
        check(
            self.registry.alias() == self.registry.versions[state["active"]],
            "Alias drift",
        )
        if r["status"] == "testing":
            exp = experiment(t, self.models, now)
            check(exp["decision"] != "collect", "Incomplete experiment")
            a, b, x, y = exp["points"][-1]
            metrics = dict(
                responses_a=a,
                responses_b=b,
                pick_a_pct=100 * x / a,
                pick_b_pct=100 * y / b,
                lift_pp=exp["lift"],
                low_pp=exp["interval"][0],
                high_pp=exp["interval"][1],
            )
            if exp["decision"] == "keep":
                t["phase"] = "closed"
                r.update(status="held", due=None)
                self.registry.record(r, metrics, terminal=True)
                return "A retained · experiment below release gate"
            if r["plan"] == "live":
                self.switch(state, "B")
                t["phase"] = "promoted"
                r.update(status="monitor", share=100, wins=2)
                self.registry.record(r, metrics)
                return "Live choice gate passed · B is serving eligible profiles"
            r.update(status="canary", share=10, due=now + PACE)
            self.registry.record(r, metrics)
            return "B passed the pick test · starting at 10% of simulated traffic"
        number = r["step"] + 1
        shift = r["plan"] == "win" and number >= 4
        window = drill(self.models, number, shift, r["share"])
        return self.measure(state, window, now)

    def measure(self, state, window, now):
        r = state["release"]
        r["step"] += 1
        live = r["plan"] == "live"
        if r["status"] == "recovering":
            check(
                state["active"] == "A"
                and not window["routed"]
                and not window["invalid"]
                and window["a"] == window["served"],
                "Recovery verification failed",
            )
            row = dict(
                **window,
                delta=100 * (window["b"] - window["a"]) / window["n"],
                before=0,
                after=0,
                decision="restored",
            )
        else:
            row = update_policy(r, window)
        decision = row["decision"]
        r["status"] = decision
        if decision == "promote":
            self.switch(state, "B")
            state["trial"]["phase"] = "promoted"
        elif decision == "rollback":
            self.switch(state, "A")
            state["trial"]["phase"] = "restored"
            r["status"] = "restored" if live else "recovering"
        elif decision == "monitor" and not live and r["step"] >= 5:
            r["status"] = "healthy"
        row.update(step=r["step"], champion=r["champion"])
        r["windows"] = (r["windows"] + [row])[-12:]
        terminal = r["status"] in ("restored", "healthy")
        r["due"] = None if live or terminal else now + PACE
        metrics = {
            "hit_a_pct": 100 * row["a"] / row["n"],
            "hit_b_pct": 100 * row["b"] / row["n"],
            "hit_gap_pp": row["delta"],
            "sent_to_b": row["routed"],
            "invalid": row["invalid"],
            "served_hits": row["served"],
        }
        self.registry.record(r, metrics, terminal)
        return f"Window {r['step']} · {decision} · B minus A {row['delta']:+.1f} pp · serving {state['active']}"

    def save_event(self, db, rev, state, note, now):
        event = dict(rev=rev + 1, text=note, time=int(now * 1000))
        state["log"] = [event, *state["log"]][:10]
        r = state["release"]
        detail = dict(
            note=note,
            run=r["run"],
            step=r["step"],
            status=r["status"],
            champion=r["champion"],
        )
        db.execute(
            "INSERT INTO events VALUES(?,?,?,?,?)",
            (rev + 1, now, "system", "release", json.dumps(detail)),
        )
        db.execute(
            "UPDATE room SET rev=?, state=? WHERE id=1", (rev + 1, json.dumps(state))
        )

    def tick(self, now=None):
        # A single server clock drives the release, even with zero or many open tabs.
        now = time.time() if now is None else now
        if self.next_check > now:
            return
        self.next_check = now + 0.2
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rev, data = db.execute("SELECT rev,state FROM room WHERE id=1").fetchone()
            state = json.loads(data)
            r = state.get("release")
            if not r or r["due"] is None or now < r["due"]:
                return
            try:
                note = self.advance(state, now)
            except Exception:
                LOG.exception("Release step failed")
                self.fail(state)
                note = "Release halted · serving A locally"
            self.save_event(db, rev, state, note, now)
