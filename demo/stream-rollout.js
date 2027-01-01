// One shared drawing for server events and the verified, fictional offline trace.
(() => {
  const $ = (id) => document.getElementById(id),
    put = (id, text) => ($(id).textContent = text),
    show = (id, visible) => ($(id).hidden = !visible);
  const names = { A: "Shortlist", B: "Transformer blend" };
  const labels = {
    expand: "Expand",
    promote: "B goes live",
    monitor: "Monitor",
    warning: "Warning",
    rollback: "Rollback",
    restored: "Recovery",
  };
  const motion = !matchMedia("(prefers-reduced-motion: reduce)").matches;
  const signed = (n) => (n > 0 ? "+" : "") + n.toFixed(1) + " pp";
  let chosen = null,
    previousRun,
    windowRows = [];
  function pipes(b, versions, live, testing) {
    let svg =
      '<svg viewBox="0 0 470 173" role="img" aria-label="A gets ' +
      (100 - b) +
      " percent, B gets " +
      b +
      ' percent."><defs><pattern id="pipGrid" width="17" height="17" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r=".95" fill="#ffffff18"/></pattern></defs><rect width="470" height="173" fill="url(#pipGrid)"/>';
    const colors = ["#ffab79", "#86deda"];
    for (let i = 0; i < 2; i++) {
      const arm = "AB"[i],
        y = i ? 133 : 40,
        value = i ? b : 100 - b,
        c = colors[i];
      const path = `M65 86 C138 86 107 ${y} 190 ${y} L276 ${y}`;
      const width = value ? 2 + value * 0.088 : 1.8;
      svg += `<path d="${path}" fill="none" stroke="${c}" stroke-width="${width + 10}" opacity="${value ? 0.055 : 0}"/>
     <path d="${path}" fill="none" stroke="${c}" stroke-linecap="round" stroke-width="${width}" opacity="${value ? 0.5 : 0.14}"/>`;
      if (value && motion)
        for (let j = 0; j < Math.ceil(value / 20); j++)
          svg += `<circle fill="${c}" r="${value > 25 ? 3.6 : 2.8}"><animateMotion dur="2.6s" repeatCount="indefinite" begin="${(-j * 2.6) / Math.ceil(value / 20)}s" path="${path}"/></circle>`;
      svg += `<text x="222" y="${y - 15}" text-anchor="middle" font-size="16" fill="${value ? c : "#b9b5c5"}" font-weight="600">${value}%</text>
    <circle cx="296" cy="${y}" r="21" fill="#151522" stroke="${c}" stroke-width="${value ? 2 : 1}"/>
    <text x="296" y="${y + 6}" font-size="18" font-weight="700" text-anchor="middle" fill="${c}">${arm}</text>
    <text x="330" y="${y - 2}" font-size="15" fill="#faf9fa" font-weight="600">${i ? "Blend" : "Shortlist"} · v${versions[arm]}</text>
    <text x="330" y="${y + 17}" font-size="13" fill="${c}">${testing ? "Experiment" : live === arm ? "Champion" : value ? "Canary" : "Standby"}</text>`;
    }
    return (
      svg +
      '<circle cx="48" cy="86" r="23" fill="#322743" stroke="#ae9acc"/><path d="M37 79h14m-14 7h21m-21 7h14m1-13 6 6-6 6" fill="none" stroke="#faf6fd" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    );
  }
  function inspect() {
    const row = windowRows.find((w) => w.step === chosen) || windowRows.at(-1);
    if (!row) return;
    for (const marker of $("trend").querySelectorAll("[data-window]"))
      marker.setAttribute("opacity", Number(marker.dataset.window) === row.step ? "1" : "0");
    show("follow", row.step !== windowRows.at(-1).step);
    put("sampleLabel", "Window " + row.step + " · " + labels[row.decision]);
    $("counts").innerHTML =
      `<span class="a">A ${((100 * row.a) / row.n).toFixed(1)}%</span><span class="b">B ${((100 * row.b) / row.n).toFixed(1)}%</span>`;
    const note = {
      expand: "Both lists passed. B gets 50% next.",
      promote: "Both rollout checks cleared five points. B takes over.",
      monitor: "B stays live. The loss counter is clear.",
      warning: "First loss of at least eight points. One more in a row triggers rollback.",
      rollback: row.invalid
        ? "Invalid list. Restore A immediately."
        : row.before < 100
          ? "Canary below the five-point gate. Keep A."
          : "Second consecutive loss. Restore A immediately.",
      restored: "Every request went to A. Its hit count matches the served results.",
    }[row.decision];
    put(
      "annotation",
      row.routed.toLocaleString() + " of " + row.n.toLocaleString() + " went to B. " + note,
    );
    for (const btn of $("scrub").children)
      btn.setAttribute("aria-pressed", String(+btn.dataset.step === row.step));
  }
  function chart(rows, live) {
    windowRows = rows;
    const n = Math.max(rows.length, 2),
      w = 570;
    const x = (i) => 52 + (i * (w - 85)) / (n - 1);
    const cap = live
      ? 100
      : Math.max(60, Math.ceil(Math.max(...rows.map((f) => (100 * Math.max(f.a, f.b)) / f.n)) / 20) * 20);
    const y = (v) => 145 - (122 * v) / cap;
    let svg =
      '<svg role="img" aria-label="Hit rate for A in orange and B in turquoise. Select a window below for precise counts." viewBox="0 0 570 174">';
    for (let j = 0; j < 4; j++) {
      const value = (cap * j) / 3,
        t = y(value);
      svg += `<path d="M44 ${t}H554" stroke="#ffffff18"/><text fill="#aaa6b9" x="0" y="${t + 4}" font-size="13">${Math.round(value)}%</text>`;
    }
    rows.forEach((r, i) => {
      svg +=
        '<path data-window="' +
        r.step +
        '" stroke="#d3cdf266" stroke-dasharray="3 4" d="M' +
        x(i) +
        ' 10V146"/>';
      if (["warning", "rollback"].includes(r.decision))
        svg += `<rect x="${x(i) - 17}" width="34" y="9" height="143" rx="6" fill="#ff637c24"/>`;
      svg += `<text x="${x(i)}" y="168" text-anchor="middle" fill="#c5c3d2" font-size="13">W${r.step}</text>`;
    });
    for (const key of ["a", "b"]) {
      const col = key === "a" ? "#ffab79" : "#86deda",
        points = rows.map((r, i) => [x(i), y((100 * r[key]) / r.n)]);
      svg += `<polyline points="${points.map((p) => p.join(",")).join(" ")}" fill="none" stroke="${col}" stroke-width="3.5" stroke-linejoin="round"/>`;
      for (const [a, b] of points)
        svg += `<circle cx="${a}" cy="${b}" r="5.5" fill="#15141e" stroke-width="3" stroke="${col}"/>`;
    }
    $("trend").innerHTML = svg + "</svg>";
    $("scrub").innerHTML = rows
      .map(
        (r) =>
          `<button data-step="${r.step}" class="${r.decision}" aria-label="Window ${r.step}, ${labels[r.decision]}, B minus A ${signed(r.delta)}"><span>${labels[r.decision]}</span>${signed(r.delta)}</button>`,
      )
      .join("");
    inspect();
  }
  $("scrub").onclick = (e) => {
    const b = e.target.closest("[data-step]");
    if (b) {
      chosen = +b.dataset.step;
      inspect();
    }
  };
  $("follow").onclick = () => {
    chosen = null;
    inspect();
  };
  window.drawRollout = ({ state, offline, short, ids, arm, lab }) => {
    if (!state.registry) {
      show("pipeline", false);
      return;
    }
    const r = state.deployment || {},
      phase = r.status || "idle",
      v = state.registry.versions,
      live = r.plan === "live",
      c = state.active;
    const test = phase === "testing",
      share = test ? 50 : (r.share ?? (c === "B" ? 100 : 0));
    const last = r.windows?.at(-1);
    const liveNote =
      "New likes in this window: " +
      (r.partial?.[0] || 0) +
      " / 25. Rate an unseen film four or five stars to add a result.";
    const stage = {
      idle: [
        "A is serving",
        "Start the A/B test. A clear win lets B take a small share of traffic. The two models keep scoring the same requests.",
        0,
      ],
      testing: [
        "Testing two lists",
        live
          ? "Each pair of eligible profiles splits between A and B. All 40 must reply before release."
          : "Each group gets one list of six. Pick rate counts viewers who choose a title. Results stay provisional until all 2,000 respond.",
        0,
      ],
      held: [
        "A stays live",
        "B did not clear the minimum lift and uncertainty checks. Release Desk sent no new traffic to B.",
        0,
      ],
      canary: [
        "B gets a 10% trial",
        "B won the pick test. Now both rankers predict the next favorite. B must beat A by five percentage points twice.",
        1,
      ],
      expand: [
        "B takes half the traffic",
        "First check passed. One more lead of at least five points switches the MLflow Champion alias to B.",
        1,
      ],
      promote: [
        "B is live",
        "Two checks passed. Eligible local profiles now receive the blend. A keeps scoring in the background.",
        2,
      ],
      monitor: [
        "B is live",
        live
          ? liveNote
          : "Watch the two lines. Two consecutive losses of at least eight points trigger automatic rollback.",
        2,
      ],
      warning: [
        "First warning",
        "B trails A by " +
          Math.abs(last?.delta || 0).toFixed(1) +
          " points. Another loss of at least eight points restores A." +
          (live ? " " + liveNote : ""),
        3,
      ],
      recovering: [
        "Rolling back to A",
        last?.invalid
          ? "An invalid list stopped the rollout. Checking A."
          : last?.before < 100
            ? "The canary missed the five-point threshold. Checking A."
            : "Two losses triggered rollback. The alias is back on A. Verifying the next 1,000 requests now.",
        3,
      ],
      restored: [
        "A is back online",
        live
          ? "Two 25-like windows breached the limit. Eligible profiles switched back to Shortlist."
          : "Rollback verified. All 1,000 recovery requests went to A. Select the warning and rollback windows to see why.",
        4,
      ],
      healthy: [
        "B stays live",
        "Five windows completed. B kept its lead. Roll back manually to start another test.",
        4,
      ],
      manual: [
        "A restored manually",
        "The operator switched the default back to Shortlist. Viewer histories are unchanged.",
        4,
      ],
      stopped: ["Test stopped", "The run ended before deployment. A is still serving.", 0],
      error: [
        "Release halted",
        "Serving the verified A package locally. Check MLflow and restart the service before retrying.",
        3,
      ],
    }[phase];
    const counts = state.trial.points.at(-1);
    show("quickScore", test);
    if (test) {
      const [a, b, x, y] = counts || [0, 0, 0, 0];
      const percent = (hits, n) => (n ? ((100 * hits) / n).toFixed(1) + "%" : "—");
      put(
        "quickScore",
        "A   " +
          percent(x, a) +
          "     /     B   " +
          percent(y, b) +
          "     ·     " +
          (a + b).toLocaleString() +
          " of " +
          state.trial.goal.toLocaleString() +
          " picks or passes",
      );
    }
    if (phase !== "idle" && $("setup").previousElementSibling !== $("pipeline"))
      $("pipeline").after($("setup"));
    show("releaseLine", !["idle", "testing", "held", "stopped"].includes(phase) && !state.locked);
    put("releaseLine", "Release Desk  /  " + stage[0] + "  →");
    show("pipeline", true);
    show("flowLink", !offline);
    if (!offline)
      $("flowLink").href =
        "http://127.0.0.1:5084/#/experiments/" +
        state.registry.experiment +
        (r.run ? "/runs/" + r.run : "");
    put("scope", offline ? "REELSHIFT  /  RECORDED MLFLOW REPLAY" : "REELSHIFT  /  LOCAL MLFLOW REGISTRY");
    put(
      "context",
      phase === "idle"
        ? "Current route"
        : (live ? "Local profiles" : offline ? "Recorded simulation" : "Simulated traffic") +
            (test
              ? " · A/B split"
              : r.plan === "win"
                ? " · audience shift"
                : r.plan === "steady"
                  ? " · steady audience"
                  : ""),
    );
    put(
      "phaseName",
      r.run ? "MLflow run " + r.run.slice(0, 8) : offline ? "Offline example" : "Two versions verified",
    );
    put("headline", stage[0]);
    put("detail", stage[1]);
    show("restoreNow", c === "B");
    const key = [r.run, phase, share, v.A, v.B, c].join("-");
    if (previousRun !== r.run || phase === "testing") chosen = null;
    previousRun = r.run;
    if ($("flowArt").dataset.key !== key) {
      $("flowArt").dataset.key = key;
      $("flowArt").innerHTML = pipes(share, v, c, test);
      $("stages").innerHTML = ["A/B test", live ? "Decision" : "Canary", "Deploy", "Monitor", "Outcome"]
        .map(
          (label, i) =>
            `<span class="${i === stage[2] ? "current" : i < stage[2] ? "done" : ""}">${label}</span>`,
        )
        .join("");
    }
    $("pipeline").dataset.phase = phase;
    put(
      "champion",
      r.status && r.champion == null
        ? "Alias unconfirmed · local A"
        : "Champion → v" + (r.champion ?? v[c]) + " · " + names[c],
    );
    put(
      "topPick",
      state.locked
        ? "Choice pending"
        : state.profiles[state.viewer] +
            " sees " +
            arm +
            "  /  " +
            (ids.length ? "#1 " + short(ids[0]) : "All titles rated"),
    );
    show("quality", !!last);
    if (last) {
      put("windowCount", "Hit@6 · " + last.n.toLocaleString() + " per window");
      put(
        "qualityHelp",
        "Both models score the same " +
          (live ? "new likes" : "simulated likes") +
          ". A hit means the favorite appeared in the first six. Select a window to see the difference in percentage points.",
      );
      chart(r.windows, live);
    } else windowRows = [];
  };
})();
