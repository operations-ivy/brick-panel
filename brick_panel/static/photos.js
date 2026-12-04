// PHOTOS (the bottom arm): the Presto's photos, whole and in their own shape,
// in a neon tube that takes each one's size, with an amber date plate under it
// and the glyph rain behind (the user, 2026-12-04). presto-photos makes the
// copies (fitted inside 440x600); the panel's server lists them (photos.py).
// A new photo is loaded and decoded before it shows, then cross-fades in:
// opacity only, like every animation here.

const Photos = (() => {
  const STAGE_H = 690; // .ph-stage's height: the tube, the gap and the plate fit in it
  const AROUND = 28 + 22 + 40; // the tubes' width round the photo, the gap, the plate
  let list = [], at = 0, shownId = null, which = 0, changed = 0, seconds = 30, loading = false;

  function build(el, back) {
    if (el.dataset.built) return;
    el.classList.add(`back-${back}`);
    el.innerHTML = `<div class="rain far"></div><div class="rain near"></div>
      <div class="ph-stage"><div class="ph-unit"></div><div class="ph-unit"></div></div>
      <div class="ph-empty"></div><div class="ph-count"></div>
      <div class="ph-tap prev" data-act="photo-prev"></div><div class="ph-tap next" data-act="photo-next"></div>`;
    el.dataset.built = "1";
  }

  // The rain's glyph tiles are Home's, painted once by scene.js (after the font).
  function borrowRain(el) {
    for (const depth of ["near", "far"]) {
      const mine = el.querySelector(`.rain.${depth}`);
      const home = document.querySelector(`.screen[data-screen="home"] .rain.${depth}`);
      if (!mine.style.backgroundImage && home && home.style.backgroundImage) {
        mine.style.backgroundImage = home.style.backgroundImage;
      }
    }
  }

  function unitHtml(p) {
    const fit = Math.min(1, (STAGE_H - AROUND) / p.h); // a tall panorama gives a little
    const w = Math.round(p.w * fit), h = Math.round(p.h * fit);
    const plate = p.date ? `<div class="ph-plate"><span class="k">${esc(p.dated)}</span><b>${esc(p.date)}</b></div>` : "";
    return `<div class="ph-tube"><img alt="" width="${w}" height="${h}" src="${esc(p.src)}"></div>${plate}`;
  }

  // Load and decode it off-screen first, so the fade never shows half a photo.
  function show(i) {
    if (!list.length || loading) return;
    at = ((i % list.length) + list.length) % list.length;
    const p = list[at];
    changed = Date.now();
    if (p.id === shownId) return;
    const img = new Image();
    img.src = p.src;
    loading = true;
    img.decode().catch(() => {}).then(() => {
      loading = false;
      const el = screens.photos, units = el.querySelectorAll(".ph-unit");
      which = 1 - which;
      units[which].innerHTML = unitHtml(p);
      units[which].classList.add("on");
      units[1 - which].classList.remove("on");
      shownId = p.id;
      setText(el.querySelector(".ph-count"), list.length > 1 ? `${at + 1} / ${list.length}` : "");
    });
  }

  function render(el, st, back) {
    build(el, back);
    borrowRain(el);
    const view = st.photos || { available: false, photos: [] };
    seconds = Math.max(5, view.seconds || 30);
    const before = shownId;
    list = view.photos;
    const empty = el.querySelector(".ph-empty");
    if (!list.length) {
      setText(empty, view.available ? "NO PHOTOS YET // UPLOAD AT PRESTO.BRICK.NOZDORMU.CLOUD" : "PRESTO-PHOTOS OFFLINE");
      el.querySelectorAll(".ph-unit").forEach((u) => u.classList.remove("on"));
      shownId = null;
      return;
    }
    setText(empty, "");
    const still = list.findIndex((p) => p.id === before);
    if (still >= 0) at = still; // the same photo stays put when the list changes round it
    else show(at);
  }

  // The next photo every `seconds` while PHOTOS is open and the panel awake
  // (the time only counts there: opening PHOTOS shows a photo its full time).
  setInterval(() => {
    const asleep = typeof dark !== "undefined" && dark;
    if (current !== "photos" || asleep || document.hidden) changed = Date.now();
    else if (Date.now() - changed >= seconds * 1000) show(at + 1);
  }, 1000);

  return { render, step: (n) => show(at + n) };
})();

Object.assign(ACTIONS, {
  "photo-next": () => Photos.step(1),
  "photo-prev": () => Photos.step(-1),
});
