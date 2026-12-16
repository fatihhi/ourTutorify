"""Patch Tahap 4: bukti transfer (foto) dari orang tua, gambar hero baru, dan warna grafik baru.

Jalankan SEKALI dari folder proyek (yang berisi main.py dan folder frontend/):

    python patch_stage4.py

Mengubah: main.py, parent.py, storage.py, frontend/index.html, frontend/manage.js,
          frontend/parent.html, frontend/parent.js, frontend/app.js, frontend/recap.js
Cadangan: *.bak4. Semua perubahan diperiksa dulu; jika ada satu saja yang tidak cocok,
atau kode Python hasilnya tidak valid, tidak ada file yang diubah.

CSS baru (style.css dan parent.css) disalin terpisah ke folder frontend/.
"""
import re
import shutil
import sys
from pathlib import Path

FILES = {
    "main": Path("main.py"),
    "parent": Path("parent.py"),
    "storage": Path("storage.py"),
    "index": Path("frontend/index.html"),
    "manage": Path("frontend/manage.js"),
    "phtml": Path("frontend/parent.html"),
    "pjs": Path("frontend/parent.js"),
    "app": Path("frontend/app.js"),
    "recap": Path("frontend/recap.js"),
}
for path in FILES.values():
    if not path.exists():
        sys.exit(f"{path} tidak ditemukan. Jalankan dari folder proyek.")

crlf, text = {}, {}
for key, path in FILES.items():
    raw = path.read_bytes().decode("utf-8")
    crlf[key] = "\r\n" in raw
    text[key] = raw.replace("\r\n", "\n")

if "save_proof" in text["storage"] or "proof_photo VARCHAR" in text["parent"]:
    sys.exit("Sudah dipatch sebelumnya. Tidak ada yang diubah.")


def once(key: str, old: str, new: str, label: str) -> None:
    n = text[key].count(old)
    if n != 1:
        sys.exit(f"GAGAL di '{label}': teks yang dicari ditemukan {n} kali (seharusnya 1). Tidak ada file yang diubah.")
    text[key] = text[key].replace(old, new)


# =====================================================================
# storage.py: penyimpanan bukti transfer
# =====================================================================
text["storage"] = text["storage"].rstrip("\n") + '''


# ==========================================
# BUKTI TRANSFER (foto yang dilampirkan orang tua pada tagihan)
# ==========================================
PROOF_DIR = UPLOAD_DIR / "payments"
PROOF_DIR.mkdir(exist_ok=True)


def detect_image_type(data: bytes):
    """Kenali JPG/PNG/WEBP dari ISI file (bukan dari nama atau tipe yang diklaim pengunggah)."""
    if data.startswith(b"\\xff\\xd8\\xff"):
        return "jpg"
    if data.startswith(b"\\x89PNG\\r\\n\\x1a\\n"):
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def proof_path(payment_id: str, ext: str) -> Path:
    return PROOF_DIR / f"{payment_id}.{ext}"


def save_proof(payment_id: str, ext: str, data: bytes) -> None:
    proof_path(payment_id, ext).write_bytes(data)


def proof_exists(payment_id: str, ext: str) -> bool:
    return ext in PHOTO_MEDIA_TYPES and proof_path(payment_id, ext).is_file()


def delete_proof(payment_id: str, ext: str) -> None:
    if ext not in PHOTO_MEDIA_TYPES:
        return
    try:
        proof_path(payment_id, ext).unlink(missing_ok=True)
    except OSError:
        pass
'''

# =====================================================================
# parent.py
# =====================================================================
once("parent",
     "from fastapi import APIRouter, Depends, HTTPException, Request, Response\n",
     "from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile\n",
     "parent: import")

once("parent",
     'cur.execute("ALTER TABLE payments ADD COLUMN IF NOT EXISTS parent_claimed_at TIMESTAMP;")',
     'cur.execute("ALTER TABLE payments ADD COLUMN IF NOT EXISTS parent_claimed_at TIMESTAMP;")\n'
     '                cur.execute("ALTER TABLE payments ADD COLUMN IF NOT EXISTS proof_photo VARCHAR(10);")',
     "parent: kolom proof_photo")

once("parent",
     "payment_date, parent_claimed_at\n                    FROM payments WHERE student_id = %s",
     "payment_date, parent_claimed_at, proof_photo\n                    FROM payments WHERE student_id = %s",
     "parent: kolom di ringkasan")

once("parent",
     '        p["claimed_at"] = p.pop("parent_claimed_at")\n',
     '        p["claimed_at"] = p.pop("parent_claimed_at")\n'
     '        p["has_proof"] = bool(p.pop("proof_photo", None))   # nama file tidak dikirim ke browser\n',
     "parent: has_proof")

once("parent",
     "    return _set_claim(payment_id, student_ids, False)",
     "    return _unclaim_and_remove_proof(payment_id, student_ids)",
     "parent: batalkan klaim + hapus bukti")

once("parent",
     '@router.get("/materials/{material_id}/file")\n',
     '''MAX_PROOF_BYTES = 5 * 1024 * 1024  # 5 MB


def _unclaim_and_remove_proof(payment_id: str, student_ids: list):
    """Batalkan 'sudah transfer' dan hapus foto buktinya (hanya untuk tagihan yang belum lunas)."""
    removed_ext = None
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT proof_photo FROM payments
                    WHERE id = %s AND student_id = ANY(%s) AND payment_status <> 'PAID'
                    FOR UPDATE;
                    """,
                    (payment_id, student_ids),
                )
                row = cur.fetchone()
                if not row:
                    raise HTTPException(status_code=404, detail="Tagihan tidak ditemukan atau sudah lunas")
                removed_ext = row["proof_photo"]
                cur.execute(
                    "UPDATE payments SET parent_claimed_at = NULL, proof_photo = NULL WHERE id = %s;",
                    (payment_id,),
                )
    except HTTPException:
        raise
    except Exception:
        logger.exception("Gagal membatalkan konfirmasi transfer")
        raise _server_error()
    if removed_ext:
        storage.delete_proof(payment_id, removed_ext)
    return {"status": "success", "data": {"id": payment_id, "claimed_at": None}}


@router.post("/payments/{payment_id}/proof")
def parent_upload_proof(
    payment_id: str,
    request: Request,
    file: UploadFile = File(...),
    student_ids: list = Depends(parent_session),
):
    """Orang tua melampirkan foto bukti transfer. Sekaligus menandai 'sudah transfer' jika belum."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_PROOF_BYTES + 1024 * 1024:
        raise HTTPException(status_code=413, detail="Ukuran foto maksimal 5 MB")
    data = file.file.read(MAX_PROOF_BYTES + 1)
    if len(data) > MAX_PROOF_BYTES:
        raise HTTPException(status_code=413, detail="Ukuran foto maksimal 5 MB")
    ext = storage.detect_image_type(data)
    if not ext:
        raise HTTPException(status_code=400, detail="Foto harus berformat JPG, PNG, atau WEBP")

    previous_ext = None
    saved = False
    claimed_at = None
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT proof_photo FROM payments
                    WHERE id = %s AND student_id = ANY(%s) AND payment_status <> 'PAID'
                    FOR UPDATE;
                    """,
                    (payment_id, student_ids),
                )
                row = cur.fetchone()
                if not row:
                    raise HTTPException(status_code=404, detail="Tagihan tidak ditemukan atau sudah lunas")
                previous_ext = row["proof_photo"]

                storage.save_proof(payment_id, ext, data)
                saved = True
                cur.execute(
                    """
                    UPDATE payments
                    SET proof_photo = %s,
                        parent_claimed_at = COALESCE(parent_claimed_at, NOW() AT TIME ZONE 'Asia/Jakarta')
                    WHERE id = %s
                    RETURNING parent_claimed_at;
                    """,
                    (ext, payment_id),
                )
                claimed_at = cur.fetchone()["parent_claimed_at"]
    except HTTPException:
        raise
    except Exception:
        if saved and ext != previous_ext:
            storage.delete_proof(payment_id, ext)
        logger.exception("Gagal menyimpan bukti transfer")
        raise _server_error()

    if previous_ext and previous_ext != ext:
        storage.delete_proof(payment_id, previous_ext)   # format lama (misal png -> jpg) dibersihkan
    return {"status": "success", "data": {"id": payment_id, "claimed_at": claimed_at, "has_proof": True}}


@router.get("/payments/{payment_id}/proof")
def parent_payment_proof(payment_id: str, student_ids: list = Depends(parent_session)):
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, proof_photo FROM payments WHERE id = %s AND student_id = ANY(%s);",
                    (payment_id, student_ids),
                )
                row = cur.fetchone()
    except Exception:
        logger.exception("Gagal mengambil bukti transfer")
        raise _server_error()

    if not row or not row["proof_photo"] or not storage.proof_exists(row["id"], row["proof_photo"]):
        raise HTTPException(status_code=404, detail="Bukti tidak ditemukan")

    return FileResponse(
        storage.proof_path(row["id"], row["proof_photo"]),
        media_type=storage.PHOTO_MEDIA_TYPES[row["proof_photo"]],
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-cache"},
    )


@router.get("/materials/{material_id}/file")
''',
     "parent: endpoint bukti")

# =====================================================================
# main.py (sisi tutor)
# =====================================================================
once("main",
     "            p.parent_claimed_at\n        FROM payments p\n",
     "            p.parent_claimed_at,\n            p.proof_photo\n        FROM payments p\n",
     "main: kolom bukti di daftar tagihan")

once("main",
     '@app.delete("/api/payments/{payment_id}")\n',
     '''@app.get("/api/payments/{payment_id}/proof")
def api_get_payment_proof(payment_id: str, user: dict = Depends(require_tutor)):
    # Foto bukti transfer yang dilampirkan orang tua; hanya tutor pemilik tagihan
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT p.id, p.proof_photo
                    FROM payments p
                    JOIN students s ON p.student_id = s.id
                    WHERE p.id = %s AND s.tutor_id = %s;
                    """,
                    (payment_id, user["id"]),
                )
                row = cur.fetchone()
    except Exception:
        logger.exception("Gagal mengambil bukti transfer")
        raise server_error()

    if not row or not row["proof_photo"] or not storage.proof_exists(row["id"], row["proof_photo"]):
        raise HTTPException(status_code=404, detail="Bukti tidak ditemukan")

    return FileResponse(
        storage.proof_path(row["id"], row["proof_photo"]),
        media_type=storage.PHOTO_MEDIA_TYPES[row["proof_photo"]],
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-cache"},
    )


@app.delete("/api/payments/{payment_id}")
''',
     "main: endpoint bukti tutor")

once("main",
     "DELETE FROM payments\n                    WHERE id = %s\n                      AND student_id IN (SELECT id FROM students WHERE tutor_id = %s)\n                    RETURNING id;",
     "DELETE FROM payments\n                    WHERE id = %s\n                      AND student_id IN (SELECT id FROM students WHERE tutor_id = %s)\n                    RETURNING id, proof_photo;",
     "main: hapus tagihan (ambil bukti)")

once("main",
     '    return {"status": "success", "message": "Tagihan dihapus", "data": dict(deleted)}',
     '    if deleted["proof_photo"]:\n'
     '        storage.delete_proof(deleted["id"], deleted["proof_photo"])\n'
     '    return {"status": "success", "message": "Tagihan dihapus", "data": {"id": deleted["id"]}}',
     "main: hapus file bukti")

once("main",
     "                student_photos = cur.fetchall()\n",
     "                student_photos = cur.fetchall()\n"
     "                cur.execute(\n"
     '                    """\n'
     "                    SELECT p.id, p.proof_photo\n"
     "                    FROM payments p\n"
     "                    JOIN students s ON p.student_id = s.id\n"
     "                    WHERE s.id = %s AND s.tutor_id = %s AND p.proof_photo IS NOT NULL;\n"
     '                    """,\n'
     '                    (student_id, user["id"]),\n'
     "                )\n"
     "                student_proofs = cur.fetchall()\n",
     "main: bukti milik murid yang dihapus")

once("main",
     '    for p in student_photos:\n        storage.delete_photo(p["id"], p["proof_photo"])\n',
     '    for p in student_photos:\n        storage.delete_photo(p["id"], p["proof_photo"])\n'
     '    for p in student_proofs:\n        storage.delete_proof(p["id"], p["proof_photo"])\n',
     "main: hapus file bukti milik murid")

# =====================================================================
# frontend/manage.js (sisi tutor)
# =====================================================================
once("manage",
     "Cek rekening, lalu tandai lunas.</div>` : \"\"}",
     "Cek rekening, lalu tandai lunas.</div>` : \"\"}\n"
     "            ${p.proof_photo ? `<div class=\"mt-2\"><button class=\"btn btn-sm btn-outline-dark rounded-pill py-0\" "
     "data-pay-action=\"proof\" data-id=\"${esc(p.id)}\">Lihat bukti transfer</button></div>` : \"\"}",
     "manage: tombol lihat bukti")

once("manage",
     '    else if (action === "delete") deletePayment(payment);\n',
     '    else if (action === "delete") deletePayment(payment);\n'
     '    else if (action === "proof") openPaymentProof(payment);\n',
     "manage: aksi bukti")

once("manage",
     "function renderEditPhotoArea() {",
     '''function openPaymentProof(payment) {
  document.getElementById("photoViewImg").src = `/api/payments/${encodeURIComponent(payment.id)}/proof?v=${Date.now()}`;
  document.getElementById("photoViewTitle").textContent = `Bukti transfer: ${payment.full_name || "Murid"} - ${payment.billing_month || ""}`;
  document.getElementById("photoViewCaption").textContent = payment.parent_claimed_at
    ? `Dikirim ${String(payment.parent_claimed_at).slice(0, 10)}` : "";
  bootstrap.Modal.getOrCreateInstance(document.getElementById("photoViewModal")).show();
}

function renderEditPhotoArea() {''',
     "manage: fungsi lihat bukti")

# =====================================================================
# frontend/parent.html
# =====================================================================
once("phtml",
     "  <!-- Modal: foto bukti les -->\n",
     '''  <!-- Modal: bukti transfer (foto opsional) -->
  <div class="modal fade" id="proofModal" tabindex="-1" aria-labelledby="proofTitle" aria-hidden="true">
    <div class="modal-dialog modal-dialog-centered">
      <div class="modal-content rounded-4">
        <form id="proofForm" novalidate>
          <div class="modal-header">
            <h5 class="modal-title fw-semibold" id="proofTitle">Saya sudah transfer</h5>
            <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Tutup"></button>
          </div>
          <div class="modal-body">
            <p class="small text-secondary mb-3" id="proofInfo"></p>
            <label for="proofFile" class="pin-label" id="proofLabel">Foto bukti transfer (opsional)</label>
            <input id="proofFile" class="form-control" type="file" accept="image/jpeg,image/png,image/webp" />
            <div class="small text-secondary mt-1">JPG, PNG, atau WEBP, maksimal 5 MB.</div>
            <img id="proofPreview" class="img-fluid rounded-3 mt-3 d-none proof-preview" alt="Pratinjau bukti transfer" />
            <div id="proofError" class="text-danger small mt-2 d-none" role="alert"></div>
          </div>
          <div class="modal-footer">
            <button type="button" class="btn btn-outline-dark rounded-pill" data-bs-dismiss="modal">Batal</button>
            <button type="submit" class="btn btn-olive" id="proofSubmit">Kirim</button>
          </div>
        </form>
      </div>
    </div>
  </div>

  <!-- Modal: foto bukti les -->
''',
     "parent.html: modal bukti")

once("phtml",
     "Setelah transfer, tekan &ldquo;Saya sudah transfer&rdquo;. Tutor akan memeriksa lalu menandai tagihan lunas.",
     "Setelah transfer, tekan &ldquo;Saya sudah transfer&rdquo; dan lampirkan foto bukti transfer jika ada. "
     "Tutor akan memeriksa lalu menandai tagihan lunas.",
     "parent.html: teks petunjuk")

# =====================================================================
# frontend/parent.js
# =====================================================================
once("pjs",
     '''      let action = "";
      if (claimed) {
        action = `<div class="pay-action small text-secondary">Anda memberi tahu tutor pada ${esc(formatDate(p.claimed_at))}.
          <button type="button" class="btn btn-link btn-sm p-0 align-baseline" data-unclaim="${esc(p.id)}">Batalkan</button></div>`;
      } else if (!paid) {
        action = `<div class="pay-action"><button type="button" class="btn btn-sm btn-olive py-0" data-claim="${esc(p.id)}">Saya sudah transfer</button></div>`;
      }''',
     '''      const proofLink = p.has_proof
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
      }''',
     "parent.js: tampilan tagihan")

once("pjs",
     '''    const claimBtn = e.target.closest("[data-claim]");
    const unclaimBtn = e.target.closest("[data-unclaim]");
    const btn = claimBtn || unclaimBtn;
    if (!btn) return;
    const id = btn.dataset.claim || btn.dataset.unclaim;
    if (claimBtn && !confirm("Beri tahu tutor bahwa Anda sudah mentransfer tagihan ini?")) return;
''',
     '''    const viewBtn = e.target.closest("[data-proof-view]");
    if (viewBtn) return openProofView(viewBtn.dataset.proofView);
    const claimBtn = e.target.closest("[data-claim]");
    if (claimBtn) return openProofModal(claimBtn.dataset.claim);   // foto bukti bersifat opsional
    const unclaimBtn = e.target.closest("[data-unclaim]");
    const btn = unclaimBtn;
    if (!btn) return;
    const id = btn.dataset.unclaim;
    const target = state.data.payments.find((x) => x.id === id);
    if (target && target.has_proof && !confirm("Batalkan pemberitahuan? Foto bukti yang sudah dikirim akan dihapus.")) return;
''',
     "parent.js: aksi tagihan")

once("pjs",
     "      if (p) p.claimed_at = claimBtn ? r.body.data.claimed_at : null;",
     "      if (p) { p.claimed_at = null; p.has_proof = false; }",
     "parent.js: setelah batal")

once("pjs",
     "  function openPhoto(id) {",
     '''  // ---------- bukti transfer ----------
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
    $("proofInfo").textContent = `${p.billing_month} \\u00b7 ${rupiah(p.amount)}. ` + (claimed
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

  function openPhoto(id) {''',
     "parent.js: fungsi bukti")

once("pjs",
     '    $("payList").addEventListener("click", onPaymentAction);\n',
     '    $("payList").addEventListener("click", onPaymentAction);\n'
     '    $("proofForm").addEventListener("submit", onProofSubmit);\n'
     '    $("proofFile").addEventListener("change", onProofFileChange);\n'
     '    $("proofModal").addEventListener("hidden.bs.modal", resetProofForm);\n',
     "parent.js: pendengar")

# =====================================================================
# frontend/index.html: gambar hero + warna
# =====================================================================
text["index"], n = re.subn(
    r'<img\s+src="https://images\.unsplash\.com/[^"]*"\s+alt="[^"]*"\s*/>',
    '<img\n'
    '        src="https://alexandreia.org/wp-content/uploads/2025/09/vecteezy_a-group-of-students-sit-around-a-table-studying-together_47785477-1024x682.jpg"\n'
    '        alt="Sekelompok siswa belajar bersama di sekeliling meja"\n'
    '        referrerpolicy="no-referrer"\n'
    '        onerror="this.onerror=null;this.src=\'https://images.unsplash.com/photo-1506744038136-46273834b3fb?auto=format&fit=crop&w=1600&q=80\';"\n'
    '      />',
    text["index"],
    count=1,
)
if n != 1:
    sys.exit("GAGAL di 'index: gambar hero'. Tidak ada file yang diubah.")

for old, new, label in [
    ("linear-gradient(145deg, var(--olive), #6f8a2c); box-shadow: 0 4px 12px rgba(75, 92, 31, .28);",
     "linear-gradient(145deg, var(--olive), var(--emerald)); box-shadow: 0 4px 12px rgba(22, 101, 52, .25);", "ikon merek"),
    (".brand-our { font-weight: 400; color: var(--olive); }",
     ".brand-our { font-weight: 400; color: var(--emerald); }", "teks merek"),
    ("#f4f6ee 55%, #e8edd8 100%", "#f0fdf4 55%, #dcfce7 100%", "latar halaman masuk"),
    ("background: #c9d6a0;", "background: #a7f3d0;", "blob 1"),
    ("background: #a3b18a; bottom", "background: #6ee7b7; bottom", "blob 2"),
    ("rgba(56, 70, 21, .10)", "rgba(22, 101, 52, .10)", "bayangan kartu"),
    ("rgba(75, 92, 31, .3)", "rgba(22, 101, 52, .3)", "tab aktif"),
    ("rgba(75, 92, 31, .12)", "rgba(5, 150, 105, .15)", "fokus isian"),
]:
    once("index", old, new, f"index: {label}")

# =====================================================================
# Warna grafik (app.js, recap.js, parent.js): zamrud untuk seri utama, biru langit untuk seri kedua
# =====================================================================
for key in ("app", "recap", "pjs"):
    t = text[key]
    t = t.replace('"#4b5c1f"', '"#059669"').replace('"#a3b18a"', '"#0ea5e9"')
    t = re.sub(r"rgba\(75, ?92, ?31, ?([\d.]+)\)", r"rgba(5, 150, 105, \1)", t)
    t = re.sub(r"rgba\(163, ?177, ?138, ?([\d.]+)\)", r"rgba(14, 165, 233, \1)", t)
    text[key] = t

# =====================================================================
# Pemeriksaan akhir sebelum menulis apa pun
# =====================================================================
for key in ("main", "parent", "storage"):
    try:
        compile(text[key], str(FILES[key]), "exec")
    except SyntaxError as err:
        sys.exit(f"GAGAL: hasil patch {FILES[key]} tidak valid ({err}). Tidak ada file yang diubah.")

left = [k for k in ("index", "app", "recap", "pjs") if re.search(r"#4b5c1f|#6f8a2c|#a3b18a|rgba\(75, ?92, ?31", text[k])]
if left:
    sys.exit(f"GAGAL: masih ada warna lama di {left}. Tidak ada file yang diubah.")

for key, path in FILES.items():
    shutil.copyfile(path, str(path) + ".bak4")
    out = text[key].replace("\n", "\r\n") if crlf[key] else text[key]
    path.write_bytes(out.encode("utf-8"))

print("Selesai. Cadangan: *.bak4")
print("- Bukti transfer: orang tua bisa melampirkan foto, tutor bisa melihatnya")
print("- Gambar hero diganti, warna grafik disesuaikan")
print("- Jangan lupa mengganti frontend/style.css dan frontend/parent.css dengan versi baru")
