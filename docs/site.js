/* ccsm site. One clock (GSAP's ticker) and one driver: how far you have read is how much of an
   account's 5-hour window you have spent. The fields draw that spend as cells; at 100% the page
   redeems onto the next account and the field drains. */
(() => {
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const html = document.documentElement;
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const G = typeof gsap !== "undefined" ? gsap : null;
  if (G && typeof ScrollTrigger !== "undefined") G.registerPlugin(ScrollTrigger);
  const css = (v) => getComputedStyle(html).getPropertyValue(v).trim();
  const colors = {};
  const readColors = () => Object.assign(colors, { ink: css("--ink"), ground: css("--ground"), acc: css("--acc"), muted: css("--muted") });
  readColors();

  /* smooth scroll on the one clock */
  if (G && !reduce && typeof Lenis !== "undefined") {
    const lenis = new Lenis({ anchors: { offset: -72 }, lerp: 0.12 });
    lenis.on("scroll", () => window.ScrollTrigger && ScrollTrigger.update());
    G.ticker.add((t) => lenis.raf(t * 1000));
    G.ticker.lagSmoothing(0);
  }

  /* ---------------- the driver ---------------- */
  const ACCOUNTS = ["work", "personal", "side"];
  const state = { acc: 0, used: 0.03, shown: 0.03 };
  const pct = (v) => Math.round(v * 100) + "%";
  function read() {
    const max = html.scrollHeight - innerHeight;
    const p = max > 0 ? Math.min(1, Math.max(0, scrollY / max)) : 0;
    const total = 0.03 + p * 2.94;                 // three windows over the page
    const acc = Math.min(2, Math.floor(total));
    return { acc, used: total - acc };
  }
  const el = { bar: $("[data-meter] .bar i"), pct: $$("[data-pct], [data-big]"), names: $$("[data-acc-name], [data-acc-name2]"),
    reset: $$("[data-reset]"), accts: $$("[data-acct]").map((a) => ({ a, i: $(".row .b i", a), v: $("[data-v]", a), rs: $("[data-rs]", a) })),
    spent: $("[data-spent]") };
  let painted = "";
  function paint() {
    const { acc, used, shown } = state;
    const key = acc + ":" + Math.round(shown * 1000);
    if (key === painted) return;
    painted = key;
    if (el.bar) el.bar.style.setProperty("--used", shown.toFixed(4));
    el.pct.forEach((n) => { n.textContent = pct(shown); });
    el.names.forEach((n) => { n.textContent = ACCOUNTS[acc]; });
    const left = Math.max(0, 299 - Math.floor(shown * 299));
    const reset = "↻ " + Math.floor(left / 60) + ":" + String(left % 60).padStart(2, "0");
    el.reset.forEach((n) => { n.textContent = reset; });
    el.accts.forEach(({ a, i: bar, v, rs }, i) => {
      const u = i < acc ? 1 : i === acc ? shown : 0;
      a.classList.toggle("live", i === acc);
      bar.style.setProperty("--u", u.toFixed(4));
      v.textContent = pct(u);
      rs.textContent = i < acc ? "↻ 4:59" : i === acc ? reset : "↻ reset";
    });
    const spent = el.spent;
    if (spent) spent.textContent = acc === 0 ? pct(used) + " of one window"
      : acc + (acc === 1 ? " window" : " windows") + " and " + pct(used) + " of the next";
  }
  function redeem(to) {
    html.dataset.acc = ACCOUNTS[to];
    readColors();
    const tag = $("[data-redeem]");
    if (!tag || reduce || !G) return;
    tag.textContent = "redeemed → " + ACCOUNTS[to];
    G.killTweensOf(tag);
    G.fromTo(tag, { opacity: 0, y: -6 }, { opacity: 1, y: 0, duration: 0.4, ease: "steps(4)" });
    G.to(tag, { opacity: 0, duration: 0.4, ease: "steps(4)", delay: 1.6 });
    G.fromTo("[data-acc-name]", { yPercent: 100 }, { yPercent: 0, duration: 0.5, ease: "expo.out" });
  }
  function update() {
    const r = read();
    if (r.acc !== state.acc) {
      const up = r.acc > state.acc;
      state.acc = r.acc; state.used = r.used;
      redeem(r.acc);
      if (G && !reduce) {               // a fresh window: the spend drains away, cell by cell
        G.fromTo(state, { shown: up ? 1 : 0 }, { shown: () => state.used, duration: 0.9, ease: "expo.out", overwrite: true, onUpdate: paint });
        return;
      }
    }
    state.used = r.used;
    if (!G || reduce || !G.isTweening(state)) state.shown = r.used;
    paint();
    if (reduce) fields.forEach((f) => f.draw(0));
  }

  /* ---------------- the fields ---------------- */
  const BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5].map((v) => (v + 0.5) / 16);
  const bayer = (x, y) => BAYER[(y & 3) * 4 + (x & 3)];
  const hash = (x, y, k) => (((x * 73856093) ^ (y * 19349663) ^ (k * 83492791)) >>> 0) % 1000 / 1000;
  const RAMP = ".:-=+*#";
  const fields = [];
  const pointer = { x: -1e4, y: -1e4 };
  addEventListener("pointermove", (e) => { pointer.x = e.clientX; pointer.y = e.clientY; }, { passive: true });

  function makeField(canvas) {
    const kind = canvas.dataset.field;
    const ctx = canvas.getContext("2d");
    const f = { canvas, visible: true, cs: 12, cols: 0, rows: 0, w: 0, h: 0, mask: null, boot: kind === "hero" && G && !reduce ? 0 : 1 };
    f.resize = () => {
      const dpr = Math.min(2, devicePixelRatio || 1);
      f.w = canvas.clientWidth; f.h = canvas.clientHeight;
      f.cs = f.w < 700 ? 14 : 12;
      canvas.width = Math.round(f.w * dpr); canvas.height = Math.round(f.h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      f.cols = Math.ceil(f.w / f.cs); f.rows = Math.ceil(f.h / f.cs);
      if (kind === "foot") f.mask = wordmask(f.cols, f.rows);
    };
    // the footer's field is the word itself, rasterised to cells
    function wordmask(cols, rows) {
      const c = document.createElement("canvas"); c.width = cols; c.height = rows;
      const x = c.getContext("2d");
      x.fillStyle = "#000"; x.textBaseline = "alphabetic";
      let size = rows * 1.3;
      x.font = `600 ${size}px Switzer, system-ui, sans-serif`;
      const wide = x.measureText("ccsm").width;
      if (wide > cols * 0.98) { size *= (cols * 0.98) / wide; x.font = `600 ${size}px Switzer, system-ui, sans-serif`; }
      x.fillText("ccsm", Math.max(0, (cols - x.measureText("ccsm").width) / 2), rows * 0.86);
      const d = x.getImageData(0, 0, cols, rows).data;
      const m = new Float32Array(cols * rows);
      for (let i = 0; i < m.length; i++) m[i] = d[i * 4 + 3] / 255;
      return m;
    }
    f.draw = (t) => {
      const { cs, cols, rows } = f;
      const ink = kind === "foot" ? colors.ground : colors.ink;
      const acc = colors.acc, muted = kind === "foot" ? "#8b8b84" : colors.muted;
      ctx.clearRect(0, 0, f.w, f.h);
      ctx.font = `500 ${Math.round(cs * 0.78)}px Martian, monospace`;
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      const r = pointer.x > -1e3 ? canvas.getBoundingClientRect() : { left: 1e5, top: 1e5 };
      const px = (pointer.x - r.left) / cs, py = (pointer.y - r.top) / cs;
      const level = kind === "hero" ? state.shown * f.boot : 1;
      const tick = Math.floor(t * 2);
      const height = (x) => kind === "lost" ? rows * 0.92 :
        rows * (0.3 + 0.55 * level) + (x / cols - 0.5) * rows * 0.5 + Math.sin(x * 0.11 + t * 0.35) * 1.7 + Math.sin(x * 0.037 - t * 0.22) * 3.4 + Math.sin(x * 0.29 + t * 0.8) * 0.6;
      const filled = (x, y) => {
        if (x < 0 || x >= cols || y < 0 || y >= rows) return false;
        if (f.mask) return f.mask[y * cols + x] > 0.5;
        return H[x] - (rows - 1 - y) >= 1;
      };
      const H = [];
      if (!f.mask) for (let x = -1; x <= cols; x++) H[x] = height(x);
      for (let y = 0; y < rows; y++) {
        for (let x = 0; x < cols; x++) {
          let d;                                   // how deep into the spend this cell is, in cells
          if (f.mask) {
            const v = f.mask[y * cols + x];
            d = v > 0.5 ? 2 : v > 0.04 ? v * 2 - 1 : (filled(x - 1, y) || filled(x + 1, y) || filled(x, y - 1) || filled(x, y + 1)) ? -0.6 : -9;
            if (d > 1 && Math.sin(x * 0.4 + y * 0.7 + t * 0.9) > 0.985) d = 0.4;   // a few cells breathe
          } else d = H[x] - (rows - 1 - y);
          const cx = x * cs, cy = y * cs;
          if (d >= 1) {
            ctx.fillStyle = d < 5 && hash(x, y, tick) < 0.012 ? acc : ink;
            ctx.fillRect(cx, cy, cs, cs);
          } else if (d > 0) {
            if (d > bayer(x, y)) { ctx.fillStyle = ink; ctx.fillRect(cx, cy, cs, cs); }
          } else if (d > -1.5) {                   // the edge: how many spent cells touch this one
            let n = 0;
            for (let j = -1; j <= 1; j++) for (let i = -1; i <= 1; i++) if ((i || j) && filled(x + i, y + j)) n++;
            if (n) { ctx.fillStyle = muted; ctx.fillText(String(n), cx + cs / 2, cy + cs / 2 + 0.5); }
          } else if (d > -4.5) {                   // above it, the spend thins out into characters
            const dens = (d + 4.5) / 3;
            if (dens > bayer(x + 1, y) + 0.25) { ctx.fillStyle = muted; ctx.fillText(RAMP[Math.min(RAMP.length - 1, Math.floor(dens * 3))], cx + cs / 2, cy + cs / 2 + 0.5); }
          } else if (!f.mask && hash(x, y, Math.floor(t * 0.6)) < 0.0035) {
            ctx.fillStyle = muted; ctx.fillText("·", cx + cs / 2, cy + cs / 2);
          }
          const dx = x + 0.5 - px, dy = y + 0.5 - py, dist = Math.sqrt(dx * dx + dy * dy);
          if (dist < 4.5) {                        // the pointer lights the cells it is over
            ctx.globalAlpha = Math.ceil((1 - dist / 4.5) * 4) / 4 * 0.9;
            ctx.fillStyle = acc; ctx.fillRect(cx, cy, cs, cs);
            ctx.globalAlpha = 1;
          }
        }
      }
    };
    f.resize();
    if ("IntersectionObserver" in window) new IntersectionObserver(([e]) => { f.visible = e.isIntersecting; }).observe(canvas);
    return f;
  }
  $$("canvas[data-field]").forEach((c) => fields.push(makeField(c)));
  addEventListener("resize", () => fields.forEach((f) => { f.resize(); f.draw(G ? G.ticker.time : 0); }));
  if (document.fonts) document.fonts.ready.then(() => fields.forEach((f) => { f.resize(); f.draw(G ? G.ticker.time : 0); }));

  if (G && window.ScrollTrigger) ScrollTrigger.create({ start: 0, end: "max", onUpdate: update, onRefresh: update });
  else addEventListener("scroll", update, { passive: true });
  update();

  if (G && !reduce) {
    let last = 0, live = false;
    const go = () => { live = true; G.to(fields.filter((f) => f.boot === 0), { boot: 1, duration: 1.4, ease: "expo.out" }); };
    if (document.readyState === "complete") go();
    else addEventListener("load", () => setTimeout(go, 250), { once: true });
    G.ticker.add((t) => {
      if (!live) return;                         // let the page paint first
      if (t - last < (innerWidth < 700 ? 1 / 20 : 1 / 30)) return;   // 30 frames a second is plenty; 20 on a phone
      last = t;
      fields.forEach((f) => { if (f.visible) f.draw(t); });
    });
  } else fields.forEach((f) => f.draw(0));

  /* hero intro */
  if (G && !reduce) {
    G.from("[data-intro] .line-mask > span", { yPercent: 108, duration: 1, ease: "expo.out", stagger: 0.08 });
    G.from("[data-intro-fade]", { opacity: 0, y: 14, duration: 0.8, ease: "expo.out", stagger: 0.05, delay: 0.25 });
  }

  /* handoff: the compactor drops its words when the transcript comes into view */
  const demo = $("[data-demo]");
  if (demo) {
    const drops = $$(".drop", demo), keeps = $$(".keep", demo);
    const run = () => {
      drops.forEach((el, i) => setTimeout(() => el.classList.add("gone"), reduce ? 0 : 120 + i * 16));
      keeps.forEach((el, i) => setTimeout(() => el.classList.add("lit"), reduce ? 0 : 120 + drops.length * 16 + i * 10));
      if (!reduce) setTimeout(() => keeps.forEach((el) => el.classList.remove("lit")), 1400 + drops.length * 16 + keeps.length * 10);
    };
    if (G && window.ScrollTrigger && !reduce) {
      $$("[data-count]", demo).forEach((el) => { el.dataset.final = el.textContent; el.textContent = el.closest("small").textContent.split("→")[0].trim(); });
      ScrollTrigger.create({ trigger: demo, start: "top 70%", once: true, onEnter: () => {
        run();
        $$("[data-count]", demo).forEach((el) => {
          const o = { v: +el.textContent };
          G.to(o, { v: +el.dataset.final, duration: 1.2, ease: "steps(12)", delay: 0.2, onUpdate: () => { el.textContent = Math.round(o.v); } });
        });
      } });
    } else run();
  }

  /* copy buttons */
  $$(".copy").forEach((b) => b.addEventListener("click", async () => {
    const text = b.previousElementSibling.textContent.trim();
    try { await navigator.clipboard.writeText(text); b.textContent = "copied"; }
    catch { b.textContent = "select it"; }
    setTimeout(() => { b.textContent = "copy"; }, 1600);
  }));

  /* the pet: one of ccsm's CC0 sprites, idling on the same clock */
  const pet = $("[data-pet]");
  if (pet) {
    const canvas = $("canvas", pet), ctx = canvas.getContext("2d");
    let sheet = null, names = [], cur = null, frame = 0, last = 0;
    const nice = (k) => k.replace("wizzard", "wizard").replace(/_[mf]$/, "").replace(/_/g, " ");
    const draw = () => {
      if (!cur) return;
      const s = sheet.sprites[cur], rows = s.frames[frame % s.frames.length];
      ctx.clearRect(0, 0, 64, 64);
      const k = Math.max(1, Math.floor(60 / Math.max(s.w, s.h)));
      const ox = Math.floor((64 - s.w * k) / 2), oy = Math.floor(64 - s.h * k - 2);
      rows.forEach((row, y) => [...row].forEach((ch, x) => {
        if (ch === " ") return;
        ctx.fillStyle = s.palette[sheet.digits.indexOf(ch)];
        ctx.fillRect(ox + x * k, oy + y * k, k, k);
      }));
    };
    const hatch = () => {
      const pool = names.filter((n) => n !== cur);
      cur = pool[Math.floor(Math.random() * pool.length)];
      const n = nice(cur);
      $("[data-pet-name]", pet).textContent = "This visit hatched " + (/^[aeiou]/.test(n) ? "an " : "a ") + n + ".";
      canvas.setAttribute("aria-label", "A pixel " + n + ", idling");
      frame = 0; draw();
    };
    fetch("pets.json").then((r) => r.json()).then((d) => {
      sheet = d; names = Object.keys(d.sprites); hatch();
      if (G && !reduce) G.ticker.add((t) => { if (t - last > 0.16) { last = t; frame++; draw(); } });
    }).catch(() => { pet.hidden = true; });
    $("[data-pet-next]", pet).addEventListener("click", hatch);
  }

  /* page transitions: cells fill the screen in dither order, then clear on the next page */
  const curtain = $("canvas.curtain");
  if (curtain && G && !reduce) {
    const ctx = curtain.getContext("2d");
    const BIG = 24;
    const cover = (p) => {
      const w = curtain.width = innerWidth, h = curtain.height = innerHeight;
      ctx.clearRect(0, 0, w, h);
      ctx.fillStyle = colors.ink;
      for (let y = 0; y * BIG < h; y++) for (let x = 0; x * BIG < w; x++) {
        const order = (bayer(x, y) + hash(x, y, 7) * 0.35) / 1.35;
        if (order < p) ctx.fillRect(x * BIG, y * BIG, BIG, BIG);
      }
    };
    const o = { p: 0 };
    if (sessionStorage.getItem("ccsm-curtain")) {
      sessionStorage.removeItem("ccsm-curtain");
      o.p = 1; cover(1);
      G.to(o, { p: 0, duration: 0.6, ease: "power2.out", delay: 0.05, onUpdate: () => cover(o.p) });
    }
    document.addEventListener("click", (e) => {
      const a = e.target.closest("a[href]");
      if (!a || e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0 || a.target) return;
      const url = new URL(a.href, location.href);
      if (url.origin !== location.origin || (url.pathname === location.pathname && url.hash)) return;
      e.preventDefault();
      sessionStorage.setItem("ccsm-curtain", "1");
      G.to(o, { p: 1, duration: 0.42, ease: "power2.in", onUpdate: () => cover(o.p), onComplete: () => { location.href = url.href; } });
    });
    addEventListener("pageshow", (e) => { if (e.persisted) { o.p = 0; cover(0); } });
  }
})();
