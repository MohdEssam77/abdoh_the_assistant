// Render several stills of the Launch video with one bundle: node tools/stills.mjs 7.5 13.5 ...
import { bundle } from "@remotion/bundler";
import { renderStill, selectComposition } from "@remotion/renderer";
import path from "node:path";

const times = process.argv.slice(2).map(Number);
const serveUrl = await bundle({ entryPoint: path.resolve("src/index.ts") });
const composition = await selectComposition({ serveUrl, id: "Launch", chromiumOptions: { gl: "angle" } });
for (const t of times) {
  const frame = Math.round(t * 30);
  await renderStill({ composition, serveUrl, frame, output: `out/stills/t${t.toFixed(2)}.png`, chromiumOptions: { gl: "angle" } });
  console.log("still", t);
}
