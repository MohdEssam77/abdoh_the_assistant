// Lamps: the desk lamp's brightness slides up.
let slider = null;
let label = null;
window.setup = async () => {
  quiet();
  slider = document.querySelector('#page-lamps input[type="range"]');
  label = [...document.querySelectorAll("#page-lamps *")].find((e) => e.children.length === 0 && /^\d+%$/.test(e.textContent.trim()));
  return { slider: !!slider, label: !!label };
};
window.renderAt = (t) => {
  const v = Math.round(30 + 70 * ease(prog(t, 0.3, 1.1)));
  if (slider) { slider.value = v; slider.style.setProperty("--value", `${v}%`); }
  if (label) label.textContent = `${v}%`;
};
