/* vqr1 sender UI: file picker, speed control, estimate and in-place QR loop. */
(() => {
  "use strict";

  const app = document.getElementById("app");
  const drop = document.getElementById("drop");
  const input = document.getElementById("file");
  const fileInfo = document.getElementById("fileInfo");
  const fileName = document.getElementById("fileName");
  const fileMeta = document.getElementById("fileMeta");
  const clearBtn = document.getElementById("clear");
  const fpsRange = document.getElementById("fps");
  const fpsLabel = document.getElementById("fpsLabel");
  const density = document.getElementById("density");
  const framesBtn = document.getElementById("framesBtn");
  const framesModal = document.getElementById("framesModal");
  const framesGrid = document.getElementById("framesGrid");
  const framesSummary = document.getElementById("framesSummary");
  const startBtn = document.getElementById("start");
  const fullscreenBtn = document.getElementById("fullscreen");
  const live = document.getElementById("live");
  const canvas = document.getElementById("qr");
  const hudName = document.getElementById("hudName");
  const hudFrame = document.getElementById("hudFrame");

  const state = {
    bytes: null,
    fileName: "",
    meta: null,
    chunk: Number(document.getElementById("density").value),
    excluded: new Set(),
    fps: Number(fpsRange.value),
    index: 0,
    paused: false,
    timer: null,
    running: false,
    cache: new Map(),
  };

  const hex = (bytes) => Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  const humanBytes = (n) => {
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / 1024 / 1024).toFixed(2)} MB`;
  };
  const humanTime = (s) => {
    if (!isFinite(s)) return "—";
    if (s < 60) return `${Math.max(1, Math.round(s))} s`;
    const m = Math.floor(s / 60);
    const rest = Math.round(s % 60);
    return rest ? `${m} min ${rest} s` : `${m} min`;
  };

  function updateEstimate() {
    const s = state.fps;
    fpsLabel.textContent = `${s} fps`;
    if (state.meta && state.meta.total > 0) renderFileMeta();
  }

  function renderFileMeta() {
    const full = hex(state.meta.sha256);
    const secs = humanTime(activeCount() / state.fps);
    fileMeta.textContent = `${humanBytes(state.meta.totalSize)} · ${state.meta.total} frames · ≈ ${secs} · sha256 ${full.slice(0, 12)}…`;
    fileMeta.title = full;
  }

  async function loadFile(file) {
    stop();
    const buf = new Uint8Array(await file.arrayBuffer());
    state.bytes = buf;
    state.fileName = file.name;
    state.meta = VQR1.metaFor(buf, file.name, state.chunk);
    state.cache.clear();
    fileName.textContent = file.name;
    renderFileMeta();
    state.excluded.clear();
    drop.classList.add("hasfile");
    startBtn.disabled = state.meta.total === 0;
    updateFramesBtn();
  }

  function clearFile() {
    stop();
    state.bytes = null;
    state.meta = null;
    state.cache.clear();
    input.value = "";
    drop.classList.remove("hasfile");
    startBtn.disabled = true;
    state.excluded.clear();
    updateFramesBtn();
    updateEstimate();
  }

  function qrFor(index) {
    const cached = state.cache.get(index);
    if (cached) return cached;
    const payload = VQR1.chunkAt(state.bytes, index, state.meta.chunkSize);
    const qr = qrcode(0, "L");
    qr.addData(VQR1.frameBase64(state.meta, index, payload));
    qr.make();
    const count = qr.getModuleCount();
    const border = 4;
    const side = count + border * 2;
    const img = new ImageData(side, side);
    img.data.fill(0xff);
    for (let y = 0; y < count; y++) {
      for (let x = 0; x < count; x++) {
        if (!qr.isDark(y, x)) continue;
        const px = (y + border) * side + (x + border);
        img.data[px * 4 + 0] = 0;
        img.data[px * 4 + 1] = 0;
        img.data[px * 4 + 2] = 0;
      }
    }
    const rec = { img, modules: side };
    if (state.cache.size > 24) state.cache.delete(state.cache.keys().next().value);
    state.cache.set(index, rec);
    return rec;
  }

  function activeCount() {
    return state.meta ? state.meta.total - state.excluded.size : 0;
  }

  function firstActive() {
    for (let i = 0; i < state.meta.total; i++) if (!state.excluded.has(i)) return i;
    return null;
  }

  // Siguiente frame activo después de `from`, dando la vuelta.
  function nextActive(from) {
    const total = state.meta.total;
    for (let step = 1; step <= total; step++) {
      const i = (from + step) % total;
      if (!state.excluded.has(i)) return i;
    }
    return null;
  }

  function updateFramesBtn() {
    if (!state.meta) {
      framesBtn.title = "Frames";
      framesBtn.disabled = true;
      startBtn.disabled = true;
      return;
    }
    const total = state.meta.total;
    const on = activeCount();
    framesBtn.title = `Frames: ${on}/${total} activos`;
    framesBtn.disabled = false;
    if (!state.running) startBtn.disabled = total === 0 || on === 0;
    if (total > 0) renderFileMeta();
  }

  function buildFramesGrid() {
    framesGrid.textContent = "";
    const frag = document.createDocumentFragment();
    for (let i = 0; i < state.meta.total; i++) {
      const b = document.createElement("button");
      b.className = "fbtn" + (state.excluded.has(i) ? " off" : "");
      b.textContent = i + 1;
      b.dataset.index = i;
      b.addEventListener("click", () => {
        if (state.excluded.has(i)) state.excluded.delete(i);
        else state.excluded.add(i);
        b.classList.toggle("off", state.excluded.has(i));
        framesSummary.textContent = `${state.meta.total - state.excluded.size}/${state.meta.total} activos`;
        updateFramesBtn();
        applyOrder();
      });
      frag.appendChild(b);
    }
    framesGrid.appendChild(frag);
    framesSummary.textContent = `${state.meta.total - state.excluded.size}/${state.meta.total} activos`;
  }

  function openFrames() {
    if (!state.meta) return;
    buildFramesGrid();
    framesModal.classList.add("show");
  }

  // Aplica la selección al envío en curso: si el frame actual se apagó, salta
  // al siguiente activo; si se vuelve a activar algo, se reanuda. Nunca detiene.
  function applyOrder() {
    if (!state.running || !state.meta) return;
    if (activeCount() === 0) return;
    if (state.excluded.has(state.index)) state.index = nextActive(state.index);
    draw();
  }

  function hudTime() {
    const active = activeCount();
    return humanTime(active / state.fps);
  }

  function draw() {
    if (activeCount() === 0) return;
    const idx = state.index;
    const rec = qrFor(idx);
    canvas.width = rec.modules;
    canvas.height = rec.modules;
    canvas.getContext("2d").putImageData(rec.img, 0, 0);
    hudName.textContent = state.meta.name;
    hudFrame.textContent = `${humanBytes(state.meta.totalSize)} · ≈ ${hudTime()} · frame ${idx + 1}/${state.meta.total}`;
  }

  function tick() {
    if (!state.running) return;
    if (!state.paused && activeCount() > 0) {
      const nxt = nextActive(state.index);
      if (nxt !== null) state.index = nxt;
      draw();
    }
    state.timer = setTimeout(tick, 1000 / state.fps);
  }

  function start() {
    if (!state.meta || state.meta.total === 0) return;
    const first = firstActive();
    if (first === null) return;
    state.index = first;
    state.paused = false;
    state.running = true;
    app.classList.add("running");
    document.body.classList.add("running");
    startBtn.textContent = "Detener";
    draw();
    state.timer = setTimeout(tick, 1000 / state.fps);
  }

  function stop() {
    state.running = false;
    clearTimeout(state.timer);
    state.timer = null;
    app.classList.remove("running");
    document.body.classList.remove("running");
    startBtn.textContent = "Empezar a enviar";
    if (typeof exitFullscreen === "function") exitFullscreen();
  }

  drop.addEventListener("click", () => input.click());
  input.addEventListener("change", () => input.files[0] && loadFile(input.files[0]));
  ["dragenter", "dragover"].forEach((ev) =>
    drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("hot"); }));
  ["dragleave", "drop"].forEach((ev) =>
    drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("hot"); }));
  drop.addEventListener("drop", (e) => {
    const f = e.dataTransfer?.files?.[0];
    if (f) loadFile(f);
  });

  fpsRange.addEventListener("input", () => {
    state.fps = Number(fpsRange.value);
    updateEstimate();
    if (state.running) draw();
  });

  density.addEventListener("change", () => {
    stop();
    state.chunk = Number(density.value);
    if (!state.bytes) return;
    state.meta = VQR1.metaFor(state.bytes, state.fileName, state.chunk);
    state.cache.clear();
    state.excluded.clear();
    renderFileMeta();
    startBtn.disabled = state.meta.total === 0;
    updateFramesBtn();
    updateEstimate();
  });

  framesBtn.addEventListener("click", openFrames);
  document.getElementById("framesAll").addEventListener("click", () => {
    state.excluded.clear();
    buildFramesGrid();
    updateFramesBtn();
    applyOrder();
  });
  document.getElementById("framesNone").addEventListener("click", () => {
    for (let i = 0; i < state.meta.total; i++) state.excluded.add(i);
    buildFramesGrid();
    updateFramesBtn();
    applyOrder();
  });
  document.getElementById("framesClose").addEventListener("click", () => {
    framesModal.classList.remove("show");
  });
  framesModal.addEventListener("click", (e) => {
    if (e.target === framesModal) framesModal.classList.remove("show");
  });

  startBtn.addEventListener("click", () => (state.running ? stop() : start()));
  clearBtn.addEventListener("click", (e) => { e.stopPropagation(); clearFile(); });

  function isFullscreen() {
    return document.fullscreenElement === live || live.classList.contains("fs");
  }
  function enterFullscreen() {
    live.classList.add("fs");
    if (!document.fullscreenElement) live.requestFullscreen?.().catch(() => {});
  }
  function exitFullscreen() {
    live.classList.remove("fs");
    if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {});
  }

  fullscreenBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    if (!state.running) start();
    if (isFullscreen()) exitFullscreen();
    else enterFullscreen();
  });

  document.addEventListener("fullscreenchange", () => {
    if (document.fullscreenElement === live) live.classList.add("fs");
    else if (!document.fullscreenElement) live.classList.remove("fs");
  });

  addEventListener("keydown", (e) => {
    if (e.code === "Escape" && state.running) stop();
    if (e.code === "Space" && state.running) {
      e.preventDefault();
      state.paused = !state.paused;
    }
    if (e.key === "f" && state.running) {
      if (isFullscreen()) exitFullscreen();
      else enterFullscreen();
    }
  });
  updateFramesBtn();
  updateEstimate();
})();
