// The city's life (the user, 2026-12-01: "stuff blinking, flying by; it looks
// and feels like a real city skyline of a cyberpunk city", as on the Presto;
// then "dystopia +15%", then "some very slight pixelation").
//
// Everything that moves is drawn into two small canvases at half resolution
// (240 wide), shown at 480 with hard pixel edges: one behind the near city
// (the megatowers, searchlights, beacons, drones, far traffic, the eye) and
// one in front of it (windows, the train, the hologram, smoke, hovercars).
// Two layers, not thirty: thirty CSS-animated layers cost brick1982's Pi 4
// late frames in every screen change (deploy/bench: 1.3-3.6% late against
// 0.3% without). The loop draws at 30 fps and skips every frame while a
// screen changes, asleep, or off Home, so screen changes cost it nothing.
"use strict";

const Life = (() => {
  const W = 240; // canvas pixels across; one is 2x2 screen pixels
  const BACK_TOP = 190, BACK_H = 305; // the back canvas: screen y 190-800
  const FRONT_TOP = 340, FRONT_H = 230; // the front canvas: screen y 340-800
  const FPS_MS = 50; // 20 fps: at 2x2 pixels, enough (30 doubled Chromium's idle CPU)
  const BEAM_EVERY = 2; // the searchlights sweep slowly: every other frame, 10 fps

  function rng(seed) {
    return () => {
      seed = (seed * 1664525 + 1013904223) >>> 0;
      return seed / 4294967296;
    };
  }
  const canvas = (w, h) => Object.assign(document.createElement("canvas"), { width: w, height: h });
  // A screen y as a canvas row: s, the screen y; top, the canvas's screen top.
  const row = (s, top) => Math.round((s - top) / 2);

  // ---- Painted once ----

  // The megatowers far behind the city, in the haze, and the smog over them.
  // Returns the canvas and the towers' beacon spots (canvas pixels).
  function paintFar() {
    const c = canvas(W, BACK_H), g = c.getContext("2d"), r = rng(2049);
    const tips = [];
    let x = -10;
    while (x < W) {
      const w = 17 + Math.floor(r() * 23), h = 115 + Math.floor(r() * 165);
      const top = BACK_H - h;
      g.fillStyle = "#0e0b28";
      g.fillRect(x, top, w, h);
      g.fillStyle = "#08061a";
      g.fillRect(x + Math.ceil(w * 0.6), top, w - Math.ceil(w * 0.6), h); // the shaded side
      const step = Math.max(2, Math.floor(w * (0.2 + r() * 0.2)));
      g.fillStyle = "#0e0b28";
      g.fillRect(x + step, top - 5, w - 2 * step, 5); // a stepped crown
      if (r() < 0.6) {
        const sx = x + Math.floor(w / 2), sh = 9 + Math.floor(r() * 20);
        g.fillRect(sx, top - 5 - sh, 1, sh); // a spire
        tips.push({ x: sx, y: top - 5 - sh });
      } else {
        tips.push({ x: x + step, y: top - 5 });
      }
      g.fillStyle = "rgba(157,78,221,0.35)";
      g.fillRect(x, top, 1, h); // its lit edge, facing the city's glow
      for (let fy = top + 6; fy < BACK_H - 4; fy += 4) { // floors: thin lit bands, mostly dark
        if (r() < 0.12) {
          g.fillStyle = r() < 0.6 ? "rgba(0,234,255,0.2)" : "rgba(255,42,109,0.18)";
          g.fillRect(x + 2, fy, w - 4, 1);
        }
      }
      x += w + 3 + Math.floor(r() * 15);
    }
    // Smog: a sickly band over the skyline (screen 340-600).
    const s0 = row(340, BACK_TOP), s1 = row(600, BACK_TOP);
    const smog = g.createLinearGradient(0, s0, 0, s1);
    smog.addColorStop(0, "rgba(107,95,42,0)");
    smog.addColorStop(0.35, "rgba(107,95,42,0.16)");
    smog.addColorStop(0.6, "rgba(90,74,42,0.26)");
    smog.addColorStop(1, "rgba(42,32,16,0)");
    g.fillStyle = smog;
    g.fillRect(0, s0, W, s1 - s0);
    return { far: c, tips };
  }

  // A searchlight's cone, pointing up from its foot (bottom middle).
  function cone(rgb) {
    const c = canvas(46, 280), g = c.getContext("2d");
    const grad = g.createLinearGradient(0, 280, 0, 0);
    grad.addColorStop(0, `rgba(${rgb},0.24)`);
    grad.addColorStop(0.6, `rgba(${rgb},0.06)`);
    grad.addColorStop(1, `rgba(${rgb},0)`);
    g.fillStyle = grad;
    g.beginPath();
    g.moveTo(21, 280); g.lineTo(25, 280); g.lineTo(46, 0); g.lineTo(0, 0);
    g.fill();
    return c;
  }

  // A puff of smoke, a soft blob drawn small and scaled up blocky.
  function puff() {
    const c = canvas(8, 8), g = c.getContext("2d");
    const grad = g.createRadialGradient(4, 4, 0, 4, 4, 4);
    grad.addColorStop(0, "rgba(74,66,88,0.7)");
    grad.addColorStop(1, "rgba(74,66,88,0)");
    g.fillStyle = grad;
    g.fillRect(0, 0, 8, 8);
    return c;
  }

  // ---- What moves ----

  const r = rng(1984);
  // Windows going dark and lit a dozen at a time, on the near row's faces
  // (below every roof: scene.js's NEAR), on their window grid; and some TVs.
  const winSpot = () => ({ x: 4 + Math.floor(r() * 38) * 6, y: row(622, FRONT_TOP) + Math.floor(r() * 13) * 6 });
  const WINDOWS = [13, 17, 23, 29, 31].map((pace, i) => ({
    pace, phase: r() * pace, colour: ["#ffb300", "#00eaff", "#ff9f1c"][i % 3],
    dots: Array.from({ length: 12 }, winSpot),
  }));
  const TVS = Array.from({ length: 6 }, winSpot);
  // Traffic: far lights both ways behind the near city; hovercars over the roofs.
  const lane = (y, d, w) => ({ y, d, w, east: r() < 0.5, phase: r() * d });
  const FAR_CARS = [[396, 44], [404, 58], [412, 37], [420, 66]].map(([y, d]) => lane(row(y, BACK_TOP), d, 3));
  const NEAR_CARS = [[474, 19], [488, 26], [456, 31]].map(([y, d]) => lane(row(y, FRONT_TOP), d, 9));
  const DRONES = [{ y: 330, d: 41, p: 0, c: "#ff3b3b" }, { y: 212, d: 57, p: 20, c: "#4a7bff" },
    { y: 384, d: 35, p: 7, c: "#ff3b3b" }].map((o) => ({ ...o, y: row(o.y, BACK_TOP) }));

  let beamCanvas, back, front, tips, beams, smoke, last = 0, frames = 0, running = false;

  const tri = (t) => { const f = ((t % 2) + 2) % 2; return f < 1 ? f : 2 - f; }; // 0..1..0
  const ease = (t) => (1 - Math.cos(Math.PI * tri(t))) / 2; // eased back and forth

  function car(g, x, y, w, h, east, glow) {
    x = Math.round(x);
    g.fillStyle = "#2a1f4a";
    g.fillRect(x, y, w, h);
    g.fillStyle = "#fff8e0"; // headlight ahead, tail behind
    g.fillRect(east ? x + w - 1 : x, y, 1, h);
    g.fillStyle = "#ff2a6d";
    g.fillRect(east ? x : x + w - 1, y, 1, h);
    if (glow) {
      g.fillStyle = "rgba(255,42,109,0.25)";
      g.fillRect(x, y + h, w, 1);
    }
  }

  // Searchlights from behind the city, sweeping the haze (one police red),
  // on their own canvas behind the megatowers.
  function drawBeams(t) {
    const g = beamCanvas.getContext("2d");
    g.imageSmoothingEnabled = false;
    g.clearRect(0, 0, W, BACK_H);
    const foot = row(570, BACK_TOP);
    for (const [x, img, d, p, a0, a1] of [[60, beams.white, 23, 0, -32, 18], [180, beams.red, 31, 9, 28, -22]]) {
      const a = (a0 + (a1 - a0) * ease((t + p) / d)) * Math.PI / 180;
      g.save();
      g.translate(x, foot);
      g.rotate(a);
      g.drawImage(img, -23, -280);
      g.restore();
    }
  }

  // In front of the megatowers (their canvas is painted once, never redrawn).
  function drawBack(t) {
    const g = back.getContext("2d");
    g.clearRect(0, 0, W, BACK_H);
    // Aircraft beacons: a short red blink, two groups out of step.
    tips.forEach((p, i) => {
      const on = ((t + (i % 2) * 1.3) % 2.6) < 0.47;
      if (on) {
        g.fillStyle = "rgba(255,42,42,0.35)";
        g.fillRect(p.x - 1, p.y - 2, 3, 3);
      }
      g.fillStyle = on ? "#ff3b3b" : "rgba(255,59,59,0.12)";
      g.fillRect(p.x, p.y - 1, 1, 1);
    });
    // The surveillance eye on the central megatower: a red slit, its pupil sweeping.
    const ex = 108, ey = row(392, BACK_TOP);
    g.globalAlpha = 0.55 + 0.45 * ease(t / 5);
    g.fillStyle = "#4a0000";
    g.fillRect(ex + 2, ey, 20, 4);
    g.fillRect(ex, ey + 1, 24, 2);
    g.fillStyle = "#ff2a2a";
    g.fillRect(ex + 10 + Math.round(8 * (2 * ease(t / 7) - 1)), ey + 1, 4, 2);
    g.globalAlpha = 1;
    // Police drones: a patrol, a hover, a strobe.
    for (const d of DRONES) {
      const x = 35 + Math.round(170 * tri((t + d.p) / d.d));
      const y = d.y + Math.round(3 * Math.sin(t * 1.85 + d.p));
      g.fillStyle = (t * 1.43 + d.p) % 1 < 0.8 ? d.c : "rgba(255,255,255,0.15)";
      g.fillRect(x, y, 2, 2);
    }
    for (const c of FAR_CARS) {
      const f = ((t + c.phase) % c.d) / c.d;
      car(g, c.east ? -30 + 300 * f : 270 - 300 * f, c.y, c.w, 1, c.east, false);
    }
  }

  function drawFront(t) {
    const g = front.getContext("2d");
    g.imageSmoothingEnabled = false;
    g.clearRect(0, 0, W, FRONT_H);
    for (const grp of WINDOWS) {
      const f = ((t + grp.phase) % grp.pace) / grp.pace;
      if (f >= 0.48 && f < 0.64) continue; // dark for a while
      g.fillStyle = grp.colour;
      g.globalAlpha = 0.85;
      for (const d of grp.dots) g.fillRect(d.x, d.y, 2, 3);
    }
    g.globalAlpha = [0.35, 0.8, 0.5, 0.9, 0.4][Math.floor((t / 0.18) % 5)];
    g.fillStyle = "#6fb7ff";
    for (const d of TVS) g.fillRect(d.x, d.y, 2, 3);
    g.globalAlpha = 1;
    // The elevated train: a rail over the roofs, lit carriages every 40 s,
    // out of sight behind the BRICK tower (screen x 424 on).
    const ry = row(510, FRONT_TOP);
    g.fillStyle = "#2c2858";
    g.fillRect(0, ry, 212, 1);
    const tf = ((t + 37) % 40) / 40;
    if (tf < 0.3) {
      const x = Math.round(-100 + 320 * (tf / 0.3));
      g.save();
      g.beginPath(); g.rect(0, 0, 212, FRONT_H); g.clip();
      g.fillStyle = "#1a1534";
      g.fillRect(x, ry - 4, 95, 4);
      g.fillStyle = "#ffe9a8";
      for (let wx = x + 1; wx < x + 93; wx += 4) g.fillRect(wx, ry - 3, 2, 1);
      g.restore();
    }
    // The hologram between the towers: COMPLY, then OBEY, glitching as it switches.
    const hf = t % 9;
    const word = hf < 4.5 ? "COMPLY" : "OBEY";
    const glitch = (hf > 4.2 && hf < 4.5) || hf > 8.7;
    g.globalAlpha = glitch ? (Math.floor(t * 20) % 2 ? 0.2 : 0.8) : 0.85;
    g.fillStyle = word === "COMPLY" ? "#7ff9ff" : "#ff7ab0";
    g.font = "8px Silkscreen";
    g.textBaseline = "top";
    [...word].forEach((ch, i) => g.fillText(ch, 40 + (glitch ? 1 : 0), row(358, FRONT_TOP) + i * 8));
    g.globalAlpha = 1;
    // Smoke from two stacks between the billboards.
    for (const [sx, sy, d] of [[136, row(586, FRONT_TOP), 7], [66, row(568, FRONT_TOP), 8.5]]) {
      for (let k = 0; k < 3; k++) {
        const f = ((t + k * d / 3) % d) / d;
        const size = Math.round(6 + 16 * f);
        g.globalAlpha = f < 0.2 ? f / 0.2 * 0.9 : 0.9 * (1 - (f - 0.2) / 0.8);
        g.drawImage(smoke, Math.round(sx + 5 * f - size / 2), Math.round(sy - 45 * f - size / 2), size, size);
      }
    }
    g.globalAlpha = 1;
    // Hovercars over the roofs, and a big one low across the faces every 47 s.
    for (const c of NEAR_CARS) {
      const f = ((t + c.phase) % c.d) / c.d;
      car(g, c.east ? -30 + 300 * f : 270 - 300 * f, c.y, c.w, 2, c.east, true);
    }
    const bf = ((t + 35) % 47) / 47;
    if (bf < 0.16) car(g, -30 + 300 * (bf / 0.16), row(654, FRONT_TOP), 23, 4, true, true);
  }

  function frame(now) {
    if (!running) return;
    requestAnimationFrame(frame);
    if (now - last < FPS_MS) return;
    // Hold still while screens move, asleep, or off Home (panel.js's state).
    const away = (typeof busy !== "undefined" && busy) || (typeof dark !== "undefined" && dark) ||
      (typeof current !== "undefined" && current !== "home");
    if (away) return;
    last = now;
    const t = now / 1000;
    if (frames++ % BEAM_EVERY === 0) drawBeams(t);
    drawBack(t);
    drawFront(t);
  }

  // ---- Pixelation ----

  // A canvas painted at 480 (scene.js's city), redrawn at half size with
  // nearest-neighbour sampling, then shown back at 480 (image-rendering:
  // pixelated): the same picture in 2x2 pixels.
  function pixelate(c) {
    const copy = canvas(c.width, c.height);
    copy.getContext("2d").drawImage(c, 0, 0);
    c.width = Math.round(c.width / 2);
    c.height = Math.round(c.height / 2);
    const g = c.getContext("2d");
    g.imageSmoothingEnabled = false;
    g.drawImage(copy, 0, 0, c.width, c.height);
  }

  // Grime: soot specks and rain streaks down the walls, a tile painted once.
  function grimeTile() {
    const c = canvas(160, 160), g = c.getContext("2d"), q = rng(1999);
    for (let i = 0; i < 260; i++) {
      g.fillStyle = `rgba(${q() < 0.5 ? "8,6,4" : "30,26,10"},${(0.25 + q() * 0.5).toFixed(2)})`;
      g.fillRect(Math.floor(q() * 160), Math.floor(q() * 160), 1 + Math.floor(q() * 2), 1 + Math.floor(q() * 2));
    }
    for (let i = 0; i < 18; i++) { // streaks, wrapped so the tile repeats seamlessly
      const x = Math.floor(q() * 160), y = Math.floor(q() * 160), len = 10 + Math.floor(q() * 40);
      g.fillStyle = `rgba(10,8,4,${(0.2 + q() * 0.3).toFixed(2)})`;
      g.fillRect(x, y, 1, len);
      if (y + len > 160) g.fillRect(x, 0, 1, y + len - 160);
    }
    return c;
  }

  // The city canvas, freshly painted by scene.js (at 480): grime over it,
  // then pixelated. Again each time scene.js repaints it.
  function dirty(home) {
    const city = home.querySelector(".city"), g = city.getContext("2d");
    g.save();
    g.globalAlpha = 0.5;
    g.fillStyle = g.createPattern(grimeTile(), "repeat");
    g.fillRect(0, 0, city.width, city.height);
    g.restore();
    pixelate(city);
  }

  function build(home) {
    beamCanvas = home.querySelector(".life.beams");
    back = home.querySelector(".life.back");
    front = home.querySelector(".life.front");
    let far;
    ({ far, tips } = paintFar());
    home.querySelector(".life.far").getContext("2d").drawImage(far, 0, 0);
    beams = { white: cone("207,230,255"), red: cone("255,59,59") };
    smoke = puff();
    dirty(home);
    // The hologram's pixel font has to be loaded before it's drawn.
    document.fonts.load("8px Silkscreen").catch(() => {}).then(() => {
      running = true;
      requestAnimationFrame(frame);
    });
  }

  return { build, dirty };
})();
