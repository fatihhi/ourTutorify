// ourTutorify - kerangka dasbor tutor: sidebar, bilah atas, menu akun, pindah tampilan, ringkasan, dan profil.
// Dimuat TERAKHIR (setelah app.js, manage.js, dan recap.js). Memakai fungsi bantu dari manage.js:
// esc(), rupiah(), apiSend(), todayLocal(), MONTHS_ID, dan fungsi open...Modal().

const APP_VIEWS = {
  dashboard: "Dashboard",
  murid: "Murid",
  absensi: "Absensi & Rekap",
  nilai: "Nilai",
  materi: "Materi",
  pembayaran: "Pembayaran",
  profil: "Profil Saya",
};
const APP_ALIASES = { "ubah-password": "profil" };
const overview = { attendance: [], payments: [] };
let currentAppView = "dashboard";

// ==========================================
// IDENTITAS & TAMPILAN
// ==========================================
function shellInitials(name) {
  const parts = String(name || "").trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return "?";
  return (parts[0][0] + (parts.length > 1 ? parts[1][0] : "")).toUpperCase();
}

function updateIdentity(user) {
  document.getElementById("avatarInitials").textContent = shellInitials(user.name);
  document.getElementById("avatarName").textContent = user.name || "";
  document.getElementById("menuName").textContent = user.name || "";
  document.getElementById("menuEmail").textContent = user.email || "";
}

function onShellLogin(user) {
  updateIdentity(user); // textContent, bukan innerHTML, supaya nama tidak bisa menyisipkan kode
}

function onShellShown() {
  routeApp();
}

function routeApp() {
  const raw = location.hash.replace("#", "");
  const name = APP_ALIASES[raw] || (APP_VIEWS[raw] ? raw : "dashboard");
  showAppView(name, raw);
}

function showAppView(name, rawHash) {
  currentAppView = name;
  document.querySelectorAll("#appShell .view").forEach((v) => v.classList.toggle("d-none", v.dataset.view !== name));
  document.querySelectorAll(".side-link[data-view]").forEach((a) => {
    const on = a.dataset.view === name;
    a.classList.toggle("active", on);
    if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  document.getElementById("appTitle").textContent = APP_VIEWS[name];
  document.getElementById("appDate").textContent = new Intl.DateTimeFormat("id-ID", {
    weekday: "long", day: "numeric", month: "long", year: "numeric",
  }).format(new Date());
  document.title = `${APP_VIEWS[name]} — ourTutorify`;
  closeSidebar();
  closeUserMenu();

  if (name === "dashboard") renderOverview();
  if (name === "profil") loadProfile();

  // Grafik yang dibuat saat tersembunyi perlu diukur ulang setelah tampil
  requestAnimationFrame(() => {
    try { attendanceChart.resize(); progressChart.resize(); } catch (err) { /* grafik belum siap */ }
  });

  if (rawHash === "ubah-password") {
    requestAnimationFrame(() => {
      document.getElementById("passwordCard").scrollIntoView({ behavior: "smooth", block: "start" });
      document.getElementById("pwCurrent").focus({ preventScroll: true });
    });
  } else {
    window.scrollTo(0, 0);
  }
}

// ==========================================
// SIDEBAR (HP) & MENU AKUN
// ==========================================
function openSidebar() {
  document.getElementById("appSidebar").classList.add("open");
  document.getElementById("appBackdrop").classList.remove("d-none");
  document.getElementById("appBurger").setAttribute("aria-expanded", "true");
}
function closeSidebar() {
  document.getElementById("appSidebar").classList.remove("open");
  document.getElementById("appBackdrop").classList.add("d-none");
  document.getElementById("appBurger").setAttribute("aria-expanded", "false");
}
function closeUserMenu() {
  document.getElementById("userMenu").classList.remove("open");
  document.getElementById("userMenuBtn").setAttribute("aria-expanded", "false");
}
function showGuide() {
  closeSidebar();
  closeUserMenu();
  bootstrap.Modal.getOrCreateInstance(document.getElementById("guideModal")).show();
}

// ==========================================
// RINGKASAN (DASHBOARD)
// ==========================================
const OV_STATUS = {
  PRESENT: ["status-present", "Hadir"],
  EXCUSED: ["status-excused", "Izin"],
  ABSENT: ["status-absent", "Tidak hadir"],
};
const OV_PAY = {
  PAID: ["status-paid", "Lunas"],
  PENDING: ["status-pending", "Belum dibayar"],
  OVERDUE: ["status-overdue", "Terlambat"],
};

async function loadOverview() {
  if (!currentUser) return;
  try {
    const [a, p] = await Promise.all([fetch("/api/reports/summary"), fetch("/api/payments")]);
    overview.attendance = a.ok ? ((await a.json()).data || []) : [];
    overview.payments = p.ok ? ((await p.json()).data || []) : [];
  } catch (err) {
    overview.attendance = [];
    overview.payments = [];
  }
  renderOverview();
}

function shortDate(iso) {
  const d = String(iso || "");
  if (d.length < 10) return "-";
  return `${Number(d.slice(8, 10))} ${MONTHS_ID[Number(d.slice(5, 7)) - 1].slice(0, 3)} ${d.slice(0, 4)}`;
}

function renderOverview() {
  if (!currentUser) return;
  const set = (id, text) => { document.getElementById(id).textContent = text; };
  const first = String(currentUser.name || "").trim().split(/\s+/)[0] || "";
  const students = (typeof studentsCache !== "undefined" ? studentsCache : []).length;

  const monthKey = todayLocal().slice(0, 7);
  const monthName = MONTHS_ID[Number(monthKey.slice(5, 7)) - 1];
  const monthRows = overview.attendance.filter((r) => String(r.date || "").startsWith(monthKey));
  const activeInMonth = new Set(monthRows.map((r) => r.student_id)).size;

  const unpaid = overview.payments.filter((p) => p.payment_status !== "PAID");
  const unpaidTotal = unpaid.reduce((sum, p) => sum + Number(p.amount || 0), 0);
  const late = overview.payments.filter((p) => p.payment_status === "OVERDUE");

  set("ovGreeting", first ? `Halo, ${first}!` : "Halo!");
  set("ovSub", students
    ? "Berikut ringkasan les privat Anda."
    : "Mulai dengan menambahkan murid pertama Anda, lalu catat sesi pertamanya.");

  set("ovStudents", String(students));
  set("ovStudentsSub", students ? "terdaftar" : "belum ada murid");
  set("ovMonthLabel", `Pertemuan ${monthName}`);
  set("ovMonth", String(monthRows.length));
  set("ovMonthSub", monthRows.length ? `${activeInMonth} murid aktif` : "belum ada absensi");
  set("ovUnpaid", rupiah(unpaidTotal));
  set("ovUnpaidSub", unpaid.length ? `${unpaid.length} tagihan` : "semua lunas");
  set("ovLate", String(late.length));
  set("ovLateSub", late.length ? "perlu ditindaklanjuti" : "tidak ada");
  document.getElementById("ovLate").closest(".tile").classList.toggle("alert-on", late.length > 0);

  // Sesi terbaru
  const sessions = overview.attendance.slice(0, 5);
  document.getElementById("ovSessions").innerHTML = sessions.length
    ? sessions.map((r) => {
        const [cls, label] = OV_STATUS[r.status] || ["status-info", r.status];
        return `
          <div class="ov-row">
            <div class="grow"><div>${esc(r.full_name)}</div><div>${esc(r.topic || "-")} • ${esc(shortDate(r.date))}</div></div>
            <span class="status-pill ${cls}">${esc(label)}</span>
          </div>`;
      }).join("")
    : `<div class="ov-empty">Belum ada sesi tercatat.</div>`;

  // Tagihan yang perlu perhatian: terlambat dulu, lalu yang belum dibayar
  const bills = unpaid.slice().sort((a, b) => (b.payment_status === "OVERDUE") - (a.payment_status === "OVERDUE")).slice(0, 5);
  document.getElementById("ovBills").innerHTML = bills.length
    ? bills.map((p) => {
        const [cls, label] = OV_PAY[p.payment_status] || ["status-info", p.payment_status];
        return `
          <div class="ov-row">
            <div class="grow"><div>${esc(p.full_name)}</div><div>${esc(p.billing_month)} • ${esc(rupiah(p.amount))}</div></div>
            <span class="status-pill ${cls}">${esc(label)}</span>
          </div>`;
      }).join("")
    : `<div class="ov-empty">${overview.payments.length ? "Semua tagihan sudah lunas." : "Belum ada tagihan."}</div>`;
}

// ==========================================
// PROFIL & UBAH PASSWORD
// ==========================================
function setMsg(id, text, ok) {
  const el = document.getElementById(id);
  el.textContent = text;
  el.classList.remove("d-none", "msg-ok", "msg-bad");
  el.classList.add(ok ? "msg-ok" : "msg-bad");
}
function clearMsg(id) {
  document.getElementById(id).classList.add("d-none");
}

async function loadProfile() {
  clearMsg("profMsg");
  clearMsg("pwMsg");
  const fill = (u) => {
    document.getElementById("profName").value = u.name || "";
    document.getElementById("profEmail").value = u.email || "";
    document.getElementById("profPhone").value = u.phone_number || "";
  };
  fill(currentUser || {});
  try {
    const res = await fetch("/api/auth/me");
    if (res.ok) fill((await res.json()).data || {});
  } catch (err) { /* tetap tampilkan data yang sudah ada */ }
}

async function saveProfile(e) {
  e.preventDefault();
  clearMsg("profMsg");
  const btn = document.getElementById("profSave");
  const name = document.getElementById("profName").value.trim();
  const phone = document.getElementById("profPhone").value.trim();
  if (name.length < 2) return setMsg("profMsg", "Nama minimal 2 karakter.", false);
  if (phone && !/^[0-9+\-\s()]{6,20}$/.test(phone)) {
    return setMsg("profMsg", "Nomor HP hanya boleh berisi angka, spasi, +, -, dan tanda kurung.", false);
  }
  btn.disabled = true;
  try {
    const result = await apiSend("PUT", "/api/auth/me", { name, phone_number: phone || null });
    currentUser = { ...currentUser, ...result.data };
    updateIdentity(currentUser);
    setMsg("profMsg", "Perubahan tersimpan.", true);
  } catch (err) {
    setMsg("profMsg", err.message, false);
  } finally {
    btn.disabled = false;
  }
}

async function changePassword(e) {
  e.preventDefault();
  clearMsg("pwMsg");
  const btn = document.getElementById("pwSave");
  const current = document.getElementById("pwCurrent").value;
  const next = document.getElementById("pwNew").value;
  const again = document.getElementById("pwNew2").value;
  if (!current) return setMsg("pwMsg", "Isi password saat ini.", false);
  if (next.length < 8) return setMsg("pwMsg", "Password baru minimal 8 karakter.", false);
  if (new TextEncoder().encode(next).length > 72) return setMsg("pwMsg", "Password baru terlalu panjang (maksimal 72 byte).", false);
  if (next !== again) return setMsg("pwMsg", "Password baru dan ulangannya tidak sama.", false);
  if (next === current) return setMsg("pwMsg", "Password baru harus berbeda dari yang lama.", false);

  btn.disabled = true;
  try {
    await apiSend("POST", "/api/auth/change-password", { current_password: current, new_password: next });
    document.getElementById("passwordForm").reset();
    document.querySelectorAll("#passwordForm [data-toggle-pw]").forEach((b) => {
      document.getElementById(b.dataset.togglePw).type = "password";
      b.setAttribute("aria-pressed", "false");
      b.setAttribute("aria-label", "Tampilkan password");
    });
    setMsg("pwMsg", "Password berhasil diganti.", true);
  } catch (err) {
    setMsg("pwMsg", err.message, false);
  } finally {
    btn.disabled = false;
  }
}

// ==========================================
// PASANG KE HALAMAN
// ==========================================
function initShell() {
  if (!document.getElementById("appShell")) return;

  // Grafik mengikuti tinggi kotaknya (300px), bukan rasio bawaan
  [attendanceChart, progressChart].forEach((c) => { c.options.maintainAspectRatio = false; c.update(); });

  document.getElementById("appBurger").addEventListener("click", () => {
    if (document.getElementById("appSidebar").classList.contains("open")) closeSidebar(); else openSidebar();
  });
  document.getElementById("appBackdrop").addEventListener("click", closeSidebar);
  document.querySelectorAll(".side-link[data-view]").forEach((a) => a.addEventListener("click", closeSidebar));

  const menuBtn = document.getElementById("userMenuBtn");
  menuBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    const open = document.getElementById("userMenu").classList.toggle("open");
    menuBtn.setAttribute("aria-expanded", String(open));
  });
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".app-user")) closeUserMenu();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { closeUserMenu(); closeSidebar(); }
  });
  document.querySelectorAll("#userMenu a").forEach((a) => a.addEventListener("click", closeUserMenu));
  document.getElementById("menuGuide").addEventListener("click", showGuide);
  document.getElementById("sideGuide").addEventListener("click", showGuide);
  document.getElementById("menuLogout").addEventListener("click", () => { closeUserMenu(); handleLogout(); });

  window.addEventListener("hashchange", () => {
    if (currentUser) routeApp();
  });

  document.getElementById("profileForm").addEventListener("submit", saveProfile);
  document.getElementById("passwordForm").addEventListener("submit", changePassword);

  // Setiap kali data dimuat ulang (login, tambah/ubah/hapus), ringkasan ikut diperbarui
  const baseRefresh = refreshAllDashboardData;
  refreshAllDashboardData = async function (...args) {
    const result = await baseRefresh(...args);
    loadOverview();
    return result;
  };
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", initShell);
} else {
  initShell();
}
