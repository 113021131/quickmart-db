/* QuickMart: parts of a page that keep themselves up to date.

   Mark a part with data-live and an id. Every few seconds the page asks the server for
   itself again, with the header X-Live: 1 (so the request uses nothing up: no messages
   meant for the next screen, no kept SQL), and swaps in each live part that changed.
   The customer's Orders, Order and Chat screens use it, and so do the staff's Online
   orders and Customer service pages: a phone and a laptop see each other's orders and
   messages without anyone pressing reload.

   - A part you are using waits: while the focus is in one of its fields, a <details> in it
     is open, or you are selecting its text, it isn't swapped. If the focus is on a link or
     button, it moves to the same link or button in the new version.
   - New things are read out: an element with data-announce-key that wasn't there before
     puts its data-announce text in the page's role="status" element, and is marked
     data-fresh for a moment, so the CSS can highlight it.
   - data-scroll-end marks a conversation: it opens at the newest message and follows new
     ones, unless you scrolled up to read older ones.
   - It asks only while the page is on screen, less often after an error, and stops when
     the page is gone (logged out in another tab, for example).

   customer.js uses window.QuickMartLive to refresh at once after sending a message. */
(() => {
  "use strict";

  const EVERY = 4000;            // ms between two checks
  const AT_MOST = 60000;         // the longest wait, after errors in a row
  const FRESH_FOR = 3200;        // ms an arrival stays marked data-fresh
  const status = document.querySelector("[data-status-line]");  // what screen readers hear
  const parser = new DOMParser();
  const shown = new Map();       // part id -> the HTML the server sent for what is on screen
  const waiting = new Map();     // part id -> a newer version, held while the part is in use
  let chain = Promise.resolve(); // checks run one after another, never two at once
  let timer = 0;
  let failures = 0;
  let stopped = false;

  const liveParts = () => [...document.querySelectorAll("[data-live][id]")];

  function announce(text) {
    if (!status || !text) return;
    status.textContent = "";
    setTimeout(() => { status.textContent = text; }, 150);  // so the same words twice are read twice
  }

  // The page as the server would show it now. live=false asks like a normal visit, so the
  // SQL kept from the last action comes with it (used after sending a message).
  async function fetchPage(live = true) {
    const response = await fetch(location.pathname + location.search, {
      credentials: "same-origin",
      cache: "no-store",
      redirect: "manual",
      headers: live ? { "X-Live": "1" } : {},
    });
    if (response.type === "opaqueredirect" || [401, 403, 404, 410].includes(response.status)) {
      const gone = new Error("This page is gone");
      gone.gone = true;
      throw gone;
    }
    if (!response.ok) throw new Error(`The server answered ${response.status}`);
    return parser.parseFromString(await response.text(), "text/html");
  }

  // ---------------------------------------------------------------- is someone using it?

  const FIELDS = new Set(["INPUT", "SELECT", "TEXTAREA"]);

  function inUse(part) {
    const active = document.activeElement;
    if (active && part.contains(active) && (FIELDS.has(active.tagName) || active.isContentEditable)) return true;
    if (part.querySelector("details[open]")) return true;
    const selection = document.getSelection();
    return Boolean(selection && !selection.isCollapsed && selection.rangeCount
      && part.contains(selection.getRangeAt(0).commonAncestorContainer));
  }

  // The same link or button in the new version of a part: by id, else by address and words.
  function twinOf(element, fresh) {
    if (element.id) return fresh.querySelector(`#${CSS.escape(element.id)}`);
    const words = element.textContent.trim();
    const target = element.getAttribute("href") || (element.form && element.form.getAttribute("action"));
    return [...fresh.querySelectorAll(element.tagName)].find((candidate) =>
      candidate.textContent.trim() === words
      && (candidate.getAttribute("href") || (candidate.closest("form") && candidate.closest("form").getAttribute("action"))) === target,
    ) || null;
  }

  // ---------------------------------------------------------------- conversations

  // A conversation either has a scroll box of its own (the staff page's thread), even while
  // it is short enough to fit, or is part of the page (the app's chat: the page scrolls).
  function hasOwnScroll(part) {
    const overflow = getComputedStyle(part).overflowY;
    return overflow === "auto" || overflow === "scroll";
  }

  function atEnd(part) {
    if (hasOwnScroll(part)) return part.scrollHeight - part.scrollTop - part.clientHeight < 80;
    return part.getBoundingClientRect().bottom < window.innerHeight + 160;
  }

  function scrollToEnd(part) {
    if (hasOwnScroll(part)) part.scrollTop = part.scrollHeight;
    else window.scrollTo(0, document.documentElement.scrollHeight);
  }

  // ---------------------------------------------------------------- swapping a part

  function keysIn(root) {
    return new Set([...root.querySelectorAll("[data-announce-key]")].map((el) => el.dataset.announceKey));
  }

  // Puts the new version in; returns what is new, or null if the part has to wait.
  function swap(part, fresh, toEnd) {
    const active = part.contains(document.activeElement) ? document.activeElement : null;
    const twin = active ? twinOf(active, fresh) : null;
    if (active && !twin) return null;  // the thing you're on is gone: wait until you move on
    const followEnd = part.hasAttribute("data-scroll-end") && (toEnd || atEnd(part));
    const before = keysIn(part);

    for (const { name } of [...part.attributes]) {
      if (name !== "id" && !fresh.hasAttribute(name)) part.removeAttribute(name);
    }
    for (const { name, value } of [...fresh.attributes]) {
      if (part.getAttribute(name) !== value) part.setAttribute(name, value);
    }
    part.replaceChildren(...fresh.childNodes);
    if (twin) twin.focus({ preventScroll: true });

    const news = [];
    for (const element of part.querySelectorAll("[data-announce-key]")) {
      if (before.has(element.dataset.announceKey)) continue;
      news.push(element.dataset.announce);
      element.setAttribute("data-fresh", "");
      setTimeout(() => element.removeAttribute("data-fresh"), FRESH_FOR);
    }
    if (followEnd) scrollToEnd(part);
    return news;
  }

  // Swaps in every waiting part that nobody is using now.
  function flush(toEnd = false) {
    const news = [];
    for (const [id, fresh] of waiting) {
      const part = document.getElementById(id);
      if (!part) { waiting.delete(id); continue; }
      if (inUse(part)) continue;
      const html = fresh.innerHTML;  // read before swap() moves its children into the page
      const arrived = swap(part, fresh, toEnd);
      if (arrived === null) continue;
      shown.set(id, html);
      waiting.delete(id);
      news.push(...arrived);
    }
    const said = news.filter(Boolean);
    if (said.length) {
      const first = said.slice(0, 3);
      if (said.length > 3) first.push(`and ${said.length - 3} more`);
      announce(first.join(". "));
    }
  }

  // "Show SQL" at the bottom of a customer screen, kept open if it was open.
  function swapSql(doc) {
    const panel = document.querySelector(".sql-panel");
    const fresh = doc.querySelector(".sql-panel");
    if (!panel || !fresh) return;
    const details = panel.querySelector("details");
    const freshDetails = fresh.querySelector("details");
    if (details && freshDetails) freshDetails.open = details.open;
    const hadFocus = panel.contains(document.activeElement);
    panel.replaceWith(fresh);
    if (hadFocus && freshDetails) freshDetails.querySelector("summary").focus({ preventScroll: true });
    if (freshDetails) freshDetails.dispatchEvent(new Event("toggle"));  // app.js: let long SQL scroll by keyboard
  }

  async function check({ sql = false, toEnd = false } = {}) {
    const parts = liveParts();
    if (!parts.length && !sql) return;
    const doc = await fetchPage(!sql);
    for (const part of parts) {
      const fresh = doc.getElementById(part.id);
      if (!fresh) continue;
      if (fresh.innerHTML === shown.get(part.id)) waiting.delete(part.id);  // no change (or changed back)
      else waiting.set(part.id, fresh);
    }
    flush(toEnd);
    if (sql) swapSql(doc);
  }

  // Check now. Resolves when done, whatever happened (an error only slows the next checks).
  function refresh(options = {}) {
    chain = chain.then(() => check(options)).then(
      () => { failures = 0; },
      (error) => {
        if (error && error.gone) stop();
        else failures = Math.min(failures + 1, 4);
      },
    );
    return chain;
  }

  function schedule() {
    clearTimeout(timer);
    if (stopped || document.hidden || !liveParts().length) return;
    timer = setTimeout(() => refresh().then(schedule), Math.min(EVERY * 2 ** failures, AT_MOST));
  }

  function stop() {
    stopped = true;
    clearTimeout(timer);
  }

  window.QuickMartLive = { refresh, fetchPage, swapSql, announce };

  const parts = liveParts();
  if (!parts.length) return;
  for (const part of parts) shown.set(part.id, part.innerHTML);

  // A conversation opens at its newest message.
  const conversations = document.querySelectorAll("[data-scroll-end]");
  if (conversations.length && "scrollRestoration" in history) history.scrollRestoration = "manual";
  for (const part of conversations) {
    if (hasOwnScroll(part) || !location.hash) scrollToEnd(part);  // a link to a place on the page wins
  }

  // When you're done with a part, it catches up at once instead of at the next check.
  document.addEventListener("focusout", () => setTimeout(() => flush(), 0));
  document.addEventListener("toggle", () => setTimeout(() => flush(), 0), true);

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) clearTimeout(timer);
    else if (!stopped) refresh().then(schedule);
  });
  window.addEventListener("pageshow", (event) => {
    if (event.persisted && !stopped) refresh().then(schedule);  // back to a page kept in memory
  });
  schedule();
})();
