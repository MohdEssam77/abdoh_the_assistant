// Memory: what Abdoh remembers about you (made-up facts: the video is public).
const SWAP = [
  [/Their name is Mo; they study at Saarland University\./, "Their name is Alex; they study computer science."],
  [/Their sister is called Lina\./, "Their sister is called Maya."],
];
let rows = [];
window.setup = async () => {
  quiet();
  const leaves = [...document.querySelectorAll("#page-memory *")].filter((e) => e.children.length === 0);
  let swapped = 0;
  for (const [re, text] of SWAP) {
    const hit = leaves.find((e) => re.test(e.textContent));
    if (hit) { hit.textContent = text; swapped += 1; }
  }
  // anything else that names the owner (older conversations further down): made up too
  for (const e of [...document.querySelectorAll("#page-memory *")].filter((e) => e.children.length === 0)) {
    e.textContent = e.textContent.replace(/Saarland University/g, "university").replace(/\bMo\b/g, "Alex").replace(/\bLina\b/g, "Maya");
  }
  // every remembered entry: the card around each "Added ..." / "Learned ..." line
  rows = [...document.querySelectorAll("#page-memory *")]
    .filter((e) => e.children.length === 0 && /^(Added|Learned) \d{4}/.test(e.textContent.trim()))
    .map((e) => { let c = e; while (c && !c.querySelector("button")) c = c.parentElement; return c; })
    .filter((v, i, a) => v && a.indexOf(v) === i);
  const leftovers = [...document.querySelectorAll("#page-memory *")].filter((e) => e.children.length === 0 && /Saarland|\bMo\b|\bLina\b/.test(e.textContent)).map((e) => e.textContent.slice(0, 80));
  return { swapped, rows: rows.length, leftovers };
};
window.renderAt = (t) => {
  rows.forEach((r, i) => grow(r, t, 0.15 + i * 0.2, 0.3));
};
