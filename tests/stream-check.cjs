// Exercise the portable lesson without the local FastAPI server.
const { JSDOM } = require("jsdom"),
  fs = require("node:fs"),
  assert = require("node:assert/strict");
const read = (file) => fs.readFileSync("demo/stream" + file, "utf8");
const dom = new JSDOM(read(".html"), { runScripts: "outside-only", url: "file:///demo/stream.html" });
const w = dom.window,
  $ = (id) => w.document.getElementById(id),
  click = (id) => $(id).click();
let advance,
  fetches = 0;
w.fetch = () => {
  fetches++;
  throw Error("no network");
};
w.matchMedia = () => ({ matches: true });
w.scrollTo = () => {};
w.HTMLDialogElement.prototype.showModal = function () {
  this.open = true;
};
w.HTMLDialogElement.prototype.close = function () {
  this.open = false;
};
w.setInterval = (cb) => {
  advance = cb;
  return 1;
};
for (const file of ["-demo.js", "-art.js", "-rollout-data.js", "-rollout.js", ".js"]) w.eval(read(file));
assert.equal($("status").textContent, "Offline replay");
for (const v of ["1", "2", "3"]) {
  $("profile").value = v;
  $("profile").dispatchEvent(new w.Event("change"));
  assert.equal($("name").textContent, w.STREAM_TOUR.profiles[v]);
  for (let i = 1; i <= 5; i++) {
    $("stars").children[i - 1].click();
    assert.equal($("stars").querySelectorAll(".on").length, i);
    const snap = w.STREAM_TOUR.cases[v][i];
    assert.deepEqual(
      [...$("shelf").children].map((el) => +el.dataset.k),
      Array.from(snap.lists.A),
    );
    click("probe");
    for (let j = 0; j < 6; j++) {
      $("target").value = j;
      $("target").onchange();
      assert.equal($("sensitivity").children.length, 6);
      const rank = snap.probes.A[j][5];
      assert.equal(
        $("sensitivity").querySelector("strong").textContent,
        rank === j + 1 ? "Same" : "#" + rank,
      );
    }
    click("close");
  }
  click("undo");
  assert.equal($("stars").querySelectorAll(".on").length, 0);
}
click("tour");
for (let i = 0; i < 5; i++) click("next");
assert.ok($("teacher").hidden);
for (const mode of ["win", "steady", "tie", "loss"]) {
  $("scenario").value = mode;
  $("scenario").onchange();
  click("start");
  for (let step = 0; step < 20; step++) {
    assert.ok($("release").hidden);
    advance();
  }
  assert.equal($("chart").querySelectorAll("polyline").length, 2);
  assert.ok($("release").hidden);
  if (mode === "win" || mode === "steady") {
    assert.equal($("pipeline").dataset.phase, "canary");
    advance();
    advance();
    assert.match($("served").textContent, /Transformer/);
    assert.match($("champion").textContent, /v2/);
    advance();
    advance();
    if (mode === "win") {
      assert.match($("headline").textContent, /warning/);
      advance();
      assert.match($("served").textContent, /Shortlist/);
      advance();
      assert.match($("headline").textContent, /back online/);
      assert.equal($("scrub").children.length, 6);
      $("scrub").children[4].click();
      assert.match($("annotation").textContent, /consecutive/);
      click("follow");
      assert.match($("annotation").textContent, /Every request/);
    } else {
      advance();
      assert.equal($("pipeline").dataset.phase, "healthy");
      click("restoreNow");
      assert.match($("served").textContent, /Shortlist/);
    }
  } else assert.equal($("pipeline").dataset.phase, "held");
}
assert.equal(fetches, 0);
w.close();
console.log(
  "PASS Reelshift · 15 ratings, 90 explanations, guided tour, four verified rollout traces, no network",
);
