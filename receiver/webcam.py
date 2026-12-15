"""Servidor HTTP de captura: el Android abre la página, decodifica los QR en el
propio navegador (zxing-wasm) y sube solo el texto del frame a /payload.
Opcionalmente acepta JPEG por /frame y los decodifica con zbar (modo legado).

Chrome exige contexto seguro para getUserMedia. En HTTP plano hay que marcar
esta origen como segura una vez en el teléfono:
  chrome://flags/#unsafely-treat-insecure-origin-as-secure
  añadir:  http://<ip-de-la-mac>:<puerto>
"""
from __future__ import annotations

import os
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = """<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>vqr1 cam</title>
<style>
  :root {
    color-scheme: dark;
    --bg: #0f1115;
    --panel: #161a21;
    --line: #262d38;
    --text: #e6e9ef;
    --muted: #8b95a6;
    --accent: #3ddc97;
  }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--text);
    font: 14px/1.45 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
  header { padding: 14px 14px 10px; display: flex; justify-content: space-between;
    align-items: baseline; gap: 10px; }
  h1 { margin: 0; font-size: 13px; font-weight: 600; letter-spacing: .08em;
    text-transform: uppercase; color: var(--muted); }
  #state { color: var(--muted); font-size: 12px; }
  #warn { margin: 0 12px 10px; padding: 10px 12px; border-radius: 10px;
    background: #3a1d25; border: 1px solid #5a2a36; color: #ffb4c0; display: none; font-size: 12px; }
  #warn.show { display: block; }
  .cam { position: relative; margin: 0 12px; aspect-ratio: 1/1; overflow: hidden;
    background: #000; border: 1px solid var(--line); border-radius: 16px; }
  #overlay { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; z-index: 2; }
  video { width: 100%; height: 100%; object-fit: cover; transform: scale(1);
    transition: transform .15s ease; }
  .zoom { display: flex; gap: 8px; padding: 10px 12px; align-items: center; }
  .zoom span { color: var(--muted); font-size: 12px; }
  .zoom button { flex: 1; padding: 8px 0; border-radius: 9px; border: 1px solid var(--line);
    background: #171c24; color: #c9d2df; font: inherit; font-size: 13px; font-weight: 600; }
  .zoom button.on { background: #1f3b2f; border-color: #2f9b6d; color: #7ef0b6; }
  .panel { margin: 0 12px 12px; background: var(--panel); border: 1px solid var(--line);
    border-radius: 14px; padding: 12px; }
  .phead { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
  .phead b { font-size: 13px; word-break: break-all; }
  #fstat { color: var(--muted); font-size: 12px; font-variant-numeric: tabular-nums; }
  #outpath { color: var(--muted); font-size: 11px; word-break: break-all; margin-top: 2px; }
  .success .spath { color: var(--muted); font-size: 11px; word-break: break-all; max-width: 100%; }
  #dirPath { color: var(--text); font-size: 12px; word-break: break-all;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
  .dirpath { display: flex; gap: 8px; align-items: center; }
  #dirUp { width: 32px; height: 32px; border-radius: 9px; border: 1px solid var(--line);
    background: #1d242e; color: var(--text); flex: 0 0 auto; padding: 0; font-size: 15px; }
  #dirUp:disabled { opacity: .35; }
  .dirlist { max-height: 46vh; overflow: auto; border: 1px solid var(--line);
    border-radius: 10px; background: #10141a; }
  .diritem { display: flex; gap: 9px; align-items: center; padding: 11px 12px;
    border-bottom: 1px solid #1a2029; color: var(--text); font-size: 13px; cursor: pointer; }
  .diritem:last-child { border-bottom: 0; }
  .diritem:hover { background: #182029; }
  .diritem svg { flex: 0 0 auto; color: var(--muted); }
  .dirempty { padding: 12px; color: var(--muted); font-size: 12px; }
  #dirErr { color: #ffb4b4; font-size: 12px; min-height: 16px; }
  .dir-actions { display: flex; gap: 8px; }
  #dirCancel { padding: 10px 14px; border-radius: 10px; border: 1px solid var(--line);
    background: #171c24; color: #c9d2df; font: inherit; font-weight: 600; }
  #dirSave { flex: 1; padding: 10px; border-radius: 10px; border: 0; background: var(--accent);
    color: #06231a; font: inherit; font-weight: 700; }
  .pactions { display: flex; gap: 8px; }
  .icon-btn { flex: 0 0 auto; width: 34px; height: 34px; padding: 0; border-radius: 50%;
    background: #1d242e; color: var(--text); border: 1px solid var(--line);
    display: grid; place-items: center; }
  .icon-btn:disabled { opacity: .4; }
  .icon-btn:hover:not(:disabled) { border-color: #3a4553; }
  .grid { display: flex; flex-wrap: wrap; gap: 2px; margin-top: 10px; }
  .grid:empty { display: none; }
  .cell { width: 6px; height: 6px; border-radius: 1px; background: #252c36; }
  .cell.on { background: var(--accent); }
  .bar { display: flex; gap: 10px; padding: 0 12px 16px; }
  #start { flex: 1; padding: 14px; border-radius: 12px; border: 0; font: inherit;
    font-size: 16px; font-weight: 700; background: var(--accent); color: #06231a; }
  #start.on { background: #2a1f22; color: #ffb4b4; border: 1px solid #4a2a2f; }
  .success { position: absolute; inset: 0; z-index: 3; display: none; flex-direction: column;
    align-items: center; justify-content: center; gap: 10px; padding: 20px; text-align: center;
    background: #0b0f14cc; backdrop-filter: blur(6px); }
  .success.show { display: flex; }
  .success .check { width: 72px; height: 72px; border-radius: 50%; background: #1f7a55;
    border: 2px solid #3ddc97; display: grid; place-items: center; box-shadow: 0 0 24px #3ddc9755; }
  .success .sname { font-size: 15px; font-weight: 700; word-break: break-all; max-width: 100%; }
  .success .stime { color: var(--muted); font-size: 13px; font-variant-numeric: tabular-nums; }
  .success #sreset { margin-top: 6px; padding: 11px 22px; border-radius: 11px; border: 0;
    background: var(--accent); color: #06231a; font: inherit; font-weight: 700; }

  .modal { display: none; position: fixed; inset: 0; z-index: 20; background: #000a;
    place-items: center; padding: 20px; }
  .modal.show { display: grid; }
  .sheet { width: min(680px, 100%); max-height: 82vh; background: var(--panel);
    border: 1px solid var(--line); border-radius: 16px; padding: 16px;
    display: flex; flex-direction: column; gap: 12px; }
  .sheet-head { display: flex; align-items: center; gap: 10px; }
  .sheet-head strong { font-size: 15px; }
  .sheet-head span { color: var(--muted); font-size: 13px; font-variant-numeric: tabular-nums; }
  .sheet-head #framesClose { margin-left: auto; width: 28px; height: 28px; padding: 0;
    border-radius: 50%; background: #1d242e; color: #aab4c2; border: 1px solid var(--line);
    display: grid; place-items: center; font-size: 14px; line-height: 1; }
  .sheet-head #framesClose:hover { color: var(--text); border-color: #3a4553; }
  .frames-grid { display: grid; gap: 6px; overflow: auto; padding-right: 4px;
    grid-template-columns: repeat(auto-fill, minmax(52px, 1fr)); }
  .fbtn { padding: 6px 0; border-radius: 7px; font-size: 12px; font-weight: 600;
    background: #1f7a55; color: #c8ffe4; border: 1px solid #2f9b6d;
    pointer-events: none; }
  .fbtn.off { background: #5a2a2f; color: #ffb4b4; border-color: #8a3f47; }
</style>
</head>
<body>
<header><h1>vqr1 · cam</h1><span id="state">cámara detenida</span></header>
<div id="warn"></div>

<div class="cam">
  <video id="v" playsinline muted></video>
  <canvas id="overlay"></canvas>
  <div class="success" id="success">
    <div class="check">
      <svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="#eafff5"
           stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="M4 12.5l5.5 5.5L20 6.5"/>
      </svg>
    </div>
    <div class="sname" id="sname"></div>
    <div class="stime" id="stime"></div>
    <div class="spath" id="spath"></div>
    <button id="sreset">Reiniciar</button>
  </div>
</div>

<div class="zoom">
  <span>Zoom</span>
  <button data-z="1" class="on">1x</button>
  <button data-z="1.2">1.2x</button>
  <button data-z="1.5">1.5x</button>
  <button data-z="2">2x</button>
</div>

<div class="panel">
  <div class="phead">
    <div>
      <b id="fname">Esperando archivo…</b>
      <div id="fstat"></div>
      <div id="outpath"></div>
    </div>
    <div class="pactions">
      <button id="dirBtn" class="icon-btn" title="Carpeta destino">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor"
             stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>
        </svg>
      </button>
      <button id="resetBtn" class="icon-btn" title="Reiniciar">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor"
             stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/>
          <path d="M3 3v5h5"/>
        </svg>
      </button>
      <button id="framesBtn" class="icon-btn" title="Ver frames" disabled>
        <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
          <rect x="1" y="1" width="4" height="4" rx="1"/><rect x="6" y="1" width="4" height="4" rx="1"/>
          <rect x="11" y="1" width="4" height="4" rx="1"/><rect x="1" y="6" width="4" height="4" rx="1"/>
          <rect x="6" y="6" width="4" height="4" rx="1"/><rect x="11" y="6" width="4" height="4" rx="1"/>
          <rect x="1" y="11" width="4" height="4" rx="1"/><rect x="6" y="11" width="4" height="4" rx="1"/>
          <rect x="11" y="11" width="4" height="4" rx="1"/>
        </svg>
      </button>
    </div>
  </div>
  <div class="grid" id="grid"></div>
</div>

<div class="bar">
  <button id="start">Iniciar cámara</button>
</div>

<div class="modal" id="framesModal">
  <div class="sheet">
    <div class="sheet-head">
      <strong>Frames</strong><span id="framesSummary"></span>
      <button id="framesClose" title="Cerrar">×</button>
    </div>
    <div class="frames-grid" id="framesGrid"></div>
  </div>
</div>

<div class="modal" id="dirModal">
  <div class="sheet" style="gap: 10px">
    <div class="sheet-head">
      <strong>Carpeta destino</strong>
      <button id="dirClose" title="Cerrar" style="margin-left:auto;width:28px;height:28px;padding:0;border-radius:50%;background:#1d242e;color:#aab4c2;border:1px solid var(--line);display:grid;place-items:center;font-size:14px;line-height:1">×</button>
    </div>
    <div class="dirpath">
      <button id="dirUp" title="Subir" disabled>↑</button>
      <span id="dirPath"></span>
    </div>
    <div class="dirlist" id="dirList"></div>
    <div id="dirErr"></div>
    <div class="dir-actions">
      <button id="dirCancel">Cancelar</button>
      <button id="dirSave">Usar esta carpeta</button>
    </div>
  </div>
</div>

<script src="/zxing-reader.js"></script>
<script>
const FPS = 5, CAPTURE = 720;
const v = document.getElementById('v');
const stateEl = document.getElementById('state'), warn = document.getElementById('warn');
const grid = document.getElementById('grid');
const fname = document.getElementById('fname'), fstat = document.getElementById('fstat');
const success = document.getElementById('success');
const sname = document.getElementById('sname'), stime = document.getElementById('stime');
const startBtn = document.getElementById('start');
const framesBtn = document.getElementById('framesBtn'), framesModal = document.getElementById('framesModal');
const framesGrid = document.getElementById('framesGrid'), framesSummary = document.getElementById('framesSummary');
const outpathEl = document.getElementById('outpath'), spath = document.getElementById('spath');
const dirModal = document.getElementById('dirModal');
const dirList = document.getElementById('dirList'), dirPath = document.getElementById('dirPath');
const dirUp = document.getElementById('dirUp');
const dirErr = document.getElementById('dirErr');
let stream = null, timer = null, zoom = 1;
let lastTotal = -1, cellCount = 0, lastGot = [], lastSig = '', currentOut = '';

// wasm local servido por el receptor
if (typeof ZXingWASM !== 'undefined') {
  ZXingWASM.setZXingModuleOverrides({
    locateFile: (path) => (String(path).endsWith('.wasm') ? '/zxing_reader.wasm' : path),
  });
}

const overlay = document.getElementById('overlay');
const octx = overlay.getContext('2d');
function drawOverlay(poly, fresh) {
  const r = overlay.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const W = Math.round(r.width * dpr), H = Math.round(r.height * dpr);
  if (overlay.width !== W || overlay.height !== H) { overlay.width = W; overlay.height = H; }
  octx.setTransform(dpr, 0, 0, dpr, 0, 0);
  octx.clearRect(0, 0, r.width, r.height);
  if (!fresh || !poly || poly.length < 4) return;
  const pts = poly.map(([x, y]) => [x * r.width, y * r.height]);
  octx.lineWidth = 2.5;
  octx.strokeStyle = '#3ddc97';
  octx.shadowColor = '#3ddc97';
  octx.shadowBlur = 10;
  octx.beginPath();
  pts.forEach(([x, y], i) => (i ? octx.lineTo(x, y) : octx.moveTo(x, y)));
  octx.closePath();
  octx.stroke();
  octx.fillStyle = '#a6ffd2';
  for (const [x, y] of pts) {
    octx.beginPath();
    octx.arc(x, y, 5, 0, Math.PI * 2);
    octx.fill();
  }
  octx.shadowBlur = 0;
}

function showCode(code) {
  try {
    const P = code.position;
    const pts = [P.topLeft, P.topRight, P.bottomRight, P.bottomLeft]
      .map(p => [p.x / CAPTURE, p.y / CAPTURE]);
    drawOverlay(pts, true);
  } catch (e) { drawOverlay(null, false); }
}
window.__vqr1Show = showCode;

function setState(t) { stateEl.textContent = t; }

function noteSecure() {
  if (window.isSecureContext) return true;
  warn.classList.add('show');
  warn.textContent = 'Esta origin no es segura para Chrome. Activa chrome://flags/#unsafely-treat-insecure-origin-as-secure y añade ' + location.origin;
  return false;
}

async function start() {
  if (stream) return;
  if (!noteSecure()) return;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } }
    });
  } catch (e) {
    warn.classList.add('show');
    warn.textContent = 'No se pudo abrir la cámara: ' + e.message;
    return;
  }
  v.srcObject = stream;
  await v.play();
  startBtn.textContent = 'Detener cámara';
  startBtn.classList.add('on');
  setState('cámara activa');
  loop();
}

function stop() {
  if (timer) clearTimeout(timer);
  timer = null;
  if (stream) stream.getTracks().forEach(t => t.stop());
  stream = null;
  drawOverlay(null, false);
  startBtn.textContent = 'Iniciar cámara';
  startBtn.classList.remove('on');
  setState('cámara detenida');
}

const c = document.createElement('canvas');
c.width = CAPTURE; c.height = CAPTURE;
const ctx = c.getContext('2d', { willReadFrequently: true });

async function loop() {
  if (!stream) return;
  const t0 = performance.now();
  const vw = v.videoWidth, vh = v.videoHeight;
  if (vw && vh) {
    const side = Math.min(vw, vh) / zoom;
    const sx = (vw - side) / 2, sy = (vh - side) / 2;
    ctx.drawImage(v, sx, sy, side, side, 0, 0, CAPTURE, CAPTURE);
    let found = null;
    try {
      const img = ctx.getImageData(0, 0, CAPTURE, CAPTURE);
      const res = await ZXingWASM.readBarcodes(img, {
        formats: ['QRCode'], tryHarder: true, maxNumberOfSymbols: 1,
      });
      if (res && res.length && res[0].isValid && res[0].text) found = res[0];
    } catch (e) { /* sin lectura */ }
    if (found) {
      showCode(found);
      try {
        fetch('/payload', {
          method: 'POST', headers: { 'Content-Type': 'text/plain' }, body: found.text,
        }).catch(() => {});
      } catch (e) {}
    } else {
      drawOverlay(null, false);
    }
  }
  const wait = Math.max(0, 1000 / FPS - (performance.now() - t0));
  if (stream) timer = setTimeout(loop, wait);
}

document.querySelectorAll('.zoom button').forEach(b => {
  b.addEventListener('click', () => {
    zoom = Number(b.dataset.z);
    document.querySelectorAll('.zoom button').forEach(x => x.classList.toggle('on', x === b));
    v.style.transform = `scale(${zoom})`;
  });
});

function buildGrid(total) {
  grid.textContent = '';
  const frag = document.createDocumentFragment();
  for (let i = 0; i < total; i++) {
    const d = document.createElement('div');
    d.className = 'cell';
    d.title = `frame ${i + 1}`;
    frag.appendChild(d);
  }
  grid.appendChild(frag);
  cellCount = total;
}

function paintGrid(got) {
  const cells = grid.children;
  const set = new Set(got);
  for (let i = 0; i < cells.length; i++) cells[i].classList.toggle('on', set.has(i));
}

function buildFramesModal() {
  framesGrid.textContent = '';
  const frag = document.createDocumentFragment();
  const set = new Set(lastGot);
  for (let i = 0; i < cellCount; i++) {
    const b = document.createElement('button');
    b.className = 'fbtn' + (set.has(i) ? '' : ' off');
    b.textContent = i + 1;
    frag.appendChild(b);
  }
  framesGrid.appendChild(frag);
  framesSummary.textContent = `${lastGot.length}/${cellCount} recibidos`;
}

framesBtn.addEventListener('click', () => {
  if (!cellCount) return;
  buildFramesModal();
  framesModal.classList.add('show');
});
document.getElementById('framesClose').addEventListener('click', () => framesModal.classList.remove('show'));
framesModal.addEventListener('click', (e) => { if (e.target === framesModal) framesModal.classList.remove('show'); });

const fmtSize = (n) => {
  if (n == null) return '';
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(2)} MB`;
};

const fmtTime = (sec) => {
  if (sec == null || !isFinite(sec)) return '—';
  if (sec < 60) return `${Math.max(1, Math.round(sec))} s`;
  const m = Math.floor(sec / 60), r = Math.round(sec % 60);
  return r ? `${m} min ${r} s` : `${m} min`;
};

async function poll() {
  try {
    const r = await fetch('/status', {cache:'no-store'});
    const s = await r.json();
    if (s.out) {
      currentOut = s.out;
      outpathEl.textContent = `→ ${s.out}`;
    }

    if (s.total > 0) {
      if (s.total !== lastTotal) { buildGrid(s.total); lastTotal = s.total; }
      const sig = s.got_list.join(',');
      if (sig !== lastSig) {
        lastSig = sig;
        lastGot = s.got_list;
        paintGrid(s.got_list);
        if (framesModal.classList.contains('show')) buildFramesModal();
      }
      fname.textContent = s.name;
      fstat.textContent = `${s.got}/${s.total} frames · ${fmtSize(s.size)}`;
      framesBtn.disabled = false;
    } else {
      if (cellCount) { grid.textContent = ''; cellCount = 0; lastTotal = -1; lastGot = []; lastSig = ''; }
      fname.textContent = s.done ? 'Esperando otro archivo…' : 'Esperando archivo…';
      fstat.textContent = '';
      framesBtn.disabled = true;
      if (framesModal.classList.contains('show')) framesModal.classList.remove('show');
    }

    if (s.done) {
      success.classList.add('show');
      sname.textContent = s.done.name;
      stime.textContent = `en ${fmtTime(s.done.elapsed)} · ${fmtSize(s.done.size)}`;
      spath.textContent = s.done.dest ? `→ ${s.done.dest}` : '';
      if (stream) stop();  // al completar se apaga la cámara
    } else {
      success.classList.remove('show');
    }
  } catch (e) {
    fstat.textContent = 'sin conexión con la computadora';
  }
  setTimeout(poll, 400);
}
poll();

startBtn.onclick = () => (stream ? stop() : start());
const doReset = async () => {
  try { await fetch('/reset', { method: 'POST' }); } catch (e) {}
  success.classList.remove('show');
  if (!stream) start();  // reiniciar vuelve a encender la cámara
};
document.getElementById('resetBtn').onclick = doReset;
document.getElementById('sreset').onclick = doReset;

// Carpeta destino
const FOLDER_SVG = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>';
let browsePath = '';

async function loadBrowse(path) {
  dirErr.textContent = '';
  try {
    const url = '/browse' + (path ? '?path=' + encodeURIComponent(path) : '');
    const r = await fetch(url, {cache:'no-store'});
    const res = await r.json();
    if (!r.ok || res.error) { dirErr.textContent = res.error || 'No se pudo abrir la carpeta.'; return; }
    browsePath = res.path;
    dirPath.textContent = browsePath;
    dirUp.disabled = !res.parent;
    dirUp.dataset.parent = res.parent || '';
    dirList.textContent = '';
    if (!res.dirs.length) {
      const d = document.createElement('div');
      d.className = 'dirempty';
      d.textContent = 'Sin subcarpetas';
      dirList.appendChild(d);
    }
    for (const name of res.dirs) {
      const row = document.createElement('div');
      row.className = 'diritem';
      row.innerHTML = FOLDER_SVG;
      const span = document.createElement('span');
      span.textContent = name;
      row.appendChild(span);
      row.addEventListener('click', () => {
        loadBrowse(browsePath.replace(/\/+$/, '') + '/' + name);
      });
      dirList.appendChild(row);
    }
  } catch (e) {
    dirErr.textContent = 'Sin conexión con la computadora.';
  }
}

const openDir = () => {
  dirModal.classList.add('show');
  loadBrowse(currentOut || '');
};
const closeDir = () => dirModal.classList.remove('show');
document.getElementById('dirBtn').onclick = openDir;
document.getElementById('dirClose').onclick = closeDir;
document.getElementById('dirCancel').onclick = closeDir;
dirModal.addEventListener('click', (e) => { if (e.target === dirModal) closeDir(); });
dirUp.onclick = () => { if (dirUp.dataset.parent) loadBrowse(dirUp.dataset.parent); };
document.getElementById('dirSave').onclick = async () => {
  dirErr.textContent = '';
  try {
    const r = await fetch('/outdir', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path: browsePath }),
    });
    const res = await r.json();
    if (!res.ok) { dirErr.textContent = res.error || 'No se pudo cambiar la carpeta.'; return; }
    currentOut = res.out || browsePath;
    outpathEl.textContent = `→ ${currentOut}`;
    closeDir();
  } catch (e) {
    dirErr.textContent = 'Sin conexión con la computadora.';
  }
};
</script>
</body>
</html>
"""


class Slot:
    """Último elemento recibido (frame JPEG o payload ya decodificado)."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._item: tuple[str, object] | None = None
        self._seq = 0

    def put(self, kind: str, data: object) -> None:
        with self._cond:
            self._item = (kind, data)
            self._seq += 1
            self._cond.notify_all()

    def clear(self) -> None:
        with self._cond:
            self._item = None
            self._seq += 1
            self._cond.notify_all()

    def get(self, last_seq: int, timeout: float = 1.0):
        with self._cond:
            self._cond.wait_for(lambda: self._seq != last_seq, timeout=timeout)
            return self._seq, self._item


def lan_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    finally:
        s.close()


def make_server(port: int, slot: Slot, status_fn, reset_fn, set_out_fn) -> ThreadingHTTPServer:
    import json
    from urllib.parse import parse_qs, urlparse

    page = PAGE.encode("utf-8")
    here = os.path.dirname(os.path.abspath(__file__))

    def _read(name: str) -> bytes:
        with open(os.path.join(here, name), "rb") as f:
            return f.read()

    zxing_js = _read("zxing-reader.js")
    zxing_wasm = _read("zxing_reader.wasm")

    class QuietServer(ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, request, client_address):
            # El navegador corta conexiones al refrescar: no es un error real.
            pass

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self._send(200, page, "text/html; charset=utf-8")
            elif self.path == "/zxing-reader.js":
                self._send(200, zxing_js, "application/javascript; charset=utf-8")
            elif self.path == "/zxing_reader.wasm":
                self._send(200, zxing_wasm, "application/wasm")
            elif self.path == "/status":
                body = json.dumps(status_fn()).encode("utf-8")
                self._send(200, body, "application/json")
            elif self.path.startswith("/browse"):
                qs = parse_qs(urlparse(self.path).query)
                raw = (qs.get("path") or [""])[0]
                base = os.path.abspath(os.path.expanduser(raw)) if raw else (
                    status_fn().get("out") or os.getcwd()
                )
                if not os.path.isdir(base):
                    base = os.path.dirname(base) or "/"
                try:
                    dirs = sorted(
                        (d for d in os.listdir(base)
                         if os.path.isdir(os.path.join(base, d)) and not d.startswith(".")),
                        key=str.lower,
                    )
                    parent = os.path.dirname(base) if base != "/" else None
                    payload = json.dumps({"path": base, "parent": parent, "dirs": dirs}).encode("utf-8")
                    self._send(200, payload, "application/json")
                except OSError as exc:
                    err = json.dumps({"error": str(exc)}).encode("utf-8")
                    self._send(400, err, "application/json")
            elif self.path == "/health":
                self._send(200, b"ok", "text/plain")
            else:
                self._send(404, b"no", "text/plain")

        def _body(self, limit: int) -> bytes | None:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if length <= 0 or length > limit:
                return None
            return self.rfile.read(length)

        def do_POST(self):
            if self.path == "/reset":
                try:
                    reset_fn()
                except Exception:
                    pass
                self._send(204, b"", "text/plain")
                return
            if self.path == "/outdir":
                body = self._body(4096)
                if body is None:
                    self._send(413, b"invalid body", "text/plain")
                    return
                try:
                    data = json.loads(body.decode("utf-8"))
                    path = str(data.get("path", ""))
                except Exception:
                    self._send(400, b'{"ok":false,"error":"JSON invalido"}', "application/json")
                    return
                err = set_out_fn(path)
                out = status_fn().get("out", "")
                res = json.dumps({"ok": err == "", "error": err, "out": out}).encode("utf-8")
                self._send(200 if err == "" else 400, res, "application/json")
                return
            if self.path == "/payload":
                body = self._body(8192)
                if body is None:
                    self._send(413, b"invalid payload", "text/plain")
                    return
                text = body.decode("ascii", "ignore").strip()
                if text:
                    slot.put("payload", text)
                self._send(204, b"", "text/plain")
                return
            if self.path != "/frame":
                self._send(404, b"no", "text/plain")
                return
            body = self._body(8_000_000)
            if body is None:
                self._send(413, b"invalid frame", "text/plain")
                return
            slot.put("frame", body)
            self._send(204, b"", "text/plain")

    return QuietServer(("0.0.0.0", port), Handler)
