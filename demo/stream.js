(() => {
  "use strict";
  const $ = (id) => document.getElementById(id),
    show = (id, yes) => ($(id).hidden = !yes),
    put = (id, t) => ($(id).textContent = t);
  const clean = (s) =>
    String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  const api = "http://127.0.0.1:8804/api/stream",
    canConnect =
      ["localhost", "127.0.0.1"].includes(location.hostname) &&
      ["8796", "8802", "8803", "8804"].includes(location.port);
  const movie = 2571,
    demo = window.STREAM_TOUR,
    reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const model = { A: "Shortlist", B: "Transformer blend" };
  const label = {
    win: "Stronger B",
    tie: "Equal odds",
    loss: "Weaker B",
    live: "Local choices",
    idle: "Ready to compare",
  };
  const option = { steady: "44%", win: "44%", tie: "32%", loss: "20%" };
  let state,
    films = {},
    feature = movie,
    lab = false,
    offline = false,
    busy = false,
    stream,
    refreshDue = false,
    lesson = -1,
    noticeTimer;
  let record = { 1: 0, 2: 0, 3: 0 },
    timer,
    stage = 0,
    trial = { mode: "idle", phase: "idle", points: [], goal: 2000 },
    active = "A";
  const short = (k) =>
    films[k].name
      .replace(/ \(\d{4}\)$/, "")
      .replace(/Star Wars: Episode [IVX]+ - /, "")
      .replace(/The Lord of the Rings: /, "")
      .replace(/ \(.+\)$/, "");
  const year = (k) => films[k].name.match(/\((\d{4})\)$/)?.[1] || "";
  const route = () => (state.history.length < 6 ? "A" : state.arm);
  const ids = () => (state.locked ? state.entry.ids : state.lists[route()]);
  const delta = (n, d = 1) => (n > 0 ? "+" : "") + n.toFixed(d);
  function notify(t) {
    clearTimeout(noticeTimer);
    put("notice", t);
    show("notice", true);
    noticeTimer = setTimeout(() => show("notice", false), 5800);
  }
  function local(v) {
    const rating = record[v];
    return {
      deployment: replay,
      registry: { versions: { A: 1, B: 2 } },
      ...demo.cases[v][rating],
      viewer: v,
      profiles: demo.profiles,
      rev: 0,
      arm: active,
      active,
      trial,
      log: [],
      undo: rating > 0,
      eligible: true,
    };
  }
  let replay = {};
  function playback(op, value, stars) {
    if (op === "rate") record[state.viewer] = stars;
    if (op === "undo") record[state.viewer] = 0;
    if (op === "start") {
      const mode = value === "steady" ? "win" : value;
      const trace = window.REELSHIFT_RELEASE[value];
      let index = 0;
      stage = 0;
      replay = { plan: value, status: "testing", windows: [], share: 0, step: 0, champion: 1 };
      trial = { mode, phase: "running", ...demo.scenarios[mode][0] };
      timer = setInterval(() => {
        trial = { ...trial, ...demo.scenarios[mode][++stage] };
        state.trial = trial;
        renderLab();
        if (stage === demo.scenarios[mode].length - 1) {
          clearInterval(timer);
          function applyFrame() {
            const f = trace.frames[index++];
            replay = { ...replay, ...f, windows: trace.windows.slice(0, f.step) };
            active = f.champion === 1 ? "A" : "B";
            trial.phase =
              active === "B"
                ? "promoted"
                : f.status === "held"
                  ? "closed"
                  : ["recovering", "restored"].includes(f.status)
                    ? "restored"
                    : "running";
            apply(local(state.viewer), true);
            if (index === trace.frames.length) clearInterval(timer);
          }
          timer = setInterval(applyFrame, 2600);
          applyFrame();
        }
      }, 700);
    }
    if (op === "stop" || op === "rollback") {
      clearInterval(timer);
      active = "A";
      trial.phase = op === "stop" ? "closed" : "restored";
      replay = { ...replay, status: op === "stop" ? "stopped" : "manual", share: 0, champion: 1 };
    }
    return local(state.viewer);
  }
  function apply(next, changed = false) {
    if (next.films) films = Object.fromEntries(next.films.map((f) => [f.id, f]));
    if (!state || state.viewer !== next.viewer) feature = movie;
    const onlyChart = state && state.rev === next.rev && state.viewer === next.viewer && !changed;
    state = next;
    if (!onlyChart) render();
    renderLab();
  }
  async function request(viewer, cmd) {
    if (busy) {
      if (!cmd) refreshDue = viewer;
      return;
    }
    busy = true;
    try {
      const res = await fetch(api + (cmd ? "" : "?viewer=" + encodeURIComponent(viewer)), {
        ...(cmd
          ? {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ viewer, rev: state.rev, ...cmd }),
            }
          : {}),
        signal: AbortSignal.timeout(6000),
        cache: "no-store",
      });
      const obj = await res.json();
      if (!res.ok) {
        if (res.status === 409) refreshDue = state.viewer;
        throw Error(typeof obj.detail === "string" ? obj.detail : "Check that input and try again.");
      }
      apply(obj, !!cmd);
      if (cmd?.op === "create") $("modal").close();
    } catch (e) {
      if (!state) throw e;
      notify(e.message + " If disconnected, open Data & setup.");
    } finally {
      busy = false;
      if (refreshDue && state) {
        const nextViewer = refreshDue;
        refreshDue = false;
        void request(nextViewer);
      }
    }
  }
  function act(op, value, stars) {
    if (busy) return notify("Syncing this room. Try that action again in a moment.");
    show("notice", false);
    if (offline) apply(playback(op, value, stars), true);
    else return request(state.viewer, { op, value, stars });
  }
  async function boot() {
    if (canConnect) {
      try {
        await request("1");
        stream = new EventSource(api + "/events");
        stream.onmessage = (e) => {
          const [rev, step] = JSON.parse(e.data);
          if (
            rev > state.rev ||
            (option[state.trial.mode] &&
              state.trial.phase === "running" &&
              step > state.trial.points.length)
          )
            void request(state.viewer);
        };
        stream.onerror = () => {
          put("status", "Reconnecting…");
          $("status").classList.remove("on");
        };
        stream.onopen = () => {
          connection();
          void request(state.viewer);
        };
      } catch {
        offline = true;
      }
    } else offline = true;
    if (offline) {
      $("scenario").querySelector('[value="live"]').disabled = true;
      apply({ ...local("1"), films: demo.films }, true);
      if (canConnect)
        notify("Server unavailable. Showing a fictional, recorded tour. Open Data & setup to reconnect.");
    }
    show("main", true);
    if (location.hash === "#release") go(true);
  }
  function connection() {
    put("status", offline ? "Offline replay" : state.real ? "Live · MovieLens" : "Live · Fiction");
    $("status").classList.toggle("on", !offline);
  }
  function go(isLab) {
    lab = isLab;
    show("home", !lab);
    show("lab", lab);
    $("watch").setAttribute("aria-pressed", String(!lab));
    $("tests").setAttribute("aria-pressed", String(lab));
    if (lab) renderLab();
    window.scrollTo(0, 0);
  }
  function modal(id, title) {
    for (const k of ["data", "reasons", "searchBox", "both", "create"]) show(k, k === id);
    put("dialogTitle", title);
    $("modal").showModal();
  }
  function setup() {
    put(
      "dataInfo",
      offline
        ? "Offline replay · three invented profiles. Try each Matrix rating and all three simulated traffic patterns. Changes last until you reload."
        : (state.real
            ? "MovieLens latest-small · GroupLens research data, 256 titles."
            : "Fictional study · 32 titles.") +
            " Profiles here are separate examples. The trained weights stay fixed as you rate films. Model B uses checkpoint " +
            state.epoch +
            ".",
    );
    modal("data", "About Reelshift");
  }
  function choose(k) {
    if (offline && k !== movie) return ids().includes(k) ? whyPick(k) : setup();
    feature = k;
    paint();
    $("hero").scrollIntoView({ block: "nearest", behavior: reduce ? "instant" : "smooth" });
  }
  function search() {
    const val = $("query").value.toLowerCase().trim();
    const matches = Object.values(films)
      .filter((f) => (f.name + " " + f.tags.join(" ")).toLowerCase().includes(val))
      .sort((a, b) => (a.id === movie ? -1 : b.id === movie ? 1 : a.name.localeCompare(b.name)));
    $("matches").innerHTML =
      matches
        .map(
          (f) =>
            `<button class="list" data-k="${f.id}"><span>${clean(f.name)}</span><small>${clean(f.tags[0])}</small></button>`,
        )
        .join("") || "<p>No match. Try a shorter title or a genre.</p>";
  }
  function whyPick(k) {
    $("target").innerHTML = ids()
      .map((id, i) => `<option value="${i}">#${i + 1} · ${clean(short(id))}</option>`)
      .join("");
    $("target").value = String(Math.max(0, ids().indexOf(k)));
    sensitivity();
    modal("reasons", "Why this pick?");
  }
  function sensitivity() {
    const i = +$("target").value,
      current = i + 1,
      trials = state.probes[route()][i],
      recent = state.history.slice(-6);
    put(
      "actual",
      model[route()] +
        " puts this film at #" +
        current +
        ". Change one rating at a time to three stars. Where would this film land?",
    );
    $("sensitivity").innerHTML = trials
      .map((rank, j) => {
        const [id, stars] = recent[j],
          gap = rank - current;
        return `<div class="list"><span>${clean(short(id))}</span><small>${stars} ★ → 3 ★</small><strong class="${gap > 0 ? "up" : gap < 0 ? "warm" : ""}">${gap ? "#" + rank : "Same"}</strong></div>`;
      })
      .reverse()
      .join("");
    put(
      "probeNote",
      recent.length
        ? "A larger rank number means the film would fall. The model reruns with the same titles in the same order. These comparisons leave your history unchanged."
        : "No ratings yet. The list starts with popularity.",
    );
  }
  $("probe").onclick = () => whyPick(feature);
  $("target").onchange = sensitivity;
  function compare() {
    put(
      "compareHelp",
      state.history.length >= 6
        ? "Same viewer and history. A uses similarity. B blends 80% of A’s rank score with 20% from the transformer."
        : "Until six different titles are rated, both lists use Shortlist.",
    );
    $("paired").innerHTML =
      '<div class="list"><small>Rank</small><span>A · Shortlist</span><span>B · Blend</span></div>' +
      state.lists.A.map(
        (k, i) =>
          `<div class="list"><small>0${i + 1} &nbsp; &nbsp;</small><span>${clean(short(k))}</span><span style="color:${k === state.lists.B[i] ? "inherit" : "var(--blue)"}">${clean(short(state.lists.B[i]))}</span></div>`,
      ).join("");
    modal("both", "Two models, one viewer");
  }
  function glow(n) {
    for (let i = 1; i <= 5; i++) $("stars").children[i - 1].classList.toggle("on", i <= n);
  }
  function rating() {
    return state.history.find(([k]) => feature === k)?.[1] || 0;
  }
  for (let i = 1; i <= 5; i++) {
    const b = document.createElement("button");
    b.innerHTML =
      '<svg viewBox="0 0 32 32" aria-hidden="true"><path d="M16 2 20.5 11 30 12.3 23 19.2 24.6 29 16 24.2 7.4 29 9 19.2 2 12.3 11.5 11z"/></svg>';
    b.setAttribute("aria-label", i + (i === 1 ? " star" : " stars"));
    b.onclick = () => act("rate", feature, i);
    b.onpointerenter = b.onfocus = () => {
      if (!state.locked) glow(i);
    };
    b.onblur = () => glow(rating());
    $("stars").appendChild(b);
  }
  $("stars").onpointerleave = () => glow(rating());
  function movement(k, i) {
    const prior = state.previous;
    if (!prior || prior.arm !== route()) return "";
    const before = prior.ids.indexOf(k);
    if (before === -1) return "New";
    return before === i ? "—" : (before > i ? "↑ " : "↓ ") + Math.abs(before - i);
  }
  function paint() {
    const f = films[feature],
      s = rating();
    if ($("art").dataset.id !== String(feature)) {
      $("art").innerHTML = landscape(feature, true);
      $("art").dataset.id = feature;
    }
    put("eyeline", state.locked ? "Test in progress" : s ? "Your rating · " + s + " / 5" : "Rate a movie");
    put("title", short(feature));
    $("title").classList.toggle("long", short(feature).length > 20);
    put("meta", [year(feature), ...f.tags].filter(Boolean).join("   ·  "));
    glow(s);
    Array.from($("stars").children).forEach((b, i) => {
      b.setAttribute("aria-pressed", String(s === i + 1));
      b.disabled = !!state.locked;
    });
    $("browse").disabled = !!state.locked;
    show("browse", !offline);
    let msg = offline
      ? "Try a star rating in this recorded example."
      : "Pick a star to update your six recommendations.";
    const gains = ids().filter((k, i) => movement(k, i) === "New").length;
    if (s && state.previous && state.previous.arm === route() && state.history.at(-1)?.[0] === feature)
      msg = gains
        ? gains + " new " + (gains === 1 ? "title" : "titles") + " in your top six. See the changes below."
        : "Rating saved. The same titles stayed in your top six.";
    else if (s) msg = "Choose another rating to see what moves.";
    if (state.history.length < 6)
      msg = "Rate " + (6 - state.history.length) + " more distinct films to unlock model B.";
    if (state.locked) msg = "Finish the test below to resume rating.";
    put("message", msg);
    show("undo", state.undo && !state.locked);
  }
  function shelf() {
    const name = state.profiles[state.viewer];
    put(
      "shelfTitle",
      state.locked
        ? "Which would you choose?"
        : name + "’s top " + (ids().length === 6 ? "six" : ids().length),
    );
    put(
      "served",
      state.locked
        ? "Select a title"
        : !state.history.length
          ? "Popular now"
          : route() + " · " + model[route()],
    );
    show("compare", !state.locked);
    show("probe", !state.locked && ids().length);
    show("insights", !state.locked);
    show("pass", state.locked);
    const old = Object.fromEntries(
      Array.from($("shelf").children).map((b) => [b.dataset.k, b.getBoundingClientRect().left]),
    );
    const cache = document.createDocumentFragment();
    ids().forEach((k, i) => {
      const b = document.createElement("button"),
        m = state.locked ? "" : movement(k, i);
      b.className = "poster";
      b.dataset.k = k;
      b.title = films[k].name;
      b.setAttribute(
        "aria-label",
        (state.locked ? "Pick " : offline ? "Explain " : "Rate ") +
          films[k].name +
          " · rank " +
          (i + 1) +
          " " +
          m,
      );
      b.innerHTML = `<span class="print">${landscape(k)}<i>${i + 1}</i>${m && m !== "—" ? '<em class="' + (m === "New" ? "new" : "") + '">' + m + "</em>" : ""}<b class="${short(k).length > 23 ? "small" : ""}">${clean(short(k))}</b></span><small>${clean([year(k), films[k].tags[0]].filter(Boolean).join("  ·  "))}</small>`;
      b.onclick = () => (state.locked ? act("pick", k) : choose(k));
      cache.append(b);
    });
    $("shelf").replaceChildren(cache);
    if (!ids().length) put("shelf", "All films rated. Undo a rating or start another profile.");
    if (!reduce && Object.keys(old).length)
      for (const b of $("shelf").children) {
        const dx = old[b.dataset.k] - b.getBoundingClientRect().left;
        if (dx || Number.isNaN(dx))
          b.animate?.(
            [
              { transform: dx ? "translateX(" + dx + "px)" : "translateY(14px)", opacity: 0.42 },
              { transform: "none", opacity: 1 },
            ],
            { duration: 460, easing: "ease-out" },
          );
      }
  }
  function details() {
    const prior = state.previous?.arm === route() ? state.previous : null;
    $("taste").innerHTML =
      Object.entries(state.mix)
        .map(
          ([k, n]) =>
            `<div class="taste"><span>${clean(k)}</span><div class="track"><i style="width:${n}%"></i>${prior ? '<b style="left:' + (prior.mix[k] || 0) + '%"></b>' : ""}</div><span>${n.toFixed(0)}%</span></div>`,
        )
        .join("") || "<p>Rate something four or five stars to see a genre here.</p>";
    put("changeTitle", prior ? "How the list moved" : "Inside your top six");
    put("changeHint", prior ? state.note : "Compare both models or explore Why this pick.");
    $("changes").innerHTML = ids()
      .map((k, i) => {
        const m = movement(k, i);
        return `<div class="list"><small>0${i + 1}</small><span>${clean(short(k))}</span><strong class="${/New|↑/.test(m) ? "up" : ""}">${m || clean(films[k].tags[0])}</strong></div>`;
      })
      .join("");
    $("recent").innerHTML =
      state.history
        .slice(-6)
        .reverse()
        .map(
          ([k, s]) =>
            `<button class="list" data-k="${k}" ${state.locked ? "disabled" : ""}><span>${clean(short(k))}</span><strong>${s} ★</strong></button>`,
        )
        .join("") || "<p>No ratings yet.</p>";
    put("revision", offline ? "Recorded example" : "Event " + state.rev);
    $("log").innerHTML =
      state.log
        .slice(0, 5)
        .map(
          (e) =>
            `<div class="event"><time>${new Date(e.time).toLocaleTimeString()}</time>${clean(e.text)}</div>`,
        )
        .join("") ||
      "<p>" +
        (offline
          ? "Start the local server to save actions and see other tabs update."
          : "Rate a title or run a test to see the first update.") +
        "</p>";
  }
  function render() {
    connection();
    $("profile").innerHTML =
      Object.entries(state.profiles)
        .map(([id, name]) => `<option value="${id}">${clean(name)}</option>`)
        .join("") + '<option value="new">＋ Create profile</option>';
    $("profile").value = state.viewer;
    const name = state.profiles[state.viewer];
    put("name", name);
    put("avatar", Array.from(name)[0].toUpperCase());
    $("avatar").style.filter = "hue-rotate(" + (Number(state.viewer) - 1) * 111 + "deg)";
    const t = state.trial,
      live = t.mode === "live" && t.phase === "running";
    show("invitation", live);
    if (live) {
      const chosen = state.entry?.pick;
      put(
        "inviteTitle",
        state.locked
          ? "Pick one of the six below or pass"
          : state.entry
            ? "Choice recorded"
            : t.enrolled >= t.goal
              ? "All test places filled"
              : "Join the A/B test",
      );
      put(
        "inviteText",
        state.locked
          ? "These six are locked until you respond."
          : state.entry
            ? (chosen ? "You chose " + short(chosen) + "." : "You passed.") +
              " Switch profiles to collect another response."
            : t.enrolled >= t.goal
              ? "Check the results on the A/B test tab."
              : state.eligible
                ? "You’ll see one model’s list and have one vote."
                : "You need six ratings and six unseen titles.",
      );
      show("join", !state.entry && state.eligible && t.enrolled < t.goal);
    }
    show("hero", !state.locked);
    paint();
    shelf();
    details();
    if ($("modal").open && (!$("both").hidden || !$("reasons").hidden)) $("modal").close();
  }
  function explain() {
    const mode = $("scenario").value;
    put(
      "assumptions",
      mode === "live"
        ? "40 eligible profiles · one response each. You control these profiles, so use this as a local practice test."
        : "2,000 simulated viewers · pick chances set to " +
            (mode === "tie" ? "32% for both models." : "32% for A and " + option[mode] + " for B.") +
            (mode === "win"
              ? " After launch, the simulated audience changes."
              : mode === "steady"
                ? " Preferences stay steady after launch."
                : " A stays live unless B wins clearly."),
    );
    put("start", mode === "live" ? "Start local test →" : offline ? "Replay release →" : "Run A/B test →");
  }
  function plot(points, goal) {
    let html =
      '<svg role="img" aria-label="Cumulative pick rate by number of responses. See current counts above." viewBox="0 0 600 214">';
    for (let i = 0; i <= 4; i++) {
      const y = 14 + i * 42;
      html +=
        '<path d="M54 ' +
        y +
        'H585" stroke="#ffffff1b"/><text fill="#aaa6b9" x="1" y="' +
        (y + 5) +
        '" font-size="14">' +
        (100 - 25 * i) +
        "%</text>";
    }
    for (let i = 0; i < 2; i++) {
      const data = points
        .filter((p) => p[i])
        .map((p) => [54 + (531 * (p[0] + p[1])) / goal, 182 - (168 * p[i + 2]) / p[i]]);
      if (!data.length) continue;
      const c = i ? "#86deda" : "#ffab79";
      html += `<polyline points="${data.map((p) => p.join(",")).join(" ")}" stroke="${c}" fill="none" stroke-width="3" stroke-linejoin="round"/><circle cx="${data.at(-1)[0]}" cy="${data.at(-1)[1]}" r="5" fill="${c}"/>`;
    }
    html +=
      '<g fill="#aba7b8" font-size="14"><text x="54" y="206">0</text><text x="315" text-anchor="middle" y="206">Responses</text><text x="585" y="206" text-anchor="end">' +
      goal +
      "</text></g>";
    $("chart").innerHTML = html + "</svg>";
  }
  function renderLab() {
    if (!state) return;
    const t = state.trial,
      sim = !!option[t.mode],
      running = t.phase === "running",
      promoted = t.phase === "promoted",
      idle = t.mode === "idle",
      ready = t.decision === "promote",
      done = t.decision && t.decision !== "collect";
    const setupOpen = !running && !promoted && state.deployment?.status !== "recovering";
    const [a, b, x, y] = t.points.at(-1) || [0, 0, 0, 0];
    const goal = idle ? ($("scenario").value === "live" ? 40 : 2000) : t.goal;
    show("setup", setupOpen);
    show("board", !idle);
    show("participate", running && !sim && !done);
    show("stop", running);
    put("stop", done ? "Keep A · finish" : "Stop test · keep A");
    put(
      "source",
      (sim ? "Simulation · " : "") + label[t.mode] + (setupOpen && !idle ? " · previous run" : ""),
    );
    put(
      "progress",
      (a + b).toLocaleString() +
        " of " +
        goal.toLocaleString() +
        " responses" +
        (sim ? " · assumed odds A 32% / B " + option[t.mode] : " · " + t.enrolled + " enrolled"),
    );
    $("meter").firstElementChild.style.width = ((a + b) / goal) * 100 + "%";
    put("delta", t.lift == null ? "Waiting for both groups" : "B − A   " + delta(t.lift) + " pp");
    $("metrics").innerHTML = [
      [a, x],
      [b, y],
    ]
      .map(
        ([n, h], i) =>
          `<div style="color:var(--${i ? "blue" : "orange"})">${i ? "B · Blend" : "A · Shortlist"}<b>${n ? ((h / n) * 100).toFixed(1) + "%" : "—"}</b><span>${h} picks / ${n} responses</span></div>`,
      )
      .join("");
    plot(t.points, goal);
    put(
      "caption",
      sim
        ? "Simulated selections. The two models gave different ordered lists to " +
            t.changed +
            " of " +
            (a + b) +
            " virtual viewers."
        : idle
          ? "The chart fills as viewers make a choice. Each line shows picks divided by responses."
          : "Only the first response from each enrolled profile counts. Unanswered lists stay pending.",
    );
    put(
      "routing",
      (offline ? "Replay" : "Local default") + " · " + state.active + " / " + model[state.active],
    );
    let title = "A is live",
      reason = "Try a simulated outcome or collect local choices. A stays the default while you compare.";
    if (promoted) {
      title = sim ? "B is live in rehearsal" : "B is live locally";
      reason =
        "Eligible profiles now use the blend. Roll back to return everyone to A without losing their ratings.";
    } else if (t.phase === "restored") {
      title = "A restored";
      reason = "Ratings were preserved. Your next list uses Shortlist.";
    } else if (t.phase === "closed") {
      title = "A retained";
      reason = done
        ? "This run ended without switching models."
        : "Stopped early. This partial run cannot authorize release.";
    } else if (running) {
      if (!done) {
        title = "Collecting choices";
        reason = sim
          ? "Watch the lead change as 100 responses arrive per step. Wait for the last group before deciding."
          : "Choose a profile, open For you and join. Pick one film or pass. Switch profiles to continue.";
      } else if (ready) {
        title = sim ? "Try B in rehearsal" : "B passed the gate";
        reason = sim
          ? "The simulated lead cleared the rule. You can try B locally. Assumed choices cannot establish a real improvement."
          : "The measured lead cleared both thresholds in this practice test. Approve the local switch or keep A.";
      } else {
        title = "Keep A";
        reason = t.invalid
          ? "Some lists were invalid."
          : t.interval?.[1] < 0
            ? "B trailed A. The entire interval is below zero."
            : t.interval?.[0] <= 0
              ? "The interval includes zero. B has no clear lead."
              : "B’s lead is below the 3-point minimum.";
      }
    }
    put("decision", title);
    put("why", reason);
    put(
      "range",
      t.interval
        ? "95% interval   " + delta(t.interval[0], 2) + " to " + delta(t.interval[1], 2) + " pp"
        : "",
    );
    put(
      "guard",
      done
        ? (t.invalid || 0) + " invalid lists · pp = percentage points"
        : "The interval appears at the end of the test.",
    );
    show("release", !state.registry && !offline && running && ready);
    put("release", sim ? "Try B locally" : "Approve B locally");
    show("return", promoted && !state.deployment?.status);
    window.drawRollout({ state, offline, short, ids: ids(), arm: route(), lab });
    if (state.deployment?.status && ready) {
      put("decision", "B won the pick test");
      put(
        "why",
        "The difference cleared the trial threshold. Release Desk evaluates new likes separately after the test.",
      );
    }
  }
  function guide(idx) {
    lesson = idx;
    const pages = [
      [
        "Start with one viewer",
        "Ava’s example starts with six ratings. Give The Matrix five stars. The model reads the six latest distinct titles, so the oldest drops out of the scoring window.",
      ],
      [
        "Read the movement",
        "New means a title entered the top six. An arrow gives its change in rank. Below, a thin tick marks the previous share of each genre. The bars summarize likes, not learned weights.",
      ],
      [
        "Switch viewers",
        "Choose Milo from the profile menu. His history is independent. Use Compare A & B to see the effect of adding the transformer to the same inputs.",
      ],
      [
        "Test the decision",
        "Choose “B wins, then slips” and start the test. The lines show the fraction who picked something. The response odds are scripted. Equal odds demonstrates why an early lead can be misleading.",
      ],
      [
        "Make a reversible switch",
        "Watch B take 10%, 50% and then 100% of simulated traffic. When B trails A by eight points or more twice in a row, follow the flow back to A. Select a window to inspect the evidence.",
      ],
    ];
    show("teacher", idx < pages.length);
    if (idx >= pages.length) {
      lesson = -1;
      return;
    }
    go(idx >= 3);
    put("chapter", idx + 1 + " / 5   ·   " + pages[idx][0]);
    put("lesson", pages[idx][1]);
    put("next", idx === 4 ? "Finish" : "Next →");
  }
  $("tour").onclick = () => guide(0);
  $("next").onclick = () => guide(lesson + 1);
  $("end").onclick = () => guide(5);
  $("profile").onchange = async (e) => {
    const v = e.target.value;
    e.target.value = state.viewer;
    if (v === "new") {
      if (offline) return setup();
      $("alias").value = "";
      modal("create", "New viewer");
      $("alias").focus();
      return;
    }
    if (offline) apply(local(v), true);
    else await request(v);
    go(false);
  };
  $("create").onsubmit = async (e) => {
    e.preventDefault();
    await act("create", $("alias").value);
    go(false);
  };
  $("status").onclick = $("about").onclick = setup;
  $("retry").onclick = () => location.reload();
  $("watch").onclick = $("see").onclick = $("participate").onclick = () => go(false);
  $("tests").onclick = $("releaseLine").onclick = () => go(true);
  $("toShelf").onclick = () => go(false);
  $("restoreNow").onclick = () => act("rollback");
  $("goLab").onclick = () => {
    $("modal").close();
    go(true);
  };
  $("close").onclick = () => $("modal").close();
  $("browse").onclick = () => {
    modal("searchBox", "Find a film");
    $("query").value = "";
    search();
    $("query").focus();
  };
  $("query").oninput = search;
  $("recent").onclick = $("matches").onclick = (e) => {
    const b = e.target.closest("[data-k]");
    if (!b) return;
    if ($("modal").open) $("modal").close();
    choose(+b.dataset.k);
  };
  $("compare").onclick = compare;
  $("undo").onclick = () => act("undo");
  $("scenario").onchange = () => {
    explain();
    renderLab();
  };
  $("start").onclick = () => act("start", $("scenario").value);
  $("join").onclick = () => act("join");
  $("pass").onclick = () => act("pick", 0);
  $("release").onclick = () => act("promote");
  $("return").onclick = () => act("rollback");
  $("stop").onclick = () => act("stop");
  if (!reduce && matchMedia("(pointer:fine)").matches) {
    $("hero").onpointermove = (e) => {
      const rect = $("hero").getBoundingClientRect();
      $("art").style.transform =
        "translate(" +
        (e.clientX / rect.width - 0.5) * 14 +
        "px," +
        ((e.clientY - rect.top) / rect.height - 0.5) * 7 +
        "px)";
    };
    $("hero").onpointerleave = () => ($("art").style.transform = "");
  }
  explain();
  void boot();
})();
