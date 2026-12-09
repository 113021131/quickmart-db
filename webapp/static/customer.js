/* QuickMart customer app: what JavaScript adds. Every form also works without it, by
   reloading the page; with it, the page stays where it is.

   - Add to cart: the cart count in the top bar changes in place.
   - The cart's + / − / remove buttons: the cart updates in place, the focus stays put.
   - Check out: the address field and the total follow the choice of pickup or delivery.
   - Log in: Show/Hide password, and "Fill in" for the demo accounts.
   - Shop: the "In stock" box filters at once; on a computer the filters start open.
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
  const sendNormally = (form) => HTMLFormElement.prototype.submit.call(form);

  async function post(form) {
    const response = await fetch(addressOf(form), {
      method: "POST",
      body: new FormData(form),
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
    const doc = await live.fetchPage(true);
    const fresh = doc.getElementById("cart-view");
    if (!fresh) throw new Error("No cart in the answer");
    view.replaceChildren(...fresh.childNodes);
    live.swapSql(doc);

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
    await live.refresh({ sql: true, toEnd: true });  // your message, and the SQL that saved it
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
    if (form.matches("[data-add]")) {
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

  for (const box of document.querySelectorAll("input[type=checkbox][data-autosubmit]")) {
    box.addEventListener("change", () => {
      if (box.form.requestSubmit) box.form.requestSubmit();
      else box.form.submit();
    });
  }

  // On a computer the filters have room in the side column: open them.
  const filters = document.querySelector("details.filters");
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
