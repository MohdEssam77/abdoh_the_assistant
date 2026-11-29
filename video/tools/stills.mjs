// Render several stills with one bundle: node tools/stills.mjs [--id Trailer] 7.5 13.5 ...
// (default id: Launch). Stills go to out/stills/<id>/t<seconds>.png.
import { bundle } from "@remotion/bundler";
import { renderStill, selectComposition } from "@remotion/renderer";
import path from "node:path";

const args = process.argv.slice(2);
const i = args.indexOf("--id");
const id = i >= 0 ? args.splice(i, 2)[1] : "Launch";
const times = args.map(Number);
const serveUrl = await bundle({ entryPoint: path.resolve("src/index.ts") });
const composition = await selectComposition({ serveUrl, id, chromiumOptions: { gl: "angle" } });
for (const t of times) {
  const frame = Math.round(t * composition.fps);
  await renderStill({ composition, serveUrl, frame, output: `out/stills/${id}/t${t.toFixed(2)}.png`, chromiumOptions: { gl: "angle" } });
  console.log("still", t);
}
