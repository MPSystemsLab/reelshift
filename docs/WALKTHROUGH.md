# Reelshift · which six films should we show?

A local streaming-service recommender. The live stream carries rating and experiment updates between browser tabs. The illustrations are original SVG landscapes. There is no movie playback, account service or external deployment.

## Open the demo

- **Portable replay** — open [Reelshift](../demo/stream.html) directly. Give The Matrix one to five stars for any of three fictional viewers. The offline tour can replay the four recorded release scenarios. Reload to reset.
- **Live local session** — from the repository root, run the following command and open [the viewer](http://127.0.0.1:8804/demo/stream.html) twice. The first launch needs network access to install dependencies. Keep the console open and stop with Ctrl+C. (`scripts/run-windows.cmd` runs the same command on Windows.)

```sh
OPENBLAS_NUM_THREADS=1 uv run --no-project --python 3.11 --with mlflow==3.19.0 --with numpy==2.4.6 --with fastapi==0.170.4 --with uvicorn==0.58.0 python service/stream_host.py
```

Without an archive, the server trains on 32 fictional titles. With a MovieLens latest-small archive that you download yourself, saved at `~/.reelshift/data/ml-latest-small.zip` or the MOVIELENS path, it uses 256 titles from the training period. A hash mismatch stops startup. The badge identifies the data source. Training runs at startup. Each profile contains invented starter ratings or choices you enter locally.

## A two-minute interview demo

1. **Make a prediction.** Select Ava on both tabs. Before touching the stars, look at her top six. Leave one tab open to see updates arrive without reloading.
2. **Change a preference.** Give The Matrix five stars. In the original MovieLens demo under A, Pulp Fiction rises from sixth to second. Three new films enter the list. Read the arrows and compare the genre bars to the thin ticks for the previous mix. A new top-six film may have been seventh before.
3. **Challenge the explanation.** Open **Why this pick?** and choose Pulp Fiction. Holding the six titles, order and exclusions fixed, changing The Matrix to three stars moves Pulp Fiction to fourth. The original sixth-to-second jump also changed which six ratings were in the window. This controlled comparison isolates the star value. It describes model behavior, not what a person thinks.
4. **Switch to Milo.** His history stays separate. Try **Compare A & B**. You can also create an empty profile. It starts with popular titles, uses similarity after the first rating and gains the blend after six distinct ratings.
5. **Rehearse a release.** Open **A/B & releases**, choose **B wins, then slips** and run. The chart receives 20 groups of 100. In the seeded example, A gets 312 picks out of 1,000 and B gets 414. B leads by 10.2 percentage points. The illustrative 95% interval runs from +5.99 to +14.36 points.
6. **Watch the alias.** Release Desk sends B 10%, then 50%, then 100% of rehearsal traffic. At full traffic, the default changes across tabs. In the fourth window the new audience favors A. The second bad window automatically restores A. Select **Warning** and **Rollback** to inspect the evidence. **B wins and stays healthy** shows the control case. The manual rollback button remains available. An inconclusive result keeps A.

## What changes in MLflow?

Open [Release Desk](http://127.0.0.1:8804/demo/stream.html#release) and use **Open MLflow** to inspect the local experiment or current run on port 5084. The first start creates the private registry, trains the models and verifies both reloads. Allow the MLflow page a little extra time to start. The offline file uses an exported fictional trace and cannot change the registry.

1. [Registry](../service/stream_registry.py) packages the two policies as MLflow Python models, including the numerical parameters and inference code. Reuse requires the same package and weights. A direct registry reload must reproduce the top picks on five histories. The app serves both rankings from those loaded Python models.
2. A separate tracking run records the test mode, version IDs, pick rates, interval and post-test metrics. Stable points to A and Candidate to B. Champion controls the default. Each change sets the alias, reads it back and updates the local route. The experiment and model name are Reelshift.
3. [The server clock](../service/stream_api.py) advances once for all tabs. [The controller](../service/stream_release.py) persists routing events and calls the [Release Desk policy](../service/release_model.py), a small pure function you can test on its own. Starting another browser does not double the traffic. The wall-clock test takes about 14 seconds, then windows arrive roughly every 2.6 seconds.
4. A production registry and SQLite cannot share a transaction. This lab uses a single local writer. On restart the last committed route restores the alias. Changed artifacts halt an active release. A registry error during promotion falls back to the loaded A package and exposes the failure. Do not edit the aliases from outside this demo.
5. Stop or roll back whenever the corresponding button is available. The server keeps all saved ratings. If the blend stays healthy, restore A before starting a new trial.

### Two metrics, two questions

**Pick rate** asks whether the viewer chose any item. **Hit@6** asks whether the same next favorite appeared anywhere in each ranker’s top six. Both score each new case, even when one model serves no traffic. The chart shows the difference in percentage points, B minus A.

In the synthetic demonstration, each traffic window has 1,000 invented rating histories. The generator deliberately chooses reference targets that favor B, then A in the failure scenario. Both registered packages are evaluated on the same labels. These are controlled tests of routing and recovery, not evidence of customer improvement. Simulated traffic percentages refer to those generated requests. The personal shelf follows the Champion alias at full promotion and rollback.

| Window | Requests sent to B | Condition | Action |
| --- | ---: | --- | --- |
| 1 | 100 | B leads by at least 5 points | Expand to 50% |
| 2 | 500 | Another lead of at least 5 points | Make B Champion |
| 3 | 1,000 | B holds | Keep watching |
| 4 | 1,000 | B trails by at least 8 points | Warn |
| 5 | 1,000 | Second consecutive loss of at least 8 points | Restore A |
| 6 | 0 | A served all requests and its hit count matches | Confirm recovery |

A smaller canary lead stops expansion. Invalid lists trip the guardrail immediately. A healthy window resets the loss counter. The healthy synthetic run ends after five windows. The local profile mode uses ongoing feedback instead.

## Collect actual local choices

Start **Local viewers · real choices**. Return to **For you** and select **Show my test picks**. One randomly assigned policy supplies a fixed list. Pick a title or select **None of these**. This click is an expression of interest. It does not add a star rating or prove that somebody watched a movie.

- The unit is one eligible local profile. It needs six distinct ratings and six unseen titles. Assignment uses randomly ordered A/B pairs, stored for the run. Reopening the same profile restores the same pending list. You cannot edit the profile’s ratings until you respond or end the experiment.
- A pick scores 1 and an explicit pass scores 0. The denominator is completed responses. Nonresponses stay pending. Clicks on the ordinary shelf, retries and changes to star ratings do not enter the trial.
- The final decision waits for all 40 profiles, 20 per arm. This small teaching sample is deliberately difficult to win. Ending early keeps A. A new run starts with empty counters. Earlier choices remain in the local audit log.
- At the fixed end, compute B minus A, with a Newcombe difference interval using Wilson scores. Require at least +3 percentage points, a lower bound above zero and valid lists. A malformed live list blocks enrollment. A simulated invalid list blocks promotion. A clear win in this 50/50 profile trial automatically promotes B. There are no synthetic canary windows in local profile mode.
- The simulation ranks fictional histories with both models. It sets A’s response probability to 32% and B’s to 44%, 32% or 20%. Those probabilities are assumptions. The simulation can switch the private Reelshift alias and local shelves. It never adds votes to a local-choice test or changes any remote deployment.
- After a local-choice win, the service scores the two lists that existed immediately before each new four- or five-star rating. A profile needs six recent ratings and six eligible titles. One viewer-title pair counts at most once per run. Edits, undo and repeat ratings cannot manufacture extra hits. The next 25 qualifying likes make a window. Two consecutive deficits of at least eight percentage points automatically restore A. The recovery batch of 1,000 is exclusive to simulations.

A person controlling multiple profiles cannot provide independent customer evidence. Before an actual launch, define the audience, size the test for a meaningful change, use authenticated stable assignments, specify a response window and count abandonment. Monitor latency, errors, longer-term satisfaction and unexpected allocation imbalance. An offline next-liked-title hit, a demo choice and a completed play measure different outcomes.

## Follow one event in the code

| Step | What happens | Source |
| --- | --- | --- |
| 1 | The browser sends a profile, revision, film ID and star value. | [Viewer](../demo/stream.js) |
| 2 | FastAPI checks the request. SQLite atomically saves the new state and an event. A stale write receives 409. | [API](../service/stream_api.py) · [Studio.change](../service/stream_model.py) |
| 3 | Keep the latest value per title. Score the last six distinct titles and mask every rated film, including older ones. Undo restores the prior ordering. | [Studio model](../service/stream_model.py) |
| 4 | Shortlist A combines popularity with co-like and genre similarities. Five stars pull similar films up, three are neutral in A, and one pushes down. B combines reciprocal ranks as `0.8/(10 + A_rank) + 0.2/(10 + transformer_rank)`. | [Ranker](../service/history_model.py) · [Blend](../service/history_lab.py) |
| 5 | Each sensitivity check changes just one rating to three. The chart separately shares positive weight across a film’s genres, giving five stars twice the weight of four. These bars summarize feedback. Model parameters remain fixed. | [Models.recommend and taste](../service/stream_model.py) |
| 6 | Server-sent events report a revision or simulation tick. Each tab fetches its own selected viewer. | [API stream](../service/stream_api.py) · [Browser](../demo/stream.js) |

## Scope and verification

Use synthetic names. All local tabs share one household and can switch profiles. This is a loopback-only teaching environment with no authentication. SQLite files live under `~/.reelshift/stream` as `fiction.db` or `movielens.db`. The corresponding fiction or movielens subdirectory holds registry.db and the MLflow artifacts. Close the server and back up the room database and its corresponding directory together to start fresh. No viewing histories, downloaded data, learned weights or SQLite files belong in the repository.

Run `python -m unittest discover -s service -p 'test_*.py'` with NumPy and MLflow, `python service/stream_release_check.py NEW_EMPTY_DIRECTORY` for a real registry exercise (add `--record` to refresh offline release data), and `node tests/stream-check.cjs` with jsdom 26.1.0 available. Regenerate the portable data with `python service/stream_demo.py`. The fixture generator always uses invented training histories. The suite checks isolation, undo, fixed-candidate comparisons, stale writes, the full 40-profile flow, forced ties, cold start, exhaustion, promotion and rollback.

MovieLens latest-small is provided by GroupLens for research. Read the [dataset terms](https://files.grouplens.org/datasets/movielens/ml-latest-small-README.html) before use. See F. Maxwell Harper and Joseph A. Konstan, [The MovieLens Datasets: History and Context](https://doi.org/10.1145/2827872), 2015. Use the fictional corpus for a distributable demo.
