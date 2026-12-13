/* QuickMart customer app: what JavaScript adds. Every form also works without it, by
   reloading the page; with it, the page stays where it is.

   - Add to cart: the cart count in the top bar changes in place. On a product card, Add
     turns into − 1 +, which changes the cart in place too.
   - A product's page: − and + for how many to add.
   - The cart's + / − / remove buttons: the cart updates in place, the focus stays put.
   - Check out: the address field and the total follow the choice of pickup or delivery.
   - Log in: Show/Hide password, and "Fill in" for the demo accounts.
   - Shop: a filter or sort shows the new list at once, without loading the page again;
     on a computer the filters start open.
   - Chat: Send without reloading (Enter sends on a computer, Shift+Enter is a new line).
   - Home: arrows and dots for the rows that scroll sideways (banners, shelves).
   - The Categories menu closes on Escape or a click outside it.

   A form sent by this script has the header X-Requested-With: fetch, and the server
   answers with JSON instead of a page: {ok: true, ...} or {ok: false, error: "..."}. */
(() => {
  "use strict";

  const live = window.QuickMartLive;  // live.js, loaded before this file
  const announce = (text) => live && live.announce(text);

  // Read the address from the attribute: a field named "action" (the cart's forms have one)
  // hides the form's own .action property, and one named "submit" would hide .submit().
  const addressOf = (form) => form.getAttribute("action") || location.pathname;
  // fields: values sent in place of (or as well as) the form's own.
  function sendNormally(form, fields = {}) {
    for (const [name, value] of Object.entries(fields)) {
      let input = form.querySelector(`input[type=hidden][name="${name}"]`);
      if (!input) {
        input = Object.assign(document.createElement("input"), { type: "hidden", name });
        form.append(input);
      }
      input.value = value;
    }
    HTMLFormElement.prototype.submit.call(form);
  }

  async function post(form, fields = {}) {
    const body = new FormData(form);
    for (const [name, value] of Object.entries(fields)) body.set(name, value);
    const response = await fetch(addressOf(form), {
      method: "POST",
      body,
      credentials: "same-origin",
      headers: { "X-Requested-With": "fetch", Accept: "application/json" },
    });
    let data = null;
    try {
      data = await response.json();
    } catch (error) {
      data = null;  // not JSON: something between us and the server answered
    }
    if (!data) throw new Error(`No answer from the server (${response.status})`);
    return data;
  }

  // A message at the bottom of the screen, for something that went wrong.
  let toast = null;
  let toastTimer = 0;
  function showProblem(text) {
    if (!toast) {
      toast = document.createElement("p");
      toast.className = "toast";
      toast.setAttribute("role", "alert");
      document.body.append(toast);
    }
    toast.textContent = text;
    toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toast.hidden = true; }, 7000);
  }

  // The cart lives in the session cookie: two changes sent at once could both start from
  // the old cart, and the second would undo the first. So they go one after another.
  let cartQueue = Promise.resolve();
  function inTurn(task) {
    const run = cartQueue.then(task);
    cartQueue = run.catch(() => {});
    return run;
  }

  function setCartCount(count) {
    for (const badge of document.querySelectorAll("[data-cart-count]")) badge.hidden = !count;
    for (const number of document.querySelectorAll("[data-cart-number]")) number.textContent = count;
  }

  // A small bump of the number on the cart icon, to show where the product went.
  const noMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  function bumpCartCount() {
    if (noMotion.matches) return;
    for (const badge of document.querySelectorAll("[data-cart-count]")) {
      for (const running of badge.getAnimations()) running.cancel();  // quick presses: start again
      badge.animate({ transform: ["scale(1)", "scale(1.3)", "scale(1)"] }, { duration: 200, easing: "ease-out" });
    }
  }

  // ---------------------------------------------------------------- add to cart

  const CHECK = '<path d="m5 12.5 4.5 4.5L19 7.5"/>';

  function showAdded(button) {
    if (!button.dataset.label) button.dataset.label = button.innerHTML;
    const icon = button.querySelector("svg");
    button.innerHTML = `${icon ? icon.outerHTML.replace(/<svg([^>]*)>[\s\S]*<\/svg>/, `<svg$1>${CHECK}</svg>`) : ""}<span>Added</span>`;
    button.classList.add("is-added");
    clearTimeout(Number(button.dataset.timer));
    button.dataset.timer = String(setTimeout(() => {
      button.innerHTML = button.dataset.label;
      button.classList.remove("is-added");
    }, 1600));
  }

  function addToCart(form, button) {
    inTurn(() => post(form)).then((answer) => {
      if (!answer.ok) {
        showProblem(answer.error);
        return;
      }
      setCartCount(answer.count);
      bumpCartCount();
      if (button) showAdded(button);
      // On a product's own page: "In your cart: 3".
      if (form.closest(".product-page")) {
        const inCart = document.querySelector("[data-in-cart]");
        const number = document.querySelector("[data-in-cart-number]");
        if (inCart && number) {
          number.textContent = answer.quantity;
          inCart.hidden = !answer.quantity;
        }
      }
      announce(answer.message);
    }, () => sendNormally(form));  // no answer: send it the ordinary way, which shows what's wrong
  }

  // ---------------------------------------------------------------- a card's Add, then − 1 +

  // The number changes at once; the server hears each change in turn ("set to 3"), so quick
  // presses all count, and the last answer decides what the card shows. The same product
  // on two shelves changes on both.
  const confirmed = new Map();   // product id → the quantity the server last gave
  const unanswered = new Map();  // product id → changes not answered yet

  function showQuantity(control, quantity) {
    const add = control.querySelector("form[data-add]");
    const step = control.querySelector("form[data-step-form]");
    const less = step.querySelector('[data-step="less"]');
    const more = step.querySelector('[data-step="more"]');
    const swapping = add.hidden !== (quantity > 0);
    control.dataset.qty = String(quantity);
    add.hidden = quantity > 0;
    step.hidden = quantity === 0;
    step.querySelector("[data-step-number]").textContent = String(quantity);
    less.value = String(quantity - 1);
    more.value = String(quantity + 1);
    more.disabled = quantity >= Number(control.dataset.most);
    const name = control.dataset.name;
    less.setAttribute("aria-label", quantity === 1 ? `Remove ${name} from cart` : `One less ${name}`);
    if (swapping && !noMotion.matches) {
      (quantity ? step : add).animate({ opacity: [0, 1], transform: ["scale(0.96)", "scale(1)"] },
        { duration: 160, easing: "cubic-bezier(0.23, 1, 0.32, 1)" });
    }
  }

  // The focus stays in the control: on + after Add, on − when + stops, on Add when the
  // last one is taken out.
  function showEverywhere(id, quantity) {
    const active = document.activeElement;
    for (const control of document.querySelectorAll(`[data-cart-control="${id}"]`)) {
      const had = control.contains(active);
      showQuantity(control, quantity);
      if (had && (active.disabled || active.closest("[hidden]"))) {
        const more = control.querySelector('[data-step="more"]');
        const less = control.querySelector('[data-step="less"]');
        (quantity ? (more.disabled ? less : more) : control.querySelector("form[data-add] button")).focus();
      }
    }
  }

  function pressCard(control, form, button) {
    const id = control.dataset.cartControl;
    const shown = Number(control.dataset.qty);
    let quantity = 1;
    let fields = {};
    if (form.matches("[data-step-form]")) {
      if (!button || button.disabled) return;
      quantity = button.dataset.step === "more"
        ? Math.min(shown + 1, Number(control.dataset.most)) : Math.max(shown - 1, 0);
      if (quantity === shown) return;
      fields = { action: quantity ? "set" : "remove", quantity: String(quantity) };
    }
    if (!confirmed.has(id)) confirmed.set(id, shown);
    unanswered.set(id, (unanswered.get(id) || 0) + 1);
    showEverywhere(id, quantity);
    inTurn(() => post(form, fields)).then((answer) => {
      if (answer.ok) {
        confirmed.set(id, answer.quantity);
        setCartCount(answer.count);
      } else {
        showProblem(answer.error);
      }
      const left = unanswered.get(id) - 1;
      unanswered.set(id, left);
      if (left) return;  // more on the way: the last answer decides
      showEverywhere(id, confirmed.get(id));
      if (answer.ok) {
        bumpCartCount();
        announce(answer.message);
      }
    }, () => sendNormally(form, fields));  // no answer: send it the ordinary way
  }

  // ---------------------------------------------------------------- how many, on a product's page

  for (const picker of document.querySelectorAll("[data-qty-picker]")) {
    const input = picker.querySelector("input");
    const less = picker.querySelector('[data-pick="less"]');
    const more = picker.querySelector('[data-pick="more"]');
    const most = Number(input.max) || 1;
    const follow = () => {
      const n = Number(input.value);
      less.disabled = !(n > 1);
      more.disabled = !(n < most);
    };
    const step = (by, button) => {
      const n = Math.round(Number(input.value)) || 1;
      input.value = String(Math.min(Math.max(n + by, 1), most));
      follow();
      if (button.disabled) {
        const other = button === more ? less : more;
        (other.disabled ? input : other).focus();
      }
    };
    less.addEventListener("click", () => step(-1, less));
    more.addEventListener("click", () => step(1, more));
    input.addEventListener("input", follow);
    follow();
  }

  // ---------------------------------------------------------------- the cart screen

  // Each button sends a whole new quantity ("set to 3"), so a second press before the cart
  // has been redrawn would send the same number again: presses wait for the redraw.
  let changing = false;

  async function changeCart(form, button) {
    if (changing) return;
    changing = true;
    const view = document.getElementById("cart-view");
    view.setAttribute("aria-busy", "true");
    try {
      await inTurn(() => redrawCart(view, form, button));
    } finally {
      changing = false;
      view.removeAttribute("aria-busy");
    }
  }

  async function redrawCart(view, form, button) {
    const lines = [...view.querySelectorAll(".cart-line")];
    const lineIndex = lines.indexOf(form.closest(".cart-line"));
    const productId = form.querySelector("input[name=product_id]").value;
    const answer = await post(form);
    if (!answer.ok) {
      showProblem(answer.error);
      return;
    }
    setCartCount(answer.count);
    const doc = await live.fetchPage();
    const fresh = doc.getElementById("cart-view");
    if (!fresh) throw new Error("No cart in the answer");
    view.replaceChildren(...fresh.childNodes);

    // The focus stays on the button you pressed, or the nearest thing that's still there.
    const pressed = button && button.id ? document.getElementById(button.id) : null;
    let target = pressed && !pressed.disabled ? pressed : null;
    if (!target && pressed) {  // "−" at 1, or "+" at the most: the other one
      target = document.getElementById(`${pressed.id.startsWith("minus") ? "plus" : "minus"}-${productId}`);
    }
    if (!target) {             // the product left the cart: the next one, else the shop button
      const left = [...view.querySelectorAll(".cart-line")];
      const next = left[Math.min(lineIndex, left.length - 1)];
      target = next ? next.querySelector(".cart-name") : view.querySelector(".empty-state .btn");
    }
    if (target) target.focus();
    announce(answer.message);
  }

  // ---------------------------------------------------------------- chat

  const chatForm = document.querySelector("form[data-chat-form]");
  const chatBox = chatForm && chatForm.querySelector("textarea");
  const chatError = chatForm && chatForm.querySelector("[data-chat-error]");
  let sending = false;

  function setChatError(text) {
    chatError.textContent = text || "";
    chatError.hidden = !text;
    if (text) {
      chatBox.setAttribute("aria-invalid", "true");
      chatBox.setAttribute("aria-describedby", chatError.id);
      chatBox.focus();
    } else {
      chatBox.removeAttribute("aria-invalid");
      chatBox.removeAttribute("aria-describedby");
    }
  }

  async function sendMessage() {
    if (sending) return;
    sending = true;
    let answer;
    try {
      answer = await post(chatForm);
    } catch (error) {
      sending = false;
      sendNormally(chatForm);  // no answer: send it the ordinary way
      return;
    }
    sending = false;
    if (!answer.ok) {
      setChatError(answer.error);
      return;
    }
    chatBox.value = "";
    setChatError("");
    announce("Message sent.");
    await live.refresh({ toEnd: true });  // your message, at the end of the conversation
  }

  if (chatForm) {
    const typedOnComputer = window.matchMedia("(pointer: fine)");
    chatBox.addEventListener("keydown", (event) => {
      // Not while an input method (Zhuyin, Pinyin, ...) is still composing: Enter picks the word.
      if (event.key !== "Enter" || event.shiftKey || event.isComposing || event.keyCode === 229) return;
      if (!typedOnComputer.matches) return;
      event.preventDefault();
      sendMessage();
    });
    // "Ask about this order" starts a message: the cursor goes after its words.
    if (document.activeElement === chatBox && chatBox.value) {
      chatBox.setSelectionRange(chatBox.value.length, chatBox.value.length);
    }
  }

  // ---------------------------------------------------------------- forms sent in the background

  document.addEventListener("submit", (event) => {
    const form = event.target;
    const control = form.closest("[data-cart-control]");
    if (control) {
      event.preventDefault();
      pressCard(control, form, event.submitter);
    } else if (form.matches("[data-add]")) {
      event.preventDefault();
      addToCart(form, event.submitter || form.querySelector("button[type=submit]"));
    } else if (form.matches("[data-cart-form]") && document.getElementById("cart-view") && live) {
      event.preventDefault();
      changeCart(form, event.submitter).catch(() => sendNormally(form));
    } else if (form === chatForm && live) {
      event.preventDefault();
      sendMessage();
    }
  });

  // ---------------------------------------------------------------- check out

  const checkout = document.querySelector("form[data-checkout]");
  if (checkout) {
    const follow = () => {
      const chosen = checkout.querySelector("input[name=fulfilment]:checked");
      const how = chosen ? chosen.value : "Pickup";
      for (const field of checkout.querySelectorAll("[data-delivery-only]")) field.hidden = how !== "Delivery";
      for (const sums of checkout.querySelectorAll("[data-sums-for]")) sums.hidden = sums.dataset.sumsFor !== how;
    };
    checkout.addEventListener("change", (event) => {
      if (event.target.name === "fulfilment") follow();
    });
    follow();
  }

  // ---------------------------------------------------------------- log in, sign up

  for (const button of document.querySelectorAll("[data-show-password]")) {
    const input = document.getElementById(button.getAttribute("aria-controls"));
    if (!input) continue;
    const word = button.firstChild;  // "Show" (then a hidden " password" for screen readers)
    button.hidden = false;
    button.addEventListener("click", () => {
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      word.nodeValue = show ? "Hide" : "Show";
      announce(show ? "Your password is shown." : "Your password is hidden.");
    });
  }

  for (const button of document.querySelectorAll("[data-fill-email]")) {
    const email = document.getElementById("email");
    const password = document.getElementById("password");
    if (!email || !password) continue;
    button.hidden = false;
    button.addEventListener("click", () => {
      email.value = button.dataset.fillEmail;
      password.value = button.dataset.fillPassword;
      email.removeAttribute("aria-invalid");
      password.removeAttribute("aria-invalid");
      const submit = email.form.querySelector("button[type=submit]");
      submit.focus();
      announce(`Filled in ${button.dataset.fillEmail}. Press Log in.`);
    });
  }

  // ---------------------------------------------------------------- shop filters

  // Ticking a filter, picking a sort or taking a filter away shows the new list at once:
  // the page asks the server for itself with the new filters and swaps in the results. The rest
  // of the page stays where it is, and the address changes, so a reload or a shared link shows
  // the same list. If anything goes wrong, the browser simply loads that address.
  const shopForm = document.getElementById("shop-filters");
  if (shopForm && window.fetch && window.DOMParser) {
    const still = window.matchMedia("(prefers-reduced-motion: reduce)");
    let asking = null;  // the request on its way, stopped if another change comes first

    const filterAddress = () => {
      const kept = new URLSearchParams();
      for (const [key, value] of new FormData(shopForm)) {  // the Sort menu too (form="shop-filters")
        if (value && !(key === "sort" && value === "popular")) kept.append(key, value);
      }
      const query = kept.toString();
      return addressOf(shopForm) + (query ? `?${query}` : "");
    };

    const showList = async (address) => {
      const results = document.querySelector("[data-shop-results]");
      if (asking) asking.abort();
      asking = new AbortController();
      results.setAttribute("aria-busy", "true");
      let page;
      try {
        const response = await fetch(address, { signal: asking.signal, credentials: "same-origin" });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        page = new DOMParser().parseFromString(await response.text(), "text/html");
      } catch (error) {
        if (error.name !== "AbortError") window.location.assign(address);
        return;
      }
      const fresh = page.querySelector("[data-shop-results]");
      if (!fresh) {
        window.location.assign(address);
        return;
      }
      const focused = results.contains(document.activeElement) ? document.activeElement : null;
      results.replaceWith(fresh);
      history.replaceState(history.state, "", address);
      document.title = page.title;

      // The filters match the new list (a chip that was taken away unticks its box).
      const twin = page.getElementById("shop-filters");
      for (const box of shopForm.querySelectorAll("input[type=checkbox], input[type=radio]")) {
        const same = twin && twin.querySelector(`input[name="${box.name}"][value="${CSS.escape(box.value)}"]`);
        box.checked = Boolean(same && same.checked);
      }
      for (const field of shopForm.querySelectorAll("input[type=number]")) {  // 60 to 20 comes back as 20 to 60
        const same = twin && twin.querySelector(`input[name="${field.name}"]`);
        if (same && document.activeElement !== field) field.value = same.value;
      }
      for (const part of ["[data-filter-count]", "[data-filters-done]"]) {  // "2 in use", "Show 24 products"
        const old = document.querySelector(part);
        const changed = page.querySelector(part);
        if (old && changed) old.textContent = changed.textContent;
        if (old && changed) old.hidden = changed.hidden;
      }

      // Keep the keyboard where it was: on the Sort menu, or on the heading if a chip went away.
      if (focused) {
        const again = focused.name && fresh.querySelector(`[name="${focused.name}"]`);
        (again || fresh.querySelector("#results-title")).focus();
      }
      announce(fresh.querySelector("#results-title").textContent.trim());
      // The page doesn't move, so you can tick another box straight away.
    };

    shopForm.addEventListener("submit", (event) => {
      event.preventDefault();
      showList(filterAddress());
    });
    document.addEventListener("change", (event) => {  // the Sort menu belongs to the form too
      const field = event.target;
      if (field.form !== shopForm) return;
      // A price range to pick and one typed in are either-or.
      if (field.name === "price") shopForm.querySelectorAll("input[type=number]").forEach((f) => { f.value = ""; });
      if (field.type === "number") shopForm.querySelectorAll("input[name=price]").forEach((r) => { r.checked = false; });
      showList(filterAddress());
    });
    document.addEventListener("click", (event) => {  // "Show 24 products" on a phone
      const done = event.target.closest("a[data-filters-done]");
      if (!done) return;
      event.preventDefault();
      const panel = done.closest("details");
      if (panel) panel.open = false;
      const heading = document.getElementById("results-title");
      heading.scrollIntoView({ block: "start", behavior: still.matches ? "auto" : "smooth" });
      heading.focus({ preventScroll: true });
    });
    document.addEventListener("click", (event) => {  // the chips and "Clear filters"
      const link = event.target.closest("a[data-shop-link]");
      if (!link || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      showList(link.href);
    });
  }

  // On a computer the filters have room in the side column: open them.
  const filters = document.querySelector("details[data-filters]");
  const wide = window.matchMedia("(min-width: 900px)");
  if (filters && wide.matches) filters.open = true;

  // On a phone the categories are a row that scrolls sideways: start it at the one you're in.
  const chosen = document.querySelector(".category-nav li [aria-current]");
  if (chosen) {
    const row = chosen.closest("ul");
    if (row.scrollWidth > row.clientWidth) row.scrollLeft = chosen.parentElement.offsetLeft - 16;
  }

  // ---------------------------------------------------------------- the Categories menu

  // It closes when you click outside it or press Escape (focus goes back to its button).
  for (const menu of document.querySelectorAll("details[data-menu]")) {
    document.addEventListener("click", (event) => {
      if (menu.open && !menu.contains(event.target)) menu.open = false;
    });
    menu.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && menu.open) {
        menu.open = false;
        menu.querySelector("summary").focus();
      }
    });
  }

  // ---------------------------------------------------------------- rows that scroll sideways

  // Home's banners and shelves scroll by swipe, trackpad or keyboard on their own. This adds
  // the arrows (shown with a mouse, only when there is more that way) and the banners' dots.
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
  for (const root of document.querySelectorAll("[data-scroller]")) {
    const track = root.querySelector("[data-scroller-track]");
    if (!track) continue;
    const prev = root.querySelector('[data-scroll="-1"]');
    const next = root.querySelector('[data-scroll="1"]');
    const dots = root.querySelector("[data-dots]");
    const slides = dots ? [...track.children] : [];
    const poster = track.querySelector(".shelf-poster");
    const step = () => (track.clientWidth - (poster && getComputedStyle(poster).position === "sticky" ? poster.offsetWidth : 0)) * 0.85;
    const go = (left) => track.scrollBy({ left, behavior: calm.matches ? "auto" : "smooth" });

    const buttons = slides.map((slide, i) => {
      const dot = document.createElement("button");
      dot.type = "button";
      dot.setAttribute("aria-label", `Show offer ${i + 1} of ${slides.length}`);
      dot.addEventListener("click", () => track.scrollTo({
        left: slide.offsetLeft - slides[0].offsetLeft,
        behavior: calm.matches ? "auto" : "smooth",
      }));
      dots.append(dot);
      return dot;
    });

    let queued = false;
    const update = () => {
      queued = false;
      const end = track.scrollWidth - track.clientWidth;
      if (prev) prev.hidden = track.scrollLeft <= 4;
      if (next) next.hidden = track.scrollLeft >= end - 4;
      if (dots) {
        dots.hidden = end <= 4;
        // The current slide: the one whose left edge is nearest the row's left edge.
        const left = track.scrollLeft + slides[0].offsetLeft;
        let current = 0;
        slides.forEach((slide, i) => {
          if (Math.abs(slide.offsetLeft - left) < Math.abs(slides[current].offsetLeft - left)) current = i;
        });
        if (track.scrollLeft >= end - 4) current = slides.length - 1;
        buttons.forEach((dot, i) => dot.setAttribute("aria-current", String(i === current)));
      }
    };
    const queue = () => {
      if (!queued) {
        queued = true;
        requestAnimationFrame(update);
      }
    };
    track.addEventListener("scroll", queue, { passive: true });
    window.addEventListener("resize", queue);
    if (prev) prev.addEventListener("click", () => go(-step()));
    if (next) next.addEventListener("click", () => go(step()));
    update();
  }
})();
