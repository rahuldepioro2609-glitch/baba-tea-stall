let menuItems = [];
let cart = [];
let orders = [];
let publicCoupons = [];
let ownerCoupons = [];
let storeSettings = {
  store_name: "Foodie Baba",
  is_open: true,
  prep_time: "20–25 mins",
  delivery_fee: 0,
  banner_text: "☕ Direct Cafe Order — Zero Platform Fees",
  upi_id: "paytm.s3g26re@pty",
  whatsapp_number: "917440872021",
  avg_rating: 4.9,
  reviews_count: 0,
};

let activeCategory = "All";
let quickFilter = "all";
let orderMode = "Dine-In";
let paymentMethod = "UPI";
let appliedCoupon = { code: "", discount: 0 };
let useCoinsInCart = false;
let customTarget = null;
let detailTarget = null;
let customState = { sugar: "Normal Sugar", addon: "Standard" };
let apiMode = false;
let toastTimer = null;
let kitchenOrderFilter = "active";
let soundEnabled = true;
let lastKnownOrderCount = -1;
let pendingOtpPhone = "";
let pendingOtpNeedsName = false;
let resendTimer = null;
let selectedRating = 5;

const LS_ORDERS_KEY = "foodie_baba_orders_v1";
const LS_STOCK_KEY = "foodie_baba_stock_v1";
const LS_SAVED_KEY = "foodie_baba_saved_v1";
const LS_AREA_KEY = "foodie_baba_area_v1";
const LS_AUTH_TOKEN = "foodie_baba_auth_token";
const LS_THEME_KEY = "foodie_baba_theme";

let authToken = localStorage.getItem(LS_AUTH_TOKEN) || "";
let currentUser = null;
let savedIds = new Set(JSON.parse(localStorage.getItem(LS_SAVED_KEY) || "[]"));
let pendingNewPhoto = "";
let pendingEditPhoto = "";
let searchPlaceholderTimer = null;
let deferredInstallPrompt = null;
let latestAnalyticsData = null;
let lastOrderStatuses = {};
let lastConfirmedOrder = null;

function isAdminUser() {
  return Boolean(currentUser && currentUser.is_admin);
}

function adminHeaders(withJson = true) {
  const h = {};
  if (withJson) h["Content-Type"] = "application/json";
  if (authToken) h.Authorization = `Bearer ${authToken}`;
  return h;
}

function esc(v) {
  return String(v == null ? "" : v)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function showToast(msg) {
  const el = document.getElementById("z-toast");
  if (!el) return;
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 2400);
}

function playNewOrderBeep() {
  if (!soundEnabled) return;
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(880, ctx.currentTime);
    osc.frequency.exponentialRampToValueAtTime(1174, ctx.currentTime + 0.15);
    gain.gain.setValueAtTime(0.18, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.45);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.45);
  } catch (_) {}
}

function toggleOrderSound() {
  soundEnabled = !soundEnabled;
  const btn = document.getElementById("sound-toggle-btn");
  if (btn) btn.textContent = soundEnabled ? "🔔 Alert ON" : "🔕 Muted";
}

/* ================= MOBILE NUMBER + OTP AUTH ================= */
async function loadCurrentUser() {
  if (!authToken) {
    currentUser = null;
    updateAuthUI();
    return;
  }
  try {
    const res = await fetch("./api/auth/me", {
      headers: { Authorization: `Bearer ${authToken}` },
    });
    if (res.ok) {
      const data = await res.json();
      currentUser = data.user || null;
      prefillUserFields();
    } else if (res.status === 401) {
      authToken = "";
      currentUser = null;
      localStorage.removeItem(LS_AUTH_TOKEN);
    }
  } catch (_) {}
  updateAuthUI();
}

function prefillUserFields() {
  if (!currentUser) return;
  const nameEl = document.getElementById("cust-name");
  const phoneEl = document.getElementById("cust-phone");
  const locEl = document.getElementById("cust-loc");
  const trkEl = document.getElementById("tracker-phone-filter");
  if (nameEl && !nameEl.value && currentUser.name && currentUser.name !== "Foodie Guest") nameEl.value = currentUser.name;
  if (phoneEl && !phoneEl.value) phoneEl.value = currentUser.phone;
  if (locEl && !locEl.value && currentUser.address) locEl.value = currentUser.address;
  if (trkEl && !trkEl.value) trkEl.value = currentUser.phone;
}

function updateAuthUI() {
  const pill = document.getElementById("auth-nav-btn");
  if (pill) {
    if (currentUser) {
      const first = (currentUser.name || "User").split(" ")[0];
      pill.textContent = isAdminUser() ? `👨‍🍳 Admin` : `🪙 ${currentUser.coins || 0} • ${first}`;
      pill.classList.add("logged-in");
    } else {
      pill.textContent = "👤 Login";
      pill.classList.remove("logged-in");
    }
  }
  renderAccountView();
}

function renderAccountView() {
  if (!currentUser) return;
  const av = document.getElementById("acc-avatar");
  if (av) av.textContent = (currentUser.name || "F")[0].toUpperCase();
  const nm = document.getElementById("acc-name");
  if (nm) nm.textContent = currentUser.name || "Foodie Guest";
  const ph = document.getElementById("acc-phone");
  if (ph) ph.textContent = `+91 ${currentUser.phone}`;
  const cn = document.getElementById("acc-coins");
  if (cn) cn.textContent = currentUser.coins || 0;
  const oc = document.getElementById("acc-orders-cnt");
  if (oc) oc.textContent = currentUser.orders_count || 0;
  const sc = document.getElementById("acc-saved-cnt");
  if (sc) sc.textContent = savedIds.size;
  const en = document.getElementById("acc-edit-name");
  if (en) en.value = currentUser.name || "";
  const ea = document.getElementById("acc-edit-addr");
  const rc = document.getElementById("acc-ref-code");
  if (rc) rc.textContent = currentUser.referral_code || "FB----";
  if (ea) ea.value = currentUser.address || "";
}

function copyReferralCode() {
  const code = (currentUser && currentUser.referral_code) || "";
  if (!code) return;
  navigator.clipboard?.writeText(code).catch(() => {});
  showToast(`📋 Referral code copied: ${code}`);
}

function shareReferralWhatsapp() {
  const code = (currentUser && currentUser.referral_code) || "";
  if (!code) return;
  const link = `${window.location.origin}${window.location.pathname}?ref=${encodeURIComponent(code)}`;
  const text = `🍵 Foodie Baba se fresh Pure Veg khana order karo!
Mera referral code *${code}* use karo aur pehle login par *50 FREE Foodie Coins* pao (25 extra)!
${link}`;
  const waBase = "https:" + `//wa.me/?text=`;
  window.open(waBase + encodeURIComponent(text), "_blank");
}

function initReferralParam() {
  try {
    const params = new URLSearchParams(window.location.search);
    const ref = (params.get("ref") || "").trim().toUpperCase();
    if (!ref) return;
    sessionStorage.setItem("foodie_baba_ref", ref);
    const inp = document.getElementById("gate-ref-input");
    if (inp) inp.value = ref;
  } catch (_) {}
}

function renderTimeSpotlight() {
  const el = document.getElementById("smart-spotlight");
  if (!el) return;
  const hour = new Date().getHours();
  let title, sub, cat, cta;
  if (hour >= 6 && hour < 11) {
    title = "☀️ Subah ka Nashta & Chai";
    sub = "Garam Kulhad Chai, Poha & Paratha ready hain!";
    cat = "🍳 नाश्ता (Breakfast)";
    cta = "Breakfast ▸";
  } else if (hour >= 11 && hour < 16) {
    title = "🍛 Lunch Special Time";
    sub = "Fresh Shahi Paneer, Dal Fry, Roti & Combo Deals!";
    cat = "🔥 Combo Deals";
    cta = "Combos ▸";
  } else if (hour >= 16 && hour < 20) {
    title = "☕ Shaam ki Chai & Snacks";
    sub = "Masala Maggi, Momos, Chowmein & Cold Drinks!";
    cat = "🍜 चाइनीज़";
    cta = "Snacks ▸";
  } else {
    title = "🌙 Dinner & Desserts Craving";
    sub = "Fresh Pure Veg sabzi, Roti & Gulab Jamun order karein!";
    cat = "🧀 पनीर और स्पेशल सब्जियाँ";
    cta = "Dinner ▸";
  }
  el.innerHTML = `
    <div>
      <div class="z-spotlight-title">${title}</div>
      <div class="z-spotlight-sub">${sub}</div>
    </div>
    <button type="button" class="z-spotlight-cta" onclick="jumpToCategory('${cat.replace(/'/g, "\\'")}')">${cta}</button>`;
  el.classList.remove("hidden");
}

window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  deferredInstallPrompt = e;
  if (sessionStorage.getItem("fb_install_dismissed") !== "1") {
    document.getElementById("pwa-install-banner")?.classList.remove("hidden");
  }
});

async function triggerPwaInstall() {
  if (!deferredInstallPrompt) {
    showToast("Browser menu → 'Add to Home Screen' dabaye");
    return;
  }
  deferredInstallPrompt.prompt();
  const { outcome } = await deferredInstallPrompt.userChoice;
  deferredInstallPrompt = null;
  document.getElementById("pwa-install-banner")?.classList.add("hidden");
  if (outcome === "accepted") showToast("🎉 Foodie Baba installed!");
}

function dismissPwaBanner() {
  sessionStorage.setItem("fb_install_dismissed", "1");
  document.getElementById("pwa-install-banner")?.classList.add("hidden");
}

async function saveAccountProfile() {
  const name = (document.getElementById("acc-edit-name")?.value || "").trim();
  const address = (document.getElementById("acc-edit-addr")?.value || "").trim();
  if (!authToken) return;
  const res = await fetch("./api/auth/profile", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` },
    body: JSON.stringify({ name, address }),
  });
  if (res.ok) {
    const data = await res.json();
    currentUser = data.user;
    const cn = document.getElementById("cust-name");
    const cl = document.getElementById("cust-loc");
    if (cn) cn.value = currentUser.name;
    if (cl) cl.value = currentUser.address;
    updateAuthUI();
    showToast("💾 Profile saved!");
  }
}

function openCombosTab() {
  switchView("customer");
  const tc = document.getElementById("tab-customer");
  const tcb = document.getElementById("tab-combos");
  if (tc) tc.classList.remove("active");
  if (tcb) tcb.classList.add("active");
  jumpToCategory("🔥 Combo Deals");
}

function openSavedDishes() {
  switchView("customer");
  const btn = document.querySelector('#filter-bar .z-filter-chip[data-filter="saved"]');
  setQuickFilter("saved", btn);
  const bar = document.getElementById("filter-bar");
  if (bar) bar.scrollIntoView({ behavior: "smooth", block: "start" });
}

/* ================= FULL-SCREEN ZOMATO-STYLE LOGIN GATE ================= */
function setAppUnlocked(unlocked) {
  const shell = document.getElementById("app-shell");
  if (shell) shell.classList.toggle("hidden", !unlocked);
  if (unlocked) hideLoginGate();
  else showLoginGate();
}

function needsCustomerName(user) {
  if (!user || user.is_admin) return false;
  const nm = String(user.name || "").trim();
  return !nm || nm === "Foodie Guest";
}

function showGateNameStep() {
  const gate = document.getElementById("login-gate");
  const shell = document.getElementById("app-shell");
  if (shell) shell.classList.add("hidden");
  if (!gate) return;
  gate.classList.remove("hidden", "gate-exit");
  document.getElementById("gate-step-phone")?.classList.add("hidden");
  document.getElementById("gate-step-otp")?.classList.add("hidden");
  document.getElementById("gate-step-name")?.classList.remove("hidden");
  const ne = document.getElementById("gate-name-err");
  if (ne) ne.textContent = "";
  setTimeout(() => document.getElementById("gate-name-input")?.focus(), 60);
}

function showLoginGate() {
  const gate = document.getElementById("login-gate");
  const shell = document.getElementById("app-shell");
  if (shell) shell.classList.add("hidden");
  if (!gate) return;
  gate.classList.remove("hidden", "gate-exit");
  ["gate-login-err", "gate-signup-err", "gate-otp-err", "gate-forgot-err", "gate-reset-err"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.textContent = "";
  });
  switchGateTab("login");
}

function hideLoginGate() {
  const gate = document.getElementById("login-gate");
  if (!gate || gate.classList.contains("hidden")) return;
  gate.classList.add("gate-exit");
  setTimeout(() => gate.classList.add("hidden"), 320);
}

function openOwnerFromGate() {
  const shell = document.getElementById("app-shell");
  if (shell) shell.classList.remove("hidden");
  hideLoginGate();
  switchView("kitchen");
}

function backToCustomerLogin() {
  if (currentUser) {
    switchView("customer");
  } else {
    setAppUnlocked(false);
  }
}

let pendingAuthEmail = "";

function _hideAllGateSteps() {
  ["gate-step-login", "gate-step-signup", "gate-step-otp", "gate-step-forgot", "gate-step-reset"].forEach((id) => {
    document.getElementById(id)?.classList.add("hidden");
  });
}

function switchGateTab(mode) {
  _hideAllGateSteps();
  document.getElementById("gate-mode-tabs")?.classList.remove("hidden");
  document.getElementById("gate-tab-login")?.classList.toggle("active", mode === "login");
  document.getElementById("gate-tab-signup")?.classList.toggle("active", mode === "signup");
  document.getElementById(mode === "signup" ? "gate-step-signup" : "gate-step-login")?.classList.remove("hidden");
}

function gateBackToAuth() {
  clearInterval(resendTimer);
  switchGateTab("login");
}

function togglePw(inputId, btn) {
  const inp = document.getElementById(inputId);
  if (!inp) return;
  const isPw = inp.type === "password";
  inp.type = isPw ? "text" : "password";
  if (btn) btn.textContent = isPw ? "🙈" : "👁";
}

function startGateResendCountdown() {
  const btn = document.getElementById("gate-resend-btn");
  if (!btn) return;
  clearInterval(resendTimer);
  let left = 30;
  btn.disabled = true;
  btn.textContent = `Resend OTP in ${left}s`;
  resendTimer = setInterval(() => {
    left -= 1;
    if (left <= 0) {
      clearInterval(resendTimer);
      btn.disabled = false;
      btn.textContent = "🔄 Resend OTP";
    } else {
      btn.textContent = `Resend OTP in ${left}s`;
    }
  }, 1000);
}

function _finishGateLogin(data) {
  authToken = data.token;
  currentUser = data.user;
  localStorage.setItem(LS_AUTH_TOKEN, authToken);
  prefillUserFields();
  updateAuthUI();
  sessionStorage.removeItem("foodie_baba_ref");
  setAppUnlocked(true);
  switchView(isAdminUser() ? "kitchen" : "customer");
  renderCartModal();
  renderTracker();
  if (isAdminUser()) {
    showToast("👨‍🍳 Admin Login Successful — Partner Dashboard");
  } else if (data.referral_bonus) {
    showToast(`🎁 Welcome, ${currentUser.name}! +${25 + data.referral_bonus} Foodie Coins credited!`);
  } else {
    showToast(`👋 Welcome, ${currentUser.name || "Foodie"}!`);
  }
}

async function gateLogin() {
  const btn = document.getElementById("gate-login-btn");
  if (btn && btn.disabled) return;
  const email = (document.getElementById("gate-login-email")?.value || "").trim().toLowerCase();
  const password = document.getElementById("gate-login-password")?.value || "";
  const err = document.getElementById("gate-login-err");
  if (err) err.textContent = "";
  if (!email || !password) {
    if (err) err.textContent = "Email aur Password dono darj karein";
    return;
  }
  if (btn) btn.disabled = true;
  try {
    const res = await fetch("./api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
    const data = await res.json().catch(() => ({}));
    if (data.needs_verification) {
      pendingAuthEmail = data.email || email;
      document.getElementById("gate-otp-email").textContent = pendingAuthEmail;
      document.getElementById("gate-otp-input").value = "";
      _hideAllGateSteps();
      document.getElementById("gate-mode-tabs")?.classList.add("hidden");
      document.getElementById("gate-step-otp")?.classList.remove("hidden");
      startGateResendCountdown();
      showToast("📧 Email verify karne ke liye OTP bhej diya gaya hai");
      return;
    }
    if (!res.ok || !data.ok) {
      if (err) err.textContent = data.error || "Login failed";
      return;
    }
    _finishGateLogin(data);
  } catch (_) {
    if (err) err.textContent = "Server se connect nahi ho paya — dobara try karein";
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function gateSignup() {
  const btn = document.getElementById("gate-signup-btn");
  if (btn && btn.disabled) return;
  const name = (document.getElementById("gate-signup-name")?.value || "").trim();
  const phone = (document.getElementById("gate-signup-phone")?.value || "").replace(/\D/g, "").slice(-10);
  const email = (document.getElementById("gate-signup-email")?.value || "").trim().toLowerCase();
  const password = document.getElementById("gate-signup-password")?.value || "";
  const referral_code = (document.getElementById("gate-ref-input")?.value || sessionStorage.getItem("foodie_baba_ref") || "").trim().toUpperCase();
  const err = document.getElementById("gate-signup-err");
  if (err) err.textContent = "";
  if (!name) { if (err) err.textContent = "Kripya apna naam darj karein"; return; }
  if (phone.length !== 10 || !/^[6-9]/.test(phone)) { if (err) err.textContent = "Sahi 10-digit mobile number darj karein"; return; }
  if (!email.includes("@")) { if (err) err.textContent = "Valid email address darj karein"; return; }
  if (password.length < 6) { if (err) err.textContent = "Password kam se kam 6 characters ka ho"; return; }
  if (btn) btn.disabled = true;
  try {
    const res = await fetch("./api/auth/signup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, phone, email, password, referral_code }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.ok) {
      if (err) err.textContent = data.error || "Sign up fail ho gaya";
      return;
    }
    pendingAuthEmail = data.email || email;
    document.getElementById("gate-otp-email").textContent = pendingAuthEmail;
    document.getElementById("gate-otp-input").value = "";
    _hideAllGateSteps();
    document.getElementById("gate-mode-tabs")?.classList.add("hidden");
    document.getElementById("gate-step-otp")?.classList.remove("hidden");
    startGateResendCountdown();
    showToast("📧 OTP aapke email par bhej diya gaya hai!");
  } catch (_) {
    if (err) err.textContent = "Server se connect nahi ho paya — dobara try karein";
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function gateVerifyEmailOtp() {
  const btn = document.getElementById("gate-verify-btn");
  if (btn && btn.disabled) return;
  const otp = (document.getElementById("gate-otp-input")?.value || "").replace(/\D/g, "");
  const err = document.getElementById("gate-otp-err");
  if (err) err.textContent = "";
  if (otp.length !== 6) { if (err) err.textContent = "6-digit Email OTP darj karein"; return; }
  if (btn) btn.disabled = true;
  try {
    const res = await fetch("./api/auth/verify-email", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: pendingAuthEmail, otp }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.ok) {
      if (err) err.textContent = data.error || "OTP galat hai";
      return;
    }
    _finishGateLogin(data);
  } catch (_) {
    if (err) err.textContent = "Verification failed — dobara try karein";
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function gateResendEmailOtp() {
  if (!pendingAuthEmail) return;
  const err = document.getElementById("gate-otp-err");
  if (err) err.textContent = "";
  try {
    const res = await fetch("./api/auth/resend-email-otp", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: pendingAuthEmail, purpose: "verify" }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.ok) {
      if (err) err.textContent = data.error || "OTP dubara nahi bhej paye";
      return;
    }
    startGateResendCountdown();
    showToast("📧 Naya OTP email par bhej diya gaya hai");
  } catch (_) {
    if (err) err.textContent = "Network error — dobara try karein";
  }
}

function openGateForgot() {
  _hideAllGateSteps();
  document.getElementById("gate-mode-tabs")?.classList.add("hidden");
  document.getElementById("gate-forgot-err").textContent = "";
  const prefill = (document.getElementById("gate-login-email")?.value || "").trim();
  if (prefill) document.getElementById("gate-forgot-email").value = prefill;
  document.getElementById("gate-step-forgot")?.classList.remove("hidden");
}

async function gateForgotRequest() {
  const btn = document.getElementById("gate-forgot-btn");
  if (btn && btn.disabled) return;
  const email = (document.getElementById("gate-forgot-email")?.value || "").trim().toLowerCase();
  const err = document.getElementById("gate-forgot-err");
  if (err) err.textContent = "";
  if (!email.includes("@")) { if (err) err.textContent = "Valid email address darj karein"; return; }
  if (btn) btn.disabled = true;
  try {
    const res = await fetch("./api/auth/forgot-password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.ok) {
      if (err) err.textContent = data.error || "Reset OTP nahi bhej paye";
      return;
    }
    pendingAuthEmail = data.email || email;
    document.getElementById("gate-reset-email").textContent = pendingAuthEmail;
    document.getElementById("gate-reset-otp").value = "";
    document.getElementById("gate-reset-password").value = "";
    _hideAllGateSteps();
    document.getElementById("gate-step-reset")?.classList.remove("hidden");
    showToast("📧 Reset OTP email par bhej diya gaya hai");
  } catch (_) {
    if (err) err.textContent = "Server error — dobara try karein";
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function gateResetPassword() {
  const btn = document.getElementById("gate-reset-btn");
  if (btn && btn.disabled) return;
  const otp = (document.getElementById("gate-reset-otp")?.value || "").replace(/\D/g, "");
  const new_password = document.getElementById("gate-reset-password")?.value || "";
  const err = document.getElementById("gate-reset-err");
  if (err) err.textContent = "";
  if (otp.length !== 6) { if (err) err.textContent = "6-digit OTP darj karein"; return; }
  if (new_password.length < 6) { if (err) err.textContent = "Naya password min 6 chars ka ho"; return; }
  if (btn) btn.disabled = true;
  try {
    const res = await fetch("./api/auth/reset-password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: pendingAuthEmail, otp, new_password }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.ok) {
      if (err) err.textContent = data.error || "Password update fail hua";
      return;
    }
    document.getElementById("gate-login-email").value = pendingAuthEmail;
    document.getElementById("gate-login-password").value = "";
    switchGateTab("login");
    showToast("✅ Password updated! Ab login karein.");
  } catch (_) {
    if (err) err.textContent = "Server error — dobara try karein";
  } finally {
    if (btn) btn.disabled = false;
  }
}

function openAuthModal() {
  if (!currentUser) {
    showLoginGate();
    return;
  }
  const modal = document.getElementById("auth-modal");
  const title = document.getElementById("auth-modal-title");
  const stepPhone = document.getElementById("auth-step-phone");
  const stepOtp = document.getElementById("auth-step-otp");
  const profView = document.getElementById("auth-profile-view");

  document.getElementById("auth-err").textContent = "";
  document.getElementById("otp-err").textContent = "";

  if (currentUser) {
    title.textContent = "My Profile & Coins";
    stepPhone.classList.add("hidden");
    stepOtp.classList.add("hidden");
    profView.classList.remove("hidden");
    document.getElementById("prof-avatar").textContent = (currentUser.name || "F")[0].toUpperCase();
    document.getElementById("prof-name").textContent = currentUser.name || "Foodie Guest";
    document.getElementById("prof-phone").textContent = `+91 ${currentUser.phone}`;
    document.getElementById("prof-coins").textContent = currentUser.coins || 0;
    document.getElementById("prof-orders-cnt").textContent = currentUser.orders_count || 0;
    document.getElementById("prof-edit-name").value = currentUser.name || "";
    document.getElementById("prof-edit-addr").value = currentUser.address || "";
  } else {
    title.textContent = "Login with Mobile OTP";
    profView.classList.add("hidden");
    stepOtp.classList.add("hidden");
    stepPhone.classList.remove("hidden");
  }
  modal.classList.remove("hidden");
}

function closeAuthModal() {
  document.getElementById("auth-modal").classList.add("hidden");
}

function backToPhoneStep() {
  document.getElementById("auth-step-otp").classList.add("hidden");
  document.getElementById("auth-step-phone").classList.remove("hidden");
}

function startResendCountdown() {
  const btn = document.getElementById("resend-otp-btn");
  if (!btn) return;
  clearInterval(resendTimer);
  let left = 20;
  btn.disabled = true;
  btn.textContent = `Resend OTP in ${left}s`;
  resendTimer = setInterval(() => {
    left -= 1;
    if (left <= 0) {
      clearInterval(resendTimer);
      btn.disabled = false;
      btn.textContent = "Resend OTP";
    } else {
      btn.textContent = `Resend OTP in ${left}s`;
    }
  }, 1000);
}

async function requestOtp() {
  const inp = document.getElementById("auth-phone-input");
  const err = document.getElementById("auth-err");
  const raw = (inp.value || "").replace(/\D/g, "").slice(-10);
  err.textContent = "";
  if (raw.length !== 10 || !/^[6-9]/.test(raw)) {
    err.textContent = "Kripya sahi 10-digit mobile number darj karein";
    return;
  }
  const res = await fetch("./api/auth/send-otp", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ phone: raw }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.sms_sent) {
    if (data.sms_error) console.warn("[Foodie Baba SMS]", data.sms_error);
    const demoBox = document.getElementById("demo-otp-box");
    if (demoBox) {
      demoBox.innerHTML = "";
      demoBox.classList.add("hidden");
    }
    err.textContent = data.error || "SMS OTP send nahi ho paya — dobara try karein";
    return;
  }
  pendingOtpPhone = data.phone;
  pendingOtpNeedsName = Boolean(data.needs_name ?? !data.is_existing_user);
  document.getElementById("otp-phone-display").textContent = `+91 ${pendingOtpPhone}`;
  document.getElementById("auth-name-wrap").classList.toggle("hidden", !pendingOtpNeedsName);
  const demoBox = document.getElementById("demo-otp-box");
  if (demoBox) {
    demoBox.innerHTML = "";
    demoBox.classList.add("hidden");
  }
  document.getElementById("auth-otp-input").value = "";
  document.getElementById("auth-step-phone").classList.add("hidden");
  document.getElementById("auth-step-otp").classList.remove("hidden");
  startResendCountdown();
  showToast("📩 SMS OTP sent to +91 " + pendingOtpPhone);
}

function requestWhatsappOtp() {
  const phone = pendingOtpPhone || (document.getElementById("auth-phone-input")?.value || "").replace(/\D/g, "").slice(-10);
  const msg = encodeURIComponent(`Hi Foodie Baba! Please verify my login OTP for mobile +91 ${phone || ""}.`);
  const waBase = "https:" + `//wa.me/${storeSettings.whatsapp_number}?text=`;
  window.open(waBase + msg, "_blank");
  showToast("📲 Opening WhatsApp for OTP...");
}

async function verifyOtp() {
  const otp = (document.getElementById("auth-otp-input").value || "").replace(/\D/g, "");
  const name = (document.getElementById("auth-name-input").value || "").trim();
  const err = document.getElementById("otp-err");
  err.textContent = "";
  if (otp.length !== 6) {
    err.textContent = "6-digit OTP darj karein";
    return;
  }
  const res = await fetch("./api/auth/verify-otp", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ phone: pendingOtpPhone, otp, name }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    err.textContent = data.error || "OTP verification failed";
    return;
  }
  authToken = data.token;
  currentUser = data.user;
  localStorage.setItem(LS_AUTH_TOKEN, authToken);
  prefillUserFields();
  updateAuthUI();
  closeAuthModal();
  setAppUnlocked(true);
  switchView(isAdminUser() ? "kitchen" : "customer");
  renderCartModal();
  renderTracker();
  if (isAdminUser()) {
    showToast("👨‍🍳 Admin Login Successful — Partner Dashboard");
  } else {
    showToast(data.is_new ? "🎉 Welcome! 25 Foodie Coins credited!" : `👋 Welcome back, ${currentUser.name}!`);
  }
}

async function saveUserProfile() {
  const name = (document.getElementById("prof-edit-name").value || "").trim();
  const address = (document.getElementById("prof-edit-addr").value || "").trim();
  if (!authToken) return;
  const res = await fetch("./api/auth/profile", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` },
    body: JSON.stringify({ name, address }),
  });
  if (res.ok) {
    const data = await res.json();
    currentUser = data.user;
    document.getElementById("cust-name").value = currentUser.name;
    document.getElementById("cust-loc").value = currentUser.address;
    updateAuthUI();
    closeAuthModal();
    showToast("💾 Profile saved!");
  }
}

async function logoutUser() {
  if (authToken) {
    fetch("./api/auth/logout", { method: "POST", headers: { Authorization: `Bearer ${authToken}` } }).catch(() => {});
  }
  authToken = "";
  currentUser = null;
  orders = [];
  cart = [];
  appliedCoupon = { code: "", discount: 0 };
  useCoinsInCart = false;
  lastKnownOrderCount = -1;
  lastOrderStatuses = {};
  lastConfirmedOrder = null;
  ["cust-name", "cust-phone", "cust-loc", "cust-notes", "tracker-phone-filter", "gate-otp-input", "gate-name-input", "gate-ref-input"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.value = "";
  });
  localStorage.removeItem(LS_AUTH_TOKEN);
  updateAuthUI();
  updateCartBar();
  closeAuthModal();
  renderCartModal();
  renderTracker();
  setAppUnlocked(false);
  showToast("Logged out");
}

/* ================= ADMIN ACCESS LOCK ================= */
function updateKitchenLockUI() {
  const locked = !isAdminUser();
  const lockBox = document.getElementById("kitchen-lock-box");
  const content = document.getElementById("kitchen-content");
  if (lockBox && content) {
    lockBox.classList.toggle("hidden", !locked);
    content.classList.toggle("hidden", locked);
  }
  if (!locked) {
    loadAnalytics();
    loadOwnerCoupons();
    syncStoreForm();
  }
}

function lockKitchen() {
  if (isAdminUser()) {
    logoutUser();
  } else {
    updateKitchenLockUI();
  }
}

function switchOwnerTab(tab) {
  ["orders", "menu", "analytics", "store"].forEach((t) => {
    document.getElementById(`otab-${t}`).classList.toggle("hidden", t !== tab);
    document.querySelector(`.z-owner-tab[data-otab="${t}"]`).classList.toggle("active", t === tab);
  });
  if (tab === "analytics") loadAnalytics();
  if (tab === "store") { syncStoreForm(); loadOwnerCoupons(); }
}

/* ================= LOCATION PICKER & GOOGLE MAP ================= */
const DEFAULT_CAFE_AREA = "Stanwada, Shivpuri, Madhya Pradesh";

function updateLocationMap(area) {
  const q = encodeURIComponent(area || DEFAULT_CAFE_AREA);
  const iframe = document.getElementById("loc-map-iframe");
  const label = document.getElementById("loc-map-label");
  const link = document.getElementById("loc-map-open");
  if (iframe) iframe.src = `https://maps.google.com/maps?q=${q}&t=&z=14&ie=UTF8&iwloc=&output=embed`;
  if (label) label.textContent = `📍 ${area || DEFAULT_CAFE_AREA}`;
  if (link) link.href = `https://www.google.com/maps/search/?api=1&query=${q}`;
}

function initArea() {
  const saved = localStorage.getItem(LS_AREA_KEY) || DEFAULT_CAFE_AREA;
  const areaEl = document.getElementById("selected-area");
  const subEl = document.getElementById("selected-sub");
  if (areaEl) areaEl.textContent = saved.split(",")[0];
  if (subEl) subEl.textContent = saved + " • Pure Veg Cafe";
  const locInp = document.getElementById("cust-loc");
  if (locInp && !locInp.value) locInp.value = saved;
  const custInp = document.getElementById("custom-area-input");
  if (custInp) custInp.value = saved;
  updateLocationMap(saved);
}
function openLocationModal() {
  const saved = localStorage.getItem(LS_AREA_KEY) || DEFAULT_CAFE_AREA;
  updateLocationMap(saved);
  document.getElementById("location-modal").classList.remove("hidden");
}
function closeLocationModal() { document.getElementById("location-modal").classList.add("hidden"); }
function pickArea(area) {
  localStorage.setItem(LS_AREA_KEY, area);
  initArea();
  const inp = document.getElementById("custom-area-input");
  if (inp) inp.value = area;
  updateLocationMap(area);
  showToast("📍 Location updated on Map: " + area.split(",")[0]);
}
function saveCustomArea() {
  const val = (document.getElementById("custom-area-input").value || "").trim() || DEFAULT_CAFE_AREA;
  localStorage.setItem(LS_AREA_KEY, val);
  initArea();
  updateLocationMap(val);
  closeLocationModal();
  showToast("📍 Location saved: " + val.split(",")[0]);
}

async function editOrderAddress(orderId, currentAddr) {
  const next = prompt("Apna exact Address / Table No. darj karein:", currentAddr || "");
  if (next === null) return;
  const clean = next.trim();
  if (!clean) { showToast("Address khali nahi ho sakta"); return; }
  if (apiMode) {
    const res = await fetch("./api/orders/address", {
      method: "POST",
      headers: adminHeaders(true),
      body: JSON.stringify({ id: orderId, table_or_address: clean }),
    });
    if (!res.ok) { showToast("Could not update address"); return; }
  } else {
    const localOrders = JSON.parse(localStorage.getItem(LS_ORDERS_KEY) || "[]");
    const target = localOrders.find((o) => o.id === orderId);
    if (target) target.table_or_address = clean;
    localStorage.setItem(LS_ORDERS_KEY, JSON.stringify(localOrders));
  }
  await loadOrders();
  showToast("📍 Order Address / Table updated!");
}

/* ================= DARK MODE & TABLE QR AUTO-DETECT ================= */
function initDarkMode() {
  const isDark = localStorage.getItem(LS_THEME_KEY) === "dark";
  document.body.classList.toggle("dark", isDark);
  const btn = document.getElementById("theme-btn");
  if (btn) btn.textContent = isDark ? "☀️" : "🌙";
}

function toggleDarkMode() {
  const isDark = document.body.classList.toggle("dark");
  localStorage.setItem(LS_THEME_KEY, isDark ? "dark" : "light");
  const btn = document.getElementById("theme-btn");
  if (btn) btn.textContent = isDark ? "☀️" : "🌙";
  showToast(isDark ? "🌙 Dark Mode ON" : "☀️ Light Mode ON");
}

function initTableQrParam() {
  try {
    const params = new URLSearchParams(window.location.search);
    const tbl = (params.get("table") || "").trim();
    if (!tbl) return;
    const label = /^table\s/i.test(tbl) ? tbl : `Table ${tbl}`;
    setOrderMode("Dine-In");
    const areaEl = document.getElementById("selected-area");
    const subEl = document.getElementById("selected-sub");
    const locInp = document.getElementById("cust-loc");
    if (areaEl) areaEl.textContent = label;
    if (subEl) subEl.textContent = "Foodie Baba • Table Service";
    if (locInp) locInp.value = label;
    setTimeout(() => showToast(`🍽️ Welcome to ${label}!`), 1550);
  } catch (_) {}
}

window.addEventListener("DOMContentLoaded", async () => {
  setTimeout(() => {
    const splash = document.getElementById("splash-screen");
    if (splash) splash.classList.add("fade-out");
  }, 1400);

  initDarkMode();
  initArea();
  initTableQrParam();
  initReferralParam();
  renderTimeSpotlight();
  initSearchPlaceholderCycle();
  await loadCurrentUser();
  if (currentUser && needsCustomerName(currentUser)) {
    showGateNameStep();
  } else if (currentUser) {
    setAppUnlocked(true);
  } else {
    setAppUnlocked(false);
  }
  await loadStore();
  await loadMenu();
  await loadOrders();
  if (currentUser && !needsCustomerName(currentUser)) {
    switchView(isAdminUser() ? "kitchen" : "customer");
  }
  setInterval(loadOrders, 5000);
});

function initSearchPlaceholderCycle() {
  const input = document.getElementById("search-input");
  if (!input) return;
  const hints = [
    "Search 'कुल्हड़ चाय', 'पनीर', 'दाल', 'मैगी'...",
    "Search 'शाही पनीर', 'मसाला डोसा', 'चाऊमीन'...",
    "Search 'आलू पराठा', 'पोहा', 'गुलाब जामुन'...",
    "Search 'Combo Deals', 'Cold Coffee', 'तंदूरी रोटी'...",
  ];
  let idx = 0;
  clearInterval(searchPlaceholderTimer);
  searchPlaceholderTimer = setInterval(() => {
    if (document.activeElement !== input && !input.value) {
      idx = (idx + 1) % hints.length;
      input.placeholder = hints[idx];
    }
  }, 3000);
}

async function loadStore() {
  try {
    const res = await fetch("./api/store");
    if (res.ok) {
      const data = await res.json();
      if (data.store) storeSettings = data.store;
      if (Array.isArray(data.coupons)) publicCoupons = data.coupons;
      applyStoreUI();
      return;
    }
  } catch (_) {}
  publicCoupons = [
    { code: "BABA10", discount_type: "percent", discount_value: 10, min_order: 100, max_discount: 50, description: "10% OFF on orders above ₹100" },
    { code: "CHAI20", discount_type: "flat", discount_value: 20, min_order: 150, max_discount: 20, description: "Flat ₹20 OFF above ₹150" },
  ];
  applyStoreUI();
}

function applyStoreUI() {
  const closedBanner = document.getElementById("shop-closed-banner");
  const openPill = document.getElementById("store-open-pill");
  const prepEl = document.getElementById("store-prep-time");
  const delEl = document.getElementById("store-del-fee");
  const cartEta = document.getElementById("cart-eta-pill");
  const ratingVal = document.getElementById("store-rating-val");
  const ratingCnt = document.getElementById("store-rating-cnt");

  if (closedBanner) closedBanner.classList.toggle("hidden", storeSettings.is_open);
  if (openPill) {
    openPill.textContent = storeSettings.is_open ? "● OPEN" : "● CLOSED";
    openPill.classList.toggle("closed", !storeSettings.is_open);
  }
  if (prepEl) prepEl.textContent = storeSettings.prep_time;
  const delLabel = storeSettings.delivery_fee === 0 ? "Freshly Made" : `₹${storeSettings.delivery_fee} Packing`;
  if (delEl) delEl.textContent = delLabel;
  if (cartEta) cartEta.textContent = `⚡ Ready in ${storeSettings.prep_time} • ${orderMode}`;
  if (ratingVal) ratingVal.textContent = `${storeSettings.avg_rating || 4.9} ★`;
  if (ratingCnt) ratingCnt.textContent = storeSettings.reviews_count > 0 ? `${storeSettings.reviews_count} verified ratings` : "1.2K+ ratings";

  const offersWrap = document.getElementById("store-offers-strip");
  if (offersWrap) {
    const baseChip = `
      <div class="z-offer-chip">
        <span class="z-offer-ic">🏷️</span>
        <div>
          <div class="z-offer-title">${storeSettings.delivery_fee === 0 ? "DIRECT CAFE ORDER" : `PACKING ₹${storeSettings.delivery_fee}`}</div>
          <div class="z-offer-sub">${esc(storeSettings.banner_text || "Zero extra fees • Fresh from Foodie Baba")}</div>
        </div>
      </div>`;
    const couponChips = publicCoupons
      .map(
        (c) => `
        <div class="z-offer-chip blue">
          <span class="z-offer-ic">🎟️</span>
          <div>
            <div class="z-offer-title">USE ${esc(c.code)}</div>
            <div class="z-offer-sub">${esc(c.description)}</div>
          </div>
        </div>`
      )
      .join("");
    offersWrap.innerHTML = baseChip + couponChips;
  }
}

async function loadMenu() {
  try {
    const res = await fetch("./api/menu");
    if (res.ok) {
      const data = await res.json();
      if (Array.isArray(data.items) && data.items.length) {
        apiMode = true;
        menuItems = data.items;
        const cntEl = document.getElementById("store-item-count");
        if (cntEl) cntEl.textContent = menuItems.length;
        renderMindCarousel();
        renderTopPicks();
        renderMenu();
        renderKitchenMenu();
        return;
      }
    }
  } catch (_) {}

  apiMode = false;
  const res = await fetch("./menu.json");
  const items = await res.json();
  const stockMap = JSON.parse(localStorage.getItem(LS_STOCK_KEY) || "{}");
  menuItems = items.map((it) => ({
    ...it,
    in_stock: stockMap[it.id] !== undefined ? stockMap[it.id] : it.in_stock,
  }));
  renderMindCarousel();
  renderTopPicks();
  renderMenu();
  renderKitchenMenu();
}

async function loadOrders() {
  if (apiMode) {
    if (!authToken || !currentUser) return;
    try {
      const headers = { Authorization: `Bearer ${authToken}` };
      const res = await fetch("./api/orders", { headers });
      if (res.ok) {
        const data = await res.json();
        const incoming = data.orders || [];
        if (lastKnownOrderCount >= 0 && incoming.length > lastKnownOrderCount && isAdminUser()) {
          playNewOrderBeep();
          showToast("🔔 New Order Received!");
        }
        if (currentUser && !isAdminUser()) {
          const myPhone = String(currentUser.phone || "").slice(-10);
          incoming.forEach((ord) => {
            const prev = lastOrderStatuses[ord.id];
            const op = String(ord.customer_phone || "").replace(/\D/g, "").slice(-10);
            if (prev && prev !== ord.status && (!myPhone || op === myPhone)) {
              const title = `Foodie Baba • ${ord.order_code}`;
              const body = ord.status === "Ready" ? "Aapka order READY hai! Counter/Table par le lein." : `Order status update: ${ord.status}`;
              showToast(`🔔 ${ord.order_code}: ${ord.status}`);
              playNewOrderBeep();
              if ("Notification" in window && Notification.permission === "granted") {
                try { new Notification(title, { body, icon: "./images/foodie-baba-logo.png" }); } catch (_) {}
              }
            }
          });
        }
        incoming.forEach((ord) => { lastOrderStatuses[ord.id] = ord.status; });
        lastKnownOrderCount = incoming.length;
        orders = incoming;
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
  if (!currentUser) {
    setAppUnlocked(false);
    showToast("🔐 Kripya pehle Mobile OTP se Login karein");
    return;
  }
  if (view === "kitchen" && !isAdminUser()) {
    showToast("🔒 Admin mobile number se login karein");
    view = "customer";
  }
  ["customer", "tracker", "account", "kitchen"].forEach((v) => {
    const el = document.getElementById(`view-${v}`);
    if (el) el.classList.toggle("hidden", v !== view);
  });
  ["customer", "combos", "tracker", "account"].forEach((t) => {
    const btn = document.getElementById(`tab-${t}`);
    if (btn) btn.classList.toggle("active", t === view);
  });
  const isKitchen = view === "kitchen";
  const topbar = document.getElementById("z-topbar");
  const bottomWrap = document.getElementById("customer-bottom-wrap");
  const previewBar = document.getElementById("admin-preview-bar");
  const searchSec = document.getElementById("z-search-section");
  const menuFab = document.getElementById("menu-fab");
  if (topbar) topbar.classList.toggle("hidden", isKitchen);
  if (bottomWrap) bottomWrap.classList.toggle("hidden", isKitchen);
  if (previewBar) previewBar.classList.toggle("hidden", !(isAdminUser() && !isKitchen));
  if (searchSec) searchSec.classList.toggle("hidden", view !== "customer");
  if (menuFab) menuFab.classList.toggle("hidden", view !== "customer");
  if (isKitchen) updateKitchenLockUI();
  if (view === "account") renderAccountView();
  updateCartBar();
}

function setOrderMode(mode) {
  orderMode = mode;
  document.querySelectorAll(".z-mode-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.mode === mode);
  });
  const locInput = document.getElementById("cust-loc");
  if (mode === "Dine-In") locInput.placeholder = "Table No. (e.g. Table 4)";
  else locInput.placeholder = "Counter Pickup Time (e.g. 10 mins में)";
}

function clearSearch() {
  document.getElementById("search-input").value = "";
  renderMenu();
}

function renderMindCarousel() {
  const shortLabels = {
    "All": "All Menu",
    "🔥 Combo Deals": "Combos",
    "🍳 नाश्ता (Breakfast)": "नाश्ता",
    "🍲 दाल (Dal)": "दाल",
    "🧀 पनीर और स्पेशल सब्जियाँ": "पनीर स्पेशल",
    "🍛 नॉर्मल सब्जियाँ": "सब्जियाँ",
    "🫓 रोटी और नान": "रोटी-नान",
    "🍚 चावल और पुलाव": "चावल-पुलाव",
    "🥞 साउथ इंडियन": "साउथ इंडियन",
    "🍜 चाइनीज़": "चाइनीज़",
    "🍔 फास्ट फूड और स्नैक्स": "फास्ट फूड",
    "🍮 मिठाई (Desserts)": "मिठाई",
    "☕ चाय और ड्रिंक्स": "चाय-ड्रिंक्स",
    "🥗 सलाद और रायता": "सलाद-रायता",
    "🥤 Cold Drinks": "Cold Drinks",
    "🥜 बिस्किट / नमकीन / चिप्स": "नमकीन",
  };
  const cats = ["All", ...new Set(menuItems.map((i) => i.category))];
  const wrap = document.getElementById("mind-carousel");
  wrap.innerHTML = cats
    .map((c) => {
      const sample = c === "All" ? menuItems.find((m) => m.name.includes("कुल्हड़ चाय")) || menuItems[0] : menuItems.find((m) => m.category === c);
      const img = sample ? sample.image_url : "./images/foodie-baba-logo.png";
      return `
        <div class="z-mind-item ${c === activeCategory ? "active" : ""}" onclick="selectCategory('${c.replace(/'/g, "\\'")}')">
          <div class="z-mind-ring"><img src="${img}" alt="${c}" loading="lazy" /></div>
          <div class="z-mind-lbl">${shortLabels[c] || c}</div>
        </div>`;
    })
    .join("");
}

/* Attractive MRP & Discount Display Helper (does not change actual charged price) */
function getPriceMeta(itemOrPrice) {
  const price = Math.round(Number(typeof itemOrPrice === "object" ? itemOrPrice.price : itemOrPrice) || 0);
  const explicitMrp = typeof itemOrPrice === "object" ? Math.round(Number(itemOrPrice.mrp) || 0) : 0;
  let mrp = explicitMrp > price ? explicitMrp : 0;
  if (!mrp && price > 0) {
    if (price >= 60) mrp = Math.ceil((price / 0.70) / 10) * 10;
    else if (price >= 20) mrp = Math.ceil((price / 0.72) / 5) * 5;
    else mrp = Math.ceil((price / 0.75) / 5) * 5;
    if (mrp <= price) mrp = price + 5;
  }
  const save = Math.max(0, mrp - price);
  const pct = mrp > 0 ? Math.round((save / mrp) * 100) : 0;
  return { price, mrp, save, pct };
}

function renderTopPicks() {
  const picks = menuItems.filter((m) => m.bestseller && m.in_stock).slice(0, 8);
  const wrap = document.getElementById("toppicks-carousel");
  if (!picks.length) { document.getElementById("toppicks-section").classList.add("hidden"); return; }
  wrap.innerHTML = picks
    .map((p) => {
      const pm = getPriceMeta(p);
      return `
      <div class="z-pick-card" onclick="openDishDetail(${p.id})">
        <img src="${p.image_url}" alt="${p.name}" loading="lazy" />
        <div class="z-pick-overlay">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
            <span class="z-pick-badge">★ ${p.rating}</span>
            ${pm.save > 0 ? `<span class="z-pick-off">${pm.pct}% OFF</span>` : ""}
          </div>
          <div>
            <div class="z-pick-name">${p.name}</div>
            <div class="z-pick-foot">
              <div style="display:flex;align-items:baseline;gap:5px;flex-wrap:wrap">
                <span class="z-pick-price">₹${pm.price}</span>
                ${pm.save > 0 ? `<span class="z-pick-mrp">₹${pm.mrp}</span>` : ""}
              </div>
              <button class="z-pick-add" onclick="event.stopPropagation(); handleAdd(${p.id})">ADD +</button>
            </div>
          </div>
        </div>
      </div>`;
    })
    .join("");
}

function selectCategory(cat) { activeCategory = cat; renderMindCarousel(); renderMenu(); }
function setQuickFilter(filter, btn) {
  quickFilter = filter;
  document.querySelectorAll("#filter-bar .z-filter-chip").forEach((b) => b.classList.remove("active"));
  if (btn) btn.classList.add("active");
  renderMenu();
}

function toggleSave(id, ev) {
  if (ev) ev.stopPropagation();
  if (savedIds.has(id)) { savedIds.delete(id); showToast("Removed from Saved"); }
  else { savedIds.add(id); showToast("❤️ Saved to Favourites"); }
  localStorage.setItem(LS_SAVED_KEY, JSON.stringify([...savedIds]));
  renderMenu();
  renderAccountView();
}

function shareDish(name, price, ev) {
  if (ev) ev.stopPropagation();
  const text = `${name} — ₹${price} at Foodie Baba!`;
  if (navigator.share) navigator.share({ title: "Foodie Baba", text }).catch(() => {});
  else { navigator.clipboard?.writeText(text).catch(() => {}); showToast("🔗 Dish copied!"); }
}

function renderMenu() {
  const input = document.getElementById("search-input");
  const q = (input.value || "").trim().toLowerCase();
  document.getElementById("clear-search").classList.toggle("hidden", !q);

  const filtered = menuItems.filter((item) => {
    const catOk = activeCategory === "All" || item.category === activeCategory;
    const qOk = !q || item.name.toLowerCase().includes(q) || item.category.toLowerCase().includes(q);
    let fOk = true;
    if (quickFilter === "bestseller") fOk = Boolean(item.bestseller);
    else if (quickFilter === "combos") fOk = item.category.includes("Combo");
    else if (quickFilter === "under50") fOk = item.price <= 50;
    else if (quickFilter === "breakfast") fOk = item.category.includes("नाश्ता");
    else if (quickFilter === "paneer") fOk = item.category.includes("पनीर") || item.name.includes("पनीर");
    else if (quickFilter === "south") fOk = item.category.includes("साउथ");
    else if (quickFilter === "chinese") fOk = item.category.includes("चाइनीज़");
    else if (quickFilter === "desserts") fOk = item.category.includes("मिठाई");
    else if (quickFilter === "saved") fOk = savedIds.has(item.id);
    else if (quickFilter === "chai") fOk = item.category.includes("चाय") || item.category.includes("Cold Drinks");
    else if (quickFilter === "drinks") fOk = item.category.includes("Cold Drinks") || item.category.includes("ड्रिंक्स");
    return catOk && qOk && fOk;
  });

  const list = document.getElementById("menu-list");
  if (!filtered.length) {
    list.innerHTML = `<div class="order-card muted" style="text-align:center;padding:24px;">कोई आइटम नहीं मिला।</div>`;
    return;
  }

  const sortVal = document.getElementById("menu-sort")?.value || "default";
  if (sortVal === "price_asc") filtered.sort((a, b) => a.price - b.price);
  else if (sortVal === "price_desc") filtered.sort((a, b) => b.price - a.price);
  else if (sortVal === "rating") filtered.sort((a, b) => (b.rating || 0) - (a.rating || 0));
  // Always show available (in-stock) food on top and disabled/out-of-stock items at the bottom
  filtered.sort((a, b) => (b.in_stock ? 1 : 0) - (a.in_stock ? 1 : 0));

  const groups = {};
  filtered.forEach((item) => {
    if (!groups[item.category]) groups[item.category] = [];
    groups[item.category].push(item);
  });

  // Also keep categories with available items above categories where everything is disabled
  const orderedGroups = Object.entries(groups).sort(([, aItems], [, bItems]) => {
    const aAvail = aItems.some((it) => it.in_stock) ? 1 : 0;
    const bAvail = bItems.some((it) => it.in_stock) ? 1 : 0;
    return bAvail - aAvail;
  });

  list.innerHTML = orderedGroups
    .map(([cat, items], gIdx) => {
      const rowsHtml = items
        .map((item) => {
          const qty = getItemQty(item.id);
          const outClass = item.in_stock ? "" : "out";
          const isSaved = savedIds.has(item.id);
          let btnHtml = `<div class="z-add-btn" style="color:#9CA3AF;border-color:#D1D5DB;background:#F9FAFB">OUT</div>`;
          if (item.in_stock) {
            if (qty > 0 && !item.customizable) {
              btnHtml = `
                <div class="z-stepper">
                  <button onclick="changeSimpleQty(${item.id}, -1)">−</button>
                  <span>${qty}</span>
                  <button onclick="changeSimpleQty(${item.id}, 1)">+</button>
                </div>`;
            } else {
              btnHtml = `<button class="z-add-btn" onclick="handleAdd(${item.id})">${qty > 0 ? `ADD (${qty})` : "ADD +"}</button>`;
            }
          }
          return `
            <div class="z-dish-row ${outClass}">
              <div class="z-dish-left">
                <div class="z-dish-badges">
                  <span class="veg-box"></span>
                  ${item.bestseller ? `<span class="z-bestseller">★ Bestseller</span>` : ""}
                </div>
                <div class="z-dish-name" onclick="openDishDetail(${item.id})">${item.name}</div>
                <div class="z-dish-rating">★ ${item.rating}</div>
                ${(() => {
                  const pm = getPriceMeta(item);
                  return `<div class="z-dish-price">₹${pm.price} ${pm.save > 0 ? `<span class="z-mrp-strike">₹${pm.mrp}</span>` : ""}</div>
                          ${pm.save > 0 ? `<div class="z-disc-tag">🏷️ ${pm.pct}% OFF • Save ₹${pm.save}</div>` : ""}`;
                })()}
                ${item.description ? `<div class="z-dish-desc">${item.description}</div>` : ""}
                <div class="z-dish-actions-mini">
                  <button class="z-mini-ic ${isSaved ? "saved" : ""}" onclick="toggleSave(${item.id}, event)">${isSaved ? "❤️" : "🤍"}</button>
                  <button class="z-mini-ic" onclick="shareDish('${item.name.replace(/'/g, "\\'")}', ${item.price}, event)">↗</button>
                </div>
              </div>
              <div class="z-dish-right">
                <div class="z-photo-wrap">
                  <img src="${item.image_url}" alt="${item.name}" loading="lazy" onclick="openDishDetail(${item.id})" />
                  ${btnHtml}
                </div>
                ${item.customizable && item.in_stock ? `<div class="z-custom-lbl">customisable</div>` : ""}
              </div>
            </div>`;
        })
        .join("");

      return `
        <section class="z-cat-block" id="cat-sec-${gIdx}" data-cat="${cat.replace(/"/g, "&quot;")}">
          <button class="z-cat-header" onclick="this.parentElement.classList.toggle('collapsed')">
            <span>${cat} (${items.length})</span>
            <span class="z-cat-chevron">▾</span>
          </button>
          <div class="z-cat-body">${rowsHtml}</div>
        </section>`;
    })
    .join("");
}

/* Dish Detail Sheet */
function openDishDetail(id) {
  const item = menuItems.find((m) => m.id === id);
  if (!item) return;
  detailTarget = item;
  document.getElementById("detail-img").src = item.image_url;
  document.getElementById("detail-name").textContent = item.name;
  const pm = getPriceMeta(item);
  document.getElementById("detail-price").innerHTML = pm.save > 0
    ? `₹${pm.price} <span class="z-mrp-strike">₹${pm.mrp}</span> <span class="z-disc-pill">${pm.pct}% OFF • Save ₹${pm.save}</span>`
    : `₹${pm.price}`;
  document.getElementById("detail-rating").textContent = `★ ${item.rating}`;
  document.getElementById("detail-bestseller").classList.toggle("hidden", !item.bestseller);
  document.getElementById("detail-desc").textContent = `${item.category} • Freshly prepared 100% Pure Veg at Foodie Baba.`;
  const btn = document.getElementById("detail-add-btn");
  btn.textContent = item.in_stock ? `Add item — ₹${item.price}` : "Currently Out of Stock";
  btn.disabled = !item.in_stock;
  document.getElementById("detail-modal").classList.remove("hidden");
}
function closeDetailModal() { document.getElementById("detail-modal").classList.add("hidden"); detailTarget = null; }
function addFromDetail() { if (!detailTarget || !detailTarget.in_stock) return; const id = detailTarget.id; closeDetailModal(); handleAdd(id); }

/* Menu Jump Drawer */
function openMenuDrawer() {
  const counts = {};
  menuItems.forEach((m) => (counts[m.category] = (counts[m.category] || 0) + 1));
  document.getElementById("drawer-cat-list").innerHTML = Object.entries(counts)
    .map(([cat, cnt]) => `<button class="z-drawer-item" onclick="jumpToCategory('${cat.replace(/'/g, "\\'")}')"><span>${cat}</span><span class="z-drawer-cnt">${cnt}</span></button>`)
    .join("");
  document.getElementById("menu-drawer").classList.remove("hidden");
}
function closeMenuDrawer() { document.getElementById("menu-drawer").classList.add("hidden"); }

function jumpToCategory(cat) {
  closeMenuDrawer();
  activeCategory = "All";
  quickFilter = "all";
  document.querySelectorAll("#filter-bar .z-filter-chip").forEach((b, i) => b.classList.toggle("active", i === 0));
  renderMindCarousel();
  renderMenu();
  setTimeout(() => {
    const el = [...document.querySelectorAll(".z-cat-block")].find((s) => s.dataset.cat === cat);
    if (el) { el.classList.remove("collapsed"); el.scrollIntoView({ behavior: "smooth", block: "start" }); }
  }, 60);
}

function getItemQty(id) { return cart.filter((c) => c.id === id).reduce((s, c) => s + c.qty, 0); }

function handleAdd(id) {
  if (!storeSettings.is_open) { showToast("🔴 Shop is currently closed"); return; }
  const item = menuItems.find((i) => i.id === id);
  if (!item || !item.in_stock) return;
  const isDrink = /चाय|कॉफी|ड्रिंक|Coffee|Tea|Drink/i.test(item.category || "");
  if (item.customizable || /पनीर|दाल|सब्जियाँ|चाइनीज़|चावल|रोटी|नाश्ता|फास्ट फूड/.test(item.category || "")) {
    customTarget = item;
    document.getElementById("custom-item-name").textContent = item.name;
    document.getElementById("custom-item-price").textContent = `₹${item.price}`;
    const t1 = document.getElementById("custom-opt-title-1");
    const t2 = document.getElementById("custom-opt-title-2");
    const g1 = document.getElementById("opt-sugar");
    const g2 = document.getElementById("opt-addon");
    if (isDrink || item.customizable) {
      customState = { sugar: "Normal Sugar", addon: "Standard" };
      if (t1) t1.textContent = "Sugar Level (चीनी)";
      if (t2) t2.textContent = "Brew Style";
      if (g1) g1.innerHTML = `
        <button class="chip active" onclick="selectChip(this, 'sugar', 'Normal Sugar')">Normal</button>
        <button class="chip" onclick="selectChip(this, 'sugar', 'Less Sugar')">कम चीनी</button>
        <button class="chip" onclick="selectChip(this, 'sugar', 'No Sugar')">बिना चीनी</button>`;
      if (g2) g2.innerHTML = `
        <button class="chip active" onclick="selectChip(this, 'addon', 'Standard')">Standard</button>
        <button class="chip" onclick="selectChip(this, 'addon', 'Extra Adrak')">Extra Adrak</button>
        <button class="chip" onclick="selectChip(this, 'addon', 'Kadak Chai')">कड़क चाय</button>`;
    } else {
      customState = { sugar: "Medium Spice", addon: "Regular" };
      if (t1) t1.textContent = "Spice Level";
      if (t2) t2.textContent = "Preference";
      if (g1) g1.innerHTML = `
        <button class="chip active" onclick="selectChip(this, 'sugar', 'Medium Spice')">Medium</button>
        <button class="chip" onclick="selectChip(this, 'sugar', 'Mild / कम तीखा')">कम तीखा</button>
        <button class="chip" onclick="selectChip(this, 'sugar', 'Spicy / तीखा')">तीखा</button>`;
      if (g2) g2.innerHTML = `
        <button class="chip active" onclick="selectChip(this, 'addon', 'Regular')">Regular</button>
        <button class="chip" onclick="selectChip(this, 'addon', 'Jain / No Onion-Garlic')">No Onion-Garlic</button>
        <button class="chip" onclick="selectChip(this, 'addon', 'Extra Butter/Ghee')">Extra Butter</button>`;
    }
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
function confirmCustomAdd() { if (!customTarget) return; addToCart(customTarget, `${customState.sugar}, ${customState.addon}`); closeCustomModal(); }
function closeCustomModal() { document.getElementById("custom-modal").classList.add("hidden"); customTarget = null; }

function addToCart(item, note) {
  const key = `${item.id}::${note}`;
  const existing = cart.find((c) => c.key === key);
  if (existing) existing.qty += 1;
  else cart.push({ key, id: item.id, name: item.name, price: item.price, image_url: item.image_url, note, qty: 1 });
  showToast(`✓ ${item.name} added`);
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
  if (!cart.length) { appliedCoupon = { code: "", discount: 0 }; useCoinsInCart = false; }
  renderMenu();
  updateCartBar();
  renderCartModal();
}

function getCartSubtotal() { return cart.reduce((s, c) => s + c.price * c.qty, 0); }
function getCartDeliveryFee() { return orderMode === "Takeaway" ? Number(storeSettings.delivery_fee || 0) : 0; }
function getCoinsDiscount() {
  if (!currentUser || !useCoinsInCart || !currentUser.coins) return 0;
  return Math.min(currentUser.coins, Math.floor(getCartSubtotal() * 0.2));
}
function getCartTotal() {
  return Math.max(0, getCartSubtotal() - (appliedCoupon.discount || 0) - getCoinsDiscount() + getCartDeliveryFee());
}

function toggleUseCoins(checked) {
  useCoinsInCart = checked;
  renderCartModal();
  updateCartBar();
}

function updateCartBar() {
  const bar = document.getElementById("cart-bar");
  const isCustomer = !document.getElementById("view-customer").classList.contains("hidden");
  const totalQty = cart.reduce((s, c) => s + c.qty, 0);
  if (!isCustomer || totalQty === 0) { bar.classList.add("hidden"); return; }
  const last = cart[cart.length - 1];
  if (last && last.image_url) document.getElementById("cart-bar-thumb").src = last.image_url;
  document.getElementById("cart-bar-count").textContent = `${totalQty} item${totalQty > 1 ? "s" : ""} added`;
  document.getElementById("cart-bar-total").textContent = `₹${getCartTotal()} • ${orderMode}`;
  bar.classList.remove("hidden");
}

function openCartModal() { prefillUserFields(); renderCartModal(); document.getElementById("cart-modal").classList.remove("hidden"); }
function closeCartModal() { document.getElementById("cart-modal").classList.add("hidden"); }

function selectPay(btn, method) {
  btn.parentElement.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
  btn.classList.add("active");
  paymentMethod = method;
  document.getElementById("upi-box").classList.toggle("hidden", method !== "UPI");
}

function getUpiId() {
  return storeSettings.upi_id || "paytm.s3g26re@pty";
}

function copyUpiId() {
  const upi = getUpiId();
  navigator.clipboard?.writeText(upi).catch(() => {});
  showToast(`📋 UPI ID copied: ${upi}`);
}

function payViaUpi() {
  const total = getCartTotal();
  if (!total) return;
  const upiLink = "upi:" + `//pay?pa=${encodeURIComponent(getUpiId())}&pn=Foodie%20Baba&am=${total}&cu=INR`;
  window.location.href = upiLink;
}

function payViaApp(app) {
  const total = getCartTotal();
  if (!total) return;
  const params = `pa=${encodeURIComponent(getUpiId())}&pn=Foodie%20Baba&am=${total}&cu=INR`;
  if (app === "phonepe") window.location.href = "phonepe:" + `//pay?${params}`;
  else if (app === "paytm") window.location.href = "paytmmp:" + `//pay?${params}`;
  else payViaUpi();
}

function quickUpsellAdd(id) {
  const item = menuItems.find((i) => i.id === id);
  if (!item) return;
  addToCart(item, "");
  renderCartModal();
}

async function applyCoupon(presetCode) {
  const inp = document.getElementById("coupon-input");
  const msg = document.getElementById("coupon-msg");
  const code = (presetCode || inp.value || "").trim().toUpperCase();
  if (presetCode) inp.value = code;
  if (!code) { appliedCoupon = { code: "", discount: 0 }; msg.textContent = ""; renderCartModal(); return; }
  const subtotal = getCartSubtotal();

  if (apiMode) {
    const res = await fetch("./api/coupons/validate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code, subtotal }),
    });
    const data = await res.json();
    if (!res.ok || !data.valid) {
      appliedCoupon = { code: "", discount: 0 };
      msg.style.color = "#DC2626";
      msg.textContent = data.error || "Invalid coupon";
    } else {
      appliedCoupon = { code: data.code, discount: data.discount };
      msg.style.color = "#16A34A";
      msg.textContent = `🎉 ${data.code} applied — You save ₹${data.discount}!`;
    }
  } else {
    const found = publicCoupons.find((c) => c.code === code);
    if (!found) {
      appliedCoupon = { code: "", discount: 0 };
      msg.style.color = "#DC2626";
      msg.textContent = "Invalid coupon code";
    } else if (subtotal < found.min_order) {
      appliedCoupon = { code: "", discount: 0 };
      msg.style.color = "#DC2626";
      msg.textContent = `Minimum order ₹${found.min_order} required`;
    } else {
      const disc = found.discount_type === "percent" ? Math.min(Math.round(subtotal * found.discount_value / 100), found.max_discount) : found.discount_value;
      appliedCoupon = { code: found.code, discount: disc };
      msg.style.color = "#16A34A";
      msg.textContent = `🎉 ${found.code} applied — You save ₹${disc}!`;
    }
  }
  renderCartModal();
  updateCartBar();
}

function renderCartModal() {
  const wrap = document.getElementById("cart-items-wrap");
  const coinsBox = document.getElementById("cart-coins-box");
  if (!cart.length) {
    wrap.innerHTML = `<p class="muted">आपका कार्ट खाली है।</p>`;
    document.getElementById("bill-box").innerHTML = "";
    if (coinsBox) coinsBox.innerHTML = "";
    return;
  }
  wrap.innerHTML = cart
    .map(
      (c) => `
      <div class="cart-row">
        <div style="flex:1">
          <div style="display:flex;align-items:center;gap:6px">
            <span class="veg-box sm"></span>
            <span style="font-weight:800;font-size:13.5px">${esc(c.name)}</span>
          </div>
          ${c.note ? `<div class="muted" style="font-size:11px;margin-left:18px">${esc(c.note)}</div>` : ""}
          ${(() => {
            const matched = menuItems.find((m) => m.id === c.id);
            const pm = getPriceMeta(matched ? { ...matched, price: c.price } : c);
            return `<div class="muted" style="font-size:12px;margin-left:18px">₹${c.price} ${pm.save > 0 ? `<span class="z-mrp-strike sm">₹${pm.mrp}</span>` : ""} × ${c.qty} = <strong>₹${c.price * c.qty}</strong>${pm.save > 0 ? ` <span class="z-disc-inline">Save ₹${pm.save * c.qty}</span>` : ""}</div>`;
          })()}
        </div>
        <div class="cart-stepper">
          <button onclick="changeCartKeyQty('${c.key.replace(/'/g, "\\'")}', -1)">−</button>
          <span>${c.qty}</span>
          <button onclick="changeCartKeyQty('${c.key.replace(/'/g, "\\'")}', 1)">+</button>
        </div>
      </div>`
    )
    .join("");

  const subtotal = getCartSubtotal();
  if (coinsBox) {
    if (currentUser && currentUser.coins > 0) {
      const maxSave = Math.min(currentUser.coins, Math.floor(subtotal * 0.2));
      coinsBox.innerHTML = `
        <label style="display:flex;justify-content:space-between;align-items:center;cursor:pointer;">
          <div>
            <div style="font-weight:800;font-size:13px">🪙 Use Foodie Baba Coins</div>
            <div class="muted">Balance: ${currentUser.coins} coins • Save up to ₹${maxSave} (20%)</div>
          </div>
          <input type="checkbox" ${useCoinsInCart ? "checked" : ""} ${maxSave <= 0 ? "disabled" : ""} onchange="toggleUseCoins(this.checked)" style="width:18px;height:18px;accent-color:#0B3D2E" />
        </label>`;
    } else if (!currentUser) {
      coinsBox.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <div>
            <div style="font-weight:800;font-size:12.5px">🪙 Login for 25 FREE Foodie Coins</div>
            <div class="muted">Earn & redeem coins on every order</div>
          </div>
          <button type="button" class="z-outline-btn" style="padding:6px 10px;font-size:12px;margin-top:0" onclick="openAuthModal()">Login</button>
        </div>`;
    } else {
      coinsBox.innerHTML = `<div class="muted">🪙 Earn 1 Foodie Coin per ₹10 spent on this order!</div>`;
    }
  }

  document.getElementById("cart-coupon-chips").innerHTML = publicCoupons
    .map((c) => `<button type="button" class="chip ${appliedCoupon.code === c.code ? "active" : ""}" onclick="applyCoupon('${c.code}')">${c.code} (${c.discount_type === "percent" ? c.discount_value + "%" : "₹" + c.discount_value} OFF)</button>`)
    .join("");

  const upsells = menuItems
    .filter((m) => m.in_stock && ["कुल्हड़ चाय", "स्पेशल चाय", "मिनरल वाटर", "गुलाब जामुन (2 पीस)", "तवा रोटी", "बूंदी रायता"].includes(m.name))
    .slice(0, 6);
  document.getElementById("upsell-strip").innerHTML = upsells
    .map(
      (u) => `
      <div class="z-upsell-card">
        <img src="${u.image_url}" alt="${u.name}" />
        <div class="z-upsell-name">${u.name}</div>
        <div class="z-upsell-foot">
          ${(() => {
            const pm = getPriceMeta(u);
            return `<span style="font-size:12px;font-weight:800">₹${pm.price} ${pm.save > 0 ? `<span class="z-mrp-strike xs">₹${pm.mrp}</span>` : ""}</span>`;
          })()}
          <button class="z-upsell-add" onclick="quickUpsellAdd(${u.id})">ADD +</button>
        </div>
      </div>`
    )
    .join("");

  const delFee = getCartDeliveryFee();
  const disc = appliedCoupon.discount || 0;
  const coinsDisc = getCoinsDiscount();
  const total = getCartTotal();
  let mrpTotal = 0;
  cart.forEach((c) => {
    const matched = menuItems.find((m) => m.id === c.id);
    const pm = getPriceMeta(matched ? { ...matched, price: c.price } : c);
    mrpTotal += pm.mrp * c.qty;
  });
  const mrpSavings = Math.max(0, mrpTotal - subtotal);
  const totalSavings = mrpSavings + disc + coinsDisc;
  document.getElementById("bill-box").innerHTML = `
    <div class="z-opt-title">Bill Summary</div>
    ${mrpSavings > 0 ? `<div class="bill-line"><span>MRP Total</span><span class="z-mrp-strike">₹${mrpTotal}</span></div>` : ""}
    ${mrpSavings > 0 ? `<div class="bill-line" style="color:#047857;font-weight:700"><span>Foodie Baba Discount</span><span>−₹${mrpSavings}</span></div>` : ""}
    <div class="bill-line"><span>Item Total</span><span>₹${subtotal}</span></div>
    ${disc > 0 ? `<div class="bill-line" style="color:#16A34A;font-weight:700"><span>Coupon (${appliedCoupon.code})</span><span>−₹${disc}</span></div>` : ""}
    ${coinsDisc > 0 ? `<div class="bill-line" style="color:#D97706;font-weight:700"><span>🪙 Foodie Coins Redeemed</span><span>−₹${coinsDisc}</span></div>` : ""}
    ${delFee > 0 ? `<div class="bill-line"><span>Packing Charge</span><span>₹${delFee}</span></div>` : `<div class="bill-line"><span>Cafe Service Charge</span><strong style="color:#24963F">FREE</strong></div>`}
    <div class="bill-total"><span>Grand Total</span><span>₹${total}</span></div>
    ${totalSavings > 0 ? `<div class="z-bill-savings">🎉 You save <strong>₹${totalSavings}</strong> on this order!</div>` : ""}`;
  const idEl = document.getElementById("upi-id-text");
  if (idEl) idEl.textContent = getUpiId();
}

let isPlacingOrder = false;
async function placeOrder(sendWhatsapp) {
  if (isPlacingOrder) return;
  if (!storeSettings.is_open) { alert("Shop is currently closed for new orders."); return; }
  if (!cart.length) return;
  const name = (document.getElementById("cust-name").value || "").trim();
  const phone = (document.getElementById("cust-phone").value || "").trim();
  const loc = (document.getElementById("cust-loc").value || "").trim();
  const notes = (document.getElementById("cust-notes").value || "").trim();
  const payment_utr = (document.getElementById("upi-utr-input")?.value || "").trim();
  if (!name || !phone || !loc) { alert("कृपया अपना नाम, मोबाइल नंबर और लोकेशन/टेबल नंबर भरें।"); return; }
  isPlacingOrder = true;
  const placeBtn = document.getElementById("place-order-btn");
  if (placeBtn) placeBtn.disabled = true;
  try {

  const itemsSnapshot = [...cart];
  const subtotal = getCartSubtotal();
  const disc = appliedCoupon.discount || 0;
  const coinsDisc = getCoinsDiscount();
  const delFee = getCartDeliveryFee();
  const total = getCartTotal();

  const payload = {
    customer_name: name,
    customer_phone: phone,
    order_mode: orderMode,
    table_or_address: loc,
    payment_method: paymentMethod,
    cooking_instructions: notes,
    payment_utr,
    coupon_code: appliedCoupon.code || "",
    use_coins: useCoinsInCart,
    items: itemsSnapshot,
  };

  let ok = false;
  if (apiMode) {
    const headers = { "Content-Type": "application/json" };
    if (authToken) headers.Authorization = `Bearer ${authToken}`;
    const res = await fetch("./api/orders", {
      method: "POST",
      headers,
      body: JSON.stringify(payload),
    });
    const respData = await res.json().catch(() => ({}));
    if (!res.ok) {
      alert(respData.error || "Order failed");
      return;
    }
    if (currentUser && typeof respData.user_coins === "number") {
      currentUser.coins = respData.user_coins;
      currentUser.orders_count = (currentUser.orders_count || 0) + 1;
      updateAuthUI();
    }
    lastConfirmedOrder = respData.order || null;
    ok = true;
  } else {
    const now = Math.floor(Date.now() / 1000);
    const localOrders = JSON.parse(localStorage.getItem(LS_ORDERS_KEY) || "[]");
    localOrders.unshift({
      id: Date.now(),
      order_code: `FB-${String(now % 10000).padStart(4, "0")}`,
      ...payload,
      payment_status: "Pending",
      subtotal,
      discount: disc,
      coins_used: coinsDisc,
      delivery_fee: delFee,
      total,
      status: "Placed",
      created_at: now,
    });
    localStorage.setItem(LS_ORDERS_KEY, JSON.stringify(localOrders.slice(0, 60)));
    ok = true;
  }

  if (ok) {
    if (sendWhatsapp) {
      const lines = itemsSnapshot.map((i) => `${i.name}${i.note ? ` (${i.note})` : ""} x ${i.qty} = ₹${i.price * i.qty}`);
      const msg = `*Foodie Baba - New Order*%0A%0A${encodeURIComponent(lines.join("\n"))}%0A%0A${disc ? `Coupon (${appliedCoupon.code}): -₹${disc}%0A` : ""}${coinsDisc ? `Foodie Coins: -₹${coinsDisc}%0A` : ""}*Total: ₹${total}*%0Aमोड: ${encodeURIComponent(orderMode)}%0Aनाम: ${encodeURIComponent(name)}%0Aमोबाइल: ${encodeURIComponent(phone)}%0Aलोकेशन: ${encodeURIComponent(loc)}${notes ? `%0Aनोट: ${encodeURIComponent(notes)}` : ""}`;
      const waBase = "https:" + `//wa.me/${storeSettings.whatsapp_number}?text=`;
      window.open(waBase + msg, "_blank");
    }
    cart = [];
    appliedCoupon = { code: "", discount: 0 };
    useCoinsInCart = false;
    document.getElementById("cust-notes").value = "";
    const utrEl = document.getElementById("upi-utr-input");
    if (utrEl) utrEl.value = "";
    document.getElementById("coupon-input").value = "";
    document.getElementById("coupon-msg").textContent = "";
    closeCartModal();
    renderMenu();
    updateCartBar();
    await loadOrders();
    if ("Notification" in window && Notification.permission === "default") {
      try { Notification.requestPermission().catch(() => {}); } catch (_) {}
    }
    openOrderConfirmModal(lastConfirmedOrder || { order_code: `FB-${String(Math.floor(Date.now() / 1000) % 10000).padStart(4, "0")}`, total, order_mode: orderMode, table_or_address: loc });
  }
  } finally {
    isPlacingOrder = false;
    if (placeBtn) placeBtn.disabled = false;
  }
}

/* ================= ORDER CONFIRMED CELEBRATION ================= */
function openOrderConfirmModal(ord) {
  lastConfirmedOrder = ord;
  const codeEl = document.getElementById("conf-order-code");
  const metaEl = document.getElementById("conf-order-meta");
  const totEl = document.getElementById("conf-order-total");
  if (codeEl) codeEl.textContent = ord.order_code || "FB-0000";
  if (metaEl) metaEl.textContent = `${ord.order_mode || orderMode} • Ready in ${storeSettings.prep_time || "15–20 mins"}`;
  if (totEl) totEl.textContent = `Total: ₹${ord.total || 0}`;
  document.getElementById("order-confirm-modal")?.classList.remove("hidden");
}
function closeOrderConfirm() {
  document.getElementById("order-confirm-modal")?.classList.add("hidden");
}
function goTrackAfterConfirm() {
  closeOrderConfirm();
  switchView("tracker");
}
function editAddrAfterConfirm() {
  const ord = lastConfirmedOrder;
  closeOrderConfirm();
  switchView("tracker");
  if (ord && ord.id) editOrderAddress(ord.id, ord.table_or_address || "");
}

/* ================= ORDER RATINGS ================= */
function openRateModal(orderId, orderCode) {
  document.getElementById("rate-order-id").value = orderId;
  document.getElementById("rate-order-title").textContent = `Rate Order ${orderCode}`;
  document.getElementById("rate-comment").value = "";
  pickStar(5);
  document.getElementById("rate-modal").classList.remove("hidden");
}
function closeRateModal() { document.getElementById("rate-modal").classList.add("hidden"); }
function pickStar(n) {
  selectedRating = n;
  document.querySelectorAll("#star-picker button").forEach((b, i) => b.classList.toggle("active", i < n));
}
async function submitOrderReview() {
  const order_id = parseInt(document.getElementById("rate-order-id").value, 10);
  const comment = (document.getElementById("rate-comment").value || "").trim();
  if (!apiMode) { closeRateModal(); showToast("⭐ Thank you for rating!"); return; }
  const res = await fetch("./api/reviews", {
    method: "POST",
    headers: adminHeaders(true),
    body: JSON.stringify({ order_id, rating: selectedRating, comment }),
  });
  if (res.ok) {
    closeRateModal();
    await loadStore();
    await loadOrders();
    showToast("⭐ Thanks for your rating!");
  }
}

function reorderItems(orderId) {
  const o = orders.find((x) => x.id === orderId);
  if (!o || !o.items) return;
  o.items.forEach((it) => {
    const m = menuItems.find((x) => x.id === it.id && x.in_stock);
    if (m) { for (let k = 0; k < (it.qty || 1); k++) addToCart(m, it.note || ""); }
  });
  switchView("customer");
  openCartModal();
}

function printKot(orderId) {
  const o = orders.find((x) => x.id === orderId);
  if (!o) return;
  const w = window.open("", "_blank", "width=340,height=520");
  if (!w) return;
  const itemsHtml = o.items.map((i) => `<tr><td>${esc(i.qty)}× ${esc(i.name)}${i.note ? `<br><small>${esc(i.note)}</small>` : ""}</td><td align="right">₹${esc(i.price * i.qty)}</td></tr>`).join("");
  w.document.write(`
    <html><head><title>KOT ${esc(o.order_code)}</title>
    <style>body{font-family:monospace;padding:12px;width:280px}h3{margin:0;text-align:center}hr{border:none;border-top:1px dashed #000}table{width:100%;font-size:13px}</style></head>
    <body>
      <h3>FOODIE BABA</h3>
      <div style="text-align:center;font-size:11px">KITCHEN ORDER TICKET / RECEIPT</div><hr>
      <div><strong>${esc(o.order_code)}</strong> • ${esc(o.order_mode)}</div>
      <div>${esc(o.customer_name)} (${esc(o.customer_phone)})</div>
      <div>${esc(o.table_or_address)}</div>
      ${o.cooking_instructions ? `<div><strong>Note:</strong> ${esc(o.cooking_instructions)}</div>` : ""}<hr>
      <table>${itemsHtml}</table><hr>
      <div>Subtotal: ₹${esc(o.subtotal)}</div>
      ${o.discount ? `<div>Discount (${esc(o.coupon_code)}): -₹${esc(o.discount)}</div>` : ""}
      ${o.coins_used ? `<div>Foodie Coins: -₹${esc(o.coins_used)}</div>` : ""}
      ${o.delivery_fee > 0 ? `<div>Packing Charge: ₹${esc(o.delivery_fee)}</div>` : ""}
      <div><strong>TOTAL: ₹${esc(o.total)}</strong> (${esc(o.payment_method)} - ${esc(o.payment_status || "Pending")})</div><hr>
      <div style="text-align:center;font-size:11px">Thank you for ordering at Foodie Baba!</div>
      <script>window.print();</script>
    </body></html>`);
  w.document.close();
}

const ORDER_ACCEPT_LIMIT_SEC = 300;
let _orderCountdownInterval = null;
let _orderExpiryRefreshLock = false;

function getOrderAcceptRemaining(createdAt) {
  const created = Number(createdAt || 0);
  if (!created) return 0;
  return Math.max(0, ORDER_ACCEPT_LIMIT_SEC - (Math.floor(Date.now() / 1000) - created));
}

function formatMMSS(sec) {
  const s = Math.max(0, Math.floor(sec));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
}

function ensureOrderCountdownTicker() {
  if (_orderCountdownInterval) return;
  _orderCountdownInterval = setInterval(() => {
    const badges = document.querySelectorAll(".order-timer-badge[data-created-at]");
    if (!badges.length) return;
    let anyExpired = false;
    badges.forEach((el) => {
      const rem = getOrderAcceptRemaining(el.getAttribute("data-created-at"));
      const isAdminBadge = el.getAttribute("data-role") === "admin";
      if (rem <= 0) {
        el.textContent = "⏱️ 5 min limit khatam — Auto-cancelling...";
        el.classList.add("urgent");
        anyExpired = true;
      } else {
        el.textContent = isAdminBadge
          ? `⏳ ${formatMMSS(rem)} me Verify/Approve karein (warna auto-cancel)`
          : `⏳ Admin verification pending — ${formatMMSS(rem)} left`;
        el.classList.toggle("urgent", rem <= 60);
      }
    });
    if (anyExpired && !_orderExpiryRefreshLock) {
      _orderExpiryRefreshLock = true;
      loadOrders().finally(() => {
        setTimeout(() => { _orderExpiryRefreshLock = false; }, 4000);
      });
    }
  }, 1000);
}

function renderTracker() {
  const wrap = document.getElementById("tracker-list");
  const phoneFilter = (document.getElementById("tracker-phone-filter")?.value || "").trim();
  const list = phoneFilter ? orders.filter((o) => (o.customer_phone || "").includes(phoneFilter)) : orders;
  if (!list.length) {
    wrap.innerHTML = `<div class="order-card muted">कोई ऑर्डर नहीं मिला। Menu टैब से आइटम चुनें!</div>`;
    return;
  }
  ensureOrderCountdownTicker();
  const steps = ["Placed", "Approved", "Preparing", "Ready", "Delivered"];
  wrap.innerHTML = list
    .map((o) => {
      const normStatus = o.status === "Served" ? "Delivered" : o.status;
      const idx = steps.indexOf(normStatus);
      const itemsText = o.items.map((i) => `${esc(i.qty)}× ${esc(i.name)}`).join(", ");
      const pstat = o.payment_status || "Pending";
      const rateBtn = o.review
        ? `<span class="z-ghost-btn" style="flex:1;text-align:center;color:#D97706">★ ${o.review.rating}/5 Rated</span>`
        : `<button class="z-ghost-btn" style="flex:1" onclick="openRateModal(${o.id}, '${o.order_code}')">⭐ Rate</button>`;
      return `
        <div class="order-card">
          <div class="order-top">
            <span class="order-code">${o.order_code} • ${o.order_mode}</span>
            <span class="status-pill ${o.status}">${o.status}</span>
          </div>
          <div class="muted">${esc(o.customer_name)} • ${esc(o.table_or_address)} • <strong>₹${o.total}</strong> (${o.payment_method}) <span class="pay-badge ${pstat}">${pstat}</span></div>
          <div style="font-size:12.5px;margin-top:6px">${itemsText}</div>
          ${o.coins_earned ? `<div style="font-size:11.5px;color:#D97706;font-weight:700;margin-top:3px">🪙 +${o.coins_earned} Foodie Coins earned</div>` : ""}
          ${o.payment_utr ? `<div style="font-size:11.5px;color:#047857;font-weight:700;margin-top:3px">🏦 UPI Ref/UTR: ${esc(o.payment_utr)}</div>` : ""}
          ${o.status === "Placed" ? (() => {
            const rem = getOrderAcceptRemaining(o.created_at);
            return `<div class="order-timer-badge customer ${rem <= 60 ? "urgent" : ""}" data-role="customer" data-created-at="${o.created_at}">⏳ Admin verification pending — ${formatMMSS(rem)} left</div>`;
          })() : ""}
          ${o.cooking_instructions ? `<div class="muted" style="margin-top:4px">📝 ${esc(o.cooking_instructions)}</div>` : ""}
          <div class="stepper">
            ${steps.map((s, i) => `<div class="step ${i <= idx ? "done" : ""}">${s}</div>`).join("")}
          </div>
          <button type="button" class="z-order-addr-btn" onclick="editOrderAddress(${o.id}, '${String(o.table_or_address || "").replace(/'/g, "\\'")}')">📍 Add / Edit Address or Table</button>
          <div class="order-foot-actions">
            <button class="z-ghost-btn" style="flex:1" onclick="reorderItems(${o.id})">↻ Reorder</button>
            ${rateBtn}
            <button class="z-ghost-btn" style="flex:1" onclick="printKot(${o.id})">🧾 Bill</button>
          </div>
        </div>`;
    })
    .join("");
}

function setKitchenOrderFilter(f) {
  kitchenOrderFilter = f;
  ["active", "Placed", "Approved", "Ready", "all"].forEach((key) => {
    const el = document.getElementById(`kfilt-${key}`);
    if (el) el.classList.toggle("active", f === key);
  });
  renderKitchenOrders();
}

function renderKitchenOrders() {
  const stats = document.getElementById("kitchen-stats");
  const validOrders = orders.filter((o) => o.status !== "Cancelled");
  const activeOrders = orders.filter((o) => ["Placed", "Approved", "Preparing"].includes(o.status)).length;
  const revenue = validOrders.reduce((s, o) => s + o.total, 0);
  stats.innerHTML = `
    <div class="stat-card"><div class="stat-val">${validOrders.length}</div><div class="stat-lbl">Orders</div></div>
    <div class="stat-card"><div class="stat-val">${activeOrders}</div><div class="stat-lbl">Active</div></div>
    <div class="stat-card"><div class="stat-val">₹${revenue}</div><div class="stat-lbl">Revenue</div></div>`;

  const activeOrdersList = orders.filter((o) => !["Served", "Delivered", "Cancelled"].includes(o.status));
  const list =
    kitchenOrderFilter === "active"
      ? activeOrdersList
      : kitchenOrderFilter === "all"
      ? orders
      : orders.filter((o) => o.status === kitchenOrderFilter);
  const wrap = document.getElementById("kitchen-orders");
  if (!list.length) {
    wrap.innerHTML = `<div class="order-card muted">इस फ़िल्टर में कोई ऑर्डर नहीं है।</div>`;
    return;
  }
  ensureOrderCountdownTicker();
  wrap.innerHTML = list
    .map((o) => {
      const itemsText = o.items.map((i) => `${i.qty}× ${esc(i.name)}${i.note ? ` (${esc(i.note)})` : ""}`).join("<br>");
      const pstat = o.payment_status || "Pending";
      const displayStatus = o.status === "Served" ? "Delivered" : o.status;
      return `
        <div class="order-card">
          <div class="order-top">
            <span class="order-code">${esc(o.order_code)} — ${esc(o.customer_name)}</span>
            <span class="status-pill ${o.status}">${displayStatus}</span>
          </div>
          <div class="muted">${esc(o.order_mode)} • ${esc(o.customer_phone)} • ${esc(o.table_or_address)} • <strong>₹${o.total}</strong> <span class="pay-badge ${pstat}">${o.payment_method}: ${pstat}</span></div>
          ${o.payment_utr ? `<div style="font-size:12px;color:#047857;font-weight:800;margin-top:4px">🏦 UPI UTR/Ref: ${esc(o.payment_utr)}</div>` : ""}
          ${o.status === "Placed" ? (() => {
            const rem = getOrderAcceptRemaining(o.created_at);
            return `<div class="order-timer-badge ${rem <= 60 ? "urgent" : ""}" data-role="admin" data-created-at="${o.created_at}">⏳ ${formatMMSS(rem)} me Verify/Approve karein (warna auto-cancel)</div>`;
          })() : ""}
          ${o.cooking_instructions ? `<div style="font-size:12px;color:#B45309;font-weight:700;margin-top:4px">📝 ${esc(o.cooking_instructions)}</div>` : ""}
          <div style="font-size:12.5px;margin-top:6px;line-height:1.45">${itemsText}</div>
          <div class="kitchen-actions">
            ${o.status === "Placed" ? `<button class="z-ghost-btn kbtn-approve" onclick="setOrderStatus(${o.id}, 'Approved')">✅ Approve</button>` : ""}
            ${["Placed", "Approved"].includes(o.status) ? `<button class="z-ghost-btn" onclick="setOrderStatus(${o.id}, 'Preparing')">👨‍🍳 Preparing</button>` : ""}
            ${["Placed", "Approved", "Preparing"].includes(o.status) ? `<button class="z-ghost-btn kbtn-ready" onclick="setOrderStatus(${o.id}, 'Ready')">🔔 Ready</button>` : ""}
            ${!["Served", "Delivered", "Cancelled"].includes(o.status) ? `<button class="z-ghost-btn kbtn-served" onclick="setOrderStatus(${o.id}, 'Delivered')">📦 Delivered</button>` : ""}
            <button class="z-ghost-btn" onclick="togglePaymentStatus(${o.id}, '${pstat === "Paid" ? "Pending" : "Paid"}')">${pstat === "Paid" ? "💰 Paid ✓" : "💵 Mark Paid"}</button>
            <button class="z-ghost-btn" style="color:#16A34A" onclick="notifyCustomerWhatsapp(${o.id})">📲 Notify</button>
            <button class="z-ghost-btn" onclick="printKot(${o.id})">🖨️ KOT</button>
            ${!["Served", "Delivered", "Cancelled"].includes(o.status) ? `<button class="z-ghost-btn kbtn-cancel" onclick="if(confirm('Cancel order ${o.order_code}?')) setOrderStatus(${o.id}, 'Cancelled')">✕ Cancel</button>` : ""}
          </div>
        </div>`;
    })
    .join("");
}

/* Owner Menu CRUD */
function renderKitchenMenu() {
  const q = (document.getElementById("kitchen-search")?.value || "").trim().toLowerCase();
  const filtered = menuItems
    .filter((m) => !q || m.name.toLowerCase().includes(q) || m.category.toLowerCase().includes(q))
    .sort((a, b) => (b.in_stock ? 1 : 0) - (a.in_stock ? 1 : 0));
  document.getElementById("kitchen-menu").innerHTML = filtered
    .map(
      (m) => `
      <div class="order-card" style="display:flex;justify-content:space-between;align-items:center;gap:8px;${m.in_stock ? "" : "opacity:0.62;"}">
        <div style="display:flex;align-items:center;gap:10px;min-width:0">
          <img src="${m.image_url}" alt="${esc(m.name)}" class="kitchen-thumb" loading="lazy" />
          <div style="min-width:0">
            <div style="font-weight:800;font-size:13.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(m.name)}</div>
            <div class="muted">₹${m.price} ${m.bestseller ? "• ★" : ""}</div>
          </div>
        </div>
        <div style="display:flex;gap:5px;flex-shrink:0">
          <button class="z-ghost-btn" onclick="openEditItemModal(${m.id})">✏️</button>
          <button class="z-ghost-btn" onclick="toggleStock(${m.id}, ${m.in_stock ? 0 : 1})">${m.in_stock ? "✅" : "❌"}</button>
          <button class="z-ghost-btn" style="color:#DC2626" onclick="deleteMenuItem(${m.id})">🗑️</button>
        </div>
      </div>`
    )
    .join("");
}

function previewUploadPhoto(input, target) {
  const file = input?.files?.[0];
  if (!file) {
    if (target === "new") pendingNewPhoto = "";
    else pendingEditPhoto = "";
    return;
  }
  const reader = new FileReader();
  reader.onload = (ev) => {
    const img = new Image();
    img.onload = () => {
      const maxDim = 420;
      let w = img.width;
      let h = img.height;
      if (w > maxDim || h > maxDim) {
        const ratio = Math.min(maxDim / w, maxDim / h);
        w = Math.round(w * ratio);
        h = Math.round(h * ratio);
      }
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      canvas.getContext("2d").drawImage(img, 0, 0, w, h);
      const dataUrl = canvas.toDataURL("image/jpeg", 0.78);
      if (target === "new") pendingNewPhoto = dataUrl;
      else pendingEditPhoto = dataUrl;
      showToast("📸 Photo ready!");
    };
    img.src = ev.target.result;
  };
  reader.readAsDataURL(file);
}

async function addNewMenuItem() {
  const name = (document.getElementById("new-item-name").value || "").trim();
  const price = parseInt(document.getElementById("new-item-price").value, 10);
  const category = document.getElementById("new-item-cat").value;
  const bestseller = document.getElementById("new-item-best").checked;
  if (!name || !price || price < 1) { alert("Valid item name & price required"); return; }
  if (!apiMode) { showToast("Requires live Render backend"); return; }
  const payload = { name, price, category, bestseller };
  if (pendingNewPhoto) payload.image_url = pendingNewPhoto;
  const res = await fetch("./api/menu", {
    method: "POST",
    headers: adminHeaders(),
    body: JSON.stringify(payload),
  });
  if (res.status === 401) { lockKitchen(); return; }
  if (res.ok) {
    document.getElementById("new-item-name").value = "";
    document.getElementById("new-item-price").value = "";
    document.getElementById("new-item-best").checked = false;
    const ph = document.getElementById("new-item-photo");
    if (ph) ph.value = "";
    pendingNewPhoto = "";
    await loadMenu();
    showToast("✅ Dish added to live menu!");
  }
}

function openEditItemModal(id) {
  const m = menuItems.find((x) => x.id === id);
  if (!m) return;
  pendingEditPhoto = "";
  const ph = document.getElementById("edit-item-photo");
  if (ph) ph.value = "";
  document.getElementById("edit-item-id").value = m.id;
  document.getElementById("edit-item-name").value = m.name;
  document.getElementById("edit-item-price").value = m.price;
  document.getElementById("edit-item-best").checked = Boolean(m.bestseller);
  document.getElementById("edit-item-modal").classList.remove("hidden");
}
function closeEditItemModal() { document.getElementById("edit-item-modal").classList.add("hidden"); }

async function saveEditMenuItem() {
  const id = parseInt(document.getElementById("edit-item-id").value, 10);
  const name = (document.getElementById("edit-item-name").value || "").trim();
  const price = parseInt(document.getElementById("edit-item-price").value, 10);
  const bestseller = document.getElementById("edit-item-best").checked;
  if (!apiMode) { showToast("Requires live Render backend"); return; }
  const payload = { id, name, price, bestseller };
  if (pendingEditPhoto) payload.image_url = pendingEditPhoto;
  const res = await fetch("./api/menu/update", {
    method: "POST",
    headers: adminHeaders(),
    body: JSON.stringify(payload),
  });
  if (res.status === 401) { lockKitchen(); return; }
  if (res.ok) {
    pendingEditPhoto = "";
    closeEditItemModal();
    await loadMenu();
    showToast("✅ Item updated!");
  }
}

async function deleteMenuItem(id) {
  if (!confirm("Delete this dish from menu?")) return;
  if (!apiMode) { showToast("Requires live Render backend"); return; }
  const res = await fetch("./api/menu/delete", {
    method: "POST",
    headers: adminHeaders(),
    body: JSON.stringify({ id }),
  });
  if (res.status === 401) { lockKitchen(); return; }
  if (res.ok) { await loadMenu(); showToast("🗑️ Item deleted"); }
}

/* Owner Order Actions */
async function setOrderStatus(id, status) {
  if (apiMode) {
    const res = await fetch("./api/orders/status", {
      method: "POST",
      headers: adminHeaders(),
      body: JSON.stringify({ id, status }),
    });
    if (res.status === 401) { lockKitchen(); return; }
  } else {
    const localOrders = JSON.parse(localStorage.getItem(LS_ORDERS_KEY) || "[]");
    const target = localOrders.find((o) => o.id === id);
    if (target) target.status = status;
    localStorage.setItem(LS_ORDERS_KEY, JSON.stringify(localOrders));
  }
  await loadOrders();
  showToast(`Order marked ${status}`);
}

async function togglePaymentStatus(id, paymentStatus) {
  if (apiMode) {
    const res = await fetch("./api/orders/payment", {
      method: "POST",
      headers: adminHeaders(),
      body: JSON.stringify({ id, payment_status: paymentStatus }),
    });
    if (res.status === 401) { lockKitchen(); return; }
  } else {
    const localOrders = JSON.parse(localStorage.getItem(LS_ORDERS_KEY) || "[]");
    const target = localOrders.find((o) => o.id === id);
    if (target) target.payment_status = paymentStatus;
    localStorage.setItem(LS_ORDERS_KEY, JSON.stringify(localOrders));
  }
  await loadOrders();
  showToast(`Payment: ${paymentStatus}`);
}

async function toggleStock(id, inStock) {
  if (apiMode) {
    const res = await fetch("./api/menu/toggle", {
      method: "POST",
      headers: adminHeaders(),
      body: JSON.stringify({ id, in_stock: Boolean(inStock) }),
    });
    if (res.status === 401) { lockKitchen(); return; }
  } else {
    const stockMap = JSON.parse(localStorage.getItem(LS_STOCK_KEY) || "{}");
    stockMap[id] = inStock ? 1 : 0;
    localStorage.setItem(LS_STOCK_KEY, JSON.stringify(stockMap));
  }
  await loadMenu();
}

/* Owner Analytics, CRM & Reviews */
async function loadAnalytics() {
  const wrap = document.getElementById("analytics-wrap");
  if (!wrap) return;
  let a = null;
  if (apiMode && isAdminUser()) {
    const res = await fetch("./api/analytics", { headers: adminHeaders(false) });
    if (res.ok) a = await res.json();
  }
  if (!a) {
    const valid = orders.filter((o) => o.status !== "Cancelled");
    const rev = valid.reduce((s, o) => s + o.total, 0);
    a = {
      today_orders: valid.length,
      today_revenue: rev,
      total_orders: valid.length,
      total_revenue: rev,
      avg_order_value: valid.length ? Math.round(rev / valid.length) : 0,
      registered_users: 0,
      avg_rating: 4.9,
      reviews_count: 0,
      recent_reviews: [],
      top_customers: [],
      payment_split: { UPI: valid.filter((o) => o.payment_method === "UPI").reduce((s, o) => s + o.total, 0), Cash: valid.filter((o) => o.payment_method === "Cash").reduce((s, o) => s + o.total, 0) },
      top_dishes: [],
    };
  }
  const topHtml = (a.top_dishes || []).length
    ? a.top_dishes.map((d) => `<div class="z-bar-row"><span>${esc(d.name)}</span><strong>${esc(d.qty)} sold • ₹${esc(d.revenue)}</strong></div>`).join("")
    : `<div class="muted">No dish sales recorded yet.</div>`;

  const custHtml = (a.top_customers || []).length
    ? a.top_customers.map((c) => `<div class="z-bar-row"><span>${esc(c.name)} (${esc(c.phone)})</span><strong>${esc(c.orders)} ord • ₹${esc(c.spent)}</strong></div>`).join("")
    : `<div class="muted">No repeat customers yet.</div>`;

  const revHtml = (a.recent_reviews || []).length
    ? a.recent_reviews.map((r) => `<div class="z-bar-row"><span>${esc(r.customer_name)} • ${"★".repeat(Number(r.rating) || 0)}${r.comment ? `<br><small class="muted">${esc(r.comment)}</small>` : ""}</span><strong>${esc(r.order_code)}</strong></div>`).join("")
    : `<div class="muted">No customer reviews yet.</div>`;

  latestAnalyticsData = a;
  wrap.innerHTML = `
    <div class="z-stats-grid">
      <div class="stat-card"><div class="stat-val">₹${a.today_revenue}</div><div class="stat-lbl">Today Sales</div></div>
      <div class="stat-card"><div class="stat-val">${a.registered_users || 0}</div><div class="stat-lbl">OTP Users</div></div>
      <div class="stat-card"><div class="stat-val">${a.avg_rating || 4.9} ★</div><div class="stat-lbl">${a.reviews_count || 0} Reviews</div></div>
    </div>
    <div class="order-card">
      <div class="z-opt-title">💳 Payment Breakdown</div>
      <div class="z-bar-row"><span>UPI / Paytm</span><strong>₹${a.payment_split?.UPI || 0}</strong></div>
      <div class="z-bar-row"><span>Cash at Counter</span><strong>₹${a.payment_split?.Cash || 0}</strong></div>
      <div class="z-bar-row"><span>All-Time Revenue (${a.total_orders} orders • Avg ₹${a.avg_order_value})</span><strong>₹${a.total_revenue}</strong></div>
      <div class="z-bar-row"><span>Database Storage</span><strong>${a.db_engine === "postgres" ? "☁️ PostgreSQL Cloud" : "💾 SQLite Local"}</strong></div>
    </div>
    <div class="order-card">
      <div class="z-opt-title">🏆 Top Selling Dishes</div>
      ${topHtml}
    </div>
    <div class="order-card">
      <div class="z-opt-title">👥 Loyal Customers</div>
      ${custHtml}
    </div>
    <div class="order-card">
      <div class="z-opt-title">⭐ Recent Reviews</div>
      ${revHtml}
    </div>`;
}

function notifyCustomerWhatsapp(orderId) {
  const o = orders.find((x) => x.id === orderId);
  if (!o) return;
  const digits = String(o.customer_phone || "").replace(/\D/g, "").slice(-10);
  if (digits.length < 10) { showToast("Valid customer phone nahi mila"); return; }
  const statusMsgs = {
    Placed: "aapka order receive ho gaya hai aur jald approve hoga! 🙏",
    Approved: "aapka order APPROVE ho gaya hai! Ab kitchen mein tayar hoga. ✅",
    Preparing: "aapka order kitchen mein fresh tayar ho raha hai! 👨‍🍳🔥",
    Ready: "aapka order READY hai! Counter / Table par le lein. 🔔",
    Delivered: "aapka order deliver ho chuka hai. Thank you for ordering from Foodie Baba! ⭐",
    Served: "aapka order deliver ho chuka hai. Thank you for ordering from Foodie Baba! ⭐",
    Cancelled: "aapka order cancel ho gaya hai. Help ke liye call karein: +91 7440872021.",
  };
  const note = statusMsgs[o.status] || `aapka order status: ${o.status}`;
  const msg = `Hi ${o.customer_name}! Foodie Baba update for *${o.order_code}* (₹${o.total}): ${note}`;
  const waBase = "https:" + `//wa.me/91${digits}?text=`;
  window.open(waBase + encodeURIComponent(msg), "_blank");
}

function sendZReportWhatsapp() {
  const a = latestAnalyticsData;
  if (!a) { showToast("Sales data load ho raha hai..."); return; }
  const todayStr = new Date().toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
  const top3 = (a.top_dishes || []).slice(0, 3).map((d, i) => `${i + 1}. ${d.name} (${d.qty}x = ₹${d.revenue})`).join("\n") || "None yet";
  const msg = `*📊 Foodie Baba — Day-Close Report*\nDate: ${todayStr}\n\nToday Orders: *${a.today_orders}*\nToday Revenue: *₹${a.today_revenue}*\n\nUPI / Paytm: ₹${a.payment_split?.UPI || 0}\nCash: ₹${a.payment_split?.Cash || 0}\nOTP Users: ${a.registered_users || 0}\nRating: ${a.avg_rating || 4.9} ★ (${a.reviews_count || 0} reviews)\n\n*🏆 Top Dishes:*\n${top3}`;
  const waBase = "https:" + `//wa.me/${storeSettings.whatsapp_number}?text=`;
  window.open(waBase + encodeURIComponent(msg), "_blank");
}

function downloadSalesCsv() {
  if (!apiMode) { showToast("CSV export requires live Render backend"); return; }
  if (!isAdminUser() || !authToken) { showToast("🔒 Admin OTP login required"); return; }
  window.open(`./api/orders/export?token=${encodeURIComponent(authToken)}`, "_blank");
}

/* Owner Store Settings & Coupons */
function syncStoreForm() {
  const btn = document.getElementById("store-toggle-btn");
  if (btn) btn.textContent = storeSettings.is_open ? "🟢 OPEN" : "🔴 CLOSED";
  const prep = document.getElementById("set-prep-time");
  if (prep) prep.value = storeSettings.prep_time;
  const del = document.getElementById("set-del-fee");
  if (del) del.value = storeSettings.delivery_fee;
  const ban = document.getElementById("set-banner");
  if (ban) ban.value = storeSettings.banner_text;
}

async function toggleShopOpen() {
  storeSettings.is_open = !storeSettings.is_open;
  syncStoreForm();
  await saveStoreSettings();
}

async function saveStoreSettings() {
  const payload = {
    is_open: storeSettings.is_open,
    prep_time: document.getElementById("set-prep-time").value,
    delivery_fee: parseInt(document.getElementById("set-del-fee").value || "0", 10),
    banner_text: document.getElementById("set-banner").value.trim(),
  };
  if (apiMode) {
    const res = await fetch("./api/store", {
      method: "POST",
      headers: adminHeaders(),
      body: JSON.stringify(payload),
    });
    if (res.status === 401) { lockKitchen(); return; }
    if (res.ok) { const d = await res.json(); storeSettings = d.store; }
  } else {
    storeSettings = { ...storeSettings, ...payload };
  }
  applyStoreUI();
  showToast("💾 Store settings updated!");
}

async function loadOwnerCoupons() {
  if (apiMode && isAdminUser()) {
    const res = await fetch("./api/coupons", { headers: adminHeaders(false) });
    if (res.ok) { const d = await res.json(); ownerCoupons = d.coupons || []; }
  } else {
    ownerCoupons = publicCoupons;
  }
  const wrap = document.getElementById("owner-coupons-list");
  if (!wrap) return;
  wrap.innerHTML = ownerCoupons
    .map(
      (c) => `
      <div style="display:flex;justify-content:space-between;align-items:center;padding:8px 0;border-bottom:1px solid #F3F4F6">
        <div>
          <div style="font-weight:800;font-size:13.5px">${esc(c.code)}</div>
          <div class="muted">${esc(c.description)}</div>
        </div>
        <div style="display:flex;gap:5px">
          <button class="z-ghost-btn" onclick="manageCoupon('toggle', ${c.id}, ${c.active ? 0 : 1})">${c.active ? "✅ On" : "⏸️ Off"}</button>
          <button class="z-ghost-btn" style="color:#DC2626" onclick="manageCoupon('delete', ${c.id})">🗑️</button>
        </div>
      </div>`
    )
    .join("");
}

async function createCoupon() {
  const code = (document.getElementById("cp-code").value || "").trim().toUpperCase();
  const discount_type = document.getElementById("cp-type").value;
  const discount_value = parseInt(document.getElementById("cp-val").value || "0", 10);
  const min_order = parseInt(document.getElementById("cp-min").value || "0", 10);
  if (!code || discount_value < 1) { alert("Valid code & discount required"); return; }
  if (!apiMode) { showToast("Requires live Render backend"); return; }
  const res = await fetch("./api/coupons", {
    method: "POST",
    headers: adminHeaders(),
    body: JSON.stringify({ action: "create", code, discount_type, discount_value, min_order, max_discount: 100 }),
  });
  if (res.ok) {
    document.getElementById("cp-code").value = "";
    document.getElementById("cp-val").value = "";
    document.getElementById("cp-min").value = "";
    await loadStore();
    await loadOwnerCoupons();
    showToast(`🎟️ Coupon ${code} created!`);
  } else {
    const err = await res.json().catch(() => ({}));
    alert(err.error || "Could not create coupon");
  }
}

async function manageCoupon(action, id, active) {
  if (!apiMode) { showToast("Requires live Render backend"); return; }
  const res = await fetch("./api/coupons", {
    method: "POST",
    headers: adminHeaders(),
    body: JSON.stringify({ action, id, active: Boolean(active) }),
  });
  if (res.ok) { await loadStore(); await loadOwnerCoupons(); showToast("Coupons updated"); }
}
