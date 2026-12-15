/* The lines of Codoh's commit graph (ABDOH_EPIC_17.md, story 239): one row's lanes (from
   codoh/gitgraph.py) as SVG paths. A lane is LANE px wide, a row ROW px high; lines that change
   lanes bend with a soft curve. */
"use strict";

const GitGraph = (() => {
  const LANE = 14;
  const ROW = 30;
  const x = (lane) => 9 + lane * LANE;

  /* [{d, colour}] for a row's lines (through, into its dot, out of it) and its dot. */
  function paths(row, height = ROW) {
    const mid = height / 2;
    const out = [];
    for (const [lane, colour] of row.through || []) out.push({ d: `M${x(lane)} 0V${height}`, colour });
    const at = x(row.lane);
    for (const [lane, colour] of row.up || []) {
      const from = x(lane);
      out.push({ d: from === at ? `M${at} 0V${mid}` : `M${from} 0C${from} ${mid * 0.7} ${at} ${mid * 0.35} ${at} ${mid}`, colour });
    }
    for (const [lane, colour] of row.down || []) {
      const to = x(lane);
      out.push({ d: to === at ? `M${at} ${mid}V${height}` : `M${at} ${mid}C${at} ${mid + mid * 0.65} ${to} ${mid + mid * 0.3} ${to} ${height}`, colour });
    }
    return out;
  }

  const width = (lanes) => Math.max(1, lanes) * LANE + 4;

  return { LANE, ROW, x, paths, width };
})();

if (typeof window !== "undefined") window.GitGraph = GitGraph;
if (typeof module !== "undefined") module.exports = GitGraph;
