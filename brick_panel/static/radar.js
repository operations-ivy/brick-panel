// RADAR (the right arm): the planes overhead, on a round phosphor scope with a
// turning sweep (the user, 2026-12-04: something fun for the freed arm). The
// server asks adsb.lol only while this screen asks it (radar.py): every
// ASK_MS while RADAR is open, nothing otherwise. Blips glide to their new
// places (a transform transition) and point along their tracks; the nearest
// few carry their callsigns. Emergencies are red and pulse, the military amber.

const Radar = (() => {
  const SCOPE = 420, R = SCOPE / 2 - 14; // the scope's size, the outer ring's radius
  const ASK_MS = 5000, LABELLED = 5, LISTED = 4;
  const COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
  let view = null, asking = false;

  function build(el, back) {
    const shell = appShell(el, "radar", back);
    if (!el.dataset.scope) {
      // Each ring's distance sits on it, just right of the north line.
      const rings = [1, 2, 3].map((i) => `<circle cx="${SCOPE / 2}" cy="${SCOPE / 2}" r="${(R * i / 3).toFixed(1)}"/>
        <text class="rl" x="${SCOPE / 2 + 5}" y="${(SCOPE / 2 - R * i / 3 + 12).toFixed(1)}"></text>`).join("");
      const points = [["N", SCOPE / 2, 9], ["E", SCOPE - 7, SCOPE / 2 + 4], ["S", SCOPE / 2, SCOPE - 2], ["W", 7, SCOPE / 2 + 4]]
        .map(([t, x, y]) => `<text x="${x}" y="${y}">${t}</text>`).join("");
      shell.body.innerHTML = `<div class="rd-scope">
          <svg class="rd-grid" viewBox="0 0 ${SCOPE} ${SCOPE}" width="${SCOPE}" height="${SCOPE}">${rings}
            <path d="M${SCOPE / 2} 14V${SCOPE - 14}M14 ${SCOPE / 2}H${SCOPE - 14}"/>${points}</svg>
          <div class="rd-sweep"></div><div class="rd-blips"></div><i class="rd-home"></i></div>
        <div class="rd-list"></div><div class="foot rd-foot"></div>`;
      el.dataset.scope = "1";
    }
    return shell;
  }

  const compass = (deg) => COMPASS[Math.round(((deg % 360) + 360) % 360 / 45) % 8];
  const altText = (p) => p.alt === "GROUND" ? "GND" : p.alt == null ? "--" :
    p.alt >= 18000 ? `FL${Math.round(p.alt / 100)}` : `${p.alt.toLocaleString("en-US")} FT`;
  const tone = (p) => p.emergency ? "emergency" : p.military ? "military" : "";

  // Where a plane sits: its bearing and distance from the house, on the scope.
  function place(p, radius) {
    const a = (p.dir * Math.PI) / 180, d = Math.min(p.dst / radius, 1) * R;
    return [SCOPE / 2 + d * Math.sin(a), SCOPE / 2 - d * Math.cos(a)];
  }

  function paintBlips(el, v) {
    const box = el.querySelector(".rd-blips"), seen = new Set();
    v.planes.forEach((p, i) => {
      seen.add(p.id);
      let b = box.querySelector(`[data-id="${CSS.escape(p.id)}"]`);
      if (!b) {
        b = document.createElement("div");
        b.dataset.id = p.id;
        b.innerHTML = `<i class="arrow"></i><span class="tag"></span>`;
        box.appendChild(b);
      }
      const [x, y] = place(p, v.radius_nm);
      // Labels go to the left of a plane on the scope's east side, so they stay on it.
      b.className = `rd-blip ${tone(p)} ${i < LABELLED || p.emergency ? "named" : ""} ${x > SCOPE * 0.62 ? "west" : ""}`;
      b.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
      b.querySelector(".arrow").style.transform = `rotate(${Math.round(p.track ?? p.dir)}deg)`;
      setText(b.querySelector(".tag"), `${p.call} ${altText(p)}`);
    });
    for (const b of [...box.children]) if (!seen.has(b.dataset.id)) b.remove();
  }

  function render(el, back) {
    const shell = build(el, back);
    const v = view;
    if (!v) {
      setText(shell.kicker, "ADS-B // ADSB.LOL");
      badge(shell.badge, "TUNING", "dim");
      return;
    }
    if (!v.available) {
      setText(shell.kicker, "ADS-B // OFF");
      badge(shell.badge, "NO POINT", "dim");
      paint(el.querySelector(".rd-list"), `<div class="soon">No radar: the panel's settings have no point (radar.point or weather.point).</div>`);
      return;
    }
    const alarm = v.planes.find((p) => p.emergency);
    setText(shell.kicker, `ADS-B // ADSB.LOL // ${v.radius_nm} NM`);
    if (alarm) badge(shell.badge, `${alarm.call} ${alarm.emergency}`, "red");
    else badge(shell.badge, v.planes.length ? `${v.planes.length} IN RANGE` : v.error ? "NO SIGNAL" : "CLEAR SKY",
      v.planes.length ? "ok" : "dim");
    el.querySelectorAll(".rd-grid .rl").forEach((t, i) => setText(t, `${Math.round(v.radius_nm * (i + 1) / 3)} NM`));
    paintBlips(el, v);
    const rows = v.planes.slice(0, LISTED).map((p) => `<div class="rd-row ${tone(p)}">
        <b>${esc(p.call)}</b><span class="t">${esc(p.type || "----")}</span><span>${esc(altText(p))}</span>
        <span>${p.kt == null ? "--" : p.kt + " KT"}</span><span class="d">${p.dst} NM ${compass(p.dir)}</span></div>`).join("");
    paint(el.querySelector(".rd-list"), rows || `<div class="soon">${v.error ? "THE ADS-B FEED ISN'T ANSWERING" : "NOTHING IN RANGE"}</div>`);
    const foot = [v.age != null ? `UPDATED ${ago(v.age)}` : "", v.error].filter(Boolean).join(" // ");
    setText(el.querySelector(".rd-foot"), foot);
  }

  async function ask() {
    if (asking) return;
    asking = true;
    try {
      const r = await fetch("/api/radar", { cache: "no-store" });
      if (r.ok) view = await r.json();
    } catch (e) { /* the next ask tries again; the scope keeps its blips */ }
    asking = false;
    if (screens.radar) render(screens.radar, backOf("radar"));
  }

  // Asked only while RADAR is open (and once as it opens).
  setInterval(() => {
    const asleep = typeof dark !== "undefined" && dark;
    if (current === "radar" && !asleep && !document.hidden) ask();
  }, ASK_MS);

  return { render, opened: ask };
})();
