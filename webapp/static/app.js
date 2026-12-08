/* QuickMart: small helpers used on every page. */
(() => {
  "use strict";

  // 1. A filter dropdown reloads the page as soon as you pick a value.
  for (const select of document.querySelectorAll("select[data-autosubmit]")) {
    select.addEventListener("change", () => {
      if (select.form.requestSubmit) select.form.requestSubmit();
      else select.form.submit();
    });
  }

  // 2. The "Copy" button in every "Show SQL" box (also the ones added later by checkout.js).
  document.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-copy]");
    if (!button) return;
    const code = button.closest(".sql-body").querySelector("pre");
    let copied = false;
    try {
      await navigator.clipboard.writeText(code.textContent);
      copied = true;
    } catch (error) {
      copied = copyBySelecting(code);  // older browsers, or a page not opened on localhost
    }
    button.textContent = copied ? "Copied" : "Press Ctrl+C";
    setTimeout(() => { button.textContent = "Copy"; }, 1800);
  });

  function copyBySelecting(element) {
    const range = document.createRange();
    range.selectNodeContents(element);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);  // if copying fails, the text stays selected for Ctrl+C
    try {
      return document.execCommand("copy");
    } catch (error) {
      return false;
    }
  }

  // 3. Chart tooltips: point at a column, or focus it with the keyboard, to see its value.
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

  // 4. A chart is one Tab stop; the left and right arrow keys (and Home, End) move between hours.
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

  // 5. A box that scrolls (a wide table on a small screen, a long SQL line) can be focused,
  //    so it can be scrolled with the keyboard too. Checked again when a <details> opens.
  function markScrollable() {
    for (const box of document.querySelectorAll(".table-wrap, details.sql pre")) {
      const scrolls = box.scrollWidth > box.clientWidth + 1 || box.scrollHeight > box.clientHeight + 1;
      if (scrolls) box.tabIndex = 0;
      else box.removeAttribute("tabindex");
    }
  }
  markScrollable();
  window.addEventListener("resize", markScrollable);
  document.addEventListener("toggle", markScrollable, true);  // "toggle" doesn't bubble; capture it
})();
