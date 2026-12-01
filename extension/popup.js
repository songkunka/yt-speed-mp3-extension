const els = {
  serverStatus: document.getElementById("serverStatus"),
  serverStatusText: document.getElementById("serverStatusText"),
  offlineBanner: document.getElementById("offlineBanner"),
  videoThumb: document.getElementById("videoThumb"),
  thumbPlaceholder: document.getElementById("thumbPlaceholder"),
  videoTitle: document.getElementById("videoTitle"),
  urlInput: document.getElementById("urlInput"),
  speedBadge: document.getElementById("speedBadge"),
  presetGrid: document.getElementById("presetGrid"),
  speedSlider: document.getElementById("speedSlider"),
  speedInput: document.getElementById("speedInput"),
  preservePitch: document.getElementById("preservePitch"),
  bitrateSelect: document.getElementById("bitrateSelect"),
  convertBtn: document.getElementById("convertBtn"),
  progressBox: document.getElementById("progressBox"),
  progressMsg: document.getElementById("progressMsg"),
  progressPct: document.getElementById("progressPct"),
  progressFill: document.getElementById("progressFill"),
};

let currentSpeed = 1;
let serverOnline = false;

function formatSpeedTag(speed) {
  const rounded = Math.round(speed * 100) / 100;
  return `x${Number(rounded.toFixed(2))}`;
}

function extractYouTubeVideoId(rawUrl) {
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
      if (parsed.pathname === "/watch") {
        return parsed.searchParams.get("v");
      }
      const shortsMatch = parsed.pathname.match(/^\/(shorts|live|embed)\/([^/?]+)/);
      if (shortsMatch) {
        return shortsMatch[2];
      }
    }
  } catch {
    return null;
  }
  return null;
}

function updateVideoPreview(url, titleHint = "") {
  const videoId = extractYouTubeVideoId(url);
  if (videoId) {
    els.videoThumb.src = `https://i.ytimg.com/vi/${videoId}/hqdefault.jpg`;
    els.videoThumb.classList.remove("hidden");
    els.thumbPlaceholder.classList.add("hidden");
    if (titleHint) {
      els.videoTitle.textContent = titleHint.replace(/\s*-\s*YouTube$/i, "");
    } else {
      els.videoTitle.textContent = `YouTube Video (${videoId})`;
    }
  } else {
    els.videoThumb.classList.add("hidden");
    els.thumbPlaceholder.classList.remove("hidden");
    els.videoTitle.textContent = "Open a YouTube video or paste URL";
  }
}

function setSpeed(value, persist = true) {
  const num = Math.min(Math.max(parseFloat(value) || 1, 0.25), 8.0);
  currentSpeed = Math.round(num * 100) / 100;

  const tag = formatSpeedTag(currentSpeed);
  els.speedBadge.textContent = tag;
  els.convertBtn.textContent = `Convert and Download (${tag})`;
  els.speedInput.value = String(currentSpeed);
  els.speedSlider.value = String(Math.min(Math.max(currentSpeed, 0.5), 6));

  document.querySelectorAll(".preset-btn").forEach((btn) => {
    const btnSpeed = parseFloat(btn.dataset.speed);
    btn.classList.toggle("active", Math.abs(btnSpeed - currentSpeed) < 0.001);
  });

  if (persist) {
    chrome.storage.local.set({ savedSpeed: currentSpeed });
  }
}

async function checkServerHealth() {
  try {
    const data = await chrome.runtime.sendMessage({ type: "CHECK_HEALTH" });
    serverOnline = Boolean(data?.ok);
    if (serverOnline) {
      els.serverStatus.classList.remove("offline");
      els.serverStatus.classList.add("online");
      els.serverStatusText.textContent = data.mode === "native" ? "On-Demand Ready" : "Server Online";
      els.offlineBanner.classList.add("hidden");
    } else {
      throw new Error(data?.error || "Not ready");
    }
  } catch {
    serverOnline = false;
    els.serverStatus.classList.remove("online");
    els.serverStatus.classList.add("offline");
    els.serverStatusText.textContent = "Setup Needed";
    els.offlineBanner.classList.remove("hidden");
  }
}

function renderJobState(job) {
  if (!job) {
    els.progressBox.classList.add("hidden");
    els.convertBtn.disabled = false;
    return;
  }

  els.progressBox.classList.remove("hidden", "error", "done");
  const pct = Math.round(job.progress || 0);
  els.progressPct.textContent = `${pct}%`;
  els.progressFill.style.width = `${pct}%`;
  els.progressMsg.textContent = job.message || "Working...";

  if (job.title) {
    els.videoTitle.textContent = job.title;
  }

  if (job.status === "done") {
    els.progressBox.classList.add("done");
    els.convertBtn.disabled = false;
  } else if (job.status === "error") {
    els.progressBox.classList.add("error");
    els.convertBtn.disabled = false;
  } else {
    els.convertBtn.disabled = true;
  }
}

async function init() {
  const stored = await chrome.storage.local.get([
    "savedSpeed",
    "savedBitrate",
    "savedPreservePitch",
    "activeJob",
  ]);

  if (stored.savedBitrate) {
    els.bitrateSelect.value = stored.savedBitrate;
  }
  if (typeof stored.savedPreservePitch === "boolean") {
    els.preservePitch.checked = stored.savedPreservePitch;
  }
  setSpeed(stored.savedSpeed || 1, false);

  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (tab?.url && extractYouTubeVideoId(tab.url)) {
    els.urlInput.value = tab.url;
    updateVideoPreview(tab.url, tab.title || "");
  }

  if (stored.activeJob && stored.activeJob.status !== "done") {
    renderJobState(stored.activeJob);
  }

  await checkServerHealth();
}

els.presetGrid.addEventListener("click", (e) => {
  const btn = e.target.closest(".preset-btn");
  if (!btn) return;
  setSpeed(btn.dataset.speed);
});

els.speedSlider.addEventListener("input", (e) => {
  setSpeed(e.target.value);
});

els.speedInput.addEventListener("change", (e) => {
  setSpeed(e.target.value);
});

els.preservePitch.addEventListener("change", () => {
  chrome.storage.local.set({ savedPreservePitch: els.preservePitch.checked });
});

els.bitrateSelect.addEventListener("change", () => {
  chrome.storage.local.set({ savedBitrate: els.bitrateSelect.value });
});

els.urlInput.addEventListener("input", () => {
  updateVideoPreview(els.urlInput.value.trim());
});

els.serverStatus.addEventListener("click", () => {
  els.serverStatusText.textContent = "Checking...";
  checkServerHealth();
});

els.convertBtn.addEventListener("click", async () => {
  const url = els.urlInput.value.trim();
  if (!extractYouTubeVideoId(url)) {
    renderJobState({
      status: "error",
      progress: 0,
      message: "Please open a YouTube video or paste a valid YouTube URL.",
    });
    return;
  }

  await checkServerHealth();
  if (!serverOnline) {
    renderJobState({
      status: "error",
      progress: 0,
      message: "Server offline. Run server/install_autostart.bat once.",
    });
    return;
  }

  els.convertBtn.disabled = true;
  const rawTitle = els.videoTitle.textContent.trim();
  const titleHint =
    rawTitle &&
    rawTitle !== "Open a YouTube video or paste URL" &&
    !rawTitle.startsWith("YouTube Video (")
      ? rawTitle
      : "";

  chrome.runtime.sendMessage({
    type: "START_JOB",
    payload: {
      url,
      title: titleHint,
      speed: currentSpeed,
      bitrate: els.bitrateSelect.value,
      preservePitch: els.preservePitch.checked,
    },
  });
});

chrome.runtime.onMessage.addListener((msg) => {
  if (msg?.type === "JOB_UPDATE") {
    renderJobState(msg.job);
  }
});

init();
