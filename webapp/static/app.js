/* QuickMart: small helpers used on every page. */
(() => {
  "use strict";

  // 1. Filters change the page as soon as you change them, with no Show button to press
  //    (it is in <noscript>, for a browser without JavaScript). A dropdown, or a day picked
  //    on the calendar, reloads the page at once. A date or number typed with the keyboard
  //    reloads it a second after you stop typing, or at once on Enter or when you leave
  //    the field, so the page doesn't reload halfway through typing "12".
  const send = (form) => {
    if (form.requestSubmit) form.requestSubmit();  // checks the fields first, like a button would
    else if (form.reportValidity()) form.submit();
  };
  for (const select of document.querySelectorAll("select[data-autosubmit]")) {
    select.addEventListener("change", () => send(select.form));
  }
  const PAUSE = 1000;  // ms without a key press that counts as done typing
  for (const form of document.querySelectorAll("form[data-autoupdate]")) {
    let typing = null;  // the field being typed in
    let timer = 0;
    const changed = (field) => field.value !== "" && field.value !== field.defaultValue;
    form.addEventListener("keydown", (event) => {
      if (!event.target.matches("input")) return;
      if (event.key === "Enter") {
        event.preventDefault();
        clearTimeout(timer);
        typing = null;
        send(form);
      } else if (!["Tab", "Shift", "Escape"].includes(event.key)) {
        typing = event.target;
      }
    });
    form.addEventListener("input", (event) => {
      if (event.target !== typing) return;
      clearTimeout(timer);
      timer = setTimeout(() => {
        if (changed(typing) && typing.checkValidity()) send(form);
      }, PAUSE);
    });
    form.addEventListener("change", (event) => {
      if (event.target.matches("input") && event.target !== typing) send(form);  // picked, not typed
    });
    form.addEventListener("focusout", (event) => {
      if (event.target !== typing) return;
      clearTimeout(timer);
      typing = null;
      if (changed(event.target)) send(form);
    });
  }

  // 2. Chart tooltips: point at a column, or focus it with the keyboard, to see its value.
  const tip = document.createElement("div");
  tip.className = "chart-tip";
  tip.hidden = true;
  const tipValue = document.createElement("strong");
  const tipLabel = document.createElement("span");
  tip.append(tipValue, tipLabel);
  document.body.append(tip);

  let tipTarget = null;  // the column the tooltip belongs to

  function placeTip() {
    if (!tipTarget) return;
    const hit = tipTarget.getBoundingClientRect();
    if (hit.bottom < 0 || hit.top > window.innerHeight) {  // its column is scrolled out of sight
      tip.hidden = true;
      return;
    }
    tip.hidden = false;
    const box = tip.getBoundingClientRect();
    const column = tipTarget.querySelector(".col-bar");
    let above = column ? column.getBoundingClientRect().top : hit.bottom;  // an empty hour: at the baseline
    const label = tipTarget.classList.contains("peak") && tipTarget.closest("svg").querySelector(".peak-label");
    if (label) above = Math.min(above, label.getBoundingClientRect().top);  // don't cover the peak's label
    const left = Math.min(Math.max(8, hit.left + hit.width / 2 - box.width / 2), window.innerWidth - box.width - 8);
    tip.style.left = `${left}px`;
    tip.style.top = `${Math.max(8, above - box.height - 8)}px`;
  }

  function showTip(target) {
    tipTarget = target;
    tipValue.textContent = target.dataset.tipValue;
    tipLabel.textContent = target.dataset.tipLabel;
    placeTip();
  }

  function hideTip() {
    tipTarget = null;
    tip.hidden = true;
  }

  const tipTargetOf = (node) => (node && node.closest ? node.closest("[data-tip-value]") : null);

  document.addEventListener("pointerover", (event) => {
    const target = tipTargetOf(event.target);
    if (target) showTip(target);
  });
  document.addEventListener("pointerout", (event) => {
    const target = tipTargetOf(event.target);
    if (target && !target.contains(event.relatedTarget)) {
      const focused = tipTargetOf(document.activeElement);  // back to the column that has the focus
      if (focused) showTip(focused);
      else hideTip();
    }
  });
  document.addEventListener("focusin", (event) => {
    const target = tipTargetOf(event.target);
    if (target) showTip(target);
    else hideTip();
  });
  document.addEventListener("focusout", (event) => {
    if (!tipTargetOf(event.relatedTarget)) hideTip();
  });
  // Focusing a column can scroll the page: the tooltip moves with its column.
  window.addEventListener("scroll", placeTip, { passive: true });
  window.addEventListener("resize", placeTip);

  // 3. A chart is one Tab stop; the left and right arrow keys (and Home, End) move between hours.
  document.addEventListener("keydown", (event) => {
    const current = event.target.closest && event.target.closest(".chart [data-tip-value]");
    if (!current) return;
    const columns = [...current.closest("svg").querySelectorAll("[data-tip-value]")];
    const index = columns.indexOf(current);
    const moves = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: columns.length - 1 };
    if (!(event.key in moves)) return;
    event.preventDefault();
    const next = columns[Math.max(0, Math.min(columns.length - 1, moves[event.key]))];
    current.tabIndex = -1;
    next.tabIndex = 0;  // Tab back into the chart returns here
    next.focus();
  });

  // 4. A box that scrolls (a wide table on a small screen) can be focused,
  //    so it can be scrolled with the keyboard too. Checked again when a <details> opens.
  function markScrollable() {
    for (const box of document.querySelectorAll(".table-wrap")) {
      const scrolls = box.scrollWidth > box.clientWidth + 1 || box.scrollHeight > box.clientHeight + 1;
      if (scrolls) box.tabIndex = 0;
      else box.removeAttribute("tabindex");
    }
  }
  markScrollable();
  window.addEventListener("resize", markScrollable);
  document.addEventListener("toggle", markScrollable, true);  // "toggle" doesn't bubble; capture it

  // 5. On a small screen the page links are one row that scrolls sideways: show the
  //    current page's link even when it is far to the right.
  const nav = document.querySelector(".side-nav");
  const current = nav && nav.querySelector('[aria-current="page"]');
  function showCurrent() {
    if (!current || nav.scrollWidth <= nav.clientWidth) return;
    const link = current.getBoundingClientRect();
    const row = nav.getBoundingClientRect();
    nav.scrollLeft += link.left - row.left - (row.width - link.width) / 2;  // centered if it can be
  }
  showCurrent();
  if (document.fonts) document.fonts.ready.then(showCurrent);  // the font changes the widths

  // 6. A row that opens (Reports, Profit by category): press the category to show its
  //    products under it, press again to hide them.
  document.addEventListener("click", (event) => {
    const toggle = event.target.closest(".row-toggle");
    if (!toggle) return;
    const open = toggle.getAttribute("aria-expanded") !== "true";
    toggle.setAttribute("aria-expanded", String(open));
    toggle.closest("tr").classList.toggle("is-open", open);
    for (const row of document.querySelectorAll(`[data-detail-of="${toggle.dataset.opens}"]`)) row.hidden = !open;
  });
})();
