let menuItems = [];
let cart = [];
let orders = [];
let activeCategory = "All";
let orderMode = "Delivery";
let paymentMethod = "UPI";
let customTarget = null;
let customState = { sugar: "Normal Sugar", addon: "Standard" };
let apiMode = false;

const LS_ORDERS_KEY = "baba_tea_orders_v1";
const LS_STOCK_KEY = "baba_tea_stock_v1";

window.addEventListener("DOMContentLoaded", async () => {
  setTimeout(() => {
    const splash = document.getElementById("splash-screen");
    if (splash) splash.classList.add("fade-out");
  }, 1400);

  await loadMenu();
  await loadOrders();
  setInterval(loadOrders, 5000);
});

async function loadMenu() {
  try {
    const res = await fetch("./api/menu");
    if (res.ok) {
      const data = await res.json();
      if (Array.isArray(data.items) && data.items.length) {
        apiMode = true;
        menuItems = data.items;
        renderCategories();
        renderMenu();
        renderKitchenMenu();
        return;
      }
    }
  } catch (_) {}

  // Static fallback (GitHub Pages mode)
  apiMode = false;
  const res = await fetch("./menu.json");
  const items = await res.json();
  const stockMap = JSON.parse(localStorage.getItem(LS_STOCK_KEY) || "{}");
  menuItems = items.map((it) => ({
    ...it,
    in_stock: stockMap[it.id] !== undefined ? stockMap[it.id] : it.in_stock,
  }));
  renderCategories();
  renderMenu();
  renderKitchenMenu();
}

async function loadOrders() {
  if (apiMode) {
    try {
      const res = await fetch("./api/orders");
      if (res.ok) {
        const data = await res.json();
        orders = data.orders || [];
        renderTracker();
        renderKitchenOrders();
        return;
      }
    } catch (_) {}
  }
  orders = JSON.parse(localStorage.getItem(LS_ORDERS_KEY) || "[]");
  renderTracker();
  renderKitchenOrders();
}

function switchView(view) {
  ["customer", "tracker", "kitchen"].forEach((v) => {
    document.getElementById(`view-${v}`).classList.toggle("hidden", v !== view);
    document.getElementById(`tab-${v}`).classList.toggle("active", v === view);
  });
  document.getElementById("customer-controls").classList.toggle("hidden", view !== "customer");
  updateCartBar();
}

function setOrderMode(mode) {
  orderMode = mode;
  document.querySelectorAll(".service-pill").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.mode === mode);
  });
  const locInput = document.getElementById("cust-loc");
  if (mode === "Dine-In") locInput.placeholder = "Table No. (e.g. Table 4)";
  else if (mode === "Delivery") locInput.placeholder = "डिलीवरी पता / लोकेशन";
  else locInput.placeholder = "Pickup Time (e.g. 15 mins में)";
}

function renderCategories() {
  const cats = ["All", ...new Set(menuItems.map((i) => i.category))];
  const bar = document.getElementById("category-bar");
  bar.innerHTML = cats
    .map(
      (c) =>
        `<button class="cat-pill ${c === activeCategory ? "active" : ""}" onclick="selectCategory('${c.replace(/'/g, "\\'")}')">${c}</button>`
    )
    .join("");
}

function selectCategory(cat) {
  activeCategory = cat;
  renderCategories();
  renderMenu();
}

function renderMenu() {
  const q = (document.getElementById("search-input").value || "").trim().toLowerCase();
  const filtered = menuItems.filter((item) => {
    const catOk = activeCategory === "All" || item.category === activeCategory;
    const qOk =
      !q ||
      item.name.toLowerCase().includes(q) ||
      item.category.toLowerCase().includes(q);
    return catOk && qOk;
  });

  const list = document.getElementById("menu-list");
  if (!filtered.length) {
    list.innerHTML = `<div class="order-card muted">कोई आइटम नहीं मिला।</div>`;
    return;
  }

  let html = "";
  let lastCat = "";
  filtered.forEach((item) => {
    if (activeCategory === "All" && item.category !== lastCat) {
      html += `<div class="cat-heading">${item.category}</div>`;
      lastCat = item.category;
    }
    const qty = getItemQty(item.id);
    const outClass = item.in_stock ? "" : "out";
    let actionHtml = `<span class="muted">Out of stock</span>`;
    if (item.in_stock) {
      if (qty > 0 && !item.customizable) {
        actionHtml = `
          <div class="qty-stepper">
            <button onclick="changeSimpleQty(${item.id}, -1)">−</button>
            <span>${qty}</span>
            <button onclick="changeSimpleQty(${item.id}, 1)">+</button>
          </div>`;
      } else {
        actionHtml = `<button class="add-btn" onclick="handleAdd(${item.id})">${qty > 0 ? `ADD (${qty})` : "ADD +"}</button>`;
      }
    }
    html += `
      <div class="menu-card ${outClass}">
        <div class="menu-info">
          <div class="badge-row">
            <span class="veg-box"></span>
            ${item.bestseller ? `<span class="bestseller-tag">★ Bestseller</span>` : ""}
            <span class="muted">${item.rating} ★</span>
          </div>
          <div class="menu-name">${item.name}</div>
          <div class="menu-price">₹${item.price}</div>
          <div class="menu-desc">${item.category}</div>
        </div>
        <div class="menu-right">
          <img src="${item.image_url}" alt="${item.name}" class="item-photo" loading="lazy" />
          ${actionHtml}
          ${item.customizable && item.in_stock ? `<span class="custom-hint">Customizable</span>` : ""}
        </div>
      </div>
    `;
  });
  list.innerHTML = html;
}

function getItemQty(id) {
  return cart.filter((c) => c.id === id).reduce((s, c) => s + c.qty, 0);
}

function handleAdd(id) {
  const item = menuItems.find((i) => i.id === id);
  if (!item || !item.in_stock) return;
  if (item.customizable) {
    customTarget = item;
    customState = { sugar: "Normal Sugar", addon: "Standard" };
    document.getElementById("custom-item-name").textContent = item.name;
    document.getElementById("custom-item-price").textContent = `₹${item.price}`;
    document.querySelectorAll("#opt-sugar .chip").forEach((c, idx) => c.classList.toggle("active", idx === 0));
    document.querySelectorAll("#opt-addon .chip").forEach((c, idx) => c.classList.toggle("active", idx === 0));
    document.getElementById("custom-modal").classList.remove("hidden");
  } else {
    addToCart(item, "");
  }
}

function selectChip(btn, group, val) {
  btn.parentElement.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
  btn.classList.add("active");
  if (group === "sugar") customState.sugar = val;
  if (group === "addon") customState.addon = val;
}

function confirmCustomAdd() {
  if (!customTarget) return;
  const note = `${customState.sugar}, ${customState.addon}`;
  addToCart(customTarget, note);
  closeCustomModal();
}

function closeCustomModal() {
  document.getElementById("custom-modal").classList.add("hidden");
  customTarget = null;
}

function addToCart(item, note) {
  const key = `${item.id}::${note}`;
  const existing = cart.find((c) => c.key === key);
  if (existing) existing.qty += 1;
  else cart.push({ key, id: item.id, name: item.name, price: item.price, note, qty: 1 });
  renderMenu();
  updateCartBar();
}

function changeSimpleQty(id, delta) {
  const idx = cart.findIndex((c) => c.id === id);
  if (idx === -1) return;
  cart[idx].qty += delta;
  if (cart[idx].qty <= 0) cart.splice(idx, 1);
  renderMenu();
  updateCartBar();
}

function changeCartKeyQty(key, delta) {
  const idx = cart.findIndex((c) => c.key === key);
  if (idx === -1) return;
  cart[idx].qty += delta;
  if (cart[idx].qty <= 0) cart.splice(idx, 1);
  renderMenu();
  updateCartBar();
  renderCartModal();
}

function updateCartBar() {
  const bar = document.getElementById("cart-bar");
  const isCustomer = !document.getElementById("view-customer").classList.contains("hidden");
  const totalQty = cart.reduce((s, c) => s + c.qty, 0);
  const subtotal = cart.reduce((s, c) => s + c.price * c.qty, 0);
  if (!isCustomer || totalQty === 0) {
    bar.classList.add("hidden");
    return;
  }
  document.getElementById("cart-bar-count").textContent = `${totalQty} ITEM${totalQty > 1 ? "S" : ""}`;
  document.getElementById("cart-bar-total").textContent = `₹${subtotal} • FREE Delivery`;
  bar.classList.remove("hidden");
}

function openCartModal() {
  renderCartModal();
  document.getElementById("cart-modal").classList.remove("hidden");
}

function closeCartModal() {
  document.getElementById("cart-modal").classList.add("hidden");
}

function selectPay(btn, method) {
  btn.parentElement.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
  btn.classList.add("active");
  paymentMethod = method;
  document.getElementById("upi-box").classList.toggle("hidden", method !== "UPI");
}

function getCartTotal() {
  return cart.reduce((s, c) => s + c.price * c.qty, 0);
}

function payViaUpi() {
  const total = getCartTotal();
  if (!total) return;
  const upiLink = "upi:" + "//pay?pa=paytm.s20zz3s@pty&pn=Pradeep%20Jatav&am=" + total + "&cu=INR";
  window.location.href = upiLink;
}

function renderCartModal() {
  const wrap = document.getElementById("cart-items-wrap");
  if (!cart.length) {
    wrap.innerHTML = `<p class="muted">आपका कार्ट खाली है।</p>`;
    document.getElementById("bill-box").innerHTML = "";
    return;
  }
  wrap.innerHTML = cart
    .map(
      (c) => `
      <div class="cart-row">
        <div>
          <div style="font-weight:700;font-size:13.5px">${c.name}</div>
          ${c.note ? `<div class="muted" style="font-size:11px">${c.note}</div>` : ""}
          <div class="muted" style="font-size:12px">₹${c.price} × ${c.qty} = ₹${c.price * c.qty}</div>
        </div>
        <div class="qty-stepper" style="margin-top:0">
          <button onclick="changeCartKeyQty('${c.key.replace(/'/g, "\\'")}', -1)">−</button>
          <span>${c.qty}</span>
          <button onclick="changeCartKeyQty('${c.key.replace(/'/g, "\\'")}', 1)">+</button>
        </div>
      </div>
    `
    )
    .join("");

  const total = getCartTotal();
  document.getElementById("bill-box").innerHTML = `
    <div class="bill-line"><span>Item Total</span><span>₹${total}</span></div>
    <div class="bill-line"><span>Delivery Charges</span><span style="color:#16a34a;font-weight:700">FREE</span></div>
    <div class="bill-total"><span>To Pay</span><span>₹${total}</span></div>
  `;
}

async function placeOrder(sendWhatsapp) {
  if (!cart.length) return;
  const name = (document.getElementById("cust-name").value || "").trim();
  const phone = (document.getElementById("cust-phone").value || "").trim();
  const loc = (document.getElementById("cust-loc").value || "").trim();
  if (!name || !phone || !loc) {
    alert("कृपया अपना नाम, मोबाइल नंबर और लोकेशन/टेबल नंबर भरें।");
    return;
  }
  const itemsSnapshot = [...cart];
  const total = getCartTotal();
  const payload = {
    customer_name: name,
    customer_phone: phone,
    order_mode: orderMode,
    table_or_address: loc,
    payment_method: paymentMethod,
    items: itemsSnapshot,
  };

  let ok = false;
  if (apiMode) {
    const res = await fetch("./api/orders", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    ok = res.ok;
  } else {
    const now = Math.floor(Date.now() / 1000);
    const localOrders = JSON.parse(localStorage.getItem(LS_ORDERS_KEY) || "[]");
    localOrders.unshift({
      id: Date.now(),
      order_code: `BTS-${String(now % 10000).padStart(4, "0")}`,
      ...payload,
      subtotal: total,
      discount: 0,
      total,
      status: "Placed",
      created_at: now,
    });
    localStorage.setItem(LS_ORDERS_KEY, JSON.stringify(localOrders.slice(0, 50)));
    ok = true;
  }

  if (ok) {
    if (sendWhatsapp) {
      const lines = itemsSnapshot.map((i) => `${i.name}${i.note ? ` (${i.note})` : ""} x ${i.qty} = ₹${i.price * i.qty}`);
      const msg = `*Baba Tea Stall - New Order*%0A%0A${encodeURIComponent(lines.join("\n"))}%0A%0A*Total: ₹${total}*%0A🎉 *Delivery FREE*%0Aमोड: ${encodeURIComponent(orderMode)}%0Aनाम: ${encodeURIComponent(name)}%0Aमोबाइल: ${encodeURIComponent(phone)}%0Aलोकेशन: ${encodeURIComponent(loc)}`;
      const waBase = "https:" + "//wa.me/917440872021?text=";
      window.open(waBase + msg, "_blank");
    }
    cart = [];
    closeCartModal();
    renderMenu();
    updateCartBar();
    await loadOrders();
    switchView("tracker");
  }
}

function renderTracker() {
  const wrap = document.getElementById("tracker-list");
  if (!orders.length) {
    wrap.innerHTML = `<div class="order-card muted">अभी तक कोई ऑर्डर नहीं हुआ है। Order टैब से आइटम चुनें!</div>`;
    return;
  }
  const steps = ["Placed", "Preparing", "Ready", "Delivered"];
  wrap.innerHTML = orders
    .map((o) => {
      const idx = steps.indexOf(o.status);
      const itemsText = o.items.map((i) => `${i.qty}× ${i.name}`).join(", ");
      return `
        <div class="order-card">
          <div class="order-top">
            <span class="order-code">${o.order_code} • ${o.order_mode}</span>
            <span class="status-pill ${o.status}">${o.status}</span>
          </div>
          <div class="muted">${o.customer_name} • ${o.table_or_address} • ₹${o.total} (${o.payment_method})</div>
          <div style="font-size:12.5px;margin-top:6px">${itemsText}</div>
          <div class="stepper">
            ${steps.map((s, i) => `<div class="step ${i <= idx ? "done" : ""}">${s}</div>`).join("")}
          </div>
        </div>
      `;
    })
    .join("");
}

function renderKitchenOrders() {
  const stats = document.getElementById("kitchen-stats");
  const totalOrders = orders.length;
  const activeOrders = orders.filter((o) => o.status === "Placed" || o.status === "Preparing").length;
  const revenue = orders.filter((o) => o.status !== "Cancelled").reduce((s, o) => s + o.total, 0);
  stats.innerHTML = `
    <div class="stat-card"><div class="stat-val">${totalOrders}</div><div class="stat-lbl">Total Orders</div></div>
    <div class="stat-card"><div class="stat-val">${activeOrders}</div><div class="stat-lbl">Active Queue</div></div>
    <div class="stat-card"><div class="stat-val">₹${revenue}</div><div class="stat-lbl">Revenue</div></div>
  `;

  const wrap = document.getElementById("kitchen-orders");
  if (!orders.length) {
    wrap.innerHTML = `<div class="order-card muted">नए ऑर्डर का इंतज़ार है...</div>`;
    return;
  }
  wrap.innerHTML = orders
    .map((o) => {
      const itemsText = o.items.map((i) => `${i.qty}× ${i.name}${i.note ? ` (${i.note})` : ""}`).join("<br>");
      return `
        <div class="order-card">
          <div class="order-top">
            <span class="order-code">${o.order_code} — ${o.customer_name}</span>
            <span class="status-pill ${o.status}">${o.status}</span>
          </div>
          <div class="muted">${o.order_mode} • ${o.table_or_address} • ₹${o.total}</div>
          <div style="font-size:12.5px;margin-top:6px;line-height:1.45">${itemsText}</div>
          <div class="kitchen-actions">
            <button class="btn-ghost" onclick="setOrderStatus(${o.id}, 'Preparing')">Preparing</button>
            <button class="btn-ghost" onclick="setOrderStatus(${o.id}, 'Ready')">Ready</button>
            <button class="btn-ghost" onclick="setOrderStatus(${o.id}, 'Delivered')">Delivered</button>
          </div>
        </div>
      `;
    })
    .join("");
}

function renderKitchenMenu() {
  const wrap = document.getElementById("kitchen-menu");
  wrap.innerHTML = menuItems
    .map(
      (m) => `
      <div class="order-card" style="display:flex;justify-content:space-between;align-items:center;gap:10px">
        <div style="display:flex;align-items:center;gap:10px">
          <img src="${m.image_url}" alt="${m.name}" class="kitchen-thumb" loading="lazy" />
          <div>
            <div style="font-weight:700;font-size:13.5px">${m.name}</div>
            <div class="muted">₹${m.price} • ${m.category}</div>
          </div>
        </div>
        <button class="btn-ghost" onclick="toggleStock(${m.id}, ${m.in_stock ? 0 : 1})">
          ${m.in_stock ? "✅ In Stock" : "❌ Out"}
        </button>
      </div>
    `
    )
    .join("");
}

async function setOrderStatus(id, status) {
  if (apiMode) {
    await fetch("./api/orders/status", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id, status }),
    });
  } else {
    const localOrders = JSON.parse(localStorage.getItem(LS_ORDERS_KEY) || "[]");
    const target = localOrders.find((o) => o.id === id);
    if (target) target.status = status;
    localStorage.setItem(LS_ORDERS_KEY, JSON.stringify(localOrders));
  }
  await loadOrders();
}

async function toggleStock(id, inStock) {
  if (apiMode) {
    await fetch("./api/menu/toggle", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id, in_stock: Boolean(inStock) }),
    });
  } else {
    const stockMap = JSON.parse(localStorage.getItem(LS_STOCK_KEY) || "{}");
    stockMap[id] = inStock ? 1 : 0;
    localStorage.setItem(LS_STOCK_KEY, JSON.stringify(stockMap));
  }
  await loadMenu();
}
