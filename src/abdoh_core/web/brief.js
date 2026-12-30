/* An explanation kept short: "The short line. || The rest." shows the line, and the rest behind
   "Details". The same everywhere; what was opened stays open when a page draws itself again. */
const briefOpen = new Set();
const isBrief = (text) => typeof text === "string" && text.includes(" || ");

function brief(text, about = "") {
  if (!isBrief(text)) return text;
  const node = document.createElement("span");
  node.className = "brief";
  node.innerHTML = briefHtml(text, about);
  return node;
}

/* The same as markup, for the pages built from text. Nothing in it is taken as markup. */
function briefHtml(text, about = "") {
  const safe = (s) => { const i = document.createElement("i"); i.textContent = s; return i.innerHTML.replace(/"/g, "&quot;"); };
  const [short, more] = text.split(" || ");
  const open = briefOpen.has(more);
  return `${safe(short)} <button type="button" class="brief-btn" aria-expanded="${open}"${about ? ` aria-label="Details: ${safe(about)}"` : ""}>${open ? "Less" : "Details"}</button>`
    + `<span class="brief-more"${open ? "" : " hidden"}>${safe(more)}</span>`;
}

document.addEventListener("click", (event) => {
  const button = event.target instanceof Element && event.target.closest(".brief-btn");
  if (!button) return;
  event.preventDefault();  // not the card or the switch around it
  event.stopPropagation();
  const more = button.nextElementSibling;
  more.hidden = !more.hidden;
  button.setAttribute("aria-expanded", String(!more.hidden));
  button.textContent = more.hidden ? "Details" : "Less";
  briefOpen[more.hidden ? "delete" : "add"](more.textContent);
}, true);
