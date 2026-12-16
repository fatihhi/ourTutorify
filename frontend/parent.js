// ourTutorify — tampilan orang tua (hanya baca). Berdiri sendiri: tidak memakai app.js / manage.js milik tutor.
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober", "November", "Desember"];
  const STATUS_ATT = { PRESENT: ["Hadir", "present"], EXCUSED: ["Izin", "excused"], ABSENT: ["Tidak hadir", "absent"] };
  const STATUS_PAY = { PAID: ["Lunas", "paid"], PENDING: ["Menunggu", "pending"], OVERDUE: ["Terlambat", "overdue"] };
  const ATT_PAGE = 10;

  const state = { children: [], activeId: null, data: null, attAll: false, seq: 0, charts: { grade: null, att: null } };

  // ---------- util ----------
  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  async function api(path, options) {
    const res = await fetch(path, { credentials: "same-origin", ...options });
    let body = null;
    try { body = await res.json(); } catch (_) { /* respons bukan JSON */ }
    return { ok: res.ok, status: res.status, body };
  }

  function detailOf(r, fallback) {
    const d = r.body && r.body.detail;
    return typeof d === "string" ? d : fallback;
  }

  function showMsg(id, text) {
    const el = $(id);
    el.textContent = text || "";
    el.classList.toggle("d-none", !text);
  }

  function dateKey(v) { return String(v || "").slice(0, 10); }

  function formatDate(v) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dateKey(v));
    return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1].slice(0, 3)} ${m[1]}` : "—";
  }

  const rupiah = (n) => "Rp " + Number(n || 0).toLocaleString("id-ID");
  const num = (n) => Number(n).toLocaleString("id-ID", { maximumFractionDigits: 2 });
  const pill = (map, key) => {
    const [label, cls] = map[key] || [key || "—", "pending"];
    return `<span class="status-pill status-${cls}">${esc(label)}</span>`;
  };
  const safeUrl = (u) => (/^https?:\/\/\S+$/i.test(u || "") || String(u || "").startsWith("/api/parent/materials/")) ? u : null;

  // ---------- tampilan: gerbang <-> dasbor ----------
  function destroyCharts() {
    Object.keys(state.charts).forEach((k) => { if (state.charts[k]) { state.charts[k].destroy(); state.charts[k] = null; } });
  }

  function showGate(message) {
    destroyCharts();
    state.children = []; state.activeId = null; state.data = null;
    $("app").classList.add("d-none");
    $("gate").classList.remove("d-none");
    showMsg("pinError", message || "");
    $("pinInput").focus();
    window.scrollTo(0, 0);
  }

  function showApp() {
    $("gate").classList.add("d-none");
    $("app").classList.remove("d-none");
  }

  function renderPills() {
    const box = $("childPills");
    box.classList.toggle("d-none", state.children.length < 2);
    box.innerHTML = state.children.map((c) =>
      `<button type="button" class="child-pill" role="tab" data-id="${esc(c.id)}" aria-selected="${c.id === state.activeId}">${esc(c.full_name)}</button>`
    ).join("");
  }

  // ---------- memuat data satu anak ----------
  async function selectChild(id) {
    const seq = ++state.seq;
    state.activeId = id;
    state.attAll = false;
    renderPills();
    showMsg("loadError", "");
    const child = state.children.find((c) => c.id === id);
    $("childName").textContent = child ? child.full_name : "Memuat…";
    $("childMeta").textContent = "";

    const r = await api(`/api/parent/children/${encodeURIComponent(id)}/overview`);
    if (seq !== state.seq) return; // pengguna sudah pindah ke anak lain
    if (r.status === 401) return showGate("Sesi berakhir. Masukkan PIN lagi.");
    if (!r.ok) {
      showMsg("loadError", detailOf(r, "Data belum bisa dimuat. Coba muat ulang halaman."));
      return;
    }
    state.data = r.body.data;
    renderAll();
  }

  // ---------- render ----------
  function renderAll() {
    const d = state.data;
    const s = d.student;
    $("childName").textContent = s.full_name;
    $("childMeta").textContent = [s.grade_level, s.subject_name, s.tutor_name ? `Tutor: ${s.tutor_name}` : ""].filter(Boolean).join(" · ");
    renderStats(d);
    renderGradeChart(d.grades);
    renderAttChart(d.attendances);
    renderAttendance();
    renderGrades(d.grades);
    renderMaterials(d.materials);
    renderPayments(d.payments, d.bank);
  }

  function renderStats(d) {
    const att = d.attendances;
    const present = att.filter((a) => a.status === "PRESENT").length;
    $("statRate").textContent = att.length ? `${Math.round((present / att.length) * 100)}%` : "—";
    $("statRateSub").textContent = att.length ? `${present} hadir dari ${att.length} les` : "Belum ada les tercatat";

    const now = new Date();
    const key = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
    $("statMonth").textContent = att.filter((a) => a.status === "PRESENT" && dateKey(a.date).startsWith(key)).length;
    $("statMonthSub").textContent = `${MONTHS[now.getMonth()]} ${now.getFullYear()}`;

    $("statGrade").textContent = d.grade_average == null ? "—" : String(d.grade_average).replace(".", ",");
    $("statGradeSub").textContent = d.grades.length ? `dari ${d.grades.length} nilai (berbobot)` : "Belum ada nilai";

    const unpaid = d.payments.filter((p) => p.payment_status !== "PAID");
    const bill = unpaid.length ? rupiah(unpaid.reduce((t, p) => t + Number(p.amount), 0)) : (d.payments.length ? "Lunas" : "—");
    const billEl = $("statBill");
    billEl.textContent = bill;
    billEl.style.fontSize = bill.length > 9 ? "1.3rem" : "";
    const late = unpaid.filter((p) => p.payment_status === "OVERDUE").length;
    $("statBillSub").textContent = unpaid.length
      ? `${unpaid.length} belum lunas${late ? `, ${late} terlambat` : ""}`
      : (d.payments.length ? "Semua tagihan lunas" : "Belum ada tagihan");
  }

  function renderGradeChart(grades) {
    if (state.charts.grade) { state.charts.grade.destroy(); state.charts.grade = null; }
    const has = grades.length > 0;
    $("gradeChart").parentElement.classList.toggle("d-none", !has);
    $("gradeChartEmpty").classList.toggle("d-none", has);
    if (!has) return;
    state.charts.grade = new Chart($("gradeChart"), {
      type: "line",
      data: {
        labels: grades.map((g) => g.title),
        datasets: [{
          label: "Nilai", data: grades.map((g) => Number(g.score)),
          borderColor: "#059669", backgroundColor: "rgba(5, 150, 105, 0.12)", tension: 0.3, fill: true, pointRadius: 4,
        }],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        scales: { y: { min: 0, max: 100 } },
        plugins: { legend: { display: false } },
      },
    });
  }

  function renderAttChart(att) {
    if (state.charts.att) { state.charts.att.destroy(); state.charts.att = null; }
    const has = att.length > 0;
    $("attChart").parentElement.classList.toggle("d-none", !has);
    $("attChartEmpty").classList.toggle("d-none", has);
    if (!has) return;

    const now = new Date();
    const months = [];
    for (let i = 5; i >= 0; i--) {
      const d = new Date(now.getFullYear(), now.getMonth() - i, 1);
      months.push({ key: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`, label: MONTHS[d.getMonth()].slice(0, 3) });
    }
    const count = (status) => months.map((m) => att.filter((a) => a.status === status && dateKey(a.date).startsWith(m.key)).length);
    state.charts.att = new Chart($("attChart"), {
      type: "bar",
      data: {
        labels: months.map((m) => m.label),
        datasets: [
          { label: "Hadir", data: count("PRESENT"), backgroundColor: "#059669", borderRadius: 4 },
          { label: "Izin", data: count("EXCUSED"), backgroundColor: "#e0b84a", borderRadius: 4 },
          { label: "Tidak hadir", data: count("ABSENT"), backgroundColor: "#c9524a", borderRadius: 4 },
        ],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        scales: { x: { stacked: true }, y: { stacked: true, beginAtZero: true, ticks: { precision: 0 } } },
        plugins: { legend: { position: "bottom", labels: { boxWidth: 12 } } },
      },
    });
  }

  function renderAttendance() {
    const att = state.data.attendances;
    const shown = state.attAll ? att : att.slice(0, ATT_PAGE);
    $("attCount").textContent = att.length ? `${att.length} les tercatat` : "";
    $("attBody").innerHTML = att.length ? shown.map((a) => {
      const note = a.notes && a.notes !== "-" ? `<span class="att-note">${esc(a.notes)}</span>` : "";
      const photo = a.has_photo ? `<button type="button" class="btn btn-sm btn-outline-secondary rounded-pill py-0" data-photo="${esc(a.id)}">Foto</button>` : "";
      return `<tr>
        <td class="small text-nowrap">${esc(formatDate(a.date))}</td>
        <td class="small">${esc(a.topic && a.topic !== "-" ? a.topic : "—")}${note}</td>
        <td>${pill(STATUS_ATT, a.status)}</td>
        <td class="text-end">${photo}</td>
      </tr>`;
    }).join("") : `<tr><td colspan="4" class="text-secondary small">Belum ada riwayat les.</td></tr>`;

    const more = $("attMore");
    more.classList.toggle("d-none", att.length <= ATT_PAGE);
    more.textContent = state.attAll ? "Ringkas" : `Tampilkan semua (${att.length})`;
  }

  function renderGrades(grades) {
    $("gradeBody").innerHTML = grades.length
      ? grades.slice().reverse().map((g) => `<tr>
          <td class="small fw-medium">${esc(g.title)}</td>
          <td class="small text-nowrap">${esc(formatDate(g.exam_date))}</td>
          <td class="small text-end fw-semibold">${esc(num(g.score))}</td>
          <td class="small text-end text-secondary">×${esc(g.weight)}</td>
        </tr>`).join("")
      : `<tr><td colspan="4" class="text-secondary small">Belum ada nilai yang dicatat.</td></tr>`;
  }

  function renderMaterials(items) {
    const box = $("matList");
    if (!items.length) {
      box.innerHTML = `<div class="col-12"><div class="card-clean text-secondary small">Belum ada materi yang dibagikan tutor.</div></div>`;
      return;
    }
    const label = { PDF: "Buka PDF", DOCX: "Unduh dokumen", LINK: "Buka tautan" };
    box.innerHTML = items.map((m) => {
      const url = safeUrl(m.url);
      const action = url
        ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer" class="btn btn-sm btn-olive align-self-start">${esc(label[m.file_type] || "Buka")}</a>`
        : `<span class="small text-secondary">Berkas belum tersedia</span>`;
      return `<div class="col-md-6 col-lg-4"><div class="card-clean mat-card">
        <div>
          <span class="badge bg-light text-dark border mb-2">${esc(m.file_type)}</span>
          <h3 class="h6 fw-semibold mb-1">${esc(m.title)}</h3>
          <div class="small text-secondary">Dibagikan ${esc(formatDate(m.created_at))}</div>
        </div>${action}
      </div></div>`;
    }).join("");
  }

  function renderPayments(items, bank) {
    const late = items.filter((p) => p.payment_status === "OVERDUE").length;
    const warn = late
      ? `<div class="alert alert-warning border-0 rounded-3 small py-2 mb-3" role="alert">Ada ${late} tagihan yang sudah lewat jatuh tempo. Mohon segera diselesaikan, atau hubungi tutor jika ada kendala.</div>`
      : "";

    $("payList").innerHTML = warn + (items.length ? items.map((p) => {
      const paid = p.payment_status === "PAID";
      const claimed = !paid && p.claimed_at;
      const overdue = p.payment_status === "OVERDUE";
      const info = [rupiah(p.amount)];
      if (paid && p.payment_date) info.push(`Lunas pada ${formatDate(p.payment_date)}`);
      if (overdue) info.push("Lewat jatuh tempo");
      const badge = claimed ? `<span class="status-pill status-pending">Menunggu konfirmasi tutor</span>` : pill(STATUS_PAY, p.payment_status);
      const proofLink = p.has_proof
        ? `<button type="button" class="btn btn-link btn-sm p-0 align-baseline" data-proof-view="${esc(p.id)}">Lihat bukti</button>`
        : "";
      let action = "";
      if (claimed) {
        action = `<div class="pay-action small text-secondary"><span>Anda memberi tahu tutor pada ${esc(formatDate(p.claimed_at))}.</span>
          ${proofLink}
          <button type="button" class="btn btn-link btn-sm p-0 align-baseline" data-claim="${esc(p.id)}">${p.has_proof ? "Ganti bukti" : "Tambah foto bukti"}</button>
          <button type="button" class="btn btn-link btn-sm p-0 align-baseline" data-unclaim="${esc(p.id)}">Batalkan</button></div>`;
      } else if (!paid) {
        action = `<div class="pay-action"><button type="button" class="btn btn-sm btn-olive py-1" data-claim="${esc(p.id)}">Saya sudah transfer</button></div>`;
      } else if (proofLink) {
        action = `<div class="pay-action small">${proofLink}</div>`;
      }
      return `<div class="pay-row${overdue ? " pay-overdue" : ""}">
        <div class="pay-main">
          <div class="fw-semibold">${esc(p.billing_month)}</div>
          <div class="small text-secondary">${esc(info.join(" · "))}</div>
        </div>${badge}${action}
      </div>`;
    }).join("") : `<div class="text-secondary small">Belum ada tagihan.</div>`);

    const hasBank = bank && bank.bank_name && bank.account_number;
    $("bankBox").classList.toggle("d-none", !hasBank);
    if (hasBank) {
      $("bankLine").textContent = `${bank.bank_name} · ${bank.account_number}`;
      $("bankHolder").textContent = bank.account_holder ? `a.n. ${bank.account_holder}` : "";
    }
  }

  // ---------- PIN ----------
  function cleanPin(el) { el.value = el.value.toUpperCase().replace(/[^A-Z0-9]/g, ""); }

  async function sendPin(pin) {
    return api("/api/parent/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pin }),
    });
  }

  async function onGateSubmit(e) {
    e.preventDefault();
    const input = $("pinInput");
    const btn = $("pinSubmit");
    showMsg("pinError", "");
    if (input.value.length < 4) return showMsg("pinError", "Masukkan PIN yang lengkap.");
    btn.disabled = true;
    try {
      const r = await sendPin(input.value);
      if (!r.ok) return showMsg("pinError", detailOf(r, "PIN tidak valid."));
      input.value = "";
      state.children = r.body.data.children;
      showApp();
      await selectChild(r.body.data.added_id);
    } catch (_) {
      showMsg("pinError", "Tidak bisa terhubung ke server. Coba lagi.");
    } finally {
      btn.disabled = false;
    }
  }

  async function onAddSubmit(e) {
    e.preventDefault();
    const input = $("addPinInput");
    showMsg("addPinError", "");
    if (input.value.length < 4) return showMsg("addPinError", "Masukkan PIN yang lengkap.");
    try {
      const r = await sendPin(input.value);
      if (!r.ok) return showMsg("addPinError", detailOf(r, "PIN tidak valid."));
      state.children = r.body.data.children;
      bootstrap.Modal.getOrCreateInstance($("addPinModal")).hide();
      await selectChild(r.body.data.added_id);
    } catch (_) {
      showMsg("addPinError", "Tidak bisa terhubung ke server. Coba lagi.");
    }
  }

  async function onPaymentAction(e) {
    const viewBtn = e.target.closest("[data-proof-view]");
    if (viewBtn) return openProofView(viewBtn.dataset.proofView);
    const claimBtn = e.target.closest("[data-claim]");
    if (claimBtn) return openProofModal(claimBtn.dataset.claim);   // foto bukti bersifat opsional
    const unclaimBtn = e.target.closest("[data-unclaim]");
    const btn = unclaimBtn;
    if (!btn) return;
    const id = btn.dataset.unclaim;
    const target = state.data.payments.find((x) => x.id === id);
    if (target && target.has_proof && !confirm("Batalkan pemberitahuan? Foto bukti yang sudah dikirim akan dihapus.")) return;
    btn.disabled = true;
    try {
      const r = await api(`/api/parent/payments/${encodeURIComponent(id)}/claim`, { method: claimBtn ? "POST" : "DELETE" });
      if (r.status === 401) return showGate("Sesi berakhir. Masukkan PIN lagi.");
      if (!r.ok) {
        btn.disabled = false;
        return showMsg("loadError", detailOf(r, "Belum bisa menyimpan. Coba lagi."));
      }
      showMsg("loadError", "");
      const p = state.data.payments.find((x) => x.id === id);
      if (p) { p.claimed_at = null; p.has_proof = false; }
      renderPayments(state.data.payments, state.data.bank);
      renderStats(state.data);
    } catch (_) {
      btn.disabled = false;
      showMsg("loadError", "Tidak bisa terhubung ke server. Coba lagi.");
    }
  }

  async function onLogout() {
    try { await api("/api/parent/logout", { method: "POST" }); } catch (_) { /* tetap keluar di sisi tampilan */ }
    showGate();
  }

  async function onCopyBank() {
    const number = state.data && state.data.bank && state.data.bank.account_number;
    if (!number) return;
    const btn = $("copyBank");
    try {
      await navigator.clipboard.writeText(number);
      btn.textContent = "Tersalin ✓";
    } catch (_) {
      btn.textContent = "Salin manual";
    }
    setTimeout(() => { btn.textContent = "Salin nomor"; }, 1800);
  }

  // ---------- bukti transfer ----------
  const PROOF_MAX_BYTES = 5 * 1024 * 1024;
  const PROOF_TYPES = ["image/jpeg", "image/png", "image/webp"];

  function clearProofPreview() {
    const prev = $("proofPreview");
    if (prev.dataset.url) URL.revokeObjectURL(prev.dataset.url);
    prev.removeAttribute("src");
    prev.removeAttribute("data-url");
    prev.classList.add("d-none");
  }

  function resetProofForm() {
    $("proofForm").reset();
    showMsg("proofError", "");
    clearProofPreview();
    $("proofSubmit").disabled = false;
  }

  function openProofModal(id) {
    const p = state.data.payments.find((x) => x.id === id);
    if (!p) return;
    resetProofForm();
    state.proofPaymentId = id;
    const claimed = !!p.claimed_at;
    $("proofTitle").textContent = claimed ? "Foto bukti transfer" : "Saya sudah transfer";
    $("proofInfo").textContent = `${p.billing_month} \u00b7 ${rupiah(p.amount)}. ` + (claimed
      ? "Lampirkan foto bukti transfer. Foto lama (jika ada) akan diganti."
      : "Anda bisa melampirkan foto bukti transfer agar tutor lebih mudah memeriksa. Foto bersifat opsional.");
    $("proofLabel").textContent = claimed ? "Foto bukti transfer" : "Foto bukti transfer (opsional)";
    $("proofSubmit").textContent = claimed ? "Kirim foto" : "Kirim";
    bootstrap.Modal.getOrCreateInstance($("proofModal")).show();
  }

  function onProofFileChange(e) {
    const file = e.target.files && e.target.files[0];
    clearProofPreview();
    showMsg("proofError", "");
    if (!file) return;
    if (!PROOF_TYPES.includes(file.type)) {
      e.target.value = "";
      return showMsg("proofError", "Foto harus berformat JPG, PNG, atau WEBP.");
    }
    if (file.size > PROOF_MAX_BYTES) {
      e.target.value = "";
      return showMsg("proofError", "Ukuran foto maksimal 5 MB.");
    }
    const url = URL.createObjectURL(file);
    const prev = $("proofPreview");
    prev.dataset.url = url;
    prev.src = url;
    prev.classList.remove("d-none");
  }

  async function onProofSubmit(e) {
    e.preventDefault();
    const id = state.proofPaymentId;
    const p = state.data && state.data.payments.find((x) => x.id === id);
    if (!p) return;
    const file = $("proofFile").files[0];
    if (p.claimed_at && !file) return showMsg("proofError", "Pilih foto bukti transfer terlebih dahulu.");
    showMsg("proofError", "");
    $("proofSubmit").disabled = true;
    try {
      let r;
      if (file) {
        const form = new FormData();
        form.append("file", file);
        r = await api(`/api/parent/payments/${encodeURIComponent(id)}/proof`, { method: "POST", body: form });
      } else {
        r = await api(`/api/parent/payments/${encodeURIComponent(id)}/claim`, { method: "POST" });
      }
      if (r.status === 401) {
        bootstrap.Modal.getOrCreateInstance($("proofModal")).hide();
        return showGate("Sesi berakhir. Masukkan PIN lagi.");
      }
      if (!r.ok) {
        $("proofSubmit").disabled = false;
        return showMsg("proofError", detailOf(r, "Belum bisa menyimpan. Coba lagi."));
      }
      p.claimed_at = r.body.data.claimed_at;
      if (file) p.has_proof = true;
      bootstrap.Modal.getOrCreateInstance($("proofModal")).hide();
      renderPayments(state.data.payments, state.data.bank);
      renderStats(state.data);
    } catch (_) {
      $("proofSubmit").disabled = false;
      showMsg("proofError", "Tidak bisa terhubung ke server. Coba lagi.");
    }
  }

  function openProofView(id) {
    const p = state.data.payments.find((x) => x.id === id);
    if (!p) return;
    $("photoImg").src = `/api/parent/payments/${encodeURIComponent(id)}/proof?v=${Date.now()}`;
    $("photoTitle").textContent = `Bukti transfer: ${p.billing_month}`;
    $("photoCaption").textContent = p.claimed_at ? `Dikirim ${formatDate(p.claimed_at)}` : "";
    bootstrap.Modal.getOrCreateInstance($("photoModal")).show();
  }

  function openPhoto(id) {
    const a = state.data.attendances.find((x) => x.id === id);
    if (!a) return;
    $("photoImg").src = `/api/parent/attendances/${encodeURIComponent(id)}/photo`;
    $("photoTitle").textContent = a.topic && a.topic !== "-" ? a.topic : "Foto les";
    $("photoCaption").textContent = formatDate(a.date);
    bootstrap.Modal.getOrCreateInstance($("photoModal")).show();
  }

  // ---------- mulai ----------
  document.addEventListener("DOMContentLoaded", async () => {
    $("pinInput").addEventListener("input", (e) => cleanPin(e.target));
    $("addPinInput").addEventListener("input", (e) => cleanPin(e.target));
    $("pinForm").addEventListener("submit", onGateSubmit);
    $("addPinForm").addEventListener("submit", onAddSubmit);
    $("logoutBtn").addEventListener("click", onLogout);
    $("copyBank").addEventListener("click", onCopyBank);
    $("payList").addEventListener("click", onPaymentAction);
    $("proofForm").addEventListener("submit", onProofSubmit);
    $("proofFile").addEventListener("change", onProofFileChange);
    $("proofModal").addEventListener("hidden.bs.modal", resetProofForm);
    $("attMore").addEventListener("click", () => { state.attAll = !state.attAll; renderAttendance(); });
    $("childPills").addEventListener("click", (e) => {
      const b = e.target.closest("[data-id]");
      if (b && b.dataset.id !== state.activeId) selectChild(b.dataset.id);
    });
    $("attBody").addEventListener("click", (e) => {
      const b = e.target.closest("[data-photo]");
      if (b) openPhoto(b.dataset.photo);
    });
    $("addPinModal").addEventListener("shown.bs.modal", () => $("addPinInput").focus());
    $("addPinModal").addEventListener("hidden.bs.modal", () => { $("addPinInput").value = ""; showMsg("addPinError", ""); });
    $("photoModal").addEventListener("hidden.bs.modal", () => { $("photoImg").removeAttribute("src"); });

    try {
      const r = await api("/api/parent/children");
      if (r.ok && r.body.data.length) {
        state.children = r.body.data;
        showApp();
        await selectChild(state.children[0].id);
      } else {
        showGate();
      }
    } catch (_) {
      showGate("Tidak bisa terhubung ke server.");
    }
  });
})();
