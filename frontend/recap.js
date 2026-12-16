// ourTutorify - rekap absensi setahun penuh (pilih bulan & tahun)
// Dimuat SETELAH app.js dan manage.js. Kedua file itu tidak perlu diubah:
// fungsi di sini "membungkus" fungsi lama supaya rekap selalu dihitung dari data absensi asli.

const RECAP_MONTHS = [
  "Januari", "Februari", "Maret", "April", "Mei", "Juni",
  "Juli", "Agustus", "September", "Oktober", "November", "Desember",
];
const RECAP_SHORT = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];

let recapYear = new Date().getFullYear();
let recapMonth = new Date().getMonth() + 1; // bulan berjalan
let recapYears = [];                        // tahun yang punya data
const recapByYear = {};                     // cache: tahun -> data dari server
let recapStatus = "loading";                // loading | ok | login | error
let recapErrorText = "";
const recapSeries = { meetings: Array(12).fill(0), active: Array(12).fill(0) };

function recapEsc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}

function recapIsLoggedIn() {
  return typeof currentUser !== "undefined" && !!currentUser;
}

// ==========================================
// CHART 12 BULAN
// Kode lama menulis angka ke chart ini; setiap update() kita kembalikan ke data rekap.
// ==========================================
(function configureRecapChart() {
  const chart = attendanceChart;
  chart.data.labels = RECAP_SHORT;
  chart.data.datasets[0].label = "Total Pertemuan";
  chart.data.datasets[1].label = "Murid Aktif";
  // Bulan terpilih berwarna penuh, bulan lain lebih pucat
  chart.data.datasets[0].backgroundColor = (ctx) =>
    ctx.dataIndex === recapMonth - 1 ? "#059669" : "rgba(5, 150, 105, 0.35)";
  chart.data.datasets[1].backgroundColor = (ctx) =>
    ctx.dataIndex === recapMonth - 1 ? "#0ea5e9" : "rgba(14, 165, 233, 0.45)";
  chart.options.scales = { y: { beginAtZero: true, ticks: { precision: 0 } } };

  const originalUpdate = chart.update.bind(chart);
  chart.update = function (mode) {
    const show = recapIsLoggedIn() && recapStatus === "ok";
    chart.data.labels = RECAP_SHORT;
    chart.data.datasets[0].data = show ? recapSeries.meetings.slice() : Array(12).fill(0);
    chart.data.datasets[1].data = show ? recapSeries.active.slice() : Array(12).fill(0);
    return originalUpdate(mode);
  };
  chart.update();
})();

// ==========================================
// AMBIL DATA
// ==========================================
async function fetchRecapYear(year, force) {
  if (!force && recapByYear[year]) return;
  const res = await fetch(`/api/reports/monthly?year=${year}`);
  if (res.status === 401) {
    const err = new Error("login");
    err.code = 401;
    throw err;
  }
  if (!res.ok) throw new Error("Gagal mengambil rekap absensi.");
  const result = await res.json();
  recapByYear[year] = result.data;
  recapYears = result.data.years || recapYears;
}

async function loadRecap(force = false) {
  if (!recapIsLoggedIn()) {
    recapStatus = "login";
    renderRecap();
    return;
  }
  if (force) Object.keys(recapByYear).forEach((k) => delete recapByYear[k]);
  if (!recapByYear[recapYear]) {
    recapStatus = "loading";
    renderRecap();
  }
  try {
    await fetchRecapYear(recapYear, force);
    if (recapMonth === 1) await fetchRecapYear(recapYear - 1, force); // pembanding: Desember tahun lalu
    recapStatus = "ok";
  } catch (err) {
    if (err.code === 401) {
      recapStatus = "login";
    } else {
      recapStatus = "error";
      recapErrorText = err.message;
    }
  }
  renderRecap();
}

function recapMonthStats(data, month) {
  const rows = (data.by_student || []).filter((r) => r.month === month);
  const sum = (key) => rows.reduce((total, r) => total + Number(r[key]), 0);
  const m = (data.months || []).find((x) => x.month === month);
  return {
    rows,
    present: sum("present"),
    excused: sum("excused"),
    absent: sum("absent"),
    meetings: m ? Number(m.meetings) : 0,
    active: m ? Number(m.active_students) : 0,
  };
}

// ==========================================
// TAMPILAN
// ==========================================
function syncRecapSelectors() {
  const monthSel = document.getElementById("recapMonth");
  const yearSel = document.getElementById("recapYear");
  if (!monthSel || !yearSel) return;

  if (!monthSel.options.length) {
    monthSel.innerHTML = RECAP_MONTHS.map((n, i) => `<option value="${i + 1}">${n}</option>`).join("");
  }
  monthSel.value = String(recapMonth);

  const thisYear = new Date().getFullYear();
  const years = Array.from(new Set([...recapYears, thisYear, recapYear])).sort((a, b) => b - a);
  yearSel.innerHTML = years.map((y) => `<option value="${y}">${y}</option>`).join("");
  yearSel.value = String(recapYear);
}

function renderRecap() {
  if (!document.getElementById("recapControls")) return;
  const el = (id) => document.getElementById(id);
  const label = `${RECAP_MONTHS[recapMonth - 1]} ${recapYear}`;
  const prevMonth = recapMonth === 1 ? 12 : recapMonth - 1;
  const prevYear = recapMonth === 1 ? recapYear - 1 : recapYear;

  // Judul ikut bulan & tahun terpilih
  const title = document.querySelector("#absensi-chart h2");
  if (title) title.textContent = `Rekap & Visualisasi Absensi ${label}`;
  const tag = document.querySelector("#absensi-chart span.text-uppercase");
  if (tag) tag.textContent = "Rekap setahun penuh";
  el("chartLeftTitle").textContent = `Pertemuan & Murid Aktif per Bulan, ${recapYear}`;
  el("recapTableTitle").textContent = `Rekap per Murid, ${label}`;
  el("recapLabel1").textContent = `Pertemuan ${label}`;
  el("recapLabel2").textContent = `Pertemuan ${RECAP_MONTHS[prevMonth - 1]} ${prevYear}`;
  el("recapLabel3").textContent = "Rata-rata per Murid Aktif";
  syncRecapSelectors();

  const data = recapByYear[recapYear];
  const status = recapIsLoggedIn() ? recapStatus : "login";
  if (status !== "ok" || !data) {
    const msg = status === "login" ? "Masuk sebagai tutor untuk melihat rekap."
      : status === "error" ? recapErrorText
      : "Memuat rekap...";
    ["statBulanIni", "statBulanLalu", "recapAvg"].forEach((id) => { el(id).textContent = "—"; });
    el("statMuridAktif").textContent = msg;
    el("recapPrevSub").textContent = "";
    el("recapAvgSub").textContent = "";
    el("recapTableBody").innerHTML =
      `<tr><td colspan="5" class="${status === "error" ? "text-danger" : "text-secondary"} small">${recapEsc(msg)}</td></tr>`;
    attendanceChart.update();
    return;
  }

  const cur = recapMonthStats(data, recapMonth);
  const prevData = recapByYear[prevYear];
  const prev = prevData ? recapMonthStats(prevData, prevMonth) : null;

  for (let m = 1; m <= 12; m++) {
    const s = recapMonthStats(data, m);
    recapSeries.meetings[m - 1] = s.meetings;
    recapSeries.active[m - 1] = s.active;
  }

  // Kartu ringkasan
  el("statBulanIni").textContent = `${cur.meetings} Pertemuan`;
  let sub = `${cur.active} murid aktif`;
  if (prev && prev.meetings > 0 && cur.meetings > 0) {
    const diff = cur.meetings - prev.meetings;
    sub += ` • ${diff > 0 ? "+" : ""}${diff} dari bulan sebelumnya`;
  }
  el("statMuridAktif").textContent = sub;
  el("statBulanLalu").textContent = prev ? `${prev.meetings} Pertemuan` : "—";
  el("recapPrevSub").textContent = prev ? `${prev.active} murid aktif` : "";

  const total = cur.present + cur.excused + cur.absent;
  el("recapAvg").textContent = cur.active > 0
    ? `${(total / cur.active).toFixed(1).replace(".", ",")} pertemuan`
    : "—";
  el("recapAvgSub").textContent = total === 0
    ? "Belum ada absensi bulan ini"
    : (cur.excused + cur.absent === 0
      ? "Semua tercatat hadir"
      : `Tingkat kehadiran ${Math.round((cur.present / total) * 100)}%`);

  // Tabel per murid
  const rows = cur.rows
    .map((r) => {
      const present = Number(r.present), excused = Number(r.excused), absent = Number(r.absent);
      return { name: r.full_name, present, excused, absent, total: present + excused + absent };
    })
    .sort((a, b) => b.total - a.total || a.name.localeCompare(b.name, "id"));

  if (rows.length === 0) {
    el("recapTableBody").innerHTML =
      `<tr><td colspan="5" class="text-secondary small">Belum ada absensi pada ${recapEsc(label)}.</td></tr>`;
  } else {
    el("recapTableBody").innerHTML = rows.map((r) => `
      <tr>
        <td class="small fw-medium">${recapEsc(r.name)}</td>
        <td class="small text-end">${r.present}</td>
        <td class="small text-end">${r.excused}</td>
        <td class="small text-end">${r.absent}</td>
        <td class="small text-end fw-semibold">${r.total}</td>
      </tr>
    `).join("") + `
      <tr class="fw-semibold">
        <td class="small">Total</td>
        <td class="small text-end">${cur.present}</td>
        <td class="small text-end">${cur.excused}</td>
        <td class="small text-end">${cur.absent}</td>
        <td class="small text-end">${total}</td>
      </tr>`;
  }

  attendanceChart.update();
}

function shiftRecapMonth(delta) {
  recapMonth += delta;
  if (recapMonth < 1) { recapMonth = 12; recapYear -= 1; }
  if (recapMonth > 12) { recapMonth = 1; recapYear += 1; }
  loadRecap(false);
}

// ==========================================
// PASANG KE HALAMAN
// ==========================================
function injectRecapUi() {
  const section = document.getElementById("absensi-chart");
  const firstCard = document.getElementById("statBulanIni");
  const studentsBody = document.getElementById("studentsTableBody");
  if (!section || !firstCard || !studentsBody) return;

  // Pilihan bulan & tahun, di sisi kanan judul
  section.querySelector(".d-flex.justify-content-between").insertAdjacentHTML("beforeend", `
    <div class="d-flex flex-wrap align-items-center gap-2" id="recapControls">
      <button type="button" class="btn btn-sm btn-outline-dark rounded-pill" id="recapPrev" title="Bulan sebelumnya">&lsaquo;</button>
      <select class="form-select form-select-sm w-auto" id="recapMonth" aria-label="Bulan"></select>
      <select class="form-select form-select-sm w-auto" id="recapYear" aria-label="Tahun"></select>
      <button type="button" class="btn btn-sm btn-outline-dark rounded-pill" id="recapNext" title="Bulan berikutnya">&rsaquo;</button>
      <button type="button" class="btn btn-sm btn-outline-dark rounded-pill" id="recapToday">Bulan ini</button>
    </div>
  `);

  // Tiga kartu ringkasan (id lama dipertahankan agar kode lama tidak error)
  firstCard.closest(".row").innerHTML = `
    <div class="col-md-4"><div class="card-clean">
      <div class="text-secondary small" id="recapLabel1"></div>
      <div class="stat-number my-1" id="statBulanIni">—</div>
      <div class="text-secondary small" id="statMuridAktif"></div>
    </div></div>
    <div class="col-md-4"><div class="card-clean">
      <div class="text-secondary small" id="recapLabel2"></div>
      <div class="stat-number my-1" id="statBulanLalu">—</div>
      <div class="text-secondary small" id="recapPrevSub"></div>
    </div></div>
    <div class="col-md-4"><div class="card-clean">
      <div class="text-secondary small" id="recapLabel3"></div>
      <div class="stat-number my-1" id="recapAvg">—</div>
      <div class="text-secondary small" id="recapAvgSub"></div>
    </div></div>
  `;

  // Tabel rekap per murid, di atas tabel murid dan riwayat absensi
  studentsBody.closest(".row").insertAdjacentHTML("beforebegin", `
    <div class="row g-4 mt-2"><div class="col-12"><div class="card-clean">
      <h5 class="fw-semibold mb-1" id="recapTableTitle">Rekap per Murid</h5>
      <p class="text-secondary small mb-3">Jumlah absensi tiap murid pada bulan terpilih. Kelas barengan dihitung per murid.</p>
      <div class="table-responsive">
        <table class="table table-sm align-middle mb-0">
          <thead><tr>
            <th>Murid</th><th class="text-end">Hadir</th><th class="text-end">Izin</th>
            <th class="text-end">Tidak hadir</th><th class="text-end">Total</th>
          </tr></thead>
          <tbody id="recapTableBody"></tbody>
        </table>
      </div>
    </div></div></div>
  `);

  document.getElementById("recapMonth").addEventListener("change", (e) => {
    recapMonth = Number(e.target.value);
    loadRecap(false);
  });
  document.getElementById("recapYear").addEventListener("change", (e) => {
    recapYear = Number(e.target.value);
    loadRecap(false);
  });
  document.getElementById("recapPrev").addEventListener("click", () => shiftRecapMonth(-1));
  document.getElementById("recapNext").addEventListener("click", () => shiftRecapMonth(1));
  document.getElementById("recapToday").addEventListener("click", () => {
    recapYear = new Date().getFullYear();
    recapMonth = new Date().getMonth() + 1;
    loadRecap(false);
  });

  renderRecap();
  if (recapIsLoggedIn()) loadRecap(true);
}

// ==========================================
// BUNGKUS FUNGSI LAMA
// ==========================================
const legacyRefreshAll = refreshAllDashboardData;
refreshAllDashboardData = async function (...args) {
  const result = await legacyRefreshAll(...args);
  await loadRecap(true); // data berubah (absensi dicatat/diubah/dihapus): hitung ulang
  return result;
};

// Kode lama menulis ke kartu rekap setiap kali tabel dimuat; tulis ulang dengan angka yang benar
const legacyLoadStudents = loadStudentsFromApi;
loadStudentsFromApi = async function (...args) {
  const result = await legacyLoadStudents(...args);
  renderRecap();
  return result;
};

const legacyLoadAttendance = loadAttendanceSummaryFromApi;
loadAttendanceSummaryFromApi = async function (...args) {
  const result = await legacyLoadAttendance(...args);
  renderRecap();
  return result;
};

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", injectRecapUi);
} else {
  injectRecapUi();
}
