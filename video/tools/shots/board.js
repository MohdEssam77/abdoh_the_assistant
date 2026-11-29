// Act as (Math teacher): the board fills with a worked equation, then a Graphviz drawing.
const CARDS = [
  "### Solving $x^2 - x - 6 = 0$\n$$x = \\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a} = \\frac{1 \\pm \\sqrt{25}}{2}$$\nSo $x = 3$ or $x = -2$. Check: $3^2 - 3 - 6 = 0$.",
  "A **binary search tree**: smaller numbers go left, bigger ones go right.\n\n```dot\ndigraph {\n  bgcolor=\"transparent\";\n  node [shape=circle, style=filled, fillcolor=\"#123b2f\", color=\"#34d399\", fontcolor=\"#eceef3\", fontname=\"Segoe UI\", penwidth=2];\n  edge [color=\"#6ee7b7\", penwidth=1.6, arrowsize=0.7];\n  8 -> 3; 8 -> 10; 3 -> 1; 3 -> 6; 6 -> 4; 6 -> 7; 10 -> 14; 14 -> 13;\n}\n```",
];
let parts = [];
window.setup = async () => {
  quiet();
  const board = document.getElementById("board");
  board.replaceChildren(...CARDS.map((c) => Board.render(c)));
  for (let i = 0; i < 60 && !board.querySelector("svg"); i++) await sleep(100); // Graphviz draws a moment later
  await sleep(300);
  const [one, two] = board.children;
  parts = [...one.children, two]; // the worked steps line by line, then the drawing whole
  return { parts: parts.length, svg: !!board.querySelector("svg") };
};
window.renderAt = (t) => {
  const times = [0.25, 0.7, 1.3, 2.4];
  parts.forEach((p, i) => grow(p, t, times[Math.min(i, times.length - 1)] + (i >= times.length ? 0.2 * (i - 3) : 0), 0.35));
  const board = document.getElementById("board");
  board.scrollTop = board.scrollHeight;
};
