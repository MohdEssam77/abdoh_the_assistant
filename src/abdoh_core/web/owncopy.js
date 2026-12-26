/* A chat's own copy of its project (ABDOH_EPIC_27.md, stories 371 and 372): what its card and its
   bar say, and their buttons. Codoh's window and the phone share it. */
"use strict";

const CodohCopy = (() => {
  const files = (n) => `${n} file${n === 1 ? "" : "s"}`;

  /* "a.py, b.py and 3 more" */
  function names(list, most = 3) {
    const more = list.length - most;
    return `${list.slice(0, most).join(", ")}${more > 0 ? ` and ${more} more` : ""}`;
  }

  /* The card after a reply: {head, line, state, buttons: [[action, label, primary]]}. `open`: the
     files that still have both versions in them. */
  function card(item, title, open = []) {
    const n = files(item.files);
    if (item.state === "brought") {
      return { head: `${n} ${item.files === 1 ? "is" : "are"} in your project now`, line: item.over ? "" : "Not committed yet. The chat goes on in its copy.",
        state: "done", buttons: item.over ? [] : [["look", "Look at the changes"], ["undo", "Undo"]] };
    }
    if (item.state === "meets" && !open.length) {
      return { head: "You changed the same places", line: `${names(item.meets || [])}: nothing was put into your project. The chat can bring both versions together.`,
        state: "needs", buttons: [["sort", "Let the chat sort it out", true], ["look", "Look at the changes"], ["throw", "Throw away"]] };
    }
    if (open.length) {
      return { head: "Not sorted out yet", line: `${names(open)} still ${open.length === 1 ? "has" : "have"} both versions. Ask the chat to finish it.`,
        state: "needs", buttons: [["look", "Look at the changes"], ["throw", "Throw away"]] };
    }
    return { head: `${title || "This chat"} is ready`, line: `${n} changed in the chat's own copy.`, state: "ready",
      buttons: [["bring", "Bring into my project", true], ["look", "Look at the changes"], ["throw", "Throw away"]] };
  }

  /* The bar over the message box: {text, busy, buttons: [[action, label, value]]}, or null. */
  function bar(copy) {
    if (!copy) return null;
    if (copy.state === "making") return { text: "Making its own copy…", busy: true, buttons: [] };
    if (copy.state === "failed") return { text: `Couldn't make its own copy: ${copy.error}`, bad: true, buttons: [["again", "Try again"], ["here", "Work in my project"]] };
    const offer = copy.offer || {}, list = offer.files || [];
    if (list.length) {
      return { text: `${list[0]}${list.length > 1 ? ` and ${list.length - 1} more` : ""} ${list.length > 1 ? "aren't" : "isn't"} in Git, so the copy doesn't have ${list.length > 1 ? "them" : "it"}.`,
        title: list.join("\n"), buttons: [["files", list.length > 1 ? "Copy them too" : "Copy it too"], ["skip", "", "files"]] };
    }
    if (offer.packages) return { text: "Packages aren't installed in the copy.", title: offer.packages, buttons: [["install", "Install"], ["skip", "", "packages"]] };
    return null;
  }

  const lost = (n) => `Its work isn't in your project yet: ${files(n)} changed. Throw the copy away with it? This can't be undone.`;

  return { card, bar, lost, names };
})();

if (typeof window !== "undefined") window.CodohCopy = CodohCopy;
if (typeof module !== "undefined") module.exports = CodohCopy;
