// ourTutorify - pengelolaan murid & absensi (tambah, ubah, hapus, catat absensi)
// Dimuat SETELAH app.js. Fungsi bernama sama di file ini menggantikan versi di app.js.

let attendancesCache = [];
let gradesCache = [];
let selectedGradeStudent = null;
let materialsCache = [];
let editingMaterial = null;
let currentUser = null; // akun yang sedang masuk (null = belum masuk)
let editingAttendance = null;
let paymentsCache = [];
let selectedPaymentStudent = ""; // "" = semua murid
let bankAccountCache = {};
const MONTHS_ID = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober", "November", "Desember"];
let selectedMaterialStudent = ""; // "" = semua murid

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}

function todayLocal() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function errorText(data) {
  if (data && typeof data.detail === "string") return data.detail;
  if (data && Array.isArray(data.detail)) return "Periksa kembali isian formulir.";
  return "Terjadi kesalahan, coba lagi.";
}

async function apiSend(method, url, body) {
  const res = await fetch(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  let data = null;
  try { data = await res.json(); } catch (e) { /* respons tanpa isi */ }
  if (!res.ok) throw new Error(res.status === 401 ? "Silakan login sebagai tutor dulu." : errorText(data));
  return data;
}

// ==========================================
// TABEL MURID
// ==========================================
async function loadStudentsFromApi() {
  const tbody = document.getElementById("studentsTableBody");
  const statEl = document.getElementById("statMuridAktif");
  try {
    const res = await fetch("/api/students");
    if (res.status === 401) throw new Error("Silakan login sebagai tutor untuk melihat data.");
    if (!res.ok) throw new Error("Gagal mengambil data murid");
    const students = await res.json();
    studentsCache = Array.isArray(students) ? students : [];

    if (studentsCache.length === 0) {
      tbody.innerHTML = `<tr><td colspan="5" class="text-secondary small">Belum ada murid. Klik "+ Tambah Murid" untuk mulai.</td></tr>`;
      statEl.textContent = "0 Murid aktif terdaftar";
      return;
    }

    tbody.innerHTML = studentsCache.map((s) => `
      <tr>
        <td class="small fw-medium">${esc(s.full_name)}</td>
        <td class="small">${esc(s.grade_level)}</td>
        <td class="small">${esc(s.subject_name || s.subject_id)}</td>
        <td class="small"><code>${esc(s.student_code)}</code></td>
        <td class="text-end text-nowrap">
          <button class="btn btn-sm btn-outline-dark rounded-pill py-0" data-action="edit" data-id="${esc(s.id)}">Ubah</button>
          <button class="btn btn-sm btn-outline-danger rounded-pill py-0" data-action="delete" data-id="${esc(s.id)}">Hapus</button>
        </td>
      </tr>
    `).join("");

    statEl.textContent = `${studentsCache.length} Murid aktif terdaftar`;
    attendanceChart.data.datasets[1].data[1] = studentsCache.length;
    attendanceChart.update();
  } catch (err) {
    studentsCache = [];
    tbody.innerHTML = `<tr><td colspan="5" class="text-danger small">${esc(err.message)}</td></tr>`;
    statEl.textContent = "Login untuk melihat murid";
  }
}

// ==========================================
// TABEL RIWAYAT ABSENSI
// ==========================================
async function loadAttendanceSummaryFromApi() {
  const tbody = document.getElementById("attendancesTableBody");
  try {
    const res = await fetch("/api/reports/summary");
    if (res.status === 401) throw new Error("Silakan login sebagai tutor untuk melihat data.");
    if (!res.ok) throw new Error("Gagal mengambil riwayat absensi");
    const result = await res.json();
    const rows = result.data || [];

    const pin = document.getElementById("parentPinInput")?.value.trim().toUpperCase();
    const matched = activeViewMode === "ortu" && pin
      ? studentsCache.find((s) => (s.student_code || "").toUpperCase() === pin)
      : null;
    const filtered = matched ? rows.filter((r) => r.student_id === matched.id) : rows;
    attendancesCache = filtered;

    attendanceChart.data.datasets[0].data[1] = filtered.length;
    attendanceChart.update();
    document.getElementById("statBulanIni").textContent = `${filtered.length} Pertemuan`;

    if (filtered.length === 0) {
      tbody.innerHTML = `<tr><td colspan="4" class="text-secondary small">Belum ada riwayat absensi tercatat.</td></tr>`;
      return;
    }

    const canEdit = activeViewMode !== "ortu";
    tbody.innerHTML = filtered.map((r) => `
      <tr>
        <td class="small fw-medium">${esc(r.full_name)}</td>
        <td class="small">${esc(r.topic)}<div class="text-secondary" style="font-size:.75rem">${esc(String(r.date || "").slice(0, 10))}</div></td>
        <td class="small"><span class="badge bg-light text-dark border">${esc(r.status)}</span></td>
        <td class="text-end text-nowrap">${r.proof_photo ? `
          <button class="btn btn-sm btn-outline-secondary rounded-pill py-0" data-att-action="photo" data-id="${esc(r.id)}">Foto</button>` : ""}${canEdit ? `
          <button class="btn btn-sm btn-outline-dark rounded-pill py-0" data-att-action="edit" data-id="${esc(r.id)}">Ubah</button>
          <button class="btn btn-sm btn-outline-danger rounded-pill py-0" data-att-action="delete" data-id="${esc(r.id)}">Hapus</button>` : ""}
        </td>
      </tr>
    `).join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="4" class="text-danger small">${esc(err.message)}</td></tr>`;
  }
}

// ==========================================
// FORM MURID (tambah & ubah)
// ==========================================
async function loadSubjectOptions(selectedId) {
  const select = document.getElementById("studentSubject");
  try {
    const res = await fetch("/api/subjects");
    if (!res.ok) throw new Error("gagal");
    const result = await res.json();
    select.innerHTML = result.data
      .map((s) => `<option value="${esc(s.id)}">${esc(s.subject_name)}</option>`)
      .join("");
    if (selectedId) select.value = selectedId;
  } catch (err) {
    select.innerHTML = `<option value="">(login dulu untuk memuat program)</option>`;
  }
}

async function openStudentModal(student = null) {
  document.getElementById("studentForm").reset();
  document.getElementById("studentFormError").classList.add("d-none");
  document.getElementById("studentId").value = student ? student.id : "";
  document.getElementById("studentModalTitle").textContent = student ? "Ubah Data Murid" : "Tambah Murid";
  if (student) {
    document.getElementById("studentName").value = student.full_name || "";
    document.getElementById("studentGrade").value = student.grade_level || "";
  }
  await loadSubjectOptions(student ? student.subject_id : null);
  bootstrap.Modal.getOrCreateInstance(document.getElementById("studentModal")).show();
}

async function submitStudent(e) {
  e.preventDefault();
  const errorBox = document.getElementById("studentFormError");
  const submitBtn = e.target.querySelector("button[type=submit]");
  errorBox.classList.add("d-none");
  submitBtn.disabled = true;

  const id = document.getElementById("studentId").value;
  const payload = {
    full_name: document.getElementById("studentName").value.trim(),
    grade_level: document.getElementById("studentGrade").value.trim(),
    subject_id: document.getElementById("studentSubject").value,
  };
  try {
    if (id) {
      await apiSend("PUT", `/api/students/${encodeURIComponent(id)}`, payload);
    } else {
      await apiSend("POST", "/api/students", payload);
    }
    bootstrap.Modal.getOrCreateInstance(document.getElementById("studentModal")).hide();
    await refreshAllDashboardData();
  } catch (err) {
    errorBox.textContent = err.message;
    errorBox.classList.remove("d-none");
  } finally {
    submitBtn.disabled = false;
  }
}

async function deleteStudent(student) {
  const ok = confirm(
    `Hapus murid "${student.full_name}"?\n\n` +
    "Semua absensi, nilai, materi, dan tagihan murid ini ikut terhapus dan tidak bisa dikembalikan."
  );
  if (!ok) return;
  try {
    await apiSend("DELETE", `/api/students/${encodeURIComponent(student.id)}`);
    await refreshAllDashboardData();
  } catch (err) {
    alert(err.message);
  }
}

// ==========================================
// FORM ABSENSI
// ==========================================
function openAttendanceModal() {
  const errorBox = document.getElementById("attError");
  document.getElementById("attendanceForm").reset();
  errorBox.classList.add("d-none");

  const select = document.getElementById("attStudent");
  select.innerHTML = studentsCache
    .map((s) => `<option value="${esc(s.id)}">${esc(s.full_name)}</option>`)
    .join("");
  if (studentsCache.length === 0) {
    errorBox.textContent = "Belum ada murid. Login dan tambahkan murid dulu.";
    errorBox.classList.remove("d-none");
  }
  document.getElementById("attDate").value = todayLocal();
  bootstrap.Modal.getOrCreateInstance(document.getElementById("attendanceModal")).show();
}

async function submitAttendance(e) {
  e.preventDefault();
  const errorBox = document.getElementById("attError");
  const submitBtn = e.target.querySelector("button[type=submit]");
  errorBox.classList.add("d-none");
  submitBtn.disabled = true;

  const payload = {
    student_id: document.getElementById("attStudent").value,
    date: document.getElementById("attDate").value,
    topic: document.getElementById("attTopic").value.trim(),
    status: document.getElementById("attStatus").value,
    notes: document.getElementById("attNotes").value.trim() || "-",
  };
  try {
    // Siapkan foto lebih dulu: kalau formatnya bermasalah, absensi belum tersimpan
    const photoFile = document.getElementById("attPhoto").files[0];
    const photoBlob = photoFile ? await prepareProofImage(photoFile) : null;

    const created = await apiSend("POST", "/api/attendances", payload);
    bootstrap.Modal.getOrCreateInstance(document.getElementById("attendanceModal")).hide();
    if (photoBlob) {
      try {
        await uploadAttendancePhoto(created.data.id, photoBlob);
      } catch (err) {
        alert(`Absensi tersimpan, tetapi foto gagal diunggah: ${err.message}\nBuka "Ubah" pada absensi itu untuk mencoba lagi.`);
      }
    }
    await refreshAllDashboardData();
  } catch (err) {
    errorBox.textContent = err.message;
    errorBox.classList.remove("d-none");
  } finally {
    submitBtn.disabled = false;
  }
}

// ==========================================
// STATUS MASUK: dasbor hanya tampil untuk akun yang sudah login
// ==========================================
// Tiga tampilan: halaman depan (belum masuk), halaman masuk/daftar (#masuk, #daftar, #orang-tua), dan dasbor tutor
const AUTH_ROUTES = { "#masuk": ["tutor", "login"], "#daftar": ["tutor", "register"], "#orang-tua": ["parent", null] };

function showLoggedOutView() {
  const route = AUTH_ROUTES[location.hash];
  document.querySelectorAll(".landing-only").forEach((el) => el.classList.toggle("d-none", !!route));
  document.querySelectorAll(".auth-only").forEach((el) => el.classList.toggle("d-none", !route));
  if (route) {
    showAuthRole(route[0]);
    if (route[1]) showAuthTab(route[1]);
    window.scrollTo(0, 0);
  }
}

function setDashboardVisible(visible) {
  document.querySelectorAll(".dashboard-only").forEach((el) => el.classList.toggle("d-none", !visible));
  if (visible) {
    document.querySelectorAll(".auth-only, .landing-only").forEach((el) => el.classList.add("d-none"));
    if (typeof onShellShown === "function") onShellShown(); // pilih tampilan dasbor sesuai alamat (shell.js)
  } else {
    showLoggedOutView();
  }
}

function resetDashboardState() {
  // Kosongkan semua data di memori dan di layar supaya tidak bocor ke akun berikutnya
  studentsCache = [];
  attendancesCache = [];
  gradesCache = [];
  materialsCache = [];
  paymentsCache = [];
  bankAccountCache = {};
  selectedGradeStudent = null;
  selectedMaterialStudent = "";
  selectedPaymentStudent = "";

  const loading = (id, cols, text) => {
    const el = document.getElementById(id);
    if (el) el.innerHTML = `<tr><td colspan="${cols}" class="text-secondary small">${text}</td></tr>`;
  };
  loading("studentsTableBody", 5, "Memuat data murid...");
  loading("attendancesTableBody", 4, "Memuat riwayat absensi...");
  loading("gradesTableBody", 5, "Memuat nilai...");
  const materials = document.getElementById("materialsContainer");
  if (materials) materials.innerHTML = "";
  const payments = document.getElementById("paymentsListArea");
  if (payments) payments.innerHTML = "";

  document.getElementById("statBulanIni").textContent = "—";
  document.getElementById("statMuridAktif").textContent = "Memuat jumlah murid aktif...";
  attendanceChart.data.datasets.forEach((ds) => { ds.data = [0, 0]; });
  attendanceChart.update();
  progressChart.data.labels = [];
  progressChart.data.datasets[0].data = [];
  progressChart.update();
}

function renderLoggedOut() {
  currentUser = null;
  resetDashboardState();
  const loginForm = document.getElementById("loginForm");
  const registerForm = document.getElementById("registerForm");
  if (loginForm) loginForm.reset();
  if (registerForm) registerForm.reset();
  const pinForm = document.getElementById("authPinForm");
  if (pinForm) pinForm.reset();
  showAuthRole("tutor");
  // Setelah keluar, kembali ke halaman depan (kecuali sedang membuka #masuk, #daftar, atau #orang-tua)
  if (!AUTH_ROUTES[location.hash] && location.hash) history.replaceState(null, "", location.pathname + location.search);
  setDashboardVisible(false);
  window.scrollTo(0, 0);
}

function renderLoggedIn(user) {
  currentUser = user;
  if (typeof onShellLogin === "function") onShellLogin(user); // nama & avatar di bilah atas (shell.js)
  if (AUTH_ROUTES[location.hash]) history.replaceState(null, "", location.pathname + location.search);
  setDashboardVisible(true);
}

async function checkSession() {
  try {
    const res = await fetch("/api/auth/me");
    if (!res.ok) return renderLoggedOut();
    const result = await res.json();
    renderLoggedIn(result.data);
    await refreshAllDashboardData();
  } catch (err) {
    renderLoggedOut();
  }
}

async function refreshAllDashboardData() {
  if (!currentUser) return; // belum masuk: tidak ada data yang diminta
  await loadStudentsFromApi();
  await Promise.all([
    loadAttendanceSummaryFromApi(),
    loadGradesChart(),
    loadMaterialsFromApi(),
    loadPaymentsFromApi(),
  ]);
}

// ==========================================
// HALAMAN MASUK / DAFTAR
// ==========================================
function showAuthTab(name) {
  const login = name === "login";
  document.getElementById("loginForm").classList.toggle("d-none", !login);
  document.getElementById("registerForm").classList.toggle("d-none", login);
  document.getElementById("authSwitchLogin").classList.toggle("d-none", !login);
  document.getElementById("authSwitchRegister").classList.toggle("d-none", login);
  document.querySelectorAll(".auth-tab").forEach((b) => b.classList.toggle("active", b.dataset.authTab === name));
  document.getElementById("authTitle").textContent = login ? "Selamat datang kembali" : "Buat akun tutor";
  document.getElementById("authSub").textContent = login
    ? "Masuk untuk mengelola murid, absensi, nilai, dan tagihan les Anda."
    : "Setelah daftar, Anda langsung masuk dan bisa menambahkan murid.";
  document.getElementById("loginError").classList.add("d-none");
  document.getElementById("regError").classList.add("d-none");
}

// Pilihan jenis akun: tutor (masuk/daftar) atau orang tua (PIN)
function showAuthRole(role) {
  const parent = role === "parent";
  document.querySelectorAll(".role-card").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.role === role)));
  document.getElementById("tutorBlock").classList.toggle("d-none", parent);
  document.getElementById("parentBlock").classList.toggle("d-none", !parent);

  // Password selalu kembali tersembunyi saat berpindah
  document.querySelectorAll("[data-toggle-pw]").forEach((btn) => {
    document.getElementById(btn.dataset.togglePw).type = "password";
    btn.setAttribute("aria-pressed", "false");
    btn.setAttribute("aria-label", "Tampilkan password");
  });
  document.getElementById("authPinError").classList.add("d-none");

  if (parent) {
    document.getElementById("authTitle").textContent = "Pantau belajar anak Anda";
    document.getElementById("authSub").textContent = "Masukkan PIN dari tutor untuk melihat kehadiran, nilai, materi, dan tagihan anak.";
    document.getElementById("authPinInput").focus();
  } else {
    showAuthTab("login");
  }
}

// Orang tua: PIN dari tutor, lalu pindah ke halaman pemantauan
async function handleParentPin(e) {
  e.preventDefault();
  const errorBox = document.getElementById("authPinError");
  const btn = document.getElementById("authPinSubmit");
  const pin = document.getElementById("authPinInput").value;
  const fail = (msg) => {
    errorBox.textContent = msg;
    errorBox.classList.remove("d-none");
  };
  errorBox.classList.add("d-none");
  if (pin.length < 4) return fail("Masukkan PIN yang lengkap.");

  btn.disabled = true;
  try {
    const res = await fetch("/api/parent/login", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pin }),
    });
    let data = null;
    try { data = await res.json(); } catch (err) { /* respons tanpa isi */ }
    if (!res.ok) throw new Error(data && typeof data.detail === "string" ? data.detail : "PIN tidak valid.");
    window.location.href = "/frontend/parent.html"; // tombol tetap nonaktif selama berpindah halaman
  } catch (err) {
    fail(err instanceof TypeError ? "Tidak bisa terhubung ke server. Pastikan server berjalan." : err.message);
    btn.disabled = false;
  }
}

async function handleLogin(e) {
  e.preventDefault();
  const errorBox = document.getElementById("loginError");
  const submitBtn = e.target.querySelector("button[type=submit]");
  errorBox.classList.add("d-none");
  submitBtn.disabled = true;
  try {
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: document.getElementById("loginEmailInput").value.trim(),
        password: document.getElementById("loginPasswordInput").value,
      }),
    });
    let data = null;
    try { data = await res.json(); } catch (err) { /* respons tanpa isi */ }
    if (!res.ok) throw new Error(data && typeof data.detail === "string" ? data.detail : "Email atau password tidak valid.");

    document.getElementById("loginPasswordInput").value = "";
    renderLoggedIn(data.data);
    refreshAllDashboardData();
  } catch (err) {
    errorBox.textContent = err instanceof TypeError ? "Tidak bisa terhubung ke server. Pastikan server berjalan." : err.message;
    errorBox.classList.remove("d-none");
  } finally {
    submitBtn.disabled = false;
  }
}

// ==========================================
// DAFTAR AKUN (tutor)
// ==========================================
function registerErrorText(status, data) {
  if (data && typeof data.detail === "string") {
    return status === 409 ? `${data.detail}. Silakan masuk lewat tab "Masuk".` : data.detail;
  }
  if (data && Array.isArray(data.detail) && data.detail.length) {
    const field = String(data.detail[0].loc ? data.detail[0].loc[data.detail[0].loc.length - 1] : "");
    const labels = { name: "Nama", email: "Email", password: "Password", phone_number: "Nomor HP" };
    return `${labels[field] || "Isian"} tidak valid. Periksa kembali.`;
  }
  return "Pendaftaran gagal, coba lagi.";
}

async function handleRegister(e) {
  e.preventDefault();
  const errorBox = document.getElementById("regError");
  const submitBtn = e.target.querySelector("button[type=submit]");
  errorBox.classList.add("d-none");

  const name = document.getElementById("regName").value.trim();
  const email = document.getElementById("regEmail").value.trim();
  const phone = document.getElementById("regPhone").value.trim();
  const password = document.getElementById("regPassword").value;
  const password2 = document.getElementById("regPassword2").value;

  const fail = (msg) => {
    errorBox.textContent = msg;
    errorBox.classList.remove("d-none");
  };
  if (name.length < 2) return fail("Nama minimal 2 karakter.");
  if (password.length < 8) return fail("Password minimal 8 karakter.");
  if (new TextEncoder().encode(password).length > 72) return fail("Password terlalu panjang (maksimal 72 byte).");
  if (password !== password2) return fail("Password dan ulangi password tidak sama.");
  if (phone && !/^[0-9+\-\s()]{6,20}$/.test(phone)) return fail("Nomor HP hanya boleh berisi angka, spasi, +, -, dan tanda kurung.");

  submitBtn.disabled = true;
  try {
    const res = await fetch("/api/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, email, password, phone_number: phone || null }),
    });
    let data = null;
    try { data = await res.json(); } catch (err) { /* respons tanpa isi */ }
    if (!res.ok) throw new Error(registerErrorText(res.status, data));

    document.getElementById("registerForm").reset();
    renderLoggedIn(data.data);
    refreshAllDashboardData();
  } catch (err) {
    fail(err instanceof TypeError ? "Tidak bisa terhubung ke server. Pastikan server berjalan." : err.message);
  } finally {
    submitBtn.disabled = false;
  }
}

// ==========================================
// FOTO BUKTI ABSENSI
// ==========================================
async function prepareProofImage(file) {
  // Validasi + perkecil di browser (maks. 1600px, JPEG) supaya unggahan ringan
  if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
    throw new Error("Foto harus berformat JPG, PNG, atau WEBP.");
  }
  let bitmap;
  try {
    bitmap = await createImageBitmap(file);
  } catch (err) {
    throw new Error("Foto tidak bisa dibaca. Coba foto lain.");
  }
  const scale = Math.min(1, 1600 / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(bitmap.width * scale));
  canvas.height = Math.max(1, Math.round(bitmap.height * scale));
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#ffffff"; // latar putih untuk PNG transparan
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  if (bitmap.close) bitmap.close();

  const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.82));
  if (!blob) throw new Error("Foto gagal diproses. Coba foto lain.");
  if (blob.size > 5 * 1024 * 1024) throw new Error("Foto terlalu besar (maksimal 5 MB).");
  return blob;
}

async function uploadAttendancePhoto(attendanceId, blob) {
  const form = new FormData();
  form.append("file", blob, "bukti.jpg");
  const res = await fetch(`/api/attendances/${encodeURIComponent(attendanceId)}/photo`, { method: "POST", body: form });
  let data = null;
  try { data = await res.json(); } catch (err) { /* respons tanpa isi */ }
  if (!res.ok) throw new Error(res.status === 401 ? "Silakan login sebagai tutor dulu." : errorText(data));
}

function openPhotoViewer(row) {
  const pin = getActivePinParam(); // mode orang tua membawa PIN
  document.getElementById("photoViewImg").src = `/api/attendances/${encodeURIComponent(row.id)}/photo${pin}`;
  document.getElementById("photoViewTitle").textContent = `${row.full_name || "Murid"} — ${row.topic || "Sesi"}`;
  document.getElementById("photoViewCaption").textContent = String(row.date || "").slice(0, 10);
  bootstrap.Modal.getOrCreateInstance(document.getElementById("photoViewModal")).show();
}

function openPaymentProof(payment) {
  document.getElementById("photoViewImg").src = `/api/payments/${encodeURIComponent(payment.id)}/proof?v=${Date.now()}`;
  document.getElementById("photoViewTitle").textContent = `Bukti transfer: ${payment.full_name || "Murid"} - ${payment.billing_month || ""}`;
  document.getElementById("photoViewCaption").textContent = payment.parent_claimed_at
    ? `Dikirim ${String(payment.parent_claimed_at).slice(0, 10)}` : "";
  bootstrap.Modal.getOrCreateInstance(document.getElementById("photoViewModal")).show();
}

function renderEditPhotoArea() {
  const area = document.getElementById("editAttPhotoArea");
  if (!area) return;
  const row = editingAttendance;
  if (row && row.proof_photo) {
    area.innerHTML = `
      <img src="/api/attendances/${esc(row.id)}/photo?t=${Date.now()}" alt="Foto bukti" class="img-thumbnail" style="max-height:140px">
      <div><button type="button" class="btn btn-sm btn-outline-danger rounded-pill py-0 mt-2" onclick="removeAttendancePhoto()">Hapus foto</button></div>`;
  } else {
    area.innerHTML = `<div class="small text-secondary">Belum ada foto.</div>`;
  }
}

async function removeAttendancePhoto() {
  if (!editingAttendance) return;
  if (!confirm("Hapus foto bukti absensi ini?")) return;
  try {
    await apiSend("DELETE", `/api/attendances/${encodeURIComponent(editingAttendance.id)}/photo`);
    editingAttendance.proof_photo = null;
    renderEditPhotoArea();
    await loadAttendanceSummaryFromApi();
  } catch (err) {
    alert(err.message);
  }
}

// ==========================================
// UBAH & HAPUS ABSENSI
// ==========================================
function openEditAttendanceModal(row) {
  const errorBox = document.getElementById("editAttError");
  errorBox.classList.add("d-none");
  document.getElementById("editAttId").value = row.id;
  document.getElementById("editAttStudent").value = row.full_name || "";
  document.getElementById("editAttDate").value = String(row.date || "").slice(0, 10);
  document.getElementById("editAttStatus").value = row.status || "PRESENT";
  document.getElementById("editAttTopic").value = row.topic || "";
  document.getElementById("editAttNotes").value = row.notes && row.notes !== "-" ? row.notes : "";
  document.getElementById("editAttPhoto").value = "";
  editingAttendance = row;
  renderEditPhotoArea();
  bootstrap.Modal.getOrCreateInstance(document.getElementById("editAttendanceModal")).show();
}

async function submitEditAttendance(e) {
  e.preventDefault();
  const errorBox = document.getElementById("editAttError");
  const submitBtn = e.target.querySelector("button[type=submit]");
  errorBox.classList.add("d-none");
  submitBtn.disabled = true;

  const id = document.getElementById("editAttId").value;
  const payload = {
    date: document.getElementById("editAttDate").value || null,
    topic: document.getElementById("editAttTopic").value.trim(),
    status: document.getElementById("editAttStatus").value,
    notes: document.getElementById("editAttNotes").value.trim() || "-",
  };
  try {
    const photoFile = document.getElementById("editAttPhoto").files[0];
    const photoBlob = photoFile ? await prepareProofImage(photoFile) : null;

    await apiSend("PUT", `/api/attendances/${encodeURIComponent(id)}`, payload);
    bootstrap.Modal.getOrCreateInstance(document.getElementById("editAttendanceModal")).hide();
    if (photoBlob) {
      try {
        await uploadAttendancePhoto(id, photoBlob);
      } catch (err) {
        alert(`Perubahan tersimpan, tetapi foto gagal diunggah: ${err.message}`);
      }
    }
    await refreshAllDashboardData();
  } catch (err) {
    errorBox.textContent = err.message;
    errorBox.classList.remove("d-none");
  } finally {
    submitBtn.disabled = false;
  }
}

async function deleteAttendance(row) {
  const ok = confirm(
    `Hapus absensi "${row.full_name}" (${row.topic || "-"})?\n\nCatatan ini tidak bisa dikembalikan.`
  );
  if (!ok) return;
  try {
    await apiSend("DELETE", `/api/attendances/${encodeURIComponent(row.id)}`);
    await refreshAllDashboardData();
  } catch (err) {
    alert(err.message);
  }
}

// ==========================================
// NILAI: grafik, daftar, tambah, ubah, hapus
// ==========================================
function weightedAverage(list) {
  const totalWeight = list.reduce((sum, g) => sum + Number(g.weight || 1), 0);
  if (!totalWeight) return null;
  return list.reduce((sum, g) => sum + Number(g.score) * Number(g.weight || 1), 0) / totalWeight;
}

function renderGradeFilter(ortu) {
  const select = document.getElementById("gradeStudentFilter");
  const toolbar = document.getElementById("gradesToolbar");
  if (!select || !toolbar) return;
  toolbar.classList.toggle("d-none", ortu);
  if (ortu) return;

  if (!studentsCache.some((s) => s.id === selectedGradeStudent)) {
    selectedGradeStudent = studentsCache.length ? studentsCache[0].id : null;
  }
  select.innerHTML = studentsCache.length
    ? studentsCache.map((s) => `<option value="${esc(s.id)}">${esc(s.full_name)}</option>`).join("")
    : `<option value="">(belum ada murid)</option>`;
  if (selectedGradeStudent) select.value = selectedGradeStudent;
}

async function loadGradesChart() {
  const ortu = activeViewMode === "ortu";
  try {
    const res = await fetch(`/api/grades${getActivePinParam()}`);
    if (res.ok) {
      const result = await res.json();
      gradesCache = result.data || [];
    } else if (res.status === 401) {
      gradesCache = [];
    } else {
      return;
    }
  } catch (err) {
    console.error("Gagal memuat nilai:", err);
    return;
  }

  renderGradeFilter(ortu);
  const visible = ortu ? gradesCache : gradesCache.filter((g) => g.student_id === selectedGradeStudent);

  // Grafik
  const name = visible.length ? visible[0].full_name : "";
  progressChart.data.labels = visible.map((g) => g.title);
  progressChart.data.datasets[0].label = visible.length ? `Nilai ${name}` : "Belum ada nilai";
  progressChart.data.datasets[0].data = visible.map((g) => Number(g.score));
  progressChart.update();

  // Rata-rata tertimbang
  const avg = weightedAverage(visible);
  const summary = document.getElementById("gradesSummary");
  if (summary) {
    summary.textContent = avg === null
      ? "Belum ada nilai tercatat."
      : `Rata-rata tertimbang: ${avg.toFixed(1)} (dari ${visible.length} nilai)`;
  }

  // Daftar nilai
  const tbody = document.getElementById("gradesTableBody");
  if (!tbody) return;
  if (visible.length === 0) {
    tbody.innerHTML = `<tr><td colspan="5" class="text-secondary small">Belum ada nilai. ${ortu ? "" : 'Klik "+ Input Nilai".'}</td></tr>`;
    return;
  }
  tbody.innerHTML = visible.map((g) => `
    <tr>
      <td class="small fw-medium">${esc(g.title)}</td>
      <td class="small">${esc(String(g.exam_date || "").slice(0, 10))}</td>
      <td class="small">${esc(Number(g.score))}</td>
      <td class="small">x${esc(g.weight)}</td>
      <td class="text-end text-nowrap">${ortu ? "" : `
        <button class="btn btn-sm btn-outline-dark rounded-pill py-0" data-grade-action="edit" data-id="${esc(g.id)}">Ubah</button>
        <button class="btn btn-sm btn-outline-danger rounded-pill py-0" data-grade-action="delete" data-id="${esc(g.id)}">Hapus</button>`}
      </td>
    </tr>
  `).join("");
}

function openGradeModal(grade = null) {
  const errorBox = document.getElementById("gradeError");
  document.getElementById("gradeForm").reset();
  errorBox.classList.add("d-none");
  document.getElementById("gradeId").value = grade ? grade.id : "";
  document.getElementById("gradeModalTitle").textContent = grade ? "Ubah Nilai" : "Input Nilai";

  const select = document.getElementById("gradeStudent");
  select.innerHTML = studentsCache
    .map((s) => `<option value="${esc(s.id)}">${esc(s.full_name)}</option>`)
    .join("");
  if (studentsCache.length === 0) {
    errorBox.textContent = "Belum ada murid. Login dan tambahkan murid dulu.";
    errorBox.classList.remove("d-none");
  }
  select.value = grade ? grade.student_id : (selectedGradeStudent || "");
  select.disabled = !!grade; // murid tidak bisa dipindah saat mengubah nilai

  document.getElementById("gradeTitle").value = grade ? grade.title : "";
  document.getElementById("gradeScore").value = grade ? Number(grade.score) : "";
  document.getElementById("gradeWeight").value = grade ? grade.weight : 1;
  document.getElementById("gradeDate").value = grade ? String(grade.exam_date).slice(0, 10) : todayLocal();
  bootstrap.Modal.getOrCreateInstance(document.getElementById("gradeModal")).show();
}

async function submitGrade(e) {
  e.preventDefault();
  const errorBox = document.getElementById("gradeError");
  const submitBtn = e.target.querySelector("button[type=submit]");
  errorBox.classList.add("d-none");
  submitBtn.disabled = true;

  const id = document.getElementById("gradeId").value;
  const studentId = document.getElementById("gradeStudent").value;
  const payload = {
    title: document.getElementById("gradeTitle").value.trim(),
    score: Number(document.getElementById("gradeScore").value),
    weight: parseInt(document.getElementById("gradeWeight").value, 10) || 1,
    exam_date: document.getElementById("gradeDate").value,
  };
  try {
    if (id) {
      await apiSend("PUT", `/api/grades/${encodeURIComponent(id)}`, payload);
    } else {
      await apiSend("POST", "/api/grades", { ...payload, student_id: studentId });
      selectedGradeStudent = studentId; // langsung tampilkan murid yang baru diberi nilai
    }
    bootstrap.Modal.getOrCreateInstance(document.getElementById("gradeModal")).hide();
    await loadGradesChart();
  } catch (err) {
    errorBox.textContent = err.message;
    errorBox.classList.remove("d-none");
  } finally {
    submitBtn.disabled = false;
  }
}

async function deleteGrade(grade) {
  const ok = confirm(`Hapus nilai "${grade.title}" (${Number(grade.score)})?\n\nCatatan ini tidak bisa dikembalikan.`);
  if (!ok) return;
  try {
    await apiSend("DELETE", `/api/grades/${encodeURIComponent(grade.id)}`);
    await loadGradesChart();
  } catch (err) {
    alert(err.message);
  }
}

// ==========================================
// MATERI (berbasis tautan)
// ==========================================
function safeHttpUrl(value) {
  try {
    const u = new URL(String(value));
    return u.protocol === "http:" || u.protocol === "https:" ? u.href : null;
  } catch (e) {
    return null;
  }
}

function isUploadedMaterial(m) {
  return String(m.file_url || "").startsWith("/api/materials/");
}

function internalFileUrl(m, ortu) {
  // Mode orang tua membawa PIN agar server tahu file ini boleh dibuka
  const pin = ortu && m.student_code ? `?student_code=${encodeURIComponent(m.student_code)}` : "";
  return `${m.file_url}${pin}`;
}

function renderMaterialFilter(ortu) {
  const select = document.getElementById("materialStudentFilter");
  const toolbar = document.getElementById("materialsToolbar");
  if (!select || !toolbar) return;
  toolbar.classList.toggle("d-none", ortu);
  if (ortu) return;

  if (selectedMaterialStudent && !studentsCache.some((s) => s.id === selectedMaterialStudent)) {
    selectedMaterialStudent = "";
  }
  select.innerHTML =
    `<option value="">Semua murid</option>` +
    studentsCache.map((s) => `<option value="${esc(s.id)}">${esc(s.full_name)}</option>`).join("");
  select.value = selectedMaterialStudent;
}

async function loadMaterialsFromApi() {
  const container = document.getElementById("materialsContainer");
  if (!container) return;
  const ortu = activeViewMode === "ortu";

  let loggedIn = true;
  try {
    const res = await fetch(`/api/materials${getActivePinParam()}`);
    if (res.ok) {
      materialsCache = (await res.json()).data || [];
    } else if (res.status === 401) {
      materialsCache = [];
      loggedIn = false;
    } else {
      return;
    }
  } catch (err) {
    console.error("Gagal memuat materi:", err);
    return;
  }

  renderMaterialFilter(ortu);
  const visible = (ortu || !selectedMaterialStudent)
    ? materialsCache
    : materialsCache.filter((m) => m.student_id === selectedMaterialStudent);

  if (visible.length === 0) {
    const msg = !loggedIn
      ? "Login sebagai tutor untuk melihat dan membagikan materi."
      : (ortu ? "Belum ada materi yang dibagikan." : 'Belum ada materi. Klik "+ Tambah Materi" untuk membagikan tautan.');
    container.innerHTML = `<div class="col-12"><div class="card-clean text-secondary small">${esc(msg)}</div></div>`;
    return;
  }

  container.innerHTML = visible.map((m) => {
    const internal = isUploadedMaterial(m);
    const url = internal ? internalFileUrl(m, ortu) : safeHttpUrl(m.file_url);
    let host = internal ? "File diunggah ke website" : "";
    if (!internal) {
      try { host = url ? new URL(url).hostname : ""; } catch (e) { /* abaikan */ }
    }
    const type = m.file_type || "LINK";
    return `
      <div class="col-md-4">
        <div class="card-clean d-flex flex-column justify-content-between">
          <div>
            <span class="badge bg-light text-dark border mb-2">${esc(type)} • ${esc(m.full_name || "Materi")}</span>
            <h5 class="fw-semibold">${esc(m.title)}</h5>
            <p class="text-secondary small mb-3">${esc(host || "Tautan tidak valid")}</p>
          </div>
          <div class="d-flex flex-wrap gap-2 align-items-center">
            ${url
              ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer" class="btn btn-sm btn-olive">${type === "LINK" ? "Buka Tautan" : "Buka / Unduh " + esc(type)}</a>`
              : `<span class="small text-danger">Tautan rusak</span>`}
            ${ortu ? "" : `
              <button class="btn btn-sm btn-outline-dark rounded-pill py-0" data-material-action="edit" data-id="${esc(m.id)}">Ubah</button>
              <button class="btn btn-sm btn-outline-danger rounded-pill py-0" data-material-action="delete" data-id="${esc(m.id)}">Hapus</button>`}
          </div>
        </div>
      </div>`;
  }).join("");
}

function applyMaterialSourceUi() {
  const editing = !!editingMaterial;
  const uploadedEdit = editing && isUploadedMaterial(editingMaterial);
  const source = document.getElementById("materialSource").value;
  const showUpload = !editing && source === "UPLOAD";
  const showLink = !uploadedEdit && (editing || source === "LINK");

  document.getElementById("materialSourceBox").classList.toggle("d-none", editing);
  document.getElementById("materialUploadBox").classList.toggle("d-none", !showUpload);
  document.getElementById("materialLinkBox").classList.toggle("d-none", !showLink);
  document.getElementById("materialUploadedNote").classList.toggle("d-none", !uploadedEdit);
  document.getElementById("materialFile").required = showUpload;
  document.getElementById("materialUrl").required = showLink;
}

function openMaterialModal(material = null) {
  editingMaterial = material;
  const errorBox = document.getElementById("materialError");
  document.getElementById("materialForm").reset();
  errorBox.classList.add("d-none");
  document.getElementById("materialId").value = material ? material.id : "";
  document.getElementById("materialModalTitle").textContent = material ? "Ubah Materi" : "Tambah Materi";

  const select = document.getElementById("materialStudent");
  select.innerHTML = studentsCache
    .map((s) => `<option value="${esc(s.id)}">${esc(s.full_name)}</option>`)
    .join("");
  if (studentsCache.length === 0) {
    errorBox.textContent = "Belum ada murid. Login dan tambahkan murid dulu.";
    errorBox.classList.remove("d-none");
  }
  select.value = material ? material.student_id : (selectedMaterialStudent || (studentsCache[0] && studentsCache[0].id) || "");
  select.disabled = !!material; // murid tidak bisa dipindah saat mengubah materi

  document.getElementById("materialSource").value = "UPLOAD";
  document.getElementById("materialTitle").value = material ? material.title : "";
  document.getElementById("materialType").value = material ? material.file_type : "LINK";
  document.getElementById("materialUrl").value = material && !isUploadedMaterial(material) ? material.file_url : "";
  applyMaterialSourceUi();
  bootstrap.Modal.getOrCreateInstance(document.getElementById("materialModal")).show();
}

async function submitMaterial(e) {
  e.preventDefault();
  const errorBox = document.getElementById("materialError");
  const submitBtn = e.target.querySelector("button[type=submit]");
  errorBox.classList.add("d-none");
  submitBtn.disabled = true;

  const id = document.getElementById("materialId").value;
  const studentId = document.getElementById("materialStudent").value;
  const title = document.getElementById("materialTitle").value.trim();
  const source = document.getElementById("materialSource").value;

  try {
    if (id && isUploadedMaterial(editingMaterial)) {
      // File unggahan: hanya judul yang bisa diubah
      await apiSend("PUT", `/api/materials/${encodeURIComponent(id)}`, { title });
    } else if (!id && source === "UPLOAD") {
      const file = document.getElementById("materialFile").files[0];
      if (!file) throw new Error("Pilih file PDF atau DOCX dulu.");
      if (!/\.(pdf|docx)$/i.test(file.name)) throw new Error("Hanya file PDF atau DOCX yang diterima.");
      if (file.size > 5 * 1024 * 1024) throw new Error("Ukuran file maksimal 5 MB.");

      const form = new FormData();
      form.append("student_id", studentId);
      form.append("title", title);
      form.append("file", file);
      const res = await fetch("/api/materials/upload", { method: "POST", body: form });
      let data = null;
      try { data = await res.json(); } catch (err) { /* respons tanpa isi */ }
      if (!res.ok) throw new Error(res.status === 401 ? "Silakan login sebagai tutor dulu." : errorText(data));
    } else {
      const url = safeHttpUrl(document.getElementById("materialUrl").value.trim());
      if (!url) throw new Error("Tautan harus diawali http:// atau https://");
      const payload = { title, file_type: document.getElementById("materialType").value, file_url: url };
      if (id) {
        await apiSend("PUT", `/api/materials/${encodeURIComponent(id)}`, payload);
      } else {
        await apiSend("POST", "/api/materials", { ...payload, student_id: studentId });
      }
    }
    bootstrap.Modal.getOrCreateInstance(document.getElementById("materialModal")).hide();
    await loadMaterialsFromApi();
  } catch (err) {
    errorBox.textContent = err.message;
    errorBox.classList.remove("d-none");
  } finally {
    submitBtn.disabled = false;
  }
}

async function deleteMaterial(material) {
  const note = isUploadedMaterial(material)
    ? "File yang diunggah ikut terhapus dan tidak bisa dikembalikan."
    : "Hanya tautannya yang dihapus dari daftar, file aslinya tidak terpengaruh.";
  const ok = confirm(`Hapus materi "${material.title}"?\n\n${note}`);
  if (!ok) return;
  try {
    await apiSend("DELETE", `/api/materials/${encodeURIComponent(material.id)}`);
    await loadMaterialsFromApi();
  } catch (err) {
    alert(err.message);
  }
}

// ==========================================
// PEMBAYARAN: tagihan, tandai lunas, rekening tutor
// ==========================================
function rupiah(value) {
  return "Rp " + Number(value || 0).toLocaleString("id-ID");
}

function monthLabelToValue(label) {
  // "Oktober 2026" -> "2026-10" (kosong bila formatnya tidak dikenali)
  const parts = String(label || "").trim().split(/\s+/);
  const idx = MONTHS_ID.findIndex((m) => m.toLowerCase() === (parts[0] || "").toLowerCase());
  return idx >= 0 && /^\d{4}$/.test(parts[1] || "") ? `${parts[1]}-${String(idx + 1).padStart(2, "0")}` : "";
}

function currentMonthValue() {
  return todayLocal().slice(0, 7);
}

function paymentStatusInfo(status) {
  if (status === "PAID") return { text: "Lunas", cls: "text-success" };
  if (status === "OVERDUE") return { text: "Terlambat", cls: "text-danger" };
  return { text: "Belum dibayar", cls: "text-warning" };
}

function renderBankAccount(ortu, loggedIn) {
  const box = document.getElementById("bankAccountBox");
  const editBtn = document.getElementById("bankEditBtn");
  if (!box) return;
  const a = bankAccountCache || {};
  if (a.bank_name && a.account_number) {
    box.innerHTML = `
      <div class="small text-secondary">Bank / Tujuan Transfer</div>
      <div class="fw-semibold">${esc(a.bank_name)} — ${esc(a.account_number)}</div>
      <div class="small text-secondary mt-1">Atas Nama: ${esc(a.account_holder)}</div>`;
  } else {
    const msg = !loggedIn
      ? "Login sebagai tutor untuk melihat atau mengatur rekening."
      : (ortu ? "Rekening tutor belum diatur." : 'Rekening belum diatur. Klik "Atur Rekening".');
    box.innerHTML = `<div class="small text-secondary">${esc(msg)}</div>`;
  }
  if (editBtn) {
    editBtn.classList.toggle("d-none", ortu || !loggedIn);
    editBtn.textContent = a.bank_name ? "Ubah Rekening" : "Atur Rekening";
  }
}

async function loadBankAccount(ortu) {
  let loggedIn = true;
  try {
    const res = await fetch(`/api/payment-account${getActivePinParam()}`);
    if (res.ok) {
      bankAccountCache = (await res.json()).data || {};
    } else {
      bankAccountCache = {};
      loggedIn = res.status !== 401;
    }
  } catch (err) {
    bankAccountCache = {};
  }
  renderBankAccount(ortu, loggedIn);
}

function renderPaymentFilter(ortu) {
  const select = document.getElementById("paymentStudentFilter");
  const toolbar = document.getElementById("paymentsToolbar");
  if (!select || !toolbar) return;
  toolbar.classList.toggle("d-none", ortu);
  if (ortu) return;
  if (selectedPaymentStudent && !studentsCache.some((s) => s.id === selectedPaymentStudent)) {
    selectedPaymentStudent = "";
  }
  select.innerHTML =
    `<option value="">Semua murid</option>` +
    studentsCache.map((s) => `<option value="${esc(s.id)}">${esc(s.full_name)}</option>`).join("");
  select.value = selectedPaymentStudent;
}

async function loadPaymentsFromApi() {
  const area = document.getElementById("paymentsListArea");
  if (!area) return;
  const ortu = activeViewMode === "ortu";

  let loggedIn = true;
  try {
    const res = await fetch(`/api/payments${getActivePinParam()}`);
    if (res.ok) {
      paymentsCache = (await res.json()).data || [];
    } else if (res.status === 401) {
      paymentsCache = [];
      loggedIn = false;
    } else {
      return;
    }
  } catch (err) {
    console.error("Gagal memuat pembayaran:", err);
    return;
  }

  renderPaymentFilter(ortu);
  await loadBankAccount(ortu);

  const visible = (ortu || !selectedPaymentStudent)
    ? paymentsCache
    : paymentsCache.filter((p) => p.student_id === selectedPaymentStudent);

  const summary = document.getElementById("paymentsSummary");
  const unpaid = visible.filter((p) => p.payment_status !== "PAID").reduce((sum, p) => sum + Number(p.amount || 0), 0);
  if (summary) {
    summary.textContent = visible.length
      ? `Belum dibayar: ${rupiah(unpaid)} (dari ${visible.length} tagihan)` +
        (visible.some((p) => p.payment_status === "OVERDUE")
          ? ` • ${visible.filter((p) => p.payment_status === "OVERDUE").length} terlambat` : "")
      : "";
  }

  if (visible.length === 0) {
    const msg = !loggedIn
      ? "Login sebagai tutor untuk melihat dan membuat tagihan."
      : (ortu ? "Belum ada tagihan." : 'Belum ada tagihan. Klik "+ Tambah Tagihan".');
    area.innerHTML = `<div class="small text-secondary p-2">${esc(msg)}</div>`;
    return;
  }

  area.innerHTML = visible.map((p) => {
    const info = paymentStatusInfo(p.payment_status);
    const paidOn = p.payment_status === "PAID" && p.payment_date ? ` • ${esc(String(p.payment_date).slice(0, 10))}` : "";
    return `
      <div class="bg-white p-3 rounded-3 border mb-2">
        <div class="d-flex justify-content-between align-items-start gap-2">
          <div>
            <div class="fw-semibold">${esc(p.full_name)} — ${esc(p.billing_month)}</div>
            <div class="small">${esc(rupiah(p.amount))} • <span class="${info.cls} fw-medium">${info.text}</span>${paidOn}</div>
            ${p.payment_status !== "PAID" && p.parent_claimed_at
              ? `<div class="small text-primary mt-1">Orang tua mengabari sudah transfer (${esc(String(p.parent_claimed_at).slice(0, 10))}). Cek rekening, lalu tandai lunas.</div>` : ""}
            ${p.proof_photo ? `<div class="mt-2"><button class="btn btn-sm btn-outline-dark rounded-pill py-0" data-pay-action="proof" data-id="${esc(p.id)}">Lihat bukti transfer</button></div>` : ""}
          </div>
        </div>
        ${ortu ? "" : `
        <div class="d-flex flex-wrap gap-2 mt-2">
          ${p.payment_status === "PAID"
            ? `<button class="btn btn-sm btn-outline-dark rounded-pill py-0" data-pay-action="unpaid" data-id="${esc(p.id)}">Batalkan Lunas</button>`
            : `<button class="btn btn-sm btn-olive py-0" data-pay-action="paid" data-id="${esc(p.id)}">Tandai Lunas</button>`}
          <button class="btn btn-sm btn-outline-dark rounded-pill py-0" data-pay-action="edit" data-id="${esc(p.id)}">Ubah</button>
          <button class="btn btn-sm btn-outline-danger rounded-pill py-0" data-pay-action="delete" data-id="${esc(p.id)}">Hapus</button>
        </div>`}
      </div>`;
  }).join("");
}

function openPaymentModal(payment = null) {
  const errorBox = document.getElementById("paymentError");
  document.getElementById("paymentForm").reset();
  errorBox.classList.add("d-none");
  document.getElementById("paymentId").value = payment ? payment.id : "";
  document.getElementById("paymentModalTitle").textContent = payment ? "Ubah Tagihan" : "Tambah Tagihan";

  const select = document.getElementById("paymentStudent");
  select.innerHTML = studentsCache
    .map((s) => `<option value="${esc(s.id)}">${esc(s.full_name)}</option>`)
    .join("");
  if (studentsCache.length === 0) {
    errorBox.textContent = "Belum ada murid. Login dan tambahkan murid dulu.";
    errorBox.classList.remove("d-none");
  }
  select.value = payment ? payment.student_id : (selectedPaymentStudent || (studentsCache[0] && studentsCache[0].id) || "");
  select.disabled = !!payment; // murid tidak bisa dipindah saat mengubah tagihan

  document.getElementById("paymentMonth").value = payment ? monthLabelToValue(payment.billing_month) : currentMonthValue();
  document.getElementById("paymentAmount").value = payment ? Number(payment.amount) : "";
  bootstrap.Modal.getOrCreateInstance(document.getElementById("paymentModal")).show();
}

async function submitPayment(e) {
  e.preventDefault();
  const errorBox = document.getElementById("paymentError");
  const submitBtn = e.target.querySelector("button[type=submit]");
  errorBox.classList.add("d-none");
  submitBtn.disabled = true;

  const id = document.getElementById("paymentId").value;
  const payload = {
    billing_month: document.getElementById("paymentMonth").value,
    amount: Number(document.getElementById("paymentAmount").value),
  };
  try {
    if (id) {
      await apiSend("PUT", `/api/payments/${encodeURIComponent(id)}`, payload);
    } else {
      const studentId = document.getElementById("paymentStudent").value;
      await apiSend("POST", "/api/payments", { ...payload, student_id: studentId });
      selectedPaymentStudent = studentId; // langsung tampilkan tagihan murid tersebut
    }
    bootstrap.Modal.getOrCreateInstance(document.getElementById("paymentModal")).hide();
    await loadPaymentsFromApi();
  } catch (err) {
    errorBox.textContent = err.message;
    errorBox.classList.remove("d-none");
  } finally {
    submitBtn.disabled = false;
  }
}

async function setPaymentStatus(payment, status) {
  const text = status === "PAID"
    ? `Tandai lunas: ${payment.full_name} — ${payment.billing_month} (${rupiah(payment.amount)})?`
    : `Batalkan status lunas: ${payment.full_name} — ${payment.billing_month}?`;
  if (!confirm(text)) return;
  try {
    await apiSend("PUT", `/api/payments/${encodeURIComponent(payment.id)}/status`, {
      status,
      payment_date: status === "PAID" ? todayLocal() : null,
    });
    await loadPaymentsFromApi();
  } catch (err) {
    alert(err.message);
  }
}

async function deletePayment(payment) {
  const ok = confirm(`Hapus tagihan ${payment.full_name} — ${payment.billing_month}?\n\nCatatan ini tidak bisa dikembalikan.`);
  if (!ok) return;
  try {
    await apiSend("DELETE", `/api/payments/${encodeURIComponent(payment.id)}`);
    await loadPaymentsFromApi();
  } catch (err) {
    alert(err.message);
  }
}

function openBankModal() {
  const a = bankAccountCache || {};
  document.getElementById("bankForm").reset();
  document.getElementById("bankError").classList.add("d-none");
  document.getElementById("bankName").value = a.bank_name || "";
  document.getElementById("bankNumber").value = a.account_number || "";
  document.getElementById("bankHolder").value = a.account_holder || "";
  bootstrap.Modal.getOrCreateInstance(document.getElementById("bankModal")).show();
}

async function submitBank(e) {
  e.preventDefault();
  const errorBox = document.getElementById("bankError");
  const submitBtn = e.target.querySelector("button[type=submit]");
  errorBox.classList.add("d-none");
  submitBtn.disabled = true;
  try {
    await apiSend("PUT", "/api/payment-account", {
      bank_name: document.getElementById("bankName").value.trim(),
      account_number: document.getElementById("bankNumber").value.trim(),
      account_holder: document.getElementById("bankHolder").value.trim(),
    });
    bootstrap.Modal.getOrCreateInstance(document.getElementById("bankModal")).hide();
    await loadBankAccount(false);
  } catch (err) {
    errorBox.textContent = err.message;
    errorBox.classList.remove("d-none");
  } finally {
    submitBtn.disabled = false;
  }
}

// ==========================================
// PASANG TOMBOL & MODAL KE HALAMAN
// ==========================================
function injectManageUi() {
  // Modal tambah/ubah murid dan catat absensi
  document.body.insertAdjacentHTML("beforeend", `
    <div class="modal fade" id="studentModal" tabindex="-1">
      <div class="modal-dialog modal-dialog-centered"><div class="modal-content rounded-4">
        <div class="modal-header">
          <h5 class="modal-title fw-semibold" id="studentModalTitle">Tambah Murid</h5>
          <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
        </div>
        <div class="modal-body">
          <form id="studentForm">
            <input type="hidden" id="studentId" />
            <div class="mb-3">
              <label class="form-label small">Nama Lengkap</label>
              <input type="text" class="form-control" id="studentName" minlength="2" maxlength="100" required />
            </div>
            <div class="mb-3">
              <label class="form-label small">Jenjang / Kelas</label>
              <input type="text" class="form-control" id="studentGrade" maxlength="30" placeholder="contoh: SMP" required />
            </div>
            <div class="mb-3">
              <label class="form-label small">Program Kursus</label>
              <select class="form-select" id="studentSubject" required></select>
            </div>
            <div class="text-danger small mb-2 d-none" id="studentFormError"></div>
            <button type="submit" class="btn btn-olive w-100">Simpan</button>
          </form>
        </div>
      </div></div>
    </div>

    <div class="modal fade" id="attendanceModal" tabindex="-1">
      <div class="modal-dialog modal-dialog-centered"><div class="modal-content rounded-4">
        <div class="modal-header">
          <h5 class="modal-title fw-semibold">Catat Absensi</h5>
          <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
        </div>
        <div class="modal-body">
          <form id="attendanceForm">
            <div class="mb-3">
              <label class="form-label small">Murid</label>
              <select class="form-select" id="attStudent" required></select>
            </div>
            <div class="row g-2 mb-3">
              <div class="col-6">
                <label class="form-label small">Tanggal</label>
                <input type="date" class="form-control" id="attDate" required />
              </div>
              <div class="col-6">
                <label class="form-label small">Kehadiran</label>
                <select class="form-select" id="attStatus">
                  <option value="PRESENT">Hadir</option>
                  <option value="ABSENT">Tidak hadir</option>
                  <option value="EXCUSED">Izin</option>
                </select>
              </div>
            </div>
            <div class="mb-3">
              <label class="form-label small">Topik yang dibahas</label>
              <input type="text" class="form-control" id="attTopic" maxlength="150" required />
            </div>
            <div class="mb-3">
              <label class="form-label small">Catatan (opsional)</label>
              <input type="text" class="form-control" id="attNotes" maxlength="500" />
            </div>
            <div class="mb-3">
              <label class="form-label small">Foto bukti (opsional)</label>
              <input type="file" class="form-control" id="attPhoto" accept="image/jpeg,image/png,image/webp" />
              <div class="form-text">JPG, PNG, atau WEBP. Foto diperkecil otomatis sebelum diunggah.</div>
            </div>
            <div class="text-danger small mb-2 d-none" id="attError"></div>
            <button type="submit" class="btn btn-olive w-100">Simpan Absensi</button>
          </form>
        </div>
      </div></div>
    </div>
  `);

  // Tombol "Tambah Murid" di samping tombol Refresh tabel murid
  const refreshStudents = document.querySelector('button[onclick="loadStudentsFromApi()"]');
  if (refreshStudents) {
    const wrap = document.createElement("div");
    wrap.className = "d-flex gap-2";
    refreshStudents.parentNode.insertBefore(wrap, refreshStudents);
    wrap.insertAdjacentHTML("beforeend",
      `<button class="btn btn-sm btn-olive rounded-pill" onclick="openStudentModal()">+ Tambah Murid</button>`);
    wrap.appendChild(refreshStudents);
  }

  // Tombol "Catat Absensi" di samping tombol Refresh riwayat absensi
  const refreshAtt = document.querySelector('button[onclick="loadAttendanceSummaryFromApi()"]');
  if (refreshAtt) {
    const wrap = document.createElement("div");
    wrap.className = "d-flex gap-2";
    refreshAtt.parentNode.insertBefore(wrap, refreshAtt);
    wrap.insertAdjacentHTML("beforeend",
      `<button class="btn btn-sm btn-olive rounded-pill" onclick="openAttendanceModal()">+ Catat Absensi</button>`);
    wrap.appendChild(refreshAtt);
  }

  // Header tabel murid: Nama, Jenjang, Program, PIN, Aksi
  const tbody = document.getElementById("studentsTableBody");
  const thead = tbody.closest("table").querySelector("thead");
  thead.innerHTML = "<tr><th>Nama</th><th>Jenjang</th><th>Program</th><th>PIN Ortu</th><th></th></tr>";

  // Tombol Ubah/Hapus di setiap baris (event delegation)
  tbody.addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const student = studentsCache.find((s) => s.id === btn.dataset.id);
    if (!student) return;
    if (btn.dataset.action === "edit") openStudentModal(student);
    else deleteStudent(student);
  });

  // ---- Halaman masuk / daftar ----
  document.querySelectorAll("[data-auth-tab]").forEach((btn) => {
    btn.addEventListener("click", () => showAuthTab(btn.dataset.authTab));
  });
  document.querySelectorAll(".role-card").forEach((btn) => {
    btn.addEventListener("click", () => showAuthRole(btn.dataset.role));
  });
  document.addEventListener("click", (e) => {
    const toggle = e.target.closest("[data-toggle-pw]");
    if (!toggle) return;
    const input = document.getElementById(toggle.dataset.togglePw);
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    toggle.setAttribute("aria-pressed", String(show));
    toggle.setAttribute("aria-label", show ? "Sembunyikan password" : "Tampilkan password");
  });
  const pinInput = document.getElementById("authPinInput");
  pinInput.addEventListener("input", () => {
    pinInput.value = pinInput.value.toUpperCase().replace(/[^A-Z0-9]/g, "");
  });
  document.getElementById("authPinForm").addEventListener("submit", handleParentPin);

  // ---- Halaman depan: pindah tampilan lewat alamat (#masuk, #daftar, #orang-tua) dan menu HP ----
  window.addEventListener("hashchange", () => {
    if (!currentUser) showLoggedOutView();
  });
  const burger = document.getElementById("landBurger");
  const landMenu = document.getElementById("landMenu");
  const setMenu = (open) => {
    landMenu.classList.toggle("open", open);
    burger.setAttribute("aria-expanded", String(open));
  };
  burger.addEventListener("click", () => setMenu(!landMenu.classList.contains("open")));
  landMenu.addEventListener("click", (e) => { if (e.target.closest("a")) setMenu(false); });

  // Angka contoh dari desain awal tidak boleh terlihat sebagai data asli
  attendanceChart.data.datasets.forEach((ds) => { ds.data = [0, 0]; });
  attendanceChart.update();

  // ---- Pembayaran: rekening, toolbar tagihan, daftar, dan modal ----
  const bankBox = document.querySelector("#pembayaran .card-clean .bg-white");
  if (bankBox) {
    bankBox.id = "bankAccountBox";
    bankBox.insertAdjacentHTML("afterend",
      `<button class="btn btn-sm btn-outline-dark rounded-pill mt-3 d-none" id="bankEditBtn" onclick="openBankModal()">Atur Rekening</button>`);
  }
  const paymentsArea = document.getElementById("paymentsListArea");
  if (paymentsArea.previousElementSibling) {
    paymentsArea.previousElementSibling.textContent =
      "Tutor mencatat tagihan dan menandai lunas setelah pembayaran diterima. Orang tua melihat tagihan dan rekening tujuan, lalu bisa memberi tahu bahwa mereka sudah transfer. Anda tetap yang memastikan dan menandai lunas.";
  }
  paymentsArea.style.maxHeight = "380px";
  paymentsArea.style.overflowY = "auto";
  paymentsArea.insertAdjacentHTML("beforebegin", `
    <div class="d-flex flex-wrap gap-2 align-items-center mb-2" id="paymentsToolbar">
      <select class="form-select form-select-sm w-auto" id="paymentStudentFilter"></select>
      <button class="btn btn-sm btn-olive rounded-pill" onclick="openPaymentModal()">+ Tambah Tagihan</button>
    </div>
    <div class="small fw-medium mb-2" id="paymentsSummary"></div>
  `);

  document.body.insertAdjacentHTML("beforeend", `
    <div class="modal fade" id="paymentModal" tabindex="-1">
      <div class="modal-dialog modal-dialog-centered"><div class="modal-content rounded-4">
        <div class="modal-header">
          <h5 class="modal-title fw-semibold" id="paymentModalTitle">Tambah Tagihan</h5>
          <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
        </div>
        <div class="modal-body">
          <form id="paymentForm">
            <input type="hidden" id="paymentId" />
            <div class="mb-3">
              <label class="form-label small">Murid</label>
              <select class="form-select" id="paymentStudent" required></select>
            </div>
            <div class="row g-2 mb-3">
              <div class="col-6">
                <label class="form-label small">Bulan tagihan</label>
                <input type="month" class="form-control" id="paymentMonth" required />
              </div>
              <div class="col-6">
                <label class="form-label small">Nominal (Rp)</label>
                <input type="number" class="form-control" id="paymentAmount" min="1" max="99999999" step="1" placeholder="450000" required />
              </div>
            </div>
            <div class="text-danger small mb-2 d-none" id="paymentError"></div>
            <button type="submit" class="btn btn-olive w-100">Simpan Tagihan</button>
          </form>
        </div>
      </div></div>
    </div>

    <div class="modal fade" id="bankModal" tabindex="-1">
      <div class="modal-dialog modal-dialog-centered"><div class="modal-content rounded-4">
        <div class="modal-header">
          <h5 class="modal-title fw-semibold">Rekening Pembayaran</h5>
          <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
        </div>
        <div class="modal-body">
          <form id="bankForm">
            <div class="mb-3">
              <label class="form-label small">Bank / E-wallet</label>
              <input type="text" class="form-control" id="bankName" list="bankList" maxlength="50" placeholder="contoh: BCA" required />
              <datalist id="bankList">
                <option value="BCA"></option><option value="BNI"></option><option value="BRI"></option>
                <option value="Mandiri"></option><option value="BSI"></option><option value="CIMB Niaga"></option>
                <option value="Permata"></option><option value="Jago"></option><option value="SeaBank"></option>
                <option value="DANA"></option><option value="OVO"></option><option value="GoPay"></option>
              </datalist>
            </div>
            <div class="mb-3">
              <label class="form-label small">Nomor rekening / HP</label>
              <input type="text" class="form-control" id="bankNumber" maxlength="30" inputmode="numeric" placeholder="hanya angka" required />
            </div>
            <div class="mb-3">
              <label class="form-label small">Atas nama</label>
              <input type="text" class="form-control" id="bankHolder" maxlength="100" required />
            </div>
            <div class="form-text mb-3">Rekening ini akan terlihat oleh orang tua murid Anda pada halaman pembayaran.</div>
            <div class="text-danger small mb-2 d-none" id="bankError"></div>
            <button type="submit" class="btn btn-olive w-100">Simpan Rekening</button>
          </form>
        </div>
      </div></div>
    </div>
  `);

  document.getElementById("paymentStudentFilter").addEventListener("change", (e) => {
    selectedPaymentStudent = e.target.value;
    loadPaymentsFromApi();
  });
  paymentsArea.addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-pay-action]");
    if (!btn) return;
    const payment = paymentsCache.find((p) => p.id === btn.dataset.id);
    if (!payment) return;
    const action = btn.dataset.payAction;
    if (action === "edit") openPaymentModal(payment);
    else if (action === "delete") deletePayment(payment);
    else if (action === "proof") openPaymentProof(payment);
    else setPaymentStatus(payment, action === "paid" ? "PAID" : "PENDING");
  });
  document.getElementById("paymentForm").addEventListener("submit", submitPayment);
  document.getElementById("bankForm").addEventListener("submit", submitBank);

  // ---- Materi: toolbar, modal, dan aksi kartu ----
  const materialsBox = document.getElementById("materialsContainer");
  const materialsHeading = document.querySelector("#materi-pdf h2");
  if (materialsHeading) materialsHeading.textContent = "Materi Belajar";
  materialsBox.insertAdjacentHTML("beforebegin", `
    <div class="d-flex flex-wrap gap-2 align-items-center mb-4" id="materialsToolbar">
      <select class="form-select form-select-sm w-auto" id="materialStudentFilter"></select>
      <button class="btn btn-sm btn-olive rounded-pill" onclick="openMaterialModal()">+ Tambah Materi</button>
    </div>
  `);

  document.body.insertAdjacentHTML("beforeend", `
    <div class="modal fade" id="materialModal" tabindex="-1">
      <div class="modal-dialog modal-dialog-centered"><div class="modal-content rounded-4">
        <div class="modal-header">
          <h5 class="modal-title fw-semibold" id="materialModalTitle">Tambah Materi</h5>
          <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
        </div>
        <div class="modal-body">
          <form id="materialForm">
            <input type="hidden" id="materialId" />
            <div class="mb-3">
              <label class="form-label small">Murid</label>
              <select class="form-select" id="materialStudent" required></select>
            </div>
            <div class="mb-3" id="materialSourceBox">
              <label class="form-label small">Sumber materi</label>
              <select class="form-select" id="materialSource">
                <option value="UPLOAD">Unggah file (PDF / DOCX)</option>
                <option value="LINK">Tautan (Drive, YouTube, dll.)</option>
              </select>
            </div>
            <div class="mb-3">
              <label class="form-label small">Judul materi</label>
              <input type="text" class="form-control" id="materialTitle" maxlength="150" placeholder="contoh: Latihan Soal Tenses" required />
            </div>
            <div class="mb-3" id="materialUploadBox">
              <label class="form-label small">File (PDF atau DOCX, maksimal 5 MB)</label>
              <input type="file" class="form-control" id="materialFile" accept=".pdf,.docx" />
            </div>
            <div id="materialLinkBox" class="d-none">
              <div class="row g-2 mb-3">
                <div class="col-4">
                  <label class="form-label small">Label</label>
                  <select class="form-select" id="materialType">
                    <option value="LINK">Tautan</option>
                    <option value="PDF">PDF</option>
                    <option value="DOCX">DOCX</option>
                  </select>
                </div>
                <div class="col-8">
                  <label class="form-label small">Tautan (URL)</label>
                  <input type="url" class="form-control" id="materialUrl" maxlength="2000" placeholder="https://drive.google.com/..." />
                </div>
              </div>
              <div class="form-text mb-3">Untuk file yang sudah ada di Google Drive, YouTube, dan sejenisnya. Pastikan tautannya bisa dibuka oleh orang yang menerima.</div>
            </div>
            <div class="form-text mb-3 d-none" id="materialUploadedNote">File yang sudah diunggah tidak bisa diganti. Untuk mengganti file, hapus materi ini lalu unggah ulang.</div>
            <div class="text-danger small mb-2 d-none" id="materialError"></div>
            <button type="submit" class="btn btn-olive w-100">Simpan Materi</button>
          </form>
        </div>
      </div></div>
    </div>
  `);

  document.getElementById("materialStudentFilter").addEventListener("change", (e) => {
    selectedMaterialStudent = e.target.value;
    loadMaterialsFromApi();
  });
  materialsBox.addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-material-action]");
    if (!btn) return;
    const material = materialsCache.find((m) => m.id === btn.dataset.id);
    if (!material) return;
    if (btn.dataset.materialAction === "edit") openMaterialModal(material);
    else deleteMaterial(material);
  });
  document.getElementById("materialForm").addEventListener("submit", submitMaterial);
  document.getElementById("materialSource").addEventListener("change", applyMaterialSourceUi);

  // ---- Nilai: toolbar, ringkasan, daftar, dan modal ----
  const progressCanvas = document.getElementById("progressChart");
  const progressBox = progressCanvas.closest(".chart-box-lg") || progressCanvas;
  progressBox.insertAdjacentHTML("beforebegin", `
    <div class="d-flex flex-wrap gap-2 align-items-center mb-3" id="gradesToolbar">
      <select class="form-select form-select-sm w-auto" id="gradeStudentFilter"></select>
      <button class="btn btn-sm btn-olive rounded-pill" onclick="openGradeModal()">+ Input Nilai</button>
    </div>
  `);
  progressBox.insertAdjacentHTML("afterend", `
    <div class="small fw-medium mt-3" id="gradesSummary"></div>
    <div class="table-responsive mt-2" style="max-height: 260px; overflow-y: auto;">
      <table class="table table-sm align-middle mb-0">
        <thead><tr><th>Judul</th><th>Tanggal</th><th>Nilai</th><th>Bobot</th><th></th></tr></thead>
        <tbody id="gradesTableBody"></tbody>
      </table>
    </div>
  `);
  progressChart.options.scales = { y: { min: 0, max: 100 } };
  progressChart.update();

  document.body.insertAdjacentHTML("beforeend", `
    <div class="modal fade" id="gradeModal" tabindex="-1">
      <div class="modal-dialog modal-dialog-centered"><div class="modal-content rounded-4">
        <div class="modal-header">
          <h5 class="modal-title fw-semibold" id="gradeModalTitle">Input Nilai</h5>
          <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
        </div>
        <div class="modal-body">
          <form id="gradeForm">
            <input type="hidden" id="gradeId" />
            <div class="mb-3">
              <label class="form-label small">Murid</label>
              <select class="form-select" id="gradeStudent" required></select>
            </div>
            <div class="mb-3">
              <label class="form-label small">Judul (tugas / kuis / ujian)</label>
              <input type="text" class="form-control" id="gradeTitle" maxlength="100" placeholder="contoh: Kuis 1 Algebra" required />
            </div>
            <div class="row g-2 mb-3">
              <div class="col-4">
                <label class="form-label small">Nilai (0-100)</label>
                <input type="number" class="form-control" id="gradeScore" min="0" max="100" step="0.01" required />
              </div>
              <div class="col-3">
                <label class="form-label small">Bobot</label>
                <input type="number" class="form-control" id="gradeWeight" min="1" max="100" step="1" value="1" required />
              </div>
              <div class="col-5">
                <label class="form-label small">Tanggal</label>
                <input type="date" class="form-control" id="gradeDate" required />
              </div>
            </div>
            <div class="text-danger small mb-2 d-none" id="gradeError"></div>
            <button type="submit" class="btn btn-olive w-100">Simpan Nilai</button>
          </form>
        </div>
      </div></div>
    </div>
  `);

  document.getElementById("gradeStudentFilter").addEventListener("change", (e) => {
    selectedGradeStudent = e.target.value || null;
    loadGradesChart();
  });
  document.getElementById("gradesTableBody").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-grade-action]");
    if (!btn) return;
    const grade = gradesCache.find((g) => g.id === btn.dataset.id);
    if (!grade) return;
    if (btn.dataset.gradeAction === "edit") openGradeModal(grade);
    else deleteGrade(grade);
  });
  document.getElementById("gradeForm").addEventListener("submit", submitGrade);

  // Modal penampil foto bukti
  document.body.insertAdjacentHTML("beforeend", `
    <div class="modal fade" id="photoViewModal" tabindex="-1">
      <div class="modal-dialog modal-dialog-centered modal-lg"><div class="modal-content rounded-4">
        <div class="modal-header">
          <h5 class="modal-title fw-semibold" id="photoViewTitle">Foto Bukti</h5>
          <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
        </div>
        <div class="modal-body text-center">
          <img id="photoViewImg" class="img-fluid rounded-3" alt="Foto bukti absensi" />
          <div class="small text-secondary mt-2" id="photoViewCaption"></div>
        </div>
      </div></div>
    </div>
  `);
  document.getElementById("photoViewModal").addEventListener("hidden.bs.modal", () => {
    document.getElementById("photoViewImg").removeAttribute("src");
  });

  // Modal ubah absensi
  document.body.insertAdjacentHTML("beforeend", `
    <div class="modal fade" id="editAttendanceModal" tabindex="-1">
      <div class="modal-dialog modal-dialog-centered"><div class="modal-content rounded-4">
        <div class="modal-header">
          <h5 class="modal-title fw-semibold">Ubah Absensi</h5>
          <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
        </div>
        <div class="modal-body">
          <form id="editAttendanceForm">
            <input type="hidden" id="editAttId" />
            <div class="mb-3">
              <label class="form-label small">Murid</label>
              <input type="text" class="form-control" id="editAttStudent" disabled />
            </div>
            <div class="row g-2 mb-3">
              <div class="col-6">
                <label class="form-label small">Tanggal</label>
                <input type="date" class="form-control" id="editAttDate" required />
              </div>
              <div class="col-6">
                <label class="form-label small">Kehadiran</label>
                <select class="form-select" id="editAttStatus">
                  <option value="PRESENT">Hadir</option>
                  <option value="ABSENT">Tidak hadir</option>
                  <option value="EXCUSED">Izin</option>
                </select>
              </div>
            </div>
            <div class="mb-3">
              <label class="form-label small">Topik yang dibahas</label>
              <input type="text" class="form-control" id="editAttTopic" maxlength="150" required />
            </div>
            <div class="mb-3">
              <label class="form-label small">Catatan (opsional)</label>
              <input type="text" class="form-control" id="editAttNotes" maxlength="500" />
            </div>
            <div class="mb-3">
              <label class="form-label small">Foto bukti</label>
              <div id="editAttPhotoArea" class="mb-2"></div>
              <input type="file" class="form-control" id="editAttPhoto" accept="image/jpeg,image/png,image/webp" />
              <div class="form-text">Pilih foto untuk menambah atau mengganti. Foto diperkecil otomatis.</div>
            </div>
            <div class="text-danger small mb-2 d-none" id="editAttError"></div>
            <button type="submit" class="btn btn-olive w-100">Simpan Perubahan</button>
          </form>
        </div>
      </div></div>
    </div>
  `);

  // Header tabel riwayat absensi + kolom aksi, dan daftar dibuat bisa digulir
  const attBody = document.getElementById("attendancesTableBody");
  attBody.closest("table").querySelector("thead").innerHTML =
    "<tr><th>Murid</th><th>Topik</th><th>Status</th><th></th></tr>";
  const attWrap = attBody.closest(".table-responsive");
  if (attWrap) { attWrap.style.maxHeight = "380px"; attWrap.style.overflowY = "auto"; }

  attBody.addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-att-action]");
    if (!btn) return;
    const row = attendancesCache.find((r) => r.id === btn.dataset.id);
    if (!row) return;
    if (btn.dataset.attAction === "photo") openPhotoViewer(row);
    else if (btn.dataset.attAction === "edit") openEditAttendanceModal(row);
    else deleteAttendance(row);
  });
  document.getElementById("editAttendanceForm").addEventListener("submit", submitEditAttendance);

  document.getElementById("studentForm").addEventListener("submit", submitStudent);
  document.getElementById("attendanceForm").addEventListener("submit", submitAttendance);
}

document.addEventListener("DOMContentLoaded", injectManageUi);
