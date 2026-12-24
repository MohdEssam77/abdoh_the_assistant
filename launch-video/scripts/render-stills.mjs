/**
 * Bundles once and renders representative keyframe stills from every scene beat + poster.
 */
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..");
const OUT = path.join(ROOT, "out/stills");
const BUNDLE = path.join(ROOT, ".remotion/bundle");
fs.mkdirSync(OUT, { recursive: true });

console.log("Bundling Remotion project once...");
execFileSync("npx", ["remotion", "bundle", "src/index.ts", `--out-dir=${BUNDLE}`], {
  cwd: ROOT,
  stdio: "inherit",
});

const STILLS = [
  ["01a-abdoh-origin", 80],
  ["01b-wave-split", 220],
  ["01c-codoh-hero", 390],
  ["02a-four-agents", 610],
  ["02b-desktop-switch", 870],
  ["03a-plan-card", 1095],
  ["03b-debate-agreed", 1290],
  ["03c-sonnet-agentmap", 1485],
  ["04a-auto-triage", 1745],
  ["04b-voice-call", 1985],
  ["05a-cloud-launch", 2200],
  ["05b-phone-tailscale", 2560],
  ["06a-git-terminal", 2810],
  ["06b-themes-mods", 3060],
  ["07a-better-together", 3230],
  ["07b-finale-cta", 3510],
];

for (const [name, frame] of STILLS) {
  const outFile = path.join(OUT, `${name}.png`);
  execFileSync(
    "npx",
    [
      "remotion",
      "still",
      BUNDLE,
      "CodohLaunch60",
      outFile,
      `--frame=${frame}`,
      "--browser-executable=/usr/bin/google-chrome",
      "--log=error",
    ],
    { cwd: ROOT, stdio: "inherit" }
  );
  console.log(`  ✓ ${name}.png (frame ${frame})`);
}

// Also render the official poster thumbnail
const posterOut = path.join(ROOT, "out/codoh-poster.png");
execFileSync(
  "npx",
  [
    "remotion",
    "still",
    BUNDLE,
    "CodohPoster",
    posterOut,
    "--browser-executable=/usr/bin/google-chrome",
    "--log=error",
  ],
  { cwd: ROOT, stdio: "inherit" }
);
console.log(`  ✓ codoh-poster.png`);
