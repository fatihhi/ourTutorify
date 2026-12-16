let cachedTotalMeetings = 28;
let activeViewMode = "guru";
let studentsCache = [];

function getActivePinParam() {
  const pin = document.getElementById("parentPinInput")?.value.trim();
  return activeViewMode === "ortu" && pin ? `?student_code=${encodeURIComponent(pin)}` : "";
}

function renderLoggedOut() {
  document.getElementById("accountActionArea").innerHTML = `
    <button class="btn btn-olive" data-bs-toggle="modal" data-bs-target="#authModal" id="topAuthBtn">
      Login / Signup
    </button>`;
}

function renderLoggedIn(user) {
  document.getElementById("accountActionArea").innerHTML = `
    <div class="d-flex align-items-center gap-2">
      <span class="small fw-medium" id="profileName"></span>
      <button class="btn btn-sm btn-outline-dark rounded-pill" onclick="handleLogout()">Keluar</button>
    </div>`;
  // textContent (bukan innerHTML) supaya nama tidak bisa menyisipkan kode
  document.getElementById("profileName").textContent = user.name;
}

async function checkSession() {
  try {
    const res = await fetch("/api/auth/me");
    if (!res.ok) return renderLoggedOut();
    const result = await res.json();
    renderLoggedIn(result.data);
  } catch (err) {
    renderLoggedOut();
  }
}

async function handleLogin(e) {
  e.preventDefault();
  const errorBox = document.getElementById("loginError");
  errorBox.classList.add("d-none");
  try {
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: document.getElementById("loginEmailInput").value.trim(),
        password: document.getElementById("loginPasswordInput").value,
      }),
    });
    const result = await res.json();
    if (!res.ok) {
      throw new Error(typeof result.detail === "string" ? result.detail : "Data tidak valid");
    }
    document.getElementById("loginPasswordInput").value = "";
    bootstrap.Modal.getInstance(document.getElementById("authModal")).hide();
    renderLoggedIn(result.data);
    refreshAllDashboardData();
  } catch (err) {
    errorBox.textContent = err.message;
    errorBox.classList.remove("d-none");
  }
}

async function handleLogout() {
  await fetch("/api/auth/logout", { method: "POST" });
  renderLoggedOut();
  studentsCache = [];
  refreshAllDashboardData();
}

const attCtx = document.getElementById("attendanceChart").getContext("2d");
const attendanceChart = new Chart(attCtx, {
  type: "bar",
  data: {
    labels: ["Bulan Lalu", "Bulan Ini"],
    datasets: [
      {
        label: "Total Pertemuan",
        data: [24, 28],
        backgroundColor: "#059669",
        borderRadius: 8
      },
      {
        label: "Murid Aktif",
        data: [12, 14],
        backgroundColor: "#0ea5e9",
        borderRadius: 8
      }
    ]
  },
  options: { responsive: true }
});

const progCtx = document.getElementById("progressChart").getContext("2d");
const progressChart = new Chart(progCtx, {
  type: "line",
  data: {
    labels: ["Sesi 1", "Sesi 2", "Sesi 3", "Sesi 4", "Sesi 5"],
    datasets: [{
      label: "Nilai Evaluasi",
      data: [74, 78, 82, 85, 90],
      borderColor: "#059669",
      backgroundColor: "rgba(5, 150, 105, 0.12)",
      tension: 0.35,
      fill: true
    }]
  },
  options: { responsive: true }
});

async function loadStudentsFromApi() {
  const tbody = document.getElementById("studentsTableBody");
  try {
    const res = await fetch("/api/students");
    if (res.status === 401) throw new Error("Silakan login sebagai tutor untuk melihat data.");
    if (!res.ok) throw new Error("Gagal mengambil data murid");
    const students = await res.json();
    studentsCache = Array.isArray(students) ? students : [];

    if (studentsCache.length === 0) {
      tbody.innerHTML = `<tr><td colspan="4" class="text-secondary small">Belum ada data murid di database.</td></tr>`;
      document.getElementById("statMuridAktif").textContent = "0 Murid aktif terdaftar";
      return;
    }

    tbody.innerHTML = studentsCache.map(s => `
      <tr>
        <td class="small">${s.id || "-"}</td>
        <td class="small fw-medium">${s.full_name || "-"}</td>
        <td class="small">${s.grade_level || "-"}</td>
        <td class="small">${s.subject_name || s.subject_id || "-"}</td>
      </tr>
    `).join("");

    document.getElementById("statMuridAktif").textContent = `${studentsCache.length} Murid aktif terdaftar`;
    attendanceChart.data.datasets[1].data[1] = studentsCache.length;
    attendanceChart.update();
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="4" class="text-danger small">${err.message}</td></tr>`;
  }
}

async function loadAttendanceSummaryFromApi() {
  const tbody = document.getElementById("attendancesTableBody");
  try {
    const res = await fetch("/api/reports/summary");
    if (!res.ok) throw new Error("Gagal mengambil riwayat absensi");
    const result = await res.json();
    const rows = result.data || [];

    const pin = document.getElementById("parentPinInput")?.value.trim().toUpperCase();
    const matchedStudent = activeViewMode === "ortu" && pin
      ? studentsCache.find(s => (s.student_code || "").toUpperCase() === pin)
      : null;

    const filtered = matchedStudent
      ? rows.filter(r => r.full_name === matchedStudent.full_name)
      : rows;

    if (filtered.length === 0) {
      tbody.innerHTML = `<tr><td colspan="3" class="text-secondary small">Belum ada riwayat absensi tercatat.</td></tr>`;
      return;
    }

    tbody.innerHTML = filtered.slice(0, 6).map(r => `
      <tr>
        <td class="small fw-medium">${r.full_name || "-"}</td>
        <td class="small">${r.topic || "-"}</td>
        <td class="small"><span class="badge bg-light text-dark border">${r.status || "-"}</span></td>
      </tr>
    `).join("");

    cachedTotalMeetings = filtered.length;
    if (activeViewMode === "ortu") {
      document.getElementById("statBulanIni").textContent = `${filtered.length} Sesi`;
      document.getElementById("statBulanLalu").textContent = "2 Sesi";
    } else {
      document.getElementById("statBulanIni").textContent = `${cachedTotalMeetings} Pertemuan`;
      document.getElementById("statBulanLalu").textContent = "24 Pertemuan";
    }

    attendanceChart.data.datasets[0].data[1] = filtered.length;
    attendanceChart.update();
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="3" class="text-danger small">${err.message}</td></tr>`;
  }
}

async function loadGradesChart() {
  try {
    const res = await fetch(`/api/grades${getActivePinParam()}`);
    if (!res.ok) return;
    const result = await res.json();
    const grades = result.data || [];
    if (grades.length === 0) return;

    progressChart.data.labels = grades.map(g => g.title);
    progressChart.data.datasets[0].label =
      activeViewMode === "ortu" ? `Nilai ${grades[0].full_name}` : "Nilai Evaluasi";
    progressChart.data.datasets[0].data = grades.map(g => Number(g.score));
    progressChart.update();
  } catch (err) {
    console.error("Gagal memuat chart nilai:", err);
  }
}

async function loadMaterialsFromApi() {
  const container = document.getElementById("materialsContainer");
  if (!container) return;
  try {
    const res = await fetch(`/api/materials${getActivePinParam()}`);
    if (!res.ok) return;
    const result = await res.json();
    const items = result.data || [];
    if (items.length === 0) return;

    container.innerHTML = items.map(m => `
      <div class="col-md-4">
        <div class="card-clean d-flex flex-column justify-content-between">
          <div>
            <span class="badge bg-light text-dark border mb-2">${m.file_type || "PDF"} • ${m.full_name || "Materi"}</span>
            <h5 class="fw-semibold">${m.title}</h5>
            <p class="text-secondary small mb-3">Tersedia untuk sesi pembelajaran murid.</p>
          </div>
          <a href="${m.file_url}" target="_blank" rel="noopener" class="btn btn-sm btn-olive align-self-start">
            Buka / Unduh ${m.file_type || "PDF"}
          </a>
        </div>
      </div>
    `).join("");
  } catch (err) {
    console.error("Gagal memuat materi:", err);
  }
}

async function loadPaymentsFromApi() {
  const area = document.getElementById("paymentsListArea");
  if (!area) return;
  try {
    const res = await fetch(`/api/payments${getActivePinParam()}`);
    if (!res.ok) return;
    const result = await res.json();
    const items = result.data || [];
    if (items.length === 0) return;

    area.innerHTML = items.slice(0, 3).map(p => {
      const isOverdue = p.payment_status === "OVERDUE";
      const statusClass = isOverdue ? "text-danger" : (p.payment_status === "PAID" ? "text-success" : "text-warning");
      return `
        <div class="d-flex justify-content-between align-items-center bg-white p-3 rounded-3 border mb-2">
          <div>
            <div class="fw-semibold">${p.full_name} — ${p.billing_month}</div>
            <div class="small ${statusClass}">Rp ${Number(p.amount).toLocaleString("id-ID")} • Status: ${p.payment_status}</div>
          </div>
          <button class="btn btn-sm btn-olive" onclick="alert('Konfirmasi pembayaran ${p.full_name} (${p.billing_month})')">
            Konfirmasi Bayar
          </button>
        </div>
      `;
    }).join("");
  } catch (err) {
    console.error("Gagal memuat pembayaran:", err);
  }
}

async function refreshAllDashboardData() {
  await loadStudentsFromApi();
  await Promise.all([
    loadAttendanceSummaryFromApi(),
    loadGradesChart(),
    loadMaterialsFromApi(),
    loadPaymentsFromApi()
  ]);
}

async function switchViewMode(mode, btn) {
  activeViewMode = mode;
  document.querySelectorAll("#absensi-chart .btn-group .btn").forEach(b => b.classList.remove("active"));
  btn.classList.add("active");

  const pinInput = document.getElementById("parentPinInput");
  if (mode === "ortu" && pinInput && !pinInput.value.trim()) {
    pinInput.value = "EL7821";
  }

  await refreshAllDashboardData();

  if (mode === "ortu") {
    document.getElementById("chartLeftTitle").textContent = "Rekap Kehadiran & Sesi Murid (Tampilan Orang Tua)";
    document.getElementById("chartRightTitle").textContent = "Grafik Perkembangan Nilai Murid";
  } else {
    document.getElementById("chartLeftTitle").textContent = "Chart Kehadiran & Murid Aktif (Bulan Lalu vs Bulan Ini)";
    document.getElementById("chartRightTitle").textContent = "Chart Perkembangan Nilai & Evaluasi Belajar";
  }
}

document.addEventListener("DOMContentLoaded", () => {
  refreshAllDashboardData();
  checkSession();
  document.getElementById("parentPinInput")?.addEventListener("change", () => {
    if (activeViewMode === "ortu") refreshAllDashboardData();
  });
});