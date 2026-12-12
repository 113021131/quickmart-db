/* Checkout page: the cart, and saving the sale with POST /api/checkout.

   The server does the real work in one transaction (checkout.py). This script only
   collects the quantities, sends them, and shows the answer: the receipt, or why the
   sale was refused. */
(() => {
  "use strict";

  const form = document.getElementById("checkout-form");
  if (!form) return;

  const MAX_QUANTITY = 100;  // the same limit as checkout.py
  const storeForm = document.getElementById("store-form");
  const storeSelect = storeForm.querySelector("select[name=store_id]");
  const search = document.getElementById("product-search");
  const scanStatus = form.querySelector("[data-scan-status]");
  const noMatch = form.querySelector("[data-no-match]");
  const noMatchText = form.querySelector("[data-no-match-text]");
  const employee = form.querySelector("select[name=employee_id]");
  const member = form.querySelector("select[name=member_id]");
  const cardInput = form.querySelector("[data-member-card]");
  const cardNote = form.querySelector("[data-member-card-note]");
  const cartLines = form.querySelector("[data-cart-lines]");
  const cartEmpty = form.querySelector("[data-cart-empty]");
  const cartTotal = form.querySelector("[data-cart-total]");
  const saleBody = form.querySelector(".pos-sale-body");  // the part of the sale panel that scrolls
  const bar = form.querySelector("[data-pos-bar]");  // on narrow screens: the total, under the list
  const barTotal = bar.querySelector("[data-bar-total]");
  const barCount = bar.querySelector("[data-bar-count]");
  const message = form.querySelector("[data-message]");
  const submit = form.querySelector("[data-submit]");
  const lastSale = form.querySelector("[data-last-sale]");
  const lastSaleText = form.querySelector("[data-last-sale-text]");
  const receipt = document.getElementById("receipt");
  const receiptBody = receipt.querySelector("[data-receipt-body]");
  let busy = false;

  // One entry per product row in the table.
  const products = [...form.querySelectorAll("tr[data-product]")].map((row) => ({
    row,
    id: Number(row.dataset.id),
    name: row.dataset.name,
    barcode: row.dataset.barcode,
    price: Number(row.dataset.price),
    stock: Number(row.dataset.stock),
    reorder: Number(row.dataset.reorder),
    input: row.querySelector("input[data-qty]"),
    stockText: row.querySelector("[data-stock-text]"),
    badge: row.querySelector("[data-stock-badge]"),
  }));
  const byId = new Map(products.map((p) => [p.id, p]));

  // ------------------------------------------------------------ helpers

  const number = (n) => n.toLocaleString("en-US", { maximumFractionDigits: 2 });
  const money = (n) => (n < 0 ? "−NT$" : "NT$") + number(Math.abs(n));

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;  // always text, never HTML
    return node;
  }

  function quantity(p) {
    const n = Math.floor(Number(p.input.value));
    return Number.isFinite(n) && n > 0 ? n : 0;
  }

  function setQuantity(p, n) {
    p.input.value = String(Math.max(0, Math.min(MAX_QUANTITY, n)));
  }

  const cartItems = () => products.filter((p) => quantity(p) > 0);

  // The same flags as stock_flag in _macros.html: a shape, a color and a word.
  const SVG = "http://www.w3.org/2000/svg";
  const SHAPES = {
    out: [["circle", { class: "flag-shape", cx: 8, cy: 8, r: 7 }],
          ["path", { class: "flag-mark", d: "M5.6 5.6l4.8 4.8m0-4.8l-4.8 4.8" }]],
    warn: [["path", { class: "flag-shape", d: "M8 1.8 14.8 14H1.2z" }],
           ["path", { class: "flag-mark", d: "M8 6.2v3.4" }],
           ["circle", { class: "flag-dot", cx: 8, cy: 11.9, r: 1.05 }]],
  };

  function flag(level, text, title) {
    const span = el("span", `flag flag-${level}`);
    span.title = title;
    const svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("viewBox", "0 0 16 16");
    svg.setAttribute("aria-hidden", "true");
    for (const [tag, attrs] of SHAPES[level === "out" ? "out" : "warn"]) {
      const shape = document.createElementNS(SVG, tag);
      for (const [name, value] of Object.entries(attrs)) shape.setAttribute(name, value);
      svg.append(shape);
    }
    span.append(svg, text);
    return span;
  }

  // Out of stock, very low (half the reorder level or less), low (at or below it): as in pages.py.
  function stockBadge(stock, reorder) {
    if (stock <= 0) return flag("out", "Out of stock", "Nothing left on the shelf");
    const title = `${number(stock)} left; the reorder level is ${number(reorder)}`;
    if (stock * 2 <= reorder) return flag("urgent", "Very low", title);
    if (stock <= reorder) return flag("low", "Low", title);
    return null;
  }

  // Show a product's new stock (after a sale, or when the server says it changed).
  function setStock(p, stock) {
    p.stock = stock;
    p.row.dataset.stock = String(stock);
    p.stockText.textContent = number(stock);
    const b = stockBadge(stock, p.reorder);
    p.badge.replaceChildren(...(b ? [b] : []));
  }

  function showMessage(text) {
    message.textContent = text;
    message.hidden = false;
  }

  function hideMessage() {
    message.hidden = true;
    message.textContent = "";
  }

  // ------------------------------------------------------------ the cart

  function render() {
    const items = cartItems();
    let total = 0;
    let units = 0;
    const lines = items.map((p) => {
      const qty = quantity(p);
      total += qty * p.price;
      units += qty;
      const li = el("li");
      li.dataset.id = String(p.id);
      const remove = el("button", "cart-remove", "×");
      remove.type = "button";
      remove.dataset.remove = String(p.id);
      remove.setAttribute("aria-label", `Remove ${p.name}`);
      li.append(el("span", "cart-qty", `${qty} ×`), el("span", "cart-name", p.name),
                el("span", "cart-amount", money(qty * p.price)), remove);
      if (qty > p.stock) {
        li.append(el("span", "cart-warn", p.stock > 0 ? `Only ${number(p.stock)} left in stock` : "Out of stock"));
      }
      return li;
    });
    cartLines.replaceChildren(...lines);
    cartEmpty.hidden = items.length > 0;
    cartTotal.textContent = money(total);
    bar.hidden = items.length === 0;
    barTotal.textContent = money(total);
    barCount.textContent = `· ${number(units)} item${units === 1 ? "" : "s"}`;
    for (const p of products) {
      const qty = quantity(p);
      p.row.classList.toggle("in-cart", qty > 0);
      p.row.classList.toggle("over-stock", qty > p.stock);
    }
    submit.disabled = busy || items.length === 0 || !employee.value;
  }

  // When the sale panel is too short for all its lines, it scrolls: bring the line of the
  // product just changed into view. (On a narrow screen the panel doesn't scroll: skip.)
  function showLine(p) {
    const li = cartLines.querySelector(`li[data-id="${p.id}"]`);
    if (!li || saleBody.scrollHeight <= saleBody.clientHeight) return;
    const line = li.getBoundingClientRect();
    const box = saleBody.getBoundingClientRect();
    if (line.bottom > box.bottom) saleBody.scrollTop += line.bottom - box.bottom + 8;
    else if (line.top < box.top) saleBody.scrollTop -= box.top - line.top + 8;
  }

  form.addEventListener("click", (event) => {
    const step = event.target.closest("button[data-step]");
    if (step) {
      const p = byId.get(Number(step.closest("tr").dataset.id));
      setQuantity(p, quantity(p) + Number(step.dataset.step));
      hideMessage();
      render();
      showLine(p);
      return;
    }
    const remove = event.target.closest("button[data-remove]");
    if (remove) {
      const buttons = [...cartLines.querySelectorAll("button[data-remove]")];
      const index = buttons.indexOf(remove);
      setQuantity(byId.get(Number(remove.dataset.remove)), 0);
      hideMessage();
      render();
      // Keep the keyboard focus in the cart: on the next line's remove button, if any.
      const left = [...cartLines.querySelectorAll("button[data-remove]")];
      if (left.length) left[Math.min(index, left.length - 1)].focus();
      else search.focus();
    }
  });

  form.addEventListener("input", (event) => {
    if (event.target.matches("input[data-qty]")) {
      hideMessage();
      render();
    }
  });

  form.addEventListener("change", (event) => {
    if (event.target.matches("input[data-qty]")) {
      const p = byId.get(Number(event.target.closest("tr").dataset.id));
      setQuantity(p, quantity(p));  // tidy what was typed: "2.5" -> 2, "-3" -> 0, "" -> 0
      render();
      showLine(p);
    }
  });

  // ------------------------------------------------------------ member card

  // A barcode scanner works like a keyboard: it types the card number (QM000087) and
  // presses Enter. Find the member with that card and choose them in the Member list.
  const cardNoteText = cardNote.textContent;

  function showCardNote(text, isError) {
    cardNote.textContent = text;
    cardNote.classList.toggle("is-error", isError);
  }

  function useCard() {
    const number = cardInput.value.trim().toUpperCase();
    if (!number) {
      showCardNote(cardNoteText, false);
      return;
    }
    const option = [...member.options].find((o) => o.dataset.card === number);
    if (option) {
      member.value = option.value;
      showCardNote(`Card ${number}: ${option.dataset.name}.`, false);
    } else {
      member.value = "";  // don't leave an earlier member on this sale
      showCardNote(`No member has card ${number}. The sale is for a walk-in customer.`, true);
    }
  }

  function clearCard() {
    cardInput.value = "";
    showCardNote(cardNoteText, false);
  }

  cardInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter") useCard();
  });
  cardInput.addEventListener("change", useCard);
  // Choosing someone else in the list: the card number no longer belongs to the sale.
  member.addEventListener("change", () => {
    const chosen = member.selectedOptions[0];
    if (cardInput.value && (!chosen || chosen.dataset.card !== cardInput.value.trim().toUpperCase())) clearCard();
  });

  // Enter in a quantity or the search box must not complete the sale by accident.
  form.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && event.target.matches("input")) event.preventDefault();
  });

  // ------------------------------------------------------------ search and scanning

  function filterProducts() {
    const query = search.value.trim().toLowerCase();
    let shown = 0;
    for (const body of form.querySelectorAll("tbody[data-category]")) {
      let any = false;
      for (const row of body.querySelectorAll("tr[data-product]")) {
        const p = byId.get(Number(row.dataset.id));
        const match = !query || p.name.toLowerCase().includes(query) || p.barcode.includes(query);
        row.hidden = !match;
        if (match) {
          any = true;
          shown += 1;
        }
      }
      body.hidden = !any;
    }
    noMatchText.textContent = search.value.trim();
    noMatch.hidden = shown > 0;
  }

  // The line under "Products" says what the last scan did; typing again brings back the hint.
  const scanHint = scanStatus.textContent;

  function showScan(text, isError) {
    scanStatus.textContent = text;
    scanStatus.classList.toggle("is-error", isError);
    scanStatus.classList.toggle("is-added", !isError);
  }

  function resetScan() {
    scanStatus.textContent = scanHint;
    scanStatus.classList.remove("is-error", "is-added");
  }

  search.addEventListener("input", () => {
    filterProducts();
    resetScan();
  });

  // A barcode scanner works like a keyboard: it types the product's barcode (13 digits) and
  // presses Enter. A whole barcode adds one of that product to the sale and empties the box
  // for the next scan; scanning the same product again adds another. A name, or part of a
  // barcode, only searches. The scan is the last 13 digits, so it works even when the box
  // still held a search ("tea egg4710001011849").
  const byBarcode = new Map(products.map((p) => [p.barcode, p]));

  // Add one of the product with this barcode. False if none has it, or the sale already has 100.
  function addScanned(code) {
    const p = byBarcode.get(code);
    if (!p) {
      showScan(`No product has barcode ${code}.`, true);
      return false;
    }
    if (quantity(p) >= MAX_QUANTITY) {
      showScan(`${p.name}: ${MAX_QUANTITY} is the most in one sale.`, true);
      return false;
    }
    setQuantity(p, quantity(p) + 1);
    hideMessage();
    render();
    showLine(p);
    showScan(`Added ${p.name}: ${quantity(p)} in this sale.`, false);
    return true;
  }

  search.addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    const scanned = search.value.trim().match(/\d{13}$/);
    if (!scanned) return;
    if (addScanned(scanned[0])) {
      search.value = "";
      filterProducts();
    } else {
      search.select();  // the next scan replaces it
    }
  });

  // A scan while the cursor is still in a quantity box or the Member card box (the cashier
  // typed there, then scanned the next product): the box gets back what it had before the
  // 13 digits, instead of a quantity like 24710001015915, and the product goes into the sale.
  // This runs first (capture), so the box's own Enter handling sees the value it had.
  document.addEventListener("keydown", (event) => {
    const box = event.target;
    if (event.key !== "Enter" || !(box instanceof HTMLInputElement)) return;
    if (!box.matches("input[data-qty], [data-member-card]")) return;
    const scanned = box.value.match(/^(.*?)(\d{13})$/);
    if (!scanned) return;
    box.value = scanned[1];
    render();
    addScanned(scanned[2]);
    search.focus();  // ready for the next scan
  }, true);

  // A scan should never be lost because the cursor is somewhere else (on a + button, a
  // payment choice, the receipt). A digit typed outside a text box starts a new search.
  // Text boxes keep their digits: the quantities and the member card number.
  const takesText = (node) => node instanceof Element &&
    node.matches("textarea, select, input:not([type=radio]):not([type=checkbox]):not([type=button]):not([type=submit])");

  document.addEventListener("keydown", (event) => {
    if (!/^\d$/.test(event.key) || event.ctrlKey || event.metaKey || event.altKey) return;
    if (takesText(event.target) || busy) return;
    event.preventDefault();
    if (receipt.open) receipt.close();  // the first product of the next customer's sale
    search.value = event.key;
    search.focus();
    search.setSelectionRange(1, 1);
    filterProducts();
    resetScan();
  });

  // ------------------------------------------------------------ switching store

  const switchAllowed = () =>
    cartItems().length === 0 || window.confirm("Switching stores empties the current sale. Switch anyway?");

  storeSelect.addEventListener("change", () => {
    if (storeForm.requestSubmit) {
      storeForm.requestSubmit();  // runs the submit check below
    } else if (switchAllowed()) {
      storeForm.submit();
    } else {
      storeSelect.value = form.dataset.storeId;
    }
  });

  storeForm.addEventListener("submit", (event) => {
    if (!switchAllowed()) {
      event.preventDefault();
      storeSelect.value = form.dataset.storeId;
    }
  });

  // ------------------------------------------------------------ completing the sale

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const items = cartItems();
    if (busy || items.length === 0 || !employee.value) return;

    const payload = {
      store_id: Number(form.dataset.storeId),
      employee_id: Number(employee.value),
      member_id: member.value ? Number(member.value) : null,
      payment_method: form.querySelector("input[name=payment_method]:checked").value,
      items: items.map((p) => ({ product_id: p.id, quantity: quantity(p) })),
    };
    const who = {
      cashier: employee.selectedOptions[0].dataset.name,
      member: member.value ? member.selectedOptions[0].dataset.name : null,
    };

    busy = true;
    hideMessage();
    submit.textContent = "Saving…";
    render();
    try {
      let response;
      try {
        response = await fetch(form.dataset.api, {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify(payload),
        });
      } catch (error) {
        showMessage("Can't reach the server. Is python app.py still running?");
        return;
      }
      let body = null;
      try {
        body = await response.json();
      } catch (error) {
        body = null;
      }
      if (response.status === 201 && body) {
        saleSaved(body, who);
      } else if (body && body.error) {
        saleRefused(response.status, body);
      } else {
        showMessage(`The server answered with error ${response.status}. Look at the terminal where app.py is running.`);
      }
    } finally {
      busy = false;
      submit.textContent = "Complete sale";
      render();
    }
  });

  function saleSaved(sale, who) {
    for (const item of sale.items) {
      const p = byId.get(item.product_id);
      if (p) setStock(p, item.stock_after);
    }
    for (const p of products) setQuantity(p, 0);
    member.value = "";  // the next customer starts as a walk-in; cashier and payment stay
    clearCard();
    resetScan();
    buildReceipt(sale, who);
    lastSaleText.textContent = `#${sale.sale_id} · ${money(sale.total)}`;
    lastSale.hidden = false;
    openReceipt();
  }

  function saleRefused(status, body) {
    // Not enough stock: the answer says how many are really left; show that in the table.
    const short = body.details && Array.isArray(body.details.short) ? body.details.short : [];
    for (const s of short) {
      const p = byId.get(s.product_id);
      if (p) setStock(p, s.in_stock);
    }
    showMessage(status === 409 ? `${body.error} Nothing was saved.` : body.error);
  }

  // ------------------------------------------------------------ the receipt

  function openReceipt() {
    receiptBody.scrollTop = 0;
    if (typeof receipt.showModal === "function") {
      if (!receipt.open) receipt.showModal();
    } else {
      receipt.setAttribute("open", "");
    }
  }

  lastSale.querySelector("[data-open-receipt]").addEventListener("click", openReceipt);
  receipt.addEventListener("click", (event) => {
    if (event.target === receipt) receipt.close();  // a click on the dark backdrop
  });
  // After the receipt, the cursor waits in the search box for the next customer's first scan.
  receipt.addEventListener("close", () => search.focus());

  function buildReceipt(sale, who) {
    const head = el("div", "receipt-head");
    const icon = el("span", "receipt-icon");
    icon.setAttribute("aria-hidden", "true");
    const title = el("h2", null, `Sale #${sale.sale_id} saved`);
    title.id = "receipt-title";
    head.append(icon, title);

    // Each part is kept on one line; a long line breaks between the parts.
    const meta = el("p", "receipt-meta");
    [sale.sale_time, `Cashier ${who.cashier}`, sale.payment_method,
     who.member ? `Member ${who.member}` : "Walk-in customer"].forEach((part, i) => {
      if (i) meta.append(" · ");
      meta.append(el("span", null, part));
    });

    const table = el("table", "data receipt-lines");
    const thead = el("thead");
    const headRow = el("tr");
    [["Product", ""], ["Quantity", "num"], ["Price", "money"], ["Amount", "money"]].forEach(([label, cls]) => {
      const th = el("th", cls, label);
      th.scope = "col";
      headRow.append(th);
    });
    thead.append(headRow);
    const tbody = el("tbody");
    for (const item of sale.items) {
      const tr = el("tr");
      tr.append(el("td", null, item.product_name), el("td", "num", number(item.quantity)),
                el("td", "money", money(item.unit_price)), el("td", "money", money(item.line_total)));
      tbody.append(tr);
    }
    const tfoot = el("tfoot");
    const totalRow = el("tr");
    const totalLabel = el("td", null, "Total");
    totalLabel.colSpan = 3;
    totalRow.append(totalLabel, el("td", "money", money(sale.total)));
    tfoot.append(totalRow);
    table.append(thead, tbody, tfoot);

    const stockTitle = el("h3", null, "Stock at this store");
    const stockList = el("ul", "stock-changes");
    for (const item of sale.items) {
      const li = el("li");
      li.append(el("span", null, item.product_name),
                el("span", "stock-change", `${number(item.stock_before)} → ${number(item.stock_after)}`));
      const b = item.needs_restock ? stockBadge(item.stock_after, item.reorder_level) : null;
      if (b) li.append(b);
      stockList.append(li);
    }

    const parts = [head, meta, table, stockTitle, stockList];
    const low = sale.now_needs_restock || [];
    if (low.length) {
      const names = low.length === 1 ? low[0] : `${low.slice(0, -1).join(", ")} and ${low[low.length - 1]}`;
      parts.push(el("p", "notice notice-warning",
        `${names} ${low.length === 1 ? "is" : "are"} now at or below the reorder level, so ` +
        `${low.length === 1 ? "it shows" : "they show"} on Restock alerts.`));
    }
    receiptBody.replaceChildren(...parts);
  }

  render();
})();
