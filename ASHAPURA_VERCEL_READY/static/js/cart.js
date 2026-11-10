/**
 * ============================================================================
 * ASHAPURA JEWELS - CART & CHECKOUT JAVASCRIPT (cart.js)
 * ============================================================================
 * Description: Client-side shopping bag state (stored in localStorage),
 *              live count badges, dynamic free shipping calculation (>= ₹499),
 *              booking amount logic, mandatory WhatsApp validation, and
 *              order submission.
 * ============================================================================
 */

const CART_STORAGE_KEY = "ashapura_cart";

/**
 * Load cart items from localStorage
 */
function loadCart() {
  try {
    return JSON.parse(localStorage.getItem(CART_STORAGE_KEY) || "[]");
  } catch (e) {
    return [];
  }
}

/**
 * Save cart items to localStorage and update badge
 */
function saveCart(items) {
  localStorage.setItem(CART_STORAGE_KEY, JSON.stringify(items));
  paintCount();
}

/**
 * Add a piece to bag
 */
function addToCart(product, qty = 1) {
  const cart = loadCart();
  const existing = cart.find((item) => item.id === product.id);
  if (existing) {
    existing.qty += qty;
  } else {
    cart.push({ ...product, qty });
  }
  saveCart(cart);
}

/**
 * Update quantity of a specific item
 */
function updateQty(id, qty) {
  const updated = loadCart().map((item) =>
    item.id === id ? { ...item, qty: Math.max(1, qty) } : item
  );
  saveCart(updated);
}

/**
 * Remove an item from the bag
 */
function removeItem(id) {
  const updated = loadCart().filter((item) => item.id !== id);
  saveCart(updated);
}

/**
 * Format number to Indian Rupee (₹)
 */
function inr(amount) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(Number(amount) || 0);
}

/**
 * Update the header badge counter
 */
function paintCount() {
  const badge = document.getElementById("bag-count");
  if (!badge) return;
  const count = loadCart().reduce((sum, item) => sum + item.qty, 0);
  badge.hidden = !count;
  badge.textContent = count;
}

/**
 * Render the /cart page dynamically
 */
function renderCartPage() {
  const root = document.getElementById("cart-root");
  if (!root) return;
  const cart = loadCart();

  if (!cart.length) {
    root.innerHTML = `
      <div class="cart-empty-state" style="text-align:center;padding:48px 16px;">
        <h1 style="font-size:36px;margin-bottom:12px;">Your bag is empty</h1>
        <p class="muted" style="max-width:400px;margin:0 auto 28px;">A necklace, a pair of jhumkis, a gold bangle — start with one piece you love.</p>
        <a class="btn gold" href="/shop">Browse the Collection &rarr;</a>
      </div>`;
    return;
  }

  const subtotal = cart.reduce((sum, item) => sum + item.price * item.qty, 0);
  const freeThreshold = Number(document.body.dataset.freeShipping) || 499;
  const defaultShipping = Number(document.body.dataset.shippingCharge) || 49;
  const shippingCharge = subtotal >= freeThreshold ? 0 : defaultShipping;
  const total = subtotal + shippingCharge;

  root.innerHTML = `
    <div class="cart-page-wrap">
      <div class="eyebrow">Your Selection</div>
      <h1 style="margin:0 0 24px;">Shopping Bag</h1>
      <div class="cart-items-container">
        ${cart
          .map(
            (item) => `
          <div class="cart-row">
            <img src="${item.image || '/static/favicon.svg'}" alt="${item.name}">
            <div>
              <h3 style="margin:0 0 6px;">${item.name}</h3>
              <div class="muted small-phone" style="margin-bottom:8px;">Unit Price: ${inr(item.price)}</div>
              <button class="chip" data-remove="${item.id}" style="padding:4px 0;color:#cf1322;">Remove piece &times;</button>
            </div>
            <div class="qty" style="margin:0">
              <button type="button" data-qty="${item.id}" data-delta="-1" aria-label="Decrease quantity">&minus;</button>
              <span>${item.qty}</span>
              <button type="button" data-qty="${item.id}" data-delta="1" aria-label="Increase quantity">&plus;</button>
            </div>
            <strong style="font-size:16px;">${inr(item.price * item.qty)}</strong>
          </div>`
          )
          .join("")}
      </div>

      <div class="cart-summary-box" style="margin-top:36px;border-top:2px solid var(--ink);padding-top:24px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:16px;">
        <div>
          <span class="muted" style="text-transform:uppercase;font-size:11px;letter-spacing:0.1em;display:block;">Estimated Total</span>
          <div style="font-size:28px;font-family:'Cormorant Garamond',serif;font-weight:600;color:var(--gold-deep);">${inr(total)}</div>
          <span class="muted" style="font-size:12px;">
            ${shippingCharge === 0 ? "🚚 Free Delivery on this order" : `Standard Shipping: ${inr(shippingCharge)} (Free on orders ₹${freeThreshold}+)`}
          </span>
        </div>
        <div style="display:flex;gap:12px;flex-wrap:wrap;">
          <a class="btn ghost" href="/shop">&larr; Continue Shopping</a>
          <a class="btn gold" href="/checkout">Proceed to Checkout &rarr;</a>
        </div>
      </div>
    </div>`;

  // Attach delete handlers
  root.querySelectorAll("[data-remove]").forEach((btn) => {
    btn.onclick = () => {
      removeItem(btn.dataset.remove);
      renderCartPage();
    };
  });

  // Attach quantity handlers
  root.querySelectorAll("[data-qty]").forEach((btn) => {
    btn.onclick = () => {
      const item = loadCart().find((i) => i.id === btn.dataset.qty);
      if (!item) return;
      const next = item.qty + Number(btn.dataset.delta);
      if (next < 1) removeItem(item.id);
      else updateQty(item.id, next);
      renderCartPage();
    };
  });
}

/**
 * Handle checkout submission and calculations
 */
async function bindCheckout() {
  const form = document.getElementById("checkout-form");
  if (!form) return;
  const cart = loadCart();

  if (!cart.length) {
    const container = document.getElementById("retail-checkout-container");
    if (container) {
      container.innerHTML = `
        <div style="text-align:center;padding:36px 0;">
          <h1>Your bag is empty</h1>
          <p class="muted">Add pieces to your bag before checking out.</p>
          <a href="/shop" class="btn gold">Browse Jewellery &rarr;</a>
        </div>`;
    }
    return;
  }

  // Live Calculation Function (Requirements 1 & 2)
  function recalcCheckoutSummary() {
    const subtotal = cart.reduce((sum, item) => sum + item.price * item.qty, 0);
    const freeThreshold = Number(document.body.dataset.freeShipping) || 499;
    const defaultShipping = Number(document.body.dataset.shippingCharge) || 49;
    const defaultCodShipping = 69;

    const stateSelect = document.getElementById("customer-state");
    const selectedOpt = stateSelect && stateSelect.selectedOptions ? stateSelect.selectedOptions[0] : null;

    const regCharge = selectedOpt && selectedOpt.dataset.reg ? Number(selectedOpt.dataset.reg) : defaultShipping;
    const codCharge = selectedOpt && selectedOpt.dataset.cod ? Number(selectedOpt.dataset.cod) : defaultCodShipping;
    const isFreeEligible = selectedOpt && selectedOpt.dataset.free ? selectedOpt.dataset.free === "1" : true;

    const activePaymentMethod = (form.querySelector('input[name="paymentMethod"]:checked') || {}).value || "COD";

    let shippingCharge = 0;
    if (activePaymentMethod === "COD") {
      shippingCharge = codCharge;
    } else {
      if (subtotal >= freeThreshold && isFreeEligible) {
        shippingCharge = 0;
      } else {
        shippingCharge = regCharge;
      }
    }

    const total = subtotal + shippingCharge;

    // Advance Booking / Advance Payment calculation
    const bookingEnabled = document.body.dataset.bookingEnabled === "1";
    const bookingType = document.body.dataset.bookingType || "percentage";
    const bookingVal = Number(document.body.dataset.bookingValue) || 10;

    let advanceAmount = 0;
    if (bookingType === "fixed") {
      advanceAmount = Math.min(total, bookingVal);
    } else {
      advanceAmount = Math.round((total * bookingVal) / 100);
    }
    if (advanceAmount <= 0) {
      advanceAmount = Math.min(total, Math.round(total * 0.10) || 100);
    }

    if (activePaymentMethod === "UPI" && !bookingEnabled) {
      advanceAmount = total;
    }

    const remainingBalance = Math.max(0, total - advanceAmount);

    // Update DOM Summary Breakdown
    const subtotalEl = document.getElementById("summary-subtotal");
    const shippingEl = document.getElementById("summary-shipping");
    const bookingEl = document.getElementById("summary-booking");
    const remainingEl = document.getElementById("summary-remaining");
    const totalEl = document.getElementById("summary-total");

    if (subtotalEl) subtotalEl.textContent = inr(subtotal);
    if (shippingEl) {
      if (shippingCharge === 0) {
        shippingEl.textContent = "FREE";
        shippingEl.style.color = "#389e0d";
      } else {
        const stateTag = selectedOpt && selectedOpt.value ? ` (${selectedOpt.value})` : "";
        shippingEl.textContent = inr(shippingCharge) + stateTag;
        shippingEl.style.color = "inherit";
      }
    }
    if (bookingEl) bookingEl.textContent = inr(advanceAmount);
    if (remainingEl) remainingEl.textContent = inr(remainingBalance);
    if (totalEl) totalEl.textContent = inr(total);

    // Update UPI QR Code display amounts
    const qrAdvEl = document.getElementById("qr-advance-amount");
    const qrRemEl = document.getElementById("qr-remaining-amount");
    const qrRemLabel = document.getElementById("qr-remaining-label");

    if (qrAdvEl) qrAdvEl.textContent = inr(advanceAmount);
    if (qrRemEl) qrRemEl.textContent = inr(remainingBalance);
    if (qrRemLabel) {
      qrRemLabel.textContent = activePaymentMethod === "COD" ? "Remaining Balance (COD)" : "Remaining Balance";
    }

    return { subtotal, shippingCharge, total, advanceAmount, remainingBalance };
  }

  window.recalcCheckoutSummary = recalcCheckoutSummary;
  recalcCheckoutSummary();

  // Attach state select change event
  const stateSelect = document.getElementById("customer-state");
  if (stateSelect) {
    stateSelect.addEventListener("change", () => {
      stateSelect.style.borderColor = "";
      recalcCheckoutSummary();
    });
  }

  // Form submission handler
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const err = document.getElementById("checkout-error");
    if (err) err.textContent = "";

    const submitBtn = form.querySelector('button[type="submit"]');

    // Validate Mandatory State Selection (Requirement 1)
    const stateInput = document.getElementById("customer-state");
    const stateValue = (stateInput ? stateInput.value : "").trim();
    if (!stateValue) {
      if (err) err.textContent = "Please select your Indian delivery State / UT.";
      if (stateInput) {
        stateInput.focus();
        stateInput.style.borderColor = "#cf1322";
      }
      return;
    }

    // Validate Mandatory WhatsApp Number (Feature 5)
    const whatsappInput = document.getElementById("customer-whatsapp");
    const waValue = (whatsappInput ? whatsappInput.value : "").trim();
    const digitsOnly = waValue.replace(/\D/g, "");

    if (!waValue || digitsOnly.length < 10) {
      if (err) {
        err.textContent = "Please enter a valid 10-digit WhatsApp number. This is mandatory for delivery updates.";
      }
      if (whatsappInput) {
        whatsappInput.focus();
        whatsappInput.style.borderColor = "#cf1322";
      }
      return;
    }

    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = "Placing Order...";
    }

    const formData = Object.fromEntries(new FormData(form).entries());

    try {
      const res = await fetch("/api/orders", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          orderType: formData.orderType || "retail",
          paymentMethod: formData.paymentMethod || "COD",
          customer: {
            name: formData.name,
            phone: formData.phone,
            whatsapp: waValue,
            email: formData.email,
            address: formData.address,
            city: formData.city,
            state: stateValue,
            pincode: formData.pincode,
          },
          notes: formData.notes,
          items: cart.map((i) => ({ id: i.id, name: i.name, qty: i.qty })),
        }),
      });

      const body = await res.json();
      if (!res.ok) throw new Error(body.error || "Could not place order");

      localStorage.removeItem(CART_STORAGE_KEY);
      location.href = "/order/" + body.id;
    } catch (ex) {
      if (err) err.textContent = ex.message;
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = "Confirm & Place Order →";
      }
    }
  });
}

/**
 * Bind product page quantity and Add to Bag button
 */
function bindProduct() {
  const btn = document.getElementById("add-to-bag");
  if (!btn) return;
  const qtyEl = document.getElementById("qty");
  const minusBtn = document.getElementById("qty-minus");
  const plusBtn = document.getElementById("qty-plus");

  if (minusBtn && qtyEl) {
    minusBtn.onclick = () => {
      qtyEl.textContent = Math.max(1, Number(qtyEl.textContent) - 1);
    };
  }
  if (plusBtn && qtyEl) {
    plusBtn.onclick = () => {
      qtyEl.textContent = Number(qtyEl.textContent) + 1;
    };
  }

  btn.onclick = () => {
    addToCart(
      {
        id: btn.dataset.id,
        name: btn.dataset.name,
        price: Number(btn.dataset.price),
        image: btn.dataset.image,
      },
      Number(qtyEl ? qtyEl.textContent : 1)
    );
    location.href = "/cart";
  };
}

// Initialize on DOM load
document.addEventListener("DOMContentLoaded", () => {
  paintCount();
  bindProduct();
  renderCartPage();
  bindCheckout();
});
