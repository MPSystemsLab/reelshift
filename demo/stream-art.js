// Original landscapes from layered paths. Static SVG unless the viewer moves a pointer.
window.landscape = (key, wide = false) => {
  const inks = [
    ["#241d45", "#9b435b", "#ff975f", "#ffebaf", "#43203b", "#100f21"],
    ["#0a1b36", "#166879", "#6ecfc2", "#f7db9a", "#164359", "#081428"],
    ["#251744", "#71448b", "#ef9a9d", "#ffe6ba", "#563777", "#190f2a"],
    ["#0a1941", "#30579a", "#89b9ff", "#ecede5", "#283d71", "#10172b"],
    ["#280f21", "#922441", "#ff6464", "#ffbf78", "#59132d", "#150b1e"],
    ["#19202a", "#615646", "#f2ba73", "#fff2c1", "#604036", "#1a111c"],
    ["#061932", "#244b4d", "#93bf88", "#ffedaf", "#203e37", "#091719"],
  ];
  const u = (wide ? "scene" : "print") + key;
  let seed = key * 347 + 7;
  const roll = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const [sky, mid, horizon, sun, far, near] =
    inks[wide && key === 2571 ? 0 : key === 296 ? 4 : (key * 11 + Math.floor(key / 6)) % inks.length];
  const w = wide ? 1440 : 300,
    h = 400,
    x = wide ? 1050 : 100 + roll() * 100,
    y = wide ? 166 : 106 + roll() * 70;
  const kind = wide ? 0 : key === 296 ? 4 : (key + Math.floor(key / 7)) % 5,
    r = wide ? 103 : kind === 3 ? 100 : 34 + roll() * 54;
  let html = `<svg aria-hidden="true" viewBox="0 0 ${w} ${h}" preserveAspectRatio="xMidYMid slice" xmlns="http://www.w3.org/2000/svg">
 <defs>
 <linearGradient id="${u}s" x2="0" y2="1"><stop stop-color="${sky}"/><stop offset=".34" stop-color="${mid}"/><stop offset=".65" stop-color="${horizon}"/><stop offset="1" stop-color="${near}"/></linearGradient>
 <linearGradient id="${u}d" x2="0" y2="1"><stop stop-color="${sun}"/><stop offset="1" stop-color="${horizon}"/></linearGradient>
 <radialGradient id="${u}g"><stop stop-color="${sun}" stop-opacity=".6"/><stop offset="1" stop-color="${horizon}" stop-opacity="0"/></radialGradient>
 <linearGradient id="${u}b" x2="0" y2="1"><stop offset=".4" stop-color="${near}" stop-opacity="0"/><stop offset="1" stop-color="${near}"/></linearGradient>
 </defs>
 <path fill="url(#${u}s)" d="M0 0H${w}V400H0Z"/>`;
  for (let i = 0; i < (wide ? 185 : 47); i++)
    html += `<circle cx="${~~(roll() * w)}" cy="${~~(roll() * 186)}" r="${(roll() * 1.1 + 0.24).toFixed(1)}" fill="white" opacity="${(0.25 + roll() * 0.65).toFixed(2)}"/>`;
  html += `<circle cx="${x}" cy="${y}" r="${r * 3}" fill="url(#${u}g)"/><circle cx="${x}" cy="${y}" r="${r}" fill="url(#${u}d)"/>`;
  if (wide || kind === 3) {
    for (const n of [1.12, 1.41, 1.9])
      html += `<circle cx="${x}" cy="${y}" r="${r * n}" stroke="${sun}" stroke-opacity=".32" fill="none" stroke-width=".8"/>`;
    if (wide)
      html += `<circle cx="1165" cy="77" r="7" fill="${sun}"/><circle cx="880" cy="70" r="3" fill="${sun}"/>`;
  }
  if (kind === 2) html += `<circle cx="${x - 12}" cy="${y - 10}" r="${r * 0.92}" fill="${sky}"/>`;
  for (let i = 0; i < (wide ? 37 : 9); i++) {
    let a = ~~(roll() * w),
      b = ~~(roll() * 135) + 95;
    html += `<path d="M${a} ${b}l${~~(80 * roll() + 30)} -2 -55 4z" fill="${sun}" opacity=".24"/>`;
  }
  function ridge(layer, base, color, opacity) {
    let d = "M0 400",
      noise = 0;
    for (let i = 0; i <= w + 6; i += 4) {
      noise = noise * 0.91 + (roll() - 0.5) * 9;
      const n = wide ? Math.min(1, Math.abs(i - x) / 380) : 0.76;
      let yy =
        base +
        noise +
        Math.sin(i / 72 + layer * 3) * 14 +
        Math.sin(i / 27 + layer) * 6 -
        n * (wide ? 88 : 62);
      d += " L" + i + " " + ~~yy;
    }
    return `<path fill="${color}" opacity="${opacity}" d="${d}V400Z"/>`;
  }
  html += ridge(1, 235, far, 0.42) + ridge(2, 260, far, 0.76);
  if (kind === 1 || kind === 4) {
    for (let i = 0; i < w; i += 13) {
      const t = 126 + ~~(roll() * 125);
      html += `<path d="M${i} 320V${t}h12V320" fill="${near}" opacity=".87"/>`;
      for (let j = t + 4; j < 273; j += 9)
        if (roll() > 0.52) html += `<path d="M${i + 3} ${j}h4" stroke="${sun}" stroke-width="2"/>`;
    }
  } else {
    html += ridge(3, 288, far, 1);
  }
  if (kind !== 1) {
    html += `<path d="M0 276H${w}V400H0Z" fill="url(#${u}s)" opacity=".8"/>`;
    for (let i = 0; i < 59; i++)
      html += `<path d="M${~~(x + roll() * 120 - 78)} ${276 + ~~(roll() * 80)}h${~~(roll() * 58)}" stroke="${sun}" opacity=".52"/>`;
  }
  if (wide) {
    html += `<path fill="${near}" d="M0 400V250L350 158 420 172 450 201 587 223 608 258 690 285 737 287 806 319 923 354 919 400ZM1115 400l18-53 50-11 15-12 91-33 58-84 40-36 53-21V400Z"/>
 <g fill="${near}"><path d="M857 344l16-16 19-6 13-8 17 9 60 1 15 5 25 2-20 8-11 10-14 5-28 46H790z"/>
 <path d="m937 324 5-34 6-15 6 15 4 34zM928 324l5-15 3 15z"/><circle cx="948" cy="270" r="5"/><path d="M947 279q-23 2-31 13l-19 2q16 5 26 0l24-4z"/></g>
 <g fill="none" stroke="${near}" stroke-width="1.8"><path d="M1132 166q9-4 15 1 4-7 12-9m-49-13q6-2 10 2 3-6 10-7m59 14q7-2 12 2 4-6 11-8"/></g>`;
  } else html += ridge(4, 339, near, 1);
  html += `<path fill="url(#${u}b)" d="M0 0H${w}V400H0Z"/></svg>`;
  return html;
};
