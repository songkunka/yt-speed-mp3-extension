const els = {
  settingsBtn: document.getElementById("settingsBtn"),
  settingsPanel: document.getElementById("settingsPanel"),
  apiUrlInput: document.getElementById("apiUrlInput"),
  preservePitch: document.getElementById("preservePitch"),
  bitrateSelect: document.getElementById("bitrateSelect"),
  urlInput: document.getElementById("urlInput"),
  pasteBtn: document.getElementById("pasteBtn"),
  previewRow: document.getElementById("previewRow"),
  thumbImg: document.getElementById("thumbImg"),
  previewText: document.getElementById("previewText"),
  speedValue: document.getElementById("speedValue"),
  speedGrid: document.getElementById("speedGrid"),
  speedSlider: document.getElementById("speedSlider"),
  speedInput: document.getElementById("speedInput"),
  convertBtn: document.getElementById("convertBtn"),
  statusBox: document.getElementById("statusBox"),
  statusText: document.getElementById("statusText"),
  statusPct: document.getElementById("statusPct"),
  trackFill: document.getElementById("trackFill"),
  manualDownload: document.getElementById("manualDownload"),
};

let currentSpeed = 3;
let pollTimer = null;

function getApiBase() {
  const saved = (localStorage.getItem("ytmp3_api_url") || "").trim();
  const fromConfig = (window.YT_MP3_CONFIG?.apiBaseUrl || "").trim();
  const chosen = saved || fromConfig;
  if (chosen) return chosen.replace(/\/+$/, "");

  // When served directly by server.py, same origin works automatically
  if (location.protocol.startsWith("http") && !location.hostname.endsWith("netlify.app")) {
    return location.origin;
  }
  return "";
}

function extractVideoId(rawUrl) {
  try {
    const parsed = new URL(rawUrl);
    const host = parsed.hostname.toLowerCase();
    if (host === "youtu.be") {
      return parsed.pathname.slice(1).split("/")[0] || null;
    }
    if (
      host === "youtube.com" ||
      host === "www.youtube.com" ||
      host === "m.youtube.com" ||
      host === "music.youtube.com"
    ) {
      if (parsed.pathname === "/watch") return parsed.searchParams.get("v");
      const match = parsed.pathname.match(/^\/(shorts|live|embed)\/([^/?]+)/);
      if (match) return match[2];
    }
  } catch {
    return null;
  }
  return null;
}

function updatePreview(url) {
  const vid = extractVideoId(url);
  if (!vid) {
    els.previewRow.classList.add("hidden");
    return;
  }
  els.thumbImg.src = `https://i.ytimg.com/vi/${vid}/hqdefault.jpg`;
  els.previewText.textContent = `YouTube (${vid})`;
  els.previewRow.classList.remove("hidden");
}

function setSpeed(val) {
  const num = Math.min(Math.max(parseFloat(val) || 1, 0.25), 8.0);
  currentSpeed = Math.round(num * 100) / 100;
  const tag = `x${Number(currentSpeed.toFixed(2))}`;

  els.speedValue.textContent = tag;
  els.convertBtn.textContent = `Convert & Download (${tag})`;
  els.speedInput.value = String(currentSpeed);
  els.speedSlider.value = String(Math.min(Math.max(currentSpeed, 0.5), 6));

  document.querySelectorAll(".speed-btn").forEach((btn) => {
    btn.classList.toggle("active", Math.abs(parseFloat(btn.dataset.speed) - currentSpeed) < 0.001);
  });
  localStorage.setItem("ytmp3_speed", String(currentSpeed));
}

function showStatus(mode, text, pct) {
  els.statusBox.classList.remove("hidden", "error", "done");
  if (mode === "error" || mode === "done") {
    els.statusBox.classList.add(mode);
  }
  els.statusText.textContent = text;
  els.statusPct.textContent = `${Math.round(pct)}%`;
  els.trackFill.style.width = `${Math.round(pct)}%`;
}

function triggerFileDownload(url, filename) {
  els.manualDownload.href = url;
  els.manualDownload.setAttribute("download", filename || "audio.mp3");
  els.manualDownload.classList.remove("hidden");

  const link = document.createElement("a");
  link.href = url;
  link.download = filename || "audio.mp3";
  link.rel = "noopener";
  document.body.appendChild(link);
  link.click();
  link.remove();
}

async function pollJob(apiBase, jobId) {
  clearTimeout(pollTimer);
  try {
    const res = await fetch(`${apiBase}/status/${encodeURIComponent(jobId)}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();

    if (data.title) {
      els.previewText.textContent = data.title;
    }

    if (data.status === "done") {
      showStatus("done", data.filename || "Done!", 100);
      els.convertBtn.disabled = false;
      triggerFileDownload(`${apiBase}/download/${encodeURIComponent(jobId)}`, data.filename);
      return;
    }

    if (data.status === "error") {
      showStatus("error", data.error || data.message || "Conversion failed", 0);
      els.convertBtn.disabled = false;
      return;
    }

    showStatus("working", data.message || "Working...", data.progress || 10);
    pollTimer = setTimeout(() => pollJob(apiBase, jobId), 700);
  } catch (err) {
    showStatus("error", err instanceof Error ? err.message : "Lost connection", 0);
    els.convertBtn.disabled = false;
  }
}

async function startConvert() {
  const url = els.urlInput.value.trim();
  if (!extractVideoId(url)) {
    showStatus("error", "กรุณาวางลิงก์ YouTube ที่ถูกต้อง", 0);
    return;
  }

  const apiBase = getApiBase();
  if (!apiBase) {
    els.settingsPanel.classList.remove("hidden");
    showStatus("error", "กรุณาตั้งค่า Backend URL ในไอคอนเฟืองก่อนใช้งาน", 0);
    return;
  }

  els.manualDownload.classList.add("hidden");
  els.convertBtn.disabled = true;
  showStatus("working", "กำลังส่งคำสั่ง...", 3);

  try {
    const res = await fetch(`${apiBase}/convert`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url,
        speed: currentSpeed,
        bitrate: els.bitrateSelect.value,
        preserve_pitch: els.preservePitch.checked,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.job_id) {
      throw new Error(data.error || `Server error (HTTP ${res.status})`);
    }
    pollJob(apiBase, data.job_id);
  } catch (err) {
    showStatus("error", err instanceof Error ? err.message : "เชื่อมต่อ Server ไม่ได้", 0);
    els.convertBtn.disabled = false;
  }
}

els.settingsBtn.addEventListener("click", () => {
  els.settingsPanel.classList.toggle("hidden");
});

els.apiUrlInput.addEventListener("change", () => {
  localStorage.setItem("ytmp3_api_url", els.apiUrlInput.value.trim());
});

els.preservePitch.addEventListener("change", () => {
  localStorage.setItem("ytmp3_pitch", String(els.preservePitch.checked));
});

els.bitrateSelect.addEventListener("change", () => {
  localStorage.setItem("ytmp3_bitrate", els.bitrateSelect.value);
});

els.urlInput.addEventListener("input", () => {
  updatePreview(els.urlInput.value.trim());
});

els.pasteBtn.addEventListener("click", async () => {
  try {
    const text = await navigator.clipboard.readText();
    if (text) {
      els.urlInput.value = text.trim();
      updatePreview(els.urlInput.value);
    }
  } catch {
    els.urlInput.focus();
  }
});

els.speedGrid.addEventListener("click", (e) => {
  const btn = e.target.closest(".speed-btn");
  if (btn) setSpeed(btn.dataset.speed);
});

els.speedSlider.addEventListener("input", (e) => setSpeed(e.target.value));
els.speedInput.addEventListener("change", (e) => setSpeed(e.target.value));
els.convertBtn.addEventListener("click", startConvert);

(function init() {
  els.apiUrlInput.value = localStorage.getItem("ytmp3_api_url") || window.YT_MP3_CONFIG?.apiBaseUrl || "";
  const savedPitch = localStorage.getItem("ytmp3_pitch");
  if (savedPitch !== null) els.preservePitch.checked = savedPitch === "true";
  const savedBitrate = localStorage.getItem("ytmp3_bitrate");
  if (savedBitrate) els.bitrateSelect.value = savedBitrate;
  setSpeed(localStorage.getItem("ytmp3_speed") || 3);
})();
