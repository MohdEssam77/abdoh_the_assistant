/* When a message can go (ABDOH_EPIC_27.md): the times to pick from, and how a time is said.
   Codoh's window and the phone share it. Times are seconds since 1970, like everywhere. */
"use strict";

const CodohLater = (() => {
  const clock = (d) => d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" }).replace(":00", "");

  /* "2 AM" within the next 20 hours, "Sun 8 AM", "Jan 12, 8 AM". */
  function when(at, now = Date.now()) {
    const d = new Date(at * 1000), away = Math.abs(d - now);
    if (away < 20 * 3600000) return clock(d);
    return away < 6 * 86400000 ? `${d.toLocaleDateString("en-US", { weekday: "short" })} ${clock(d)}` : `${d.toLocaleDateString("en-US", { month: "short", day: "numeric" })}, ${clock(d)}`;
  }

  /* The same in a sentence: "at 2 AM", "Sunday at 8 AM", "on Jan 12 at 8 AM". */
  function said(at, now = Date.now()) {
    const d = new Date(at * 1000), away = Math.abs(d - now);
    if (away < 20 * 3600000) return `at ${clock(d)}`;
    return away < 6 * 86400000 ? `${d.toLocaleDateString("en-US", { weekday: "long" })} at ${clock(d)}` : `on ${d.toLocaleDateString("en-US", { month: "short", day: "numeric" })} at ${clock(d)}`;
  }
  const wasFor = (at) => `This was for ${said(at).replace(/^(at|on) /, "")}. Send it now?`;

  /* The next time it's that hour, at least `least` minutes away. */
  function next(hour, now, least = 1) {
    const d = new Date(now);
    d.setHours(hour, 0, 0, 0);
    if (d - now < least * 60000) d.setDate(d.getDate() + 1);
    return d;
  }

  /* [{label, line, at}] to pick from. `reset`: when the plan's limit resets (0: it isn't used up). */
  function times(reset = 0, now = Date.now()) {
    const night = next(2, now), morning = next(8, now), today = morning.getDate() === new Date(now).getDate();
    const at = (d) => Math.round(d / 1000), hour = at(now + 3600000);
    return [
      reset ? { label: "When the limit resets", line: when(reset, now), at: reset } : null,
      { label: "In an hour", line: when(hour, now), at: hour },
      { label: "Tonight at 2 AM", line: "", at: at(night) },
      { label: today ? "This morning at 8 AM" : "Tomorrow at 8 AM", line: "", at: at(morning) },
    ].filter(Boolean);
  }

  /* What a field for a day and a time holds, here on the clock. */
  const field = (at) => { const d = new Date(at * 1000); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };
  const read = (value) => (value ? Math.round(new Date(value) / 1000) : 0);

  return { when, said, wasFor, times, field, read };
})();

if (typeof window !== "undefined") window.CodohLater = CodohLater;
if (typeof module !== "undefined") module.exports = CodohLater;
