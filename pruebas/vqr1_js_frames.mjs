// Genera frames VQR1 con la implementación JS para compararlos con qrfile.py.
// Uso: node pruebas/vqr1_js_frames.mjs archivo salida.json [chunkSize]
import { readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const VQR1 = require("../sender/web/vqr1.js");

const [input, output, chunkArg] = process.argv.slice(2);
if (!input || !output) {
  console.error("uso: node vqr1_js_frames.mjs archivo salida.json");
  process.exit(1);
}

const chunk = chunkArg ? Number(chunkArg) : undefined;
const bytes = new Uint8Array(readFileSync(input));
const meta = VQR1.metaFor(bytes, input.split("/").pop(), chunk);
const frames = [];
for (let i = 0; i < meta.total; i++) {
  frames.push(VQR1.frameBase64(meta, i, VQR1.chunkAt(bytes, i, meta.chunkSize)));
}

writeFileSync(
  output,
  JSON.stringify({
    name: meta.name,
    sha256: Buffer.from(meta.sha256).toString("hex"),
    total_size: meta.totalSize,
    total: meta.total,
    frames,
  })
);
console.log(`${frames.length} frames · ${bytes.length} B · sha ${Buffer.from(meta.sha256).toString("hex").slice(0, 16)}…`);
