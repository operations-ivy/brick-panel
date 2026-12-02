// The city's life (the user, 2026-12-01: "stuff blinking, flying by; it looks
// and feels like a real city skyline of a cyberpunk city", as on the Presto).
// Built once at load, like scene.js: the far megatowers are painted once into
// a canvas, and everything that moves is a static layer animated by CSS
// transform and opacity on the compositor. Lights that blink together share
// one layer (a group's opacity), so the compositor has few layers to move.
"use strict";

const Life = (() => {
  const W = 480;
  const FAR_TOP = 190; // where the far canvas starts on screen (it runs to the bottom)
  const FAR_H = 800 - FAR_TOP;

  function rng(seed) {
    return () => {
      seed = (seed * 1664525 + 1013904223) >>> 0;
      return seed / 4294967296;
    };
  }

  // The megatowers far behind the city, in the haze: tall, dim, a few lit
  // floors, stepped crowns and spires. Returns the spires' tips (screen
  // coordinates) for the aircraft beacons.
  function paintFar(canvas) {
    const g = canvas.getContext("2d", { alpha: true });
    const r = rng(2049);
    const tips = [];
    g.clearRect(0, 0, W, FAR_H);
    let x = -20;
    while (x < W) {
      const w = 34 + Math.floor(r() * 46);
      const h = 230 + Math.floor(r() * 330);
      const top = FAR_H - h;
      const body = g.createLinearGradient(x, 0, x + w, 0);
      body.addColorStop(0, "#120f30");
      body.addColorStop(0.5, "#0c0a24");
      body.addColorStop(1, "#08061a");
      g.fillStyle = body;
      g.fillRect(x, top, w, h);
      // A stepped crown, then sometimes a spire.
      const step = Math.floor(w * (0.2 + r() * 0.2));
      g.fillRect(x + step, top - 10, w - 2 * step, 10);
      if (r() < 0.6) {
        const sx = x + Math.floor(w / 2), sh = 18 + Math.floor(r() * 40);
        g.fillRect(sx - 1, top - 10 - sh, 2, sh);
        tips.push({ x: sx, y: FAR_TOP + top - 10 - sh });
      } else {
        tips.push({ x: x + step + 1, y: FAR_TOP + top - 10 }); // on the crown's corner instead
      }
      // Its lit edge, facing the city's glow.
      g.fillStyle = "rgba(157,78,221,0.22)";
      g.fillRect(x, top, 1, h);
      // Floors: thin lit bands, mostly dark.
      for (let fy = top + 12; fy < FAR_H - 8; fy += 7) {
        if (r() < 0.12) {
          g.fillStyle = r() < 0.6 ? "rgba(0,234,255,0.16)" : "rgba(255,42,109,0.14)";
          g.fillRect(x + 3, fy, w - 6, 2);
        }
      }
      x += w + 6 + Math.floor(r() * 30);
    }
    // Smog: a sickly band over the skyline (screen 340-600), painted in, not a layer.
    const smog = g.createLinearGradient(0, 340 - FAR_TOP, 0, 600 - FAR_TOP);
    smog.addColorStop(0, "rgba(107,95,42,0)");
    smog.addColorStop(0.35, "rgba(107,95,42,0.16)");
    smog.addColorStop(0.6, "rgba(90,74,42,0.26)");
    smog.addColorStop(1, "rgba(42,32,16,0)");
    g.fillStyle = smog;
    g.fillRect(0, 340 - FAR_TOP, W, 260);
    return tips;
  }

  // Lights in groups: each group is one layer, its own blink, only as big as
  // the lights in it (a screen-sized layer per group cost the Pi 4 late
  // frames: 2.2% against main's 0.3%). dots: [{x, y}], screen coordinates.
  function group(cls, dots, extra = "") {
    const pad = 6;
    const x0 = Math.min(...dots.map((d) => d.x)) - pad, y0 = Math.min(...dots.map((d) => d.y)) - pad;
    const x1 = Math.max(...dots.map((d) => d.x)) + pad + 6, y1 = Math.max(...dots.map((d) => d.y)) + pad + 7;
    return `<div class="lg ${cls}" style="left:${x0}px;top:${y0}px;width:${x1 - x0}px;height:${y1 - y0}px;${extra}">` +
      dots.map((d) => `<i style="left:${d.x - x0}px;top:${d.y - y0}px"></i>`).join("") + "</div>";
  }

  // Aircraft warning lights on the spires and antennas: red, two groups
  // blinking out of step.
  function beacons(el, tips) {
    const a = tips.filter((_, i) => i % 2 === 0), b = tips.filter((_, i) => i % 2 === 1);
    el.innerHTML = group("beacon", a) + group("beacon late", b);
  }

  // Windows that go dark and light again, a handful at a time, across the
  // whole city; and a few with a television's blue flicker.
  function windowGroups(el) {
    const r = rng(1983);
    // On the near row's faces (below every roof: scene.js's NEAR), on their window grid.
    const spot = () => ({ x: 8 + Math.floor(r() * 38) * 12, y: 622 + Math.floor(r() * 13) * 13 });
    let html = "";
    const paces = [13, 17, 23, 29, 31];
    paces.forEach((pace, i) => {
      const dots = Array.from({ length: 12 }, spot);
      html += group(`win w${i % 3}`, dots, `--d:${pace}s;--del:-${(r() * pace).toFixed(1)}s`);
    });
    html += group("win tv", Array.from({ length: 6 }, spot), "--d:.9s;--del:0s");
    el.innerHTML = html;
  }

  // Traffic: lanes at three depths. Far: tiny lights, slow, both ways, behind
  // the near city; mid: hovercars over the rooftops; near: one big one now
  // and then. Each car: a dark body, white headlight ahead, red tail behind.
  const LANES = [
    { depth: "far", y: [396, 404, 412, 420], d: [44, 58, 37, 66], w: 7 },
    { depth: "mid", y: [474, 488, 456], d: [19, 26, 31], w: 18 },
  ];
  function traffic(far, near) {
    const r = rng(1984);
    const car = (lane, i) => {
      const left = r() < 0.5;
      const d = lane.d[i];
      return `<div class="car ${lane.depth} ${left ? "west" : "east"}" style="top:${lane.y[i]}px;--w:${lane.w}px;` +
        `--d:${d}s;--del:-${(r() * d).toFixed(1)}s"><i></i></div>`;
    };
    far.innerHTML = LANES[0].y.map((_, i) => car(LANES[0], i)).join("");
    near.innerHTML = LANES[1].y.map((_, i) => car(LANES[1], i)).join("") +
      `<div class="car big east" style="top:654px;--w:46px"><i></i></div>`;
  }

  // Grime: soot specks and rain streaks down the walls, a tile painted once
  // and laid over the city's own canvas (not a layer of its own).
  function grimeTile() {
    const c = document.createElement("canvas");
    c.width = 160; c.height = 160;
    const g = c.getContext("2d"), r = rng(1999);
    for (let i = 0; i < 260; i++) {
      g.fillStyle = `rgba(${r() < 0.5 ? "8,6,4" : "30,26,10"},${(0.25 + r() * 0.5).toFixed(2)})`;
      g.fillRect(Math.floor(r() * 160), Math.floor(r() * 160), 1 + Math.floor(r() * 2), 1 + Math.floor(r() * 2));
    }
    for (let i = 0; i < 18; i++) { // streaks
      const x = Math.floor(r() * 160), y = Math.floor(r() * 160), len = 10 + Math.floor(r() * 40);
      g.fillStyle = `rgba(10,8,4,${(0.2 + r() * 0.3).toFixed(2)})`;
      g.fillRect(x, y, 1, len);
      if (y + len > 160) g.fillRect(x, 0, 1, y + len - 160); // wrapped, so the tile repeats seamlessly
    }
    return c;
  }

  // Lay the grime over the city canvas. Again after scene.js repaints it.
  function dirty(home) {
    const city = home.querySelector(".city"), g = city.getContext("2d");
    g.save();
    g.globalAlpha = 0.5;
    g.fillStyle = g.createPattern(grimeTile(), "repeat");
    g.fillRect(0, 0, city.width, city.height);
    g.restore();
  }

  function build(home) {
    const tips = paintFar(home.querySelector(".far-city"));
    beacons(home.querySelector(".beacons"), tips);
    windowGroups(home.querySelector(".lit-windows"));
    traffic(home.querySelector(".traffic.far"), home.querySelector(".traffic.near"));
    dirty(home);
  }

  return { build, dirty };
})();
