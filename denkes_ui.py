def render_denkes_portal_html() -> str:
    """Return the self-contained HTML portal for Denkes staff and chat testing."""
    return """<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Portal Kesehatan Harian Denkes</title>
  <style>
    :root {
      --bg: #f4f7f9;
      --card: #ffffff;
      --text: #16242f;
      --muted: #5a6b7a;
      --primary: #0f766e;
      --primary-hover: #0d5e58;
      --border: #dce4ea;
      --ok-bg: #dcfce7;
      --ok-text: #166534;
      --warn-bg: #fef3c7;
      --warn-text: #92400e;
      --alert-bg: #fee2e2;
      --alert-text: #991b1b;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }
    header {
      background: linear-gradient(135deg, #0f766e, #115e59);
      color: #fff;
      padding: 20px 24px;
    }
    header h1 { margin: 0 0 4px; font-size: 1.4rem; }
    header p { margin: 0; opacity: 0.9; font-size: 0.92rem; }
    .container {
      max-width: 1180px;
      margin: 24px auto;
      padding: 0 16px 40px;
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 20px;
    }
    .full { grid-column: 1 / -1; }
    .card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 20px;
      box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
    }
    h2 {
      margin: 0 0 14px;
      font-size: 1.08rem;
      border-bottom: 1px solid var(--border);
      padding-bottom: 8px;
    }
    label {
      display: block;
      font-size: 0.85rem;
      font-weight: 600;
      margin-bottom: 4px;
      color: var(--muted);
    }
    input, select, textarea {
      width: 100%;
      padding: 9px 11px;
      border: 1px solid var(--border);
      border-radius: 8px;
      font-size: 0.92rem;
      font-family: inherit;
      margin-bottom: 12px;
      background: #fff;
    }
    textarea { min-height: 70px; resize: vertical; }
    .row-2 {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 12px;
    }
    button {
      background: var(--primary);
      color: #fff;
      border: none;
      border-radius: 8px;
      padding: 10px 16px;
      font-size: 0.92rem;
      font-weight: 600;
      cursor: pointer;
    }
    button:hover { background: var(--primary-hover); }
    button.secondary {
      background: #e2e8f0;
      color: var(--text);
    }
    button.btn-danger {
      background: #dc2626;
      color: #ffffff;
      padding: 6px 10px;
      font-size: 0.82rem;
    }
    button.btn-danger:hover { background: #b91c1c; }
    .msg {
      margin-top: 10px;
      font-size: 0.88rem;
      font-weight: 600;
      min-height: 20px;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.88rem;
    }
    th, td {
      text-align: left;
      padding: 10px 8px;
      border-bottom: 1px solid var(--border);
      vertical-align: top;
    }
    th { color: var(--muted); font-weight: 600; }
    .badge {
      display: inline-block;
      padding: 2px 9px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 700;
    }
    .badge.ok { background: var(--ok-bg); color: var(--ok-text); }
    .badge.warn { background: var(--warn-bg); color: var(--warn-text); }
    .badge.alert { background: var(--alert-bg); color: var(--alert-text); }
    .chat-box {
      background: #ece5dd;
      border-radius: 10px;
      padding: 14px;
      height: 260px;
      overflow-y: auto;
      margin-bottom: 12px;
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .bubble {
      max-width: 82%;
      padding: 8px 12px;
      border-radius: 10px;
      white-space: pre-wrap;
      font-size: 0.88rem;
    }
    .bubble.user {
      align-self: flex-end;
      background: #dcf8c6;
    }
    .bubble.bot {
      align-self: flex-start;
      background: #ffffff;
    }
    .chat-controls {
      display: flex;
      gap: 8px;
    }
    .chat-controls input { margin-bottom: 0; flex: 1; }
    .hint {
      font-size: 0.82rem;
      color: var(--muted);
      margin-bottom: 10px;
    }
    .wa-panel {
      display: flex;
      align-items: center;
      gap: 20px;
      flex-wrap: wrap;
    }
    .wa-qr-box {
      width: 240px;
      height: 240px;
      border: 1px solid var(--border);
      border-radius: 10px;
      background: #ffffff;
      display: none;
      align-items: center;
      justify-content: center;
      padding: 10px;
      flex-shrink: 0;
    }
    .wa-qr-box img {
      width: 100%;
      height: 100%;
      object-fit: contain;
    }
    .export-toolbar {
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      align-items: flex-end;
      margin-bottom: 14px;
    }
    .export-toolbar > div { min-width: 170px; }
    .export-toolbar input { margin-bottom: 0; }
    .export-actions {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
    }
    @media (max-width: 860px) {
      .container { grid-template-columns: 1fr; }
      .row-2 { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <header>
    <h1>Portal Kesehatan Harian Denkes</h1>
    <p>Input pemeriksaan harian siswa oleh petugas Denkes — langsung terbaca oleh Chatbot WhatsApp Orang Tua</p>
  </header>

  <main class="container">
    <section class="card full">
      <h2>Status Koneksi WhatsApp Bot (Scan QR)</h2>
      <div class="wa-panel">
        <div id="waQrBox" class="wa-qr-box">
          <img id="waQrImg" alt="QR Code WhatsApp Bot Denkes" />
        </div>
        <div>
          <div style="margin-bottom: 8px;">
            <span id="waStatusBadge" class="badge warn">Memeriksa status...</span>
          </div>
          <div id="waStatusDesc" class="hint" style="margin-bottom: 0;">
            Memuat status koneksi WhatsApp...
          </div>
        </div>
      </div>
    </section>

    <section class="card">
      <h2>1. Input Update Kesehatan Harian</h2>
      <form id="healthForm">
        <label for="studentSelect">Pilih Siswa</label>
        <select id="studentSelect" required></select>

        <div class="row-2">
          <div>
            <label for="updateDate">Tanggal</label>
            <input type="date" id="updateDate" required />
          </div>
          <div>
            <label for="statusSelect">Status Kesehatan</label>
            <select id="statusSelect" required>
              <option value="Sehat">Sehat</option>
              <option value="Rawat Jalan">Rawat Jalan</option>
              <option value="Observasi Poliklinik">Observasi Poliklinik</option>
              <option value="Rawat Inap">Rawat Inap</option>
              <option value="Pemulihan">Pemulihan</option>
            </select>
          </div>
        </div>

        <div class="row-2">
          <div>
            <label for="suhuInput">Suhu Tubuh</label>
            <input type="text" id="suhuInput" placeholder="Contoh: 36.6 C" />
          </div>
          <div>
            <label for="petugasInput">Petugas Denkes</label>
            <input type="text" id="petugasInput" placeholder="Contoh: Serka Dimas" />
          </div>
        </div>

        <label for="keluhanInput">Keluhan</label>
        <input type="text" id="keluhanInput" placeholder="Contoh: Tidak ada keluhan / Demam ringan" />

        <label for="tindakanInput">Tindakan Medis / Obat</label>
        <input type="text" id="tindakanInput" placeholder="Contoh: Pemeriksaan rutin / Parasetamol" />

        <label for="catatanInput">Catatan untuk Orang Tua</label>
        <textarea id="catatanInput" placeholder="Contoh: Kondisi stabil, istirahat cukup di poliklinik."></textarea>

        <button type="submit">Simpan Update Harian</button>
        <div id="healthMsg" class="msg"></div>
      </form>
    </section>

    <section class="card">
      <h2>2. Tambah Data Siswa Baru</h2>
      <form id="studentForm">
        <div class="row-2">
          <div>
            <label for="nisInput">NIM / NIS / NRP</label>
            <input type="text" id="nisInput" placeholder="Contoh: 2026003" required />
          </div>
          <div>
            <label for="dobInput">Tanggal Lahir (Opsional)</label>
            <input type="date" id="dobInput" />
          </div>
        </div>

        <label for="namaInput">Nama Lengkap Siswa</label>
        <input type="text" id="namaInput" placeholder="Contoh: Rizky Pratama" required />

        <div class="row-2">
          <div>
            <label for="barakInput">Barak / Kamar</label>
            <input type="text" id="barakInput" placeholder="Contoh: Barak A - Kamar 05" />
          </div>
          <div>
            <label for="ortuInput">Nama Orang Tua / Wali</label>
            <input type="text" id="ortuInput" placeholder="Contoh: Bapak Agus" />
          </div>
        </div>

        <button type="submit">Tambah Siswa</button>
        <div id="studentMsg" class="msg"></div>
      </form>
    </section>

    <section class="card full">
      <h2>3. Daftar Siswa & Status Kesehatan Terakhir</h2>
      <div style="overflow-x:auto;">
        <table>
          <thead>
            <tr>
              <th>NIS/NRP</th>
              <th>Nama Siswa</th>
              <th>Tgl Lahir</th>
              <th>Barak / Kamar</th>
              <th>Update Terakhir</th>
              <th>Status</th>
              <th>Detail Denkes</th>
              <th>Aksi</th>
            </tr>
          </thead>
          <tbody id="studentsTableBody"></tbody>
        </table>
      </div>
    </section>

    <section class="card full">
      <h2>4. Export Laporan Kesehatan Harian (Excel / CSV)</h2>
      <div class="export-toolbar">
        <div>
          <label for="exportStartDate">Dari Tanggal</label>
          <input type="date" id="exportStartDate" />
        </div>
        <div>
          <label for="exportEndDate">Sampai Tanggal</label>
          <input type="date" id="exportEndDate" />
        </div>
        <div class="export-actions">
          <button type="button" id="filterUpdatesBtn" class="secondary">Tampilkan Data</button>
          <button type="button" id="exportCsvBtn">Export CSV (Excel)</button>
          <button type="button" id="exportAllCsvBtn" class="secondary">Export Semua</button>
        </div>
      </div>
      <div id="exportInfo" class="hint">Menampilkan data sesuai tanggal yang dipilih.</div>
      <div style="overflow-x:auto;">
        <table>
          <thead>
            <tr>
              <th>Tanggal</th>
              <th>NIM/NIS</th>
              <th>Nama Siswa</th>
              <th>Status</th>
              <th>Suhu</th>
              <th>Keluhan</th>
              <th>Tindakan & Catatan Denkes</th>
              <th>Petugas</th>
              <th>Aksi</th>
            </tr>
          </thead>
          <tbody id="exportUpdatesBody"></tbody>
        </table>
      </div>
    </section>

    <section class="card full">
      <h2>5. Simulator Chat WhatsApp Orang Tua</h2>
      <div class="hint">
        Coba cek siswa (<strong>Kondisi Ahmad Fauzan gimana?</strong>, <strong>Suhu Budi berapa?</strong>, <strong>2026001</strong>) atau tanya kesehatan umum (<strong>Cara meredakan demam ringan?</strong>). Bot menolak topik di luar kesehatan. Ketik <strong>/status</strong> atau <strong>/keluar</strong>.
      </div>
      <div id="chatBox" class="chat-box">
        <div class="bubble bot">Halo, selamat datang di Layanan Informasi Kesehatan Denkes. 🙏

Kami adalah layanan resmi yang siap membantu Bapak/Ibu memantau kondisi kesehatan harian putra/putri di asrama serta melayani pertanyaan seputar dunia kesehatan.

Agar kami dapat melayani dengan lebih nyaman, silakan sebutkan nama Bapak/Ibu terlebih dahulu ya. 😊</div>
      </div>
      <form id="chatForm" class="chat-controls">
        <input type="text" id="chatInput" placeholder="Ketik pesan sebagai orang tua..." required />
        <button type="submit">Kirim</button>
        <button type="button" id="resetChatBtn" class="secondary">/keluar</button>
      </form>
    </section>
  </main>

  <script>
    const studentSelect = document.getElementById("studentSelect");
    const studentsTableBody = document.getElementById("studentsTableBody");
    const updateDate = document.getElementById("updateDate");
    updateDate.value = new Date().toISOString().slice(0, 10);

    function statusBadgeClass(status) {
      const s = (status || "").toLowerCase();
      if (s.includes("sehat") || s.includes("pulih")) return "ok";
      if (s.includes("inap")) return "alert";
      return "warn";
    }

    function escapeHtml(str) {
      return String(str || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    async function loadStudents() {
      const resp = await fetch("/api/students");
      const data = await resp.json();
      const students = data.students || [];

      const previousSelection = studentSelect.value;
      studentSelect.innerHTML = "";
      studentsTableBody.innerHTML = "";

      students.forEach((s) => {
        const opt = document.createElement("option");
        opt.value = s.id;
        opt.textContent = `${s.nis_nrp} - ${s.nama}`;
        studentSelect.appendChild(opt);

        const latest = s.latest_update;
        const badgeClass = latest ? statusBadgeClass(latest.status_kesehatan) : "warn";
        const statusText = latest ? latest.status_kesehatan : "Belum ada update";
        const dateText = latest ? latest.tanggal : "-";
        const detailText = latest
          ? [
              latest.suhu_tubuh ? `Suhu: ${latest.suhu_tubuh}` : "",
              latest.keluhan ? `Keluhan: ${latest.keluhan}` : "",
              latest.tindakan_medis ? `Tindakan: ${latest.tindakan_medis}` : "",
              latest.catatan_denkes ? `Catatan: ${latest.catatan_denkes}` : "",
              latest.petugas ? `Petugas: ${latest.petugas}` : "",
            ]
              .filter(Boolean)
              .join(" | ")
          : "Belum ada pemeriksaan harian.";

        const tr = document.createElement("tr");
        tr.innerHTML = `
          <td><strong>${escapeHtml(s.nis_nrp)}</strong></td>
          <td>${escapeHtml(s.nama)}</td>
          <td>${escapeHtml(s.tanggal_lahir)}</td>
          <td>${escapeHtml(s.barak_kamar || "-")}</td>
          <td>${escapeHtml(dateText)}</td>
          <td><span class="badge ${badgeClass}">${escapeHtml(statusText)}</span></td>
          <td>${escapeHtml(detailText)}</td>
          <td><button type="button" class="btn-danger" data-delete-student-id="${s.id}" data-delete-student-name="${escapeHtml(s.nama)}">Hapus</button></td>
        `;
        studentsTableBody.appendChild(tr);
      });

      if (previousSelection) {
        studentSelect.value = previousSelection;
      }
    }

    document.getElementById("healthForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const msgEl = document.getElementById("healthMsg");
      msgEl.textContent = "Menyimpan...";
      const payload = {
        student_id: Number(studentSelect.value),
        tanggal: updateDate.value,
        status_kesehatan: document.getElementById("statusSelect").value,
        suhu_tubuh: document.getElementById("suhuInput").value,
        keluhan: document.getElementById("keluhanInput").value,
        tindakan_medis: document.getElementById("tindakanInput").value,
        catatan_denkes: document.getElementById("catatanInput").value,
        petugas: document.getElementById("petugasInput").value,
      };

      const resp = await fetch("/api/health-updates", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const result = await resp.json();
      if (resp.ok) {
        msgEl.style.color = "#166534";
        msgEl.textContent = "Update kesehatan berhasil disimpan.";
        document.getElementById("keluhanInput").value = "";
        document.getElementById("tindakanInput").value = "";
        document.getElementById("catatanInput").value = "";
        await loadStudents();
        await loadFilteredUpdates();
      } else {
        msgEl.style.color = "#991b1b";
        msgEl.textContent = result.detail || "Gagal menyimpan update.";
      }
    });

    document.getElementById("studentForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const msgEl = document.getElementById("studentMsg");
      msgEl.textContent = "Menambahkan siswa...";
      const payload = {
        nis_nrp: document.getElementById("nisInput").value,
        nama: document.getElementById("namaInput").value,
        tanggal_lahir: document.getElementById("dobInput").value,
        barak_kamar: document.getElementById("barakInput").value,
        nama_orang_tua: document.getElementById("ortuInput").value,
      };

      const resp = await fetch("/api/students", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const result = await resp.json();
      if (resp.ok) {
        msgEl.style.color = "#166534";
        msgEl.textContent = `Siswa ${result.nama} berhasil ditambahkan.`;
        e.target.reset();
        await loadStudents();
      } else {
        msgEl.style.color = "#991b1b";
        msgEl.textContent = result.detail || "Gagal menambahkan siswa.";
      }
    });

    const chatBox = document.getElementById("chatBox");
    const chatInput = document.getElementById("chatInput");

    function appendBubble(text, role) {
      const div = document.createElement("div");
      div.className = `bubble ${role}`;
      div.textContent = text;
      chatBox.appendChild(div);
      chatBox.scrollTop = chatBox.scrollHeight;
    }

    async function sendChatMessage(message) {
      appendBubble(message, "user");
      const resp = await fetch("/test-chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sender: "portal-simulator", message }),
      });
      const data = await resp.json();
      appendBubble(data.reply || data.detail || "Terjadi kesalahan.", "bot");
    }

    document.getElementById("chatForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const text = chatInput.value.trim();
      if (!text) return;
      chatInput.value = "";
      await sendChatMessage(text);
    });

    document.getElementById("resetChatBtn").addEventListener("click", async () => {
      await sendChatMessage("/keluar");
    });

    const waQrBox = document.getElementById("waQrBox");
    const waQrImg = document.getElementById("waQrImg");
    const waStatusBadge = document.getElementById("waStatusBadge");
    const waStatusDesc = document.getElementById("waStatusDesc");

    async function refreshWaStatus() {
      try {
        const resp = await fetch("/api/wa-status");
        const data = await resp.json();
        const status = data.status || "idle";

        if (status === "qr" && data.qr_data_uri) {
          waStatusBadge.className = "badge warn";
          waStatusBadge.textContent = "Menunggu Scan QR Code";
          waStatusDesc.innerHTML =
            "Buka <strong>WhatsApp di HP</strong> &rarr; <strong>Perangkat Tertaut</strong> &rarr; <strong>Tautkan Perangkat</strong>, lalu scan QR Code di samping. Halaman ini refresh otomatis.";
          waQrImg.src = data.qr_data_uri;
          waQrBox.style.display = "flex";
        } else if (status === "connected") {
          waStatusBadge.className = "badge ok";
          waStatusBadge.textContent = "Terhubung ke WhatsApp — Bot Aktif!";
          waStatusDesc.textContent =
            "Bot Denkes siap membalas pesan WhatsApp orang tua siswa secara otomatis.";
          waQrBox.style.display = "none";
          waQrImg.removeAttribute("src");
        } else if (status === "connecting") {
          waStatusBadge.className = "badge warn";
          waStatusBadge.textContent = "Menghubungkan ke WhatsApp...";
          waStatusDesc.textContent =
            "Menghubungkan ke WhatsApp, menunggu QR Code atau pemulihan sesi tersimpan.";
          waQrBox.style.display = "none";
        } else {
          waStatusBadge.className = "badge warn";
          waStatusBadge.textContent =
            status === "disconnected" ? "Koneksi Terputus" : "Bot WhatsApp Belum Berjalan";
          waStatusDesc.innerHTML =
            "Jalankan <code>.\\.venv\\Scripts\\python.exe run_all.py</code> di terminal agar QR Code tampil di sini.";
          waQrBox.style.display = "none";
        }
      } catch (err) {
        waStatusBadge.className = "badge alert";
        waStatusBadge.textContent = "Gagal Memuat Status";
      }
    }

    const exportStartDate = document.getElementById("exportStartDate");
    const exportEndDate = document.getElementById("exportEndDate");
    const exportUpdatesBody = document.getElementById("exportUpdatesBody");
    const exportInfo = document.getElementById("exportInfo");
    const todayIso = new Date().toISOString().slice(0, 10);
    exportStartDate.value = todayIso;
    exportEndDate.value = todayIso;

    function buildDateQuery() {
      const params = new URLSearchParams();
      if (exportStartDate.value) params.set("start_date", exportStartDate.value);
      if (exportEndDate.value) params.set("end_date", exportEndDate.value);
      return params.toString();
    }

    async function loadFilteredUpdates() {
      const qs = buildDateQuery();
      const url = qs ? `/api/health-updates?${qs}` : "/api/health-updates";
      const resp = await fetch(url);
      const data = await resp.json();
      exportUpdatesBody.innerHTML = "";

      if (!resp.ok) {
        exportInfo.textContent = data.detail || "Gagal memuat laporan harian.";
        return;
      }

      const updates = data.updates || [];
      exportInfo.textContent = `Ditemukan ${updates.length} catatan pemeriksaan pada rentang tanggal terpilih.`;
      if (updates.length === 0) {
        exportUpdatesBody.innerHTML =
          '<tr><td colspan="9" style="color:#5a6b7a;">Tidak ada data pemeriksaan pada tanggal ini.</td></tr>';
        return;
      }

      updates.forEach((u) => {
        const tr = document.createElement("tr");
        const noteText = [u.tindakan_medis, u.catatan_denkes].filter(Boolean).join(" — ") || "-";
        tr.innerHTML = `
          <td>${escapeHtml(u.tanggal)}</td>
          <td><strong>${escapeHtml(u.nis_nrp)}</strong></td>
          <td>${escapeHtml(u.nama)}</td>
          <td><span class="badge ${statusBadgeClass(u.status_kesehatan)}">${escapeHtml(u.status_kesehatan)}</span></td>
          <td>${escapeHtml(u.suhu_tubuh || "-")}</td>
          <td>${escapeHtml(u.keluhan || "-")}</td>
          <td>${escapeHtml(noteText)}</td>
          <td>${escapeHtml(u.petugas || "-")}</td>
          <td><button type="button" class="btn-danger" data-delete-update-id="${u.id}" data-delete-update-label="${escapeHtml(u.nama)} (${escapeHtml(u.tanggal)})">Hapus</button></td>
        `;
        exportUpdatesBody.appendChild(tr);
      });
    }

    async function deleteRecord(url, confirmMessage, btn) {
      if (!confirm(confirmMessage)) return;
      btn.disabled = true;
      try {
        const resp = await fetch(url, { method: "DELETE" });
        const result = await resp.json();
        if (!resp.ok) {
          alert(result.detail || "Gagal menghapus data.");
          return;
        }
        await Promise.all([loadStudents(), loadFilteredUpdates()]);
      } catch (err) {
        alert("Terjadi kesalahan jaringan saat menghapus data.");
      } finally {
        btn.disabled = false;
      }
    }

    studentsTableBody.addEventListener("click", async (e) => {
      const btn = e.target.closest("button[data-delete-student-id]");
      if (!btn) return;
      const studentId = btn.getAttribute("data-delete-student-id");
      const studentName = btn.getAttribute("data-delete-student-name") || "siswa ini";
      await deleteRecord(
        `/api/students/${studentId}`,
        `Hapus data siswa "${studentName}" beserta seluruh riwayat kesehatannya secara permanen?`,
        btn
      );
    });

    exportUpdatesBody.addEventListener("click", async (e) => {
      const btn = e.target.closest("button[data-delete-update-id]");
      if (!btn) return;
      const updateId = btn.getAttribute("data-delete-update-id");
      const label = btn.getAttribute("data-delete-update-label") || "catatan ini";
      await deleteRecord(
        `/api/health-updates/${updateId}`,
        `Hapus catatan pemeriksaan "${label}" secara permanen?`,
        btn
      );
    });

    document.getElementById("filterUpdatesBtn").addEventListener("click", loadFilteredUpdates);
    document.getElementById("exportCsvBtn").addEventListener("click", () => {
      const qs = buildDateQuery();
      window.location.href = qs
        ? `/api/health-updates/export?${qs}`
        : "/api/health-updates/export";
    });
    document.getElementById("exportAllCsvBtn").addEventListener("click", () => {
      window.location.href = "/api/health-updates/export";
    });

    loadStudents();
    loadFilteredUpdates();
    refreshWaStatus();
    setInterval(refreshWaStatus, 3000);
  </script>
</body>
</html>
"""
