# Reelshift

**When a recommendation model wins an experiment and then starts hurting results, how does the system know when to switch back?**

Reelshift is a small movie recommender with a release controller. A challenger model (B) wins a simulated A/B test, gets 10%, then 50%, then 100% of traffic. When the simulated audience changes and B starts missing, the controller warns after the first bad window, rolls back to A after the second, and then checks that A really served the next batch.

**[Open the live demo](https://mpsystemslab.github.io/reelshift/demo/stream.html)** (runs in the browser, no server, no account). Choose **A/B & releases → B wins, then slips → Run A/B test**. The same page is at [`demo/stream.html`](demo/stream.html) if you clone the repo.

> **All data here is simulated.** Viewers, ratings, A/B results and traffic are generated from a fictional 32-title catalog. The numbers test the release rule. They are not evidence of a real product improvement.

## The 30-second version

| Window | Share of traffic on B | What happened (recorded simulation) | Action |
| --- | ---: | --- | --- |
| A/B test | 50/50 | A: 312 picks of 1,000. B: 414 of 1,000. B leads by 10.2 points (illustrative 95% interval +5.99 to +14.36). | Start a canary |
| 1 | 10% | B leads by at least 5 points | Expand to 50% |
| 2 | 50% | B leads by at least 5 points again | Make B the default |
| 3 | 100% | B holds | Keep watching |
| 4 | 100% | Audience changes. B trails A by 22.6 points on hit@6 | **Warn** |
| 5 | 100% | B trails by 17.8 points, second bad window in a row | **Roll back to A** |
| 6 | 0% | A served every request, and its 449 hits match the independent count | Confirm recovery |

Why wait for a second bad window? One window can be noise. Two in a row at 8+ points is the rule's bar for acting. A healthy window in between resets the count. The whole rule is one function, [`route()` in `service/release_model.py`](service/release_model.py), and [`service/test_break_it.py`](service/test_break_it.py) pins every threshold: change 8 to 7 and a named test fails.

## What is in here

| Part | Files | Notes |
| --- | --- | --- |
| Recommender | [`history_model.py`](service/history_model.py), [`history_lab.py`](service/history_lab.py), [`tiny_decoder.py`](service/tiny_decoder.py) | A: popularity + co-like + genre similarity. B: a blend of A with a tiny attention model trained at startup. |
| Profiles and events | [`stream_model.py`](service/stream_model.py), [`stream_api.py`](service/stream_api.py) | FastAPI + SQLite. Stale writes get HTTP 409. Server-sent events keep tabs in sync. |
| Release controller | [`release_model.py`](service/release_model.py), [`stream_release.py`](service/stream_release.py) | Canary, promotion, warning, rollback and recovery check. |
| Model registry | [`stream_registry.py`](service/stream_registry.py), [`stream_package.py`](service/stream_package.py) | Both rankers are packaged as MLflow models. The app serves the reloaded packages. Aliases mark Stable, Candidate and Champion. |
| Browser demo | [`demo/`](demo) | Plain HTML, CSS and JavaScript. Offline it replays recorded traces; with the server running it goes live. |

The [walkthrough](docs/WALKTHROUGH.md) has a two-minute demo script, the full rule, the local-choices experiment and a table that follows one rating through the code.

## Run it

The offline demo needs nothing: open `demo/stream.html`.

For the live server (Python 3.11, tested on Linux and Windows):

```sh
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python service/stream_host.py                     # then open http://127.0.0.1:8804/demo/stream.html
```

It starts the API on port 8804 and an MLflow UI on port 5084, both on loopback only. Data lives in `~/.reelshift/stream`. Delete that folder to start fresh.

## Tests

```sh
python -m unittest discover -s service -p 'test_*.py'     # 43 tests, about 10 s
python service/stream_release_check.py "$(mktemp -d)"     # real MLflow registry, all four scenarios
npm install jsdom@26.1.0 && node tests/stream-check.cjs   # offline browser demo, no network
python service/stream_demo.py                             # regenerates demo/stream-demo.js byte-for-byte
```

- 16 original tests cover profile isolation, undo, fixed-candidate comparisons, stale writes, a full 40-profile trial, ties, cold start, promotion and rollback.
- 27 break-it tests push the release thresholds to their exact edges and throw bad input at the profile store (stars of 0, 6, 3.5 or `True`; unknown film IDs; stale revisions; the 121st profile). A rejected command must not change saved state.
- The registry check produced `tie: held`, `loss: held`, `steady: … healthy`, and `win: canary, expand, promote, monitor, warning, recovering, restored` on January 1, 2027.

## Limits, stated plainly

- Simulated traffic. The generator picks targets that favour B and then A on purpose, to exercise the rule. No real users are involved.
- One machine, one writer. SQLite and the MLflow registry cannot share a transaction, so this runs a single local writer. It is a teaching system, not a production deployment.
- No authentication. The server only accepts loopback connections.
- Optional real data. If you download [MovieLens latest-small](https://files.grouplens.org/datasets/movielens/ml-latest-small-README.html) yourself and put it at `~/.reelshift/data/ml-latest-small.zip` (or set `MOVIELENS`), the server trains on it instead. No MovieLens data is included here; read GroupLens's terms first.
- `service/history_lab.py` has a `__main__` block that writes a fixture for a separate page that is not part of this repository.

## License

MIT. See [LICENSE](LICENSE). Data sets downloaded by the scripts (MovieLens, NASA C-MAPSS, ARC-Easy, model files) keep their own terms and are not included.
