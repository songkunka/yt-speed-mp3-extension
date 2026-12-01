const NATIVE_HOST = "com.ytspeedmp3.host";
const HTTP_FALLBACK_URL = "http://127.0.0.1:8765";
const POLL_INTERVAL_MS = 700;

let activePort = null;
let pollTimer = null;

async function setJobState(job) {
  await chrome.storage.local.set({ activeJob: job });
  chrome.runtime.sendMessage({ type: "JOB_UPDATE", job }).catch(() => {});
  updateBadge(job);
}

function updateBadge(job) {
  if (!job || job.status === "idle") {
    chrome.action.setBadgeText({ text: "" });
    return;
  }
  if (job.status === "downloading" || job.status === "converting" || job.status === "queued") {
    const pct = Math.round(job.progress || 0);
    chrome.action.setBadgeBackgroundColor({ color: "#e11d48" });
    chrome.action.setBadgeText({ text: pct > 0 ? `${pct}%` : "..." });
  } else if (job.status === "done") {
    chrome.action.setBadgeBackgroundColor({ color: "#16a34a" });
    chrome.action.setBadgeText({ text: "OK" });
    setTimeout(() => {
      chrome.action.setBadgeText({ text: "" });
    }, 5000);
  } else if (job.status === "error") {
    chrome.action.setBadgeBackgroundColor({ color: "#dc2626" });
    chrome.action.setBadgeText({ text: "ERR" });
  }
}

function stopHttpPolling() {
  if (pollTimer !== null) {
    clearTimeout(pollTimer);
    pollTimer = null;
  }
}

function closeNativePort() {
  if (activePort) {
    try {
      activePort.disconnect();
    } catch {
      // ignore
    }
    activePort = null;
  }
}

function sendNativePing() {
  return new Promise((resolve) => {
    chrome.runtime.sendNativeMessage(NATIVE_HOST, { cmd: "ping" }, (resp) => {
      if (chrome.runtime.lastError || !resp) {
        resolve({
          ok: false,
          error: chrome.runtime.lastError?.message || "Native host not registered",
        });
        return;
      }
      resolve({
        ok: Boolean(resp.ok && resp.yt_dlp && resp.ffmpeg),
        mode: "native",
        yt_dlp: Boolean(resp.yt_dlp),
        ffmpeg: Boolean(resp.ffmpeg),
      });
    });
  });
}

async function checkHealth() {
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 500);
    const res = await fetch(`${HTTP_FALLBACK_URL}/health`, { signal: controller.signal });
    clearTimeout(timer);
    if (res.ok) {
      const data = await res.json();
      if (data.ok && data.yt_dlp && data.ffmpeg) {
        return { ok: true, mode: "http", yt_dlp: true, ffmpeg: true };
      }
    }
  } catch {
    // ignore HTTP check failure and fall back to Native Messaging
  }

  const native = await sendNativePing();
  if (native.ok) {
    return native;
  }

  return { ok: false, mode: "none", error: native.error };
}

function downloadAndFinalizeNative(port, msg) {
  return new Promise((resolve) => {
    chrome.downloads.download(
      {
        url: msg.download_url,
        filename: msg.filename || "youtube-audio.mp3",
        saveAs: false,
      },
      (downloadId) => {
        if (chrome.runtime.lastError || downloadId === undefined) {
          resolve({
            ok: false,
            error: chrome.runtime.lastError?.message || "Failed to start Chrome download",
          });
          return;
        }

        const onChanged = (delta) => {
          if (delta.id !== downloadId || !delta.state) return;
          if (delta.state.current === "complete") {
            chrome.downloads.onChanged.removeListener(onChanged);
            try {
              port.postMessage({ cmd: "done" });
            } catch {
              // ignore
            }
            resolve({ ok: true });
          } else if (delta.state.current === "interrupted") {
            chrome.downloads.onChanged.removeListener(onChanged);
            try {
              port.postMessage({ cmd: "done" });
            } catch {
              // ignore
            }
            resolve({ ok: false, error: "Download interrupted" });
          }
        };

        chrome.downloads.onChanged.addListener(onChanged);
      }
    );
  });
}

async function startNativeConversion(payload) {
  stopHttpPolling();
  closeNativePort();

  let finished = false;
  const currentJob = {
    status: "queued",
    progress: 2,
    message: "Starting converter...",
    title: payload.title || "",
    filename: "",
    error: "",
  };
  await setJobState(currentJob);

  const port = chrome.runtime.connectNative(NATIVE_HOST);
  activePort = port;

  port.onMessage.addListener(async (msg) => {
    if (msg.type === "progress") {
      Object.assign(currentJob, {
        status: msg.status || "downloading",
        progress: msg.progress ?? currentJob.progress,
        message: msg.message || currentJob.message,
        title: msg.title || currentJob.title,
      });
      await setJobState({ ...currentJob });
      return;
    }

    if (msg.type === "ready") {
      Object.assign(currentJob, {
        status: "converting",
        progress: 99,
        message: msg.message || "Saving MP3...",
        title: msg.title || currentJob.title,
        filename: msg.filename || "",
      });
      await setJobState({ ...currentJob });

      const dlResult = await downloadAndFinalizeNative(port, msg);
      finished = true;
      closeNativePort();

      if (dlResult.ok) {
        await setJobState({
          ...currentJob,
          status: "done",
          progress: 100,
          message: `Downloaded: ${currentJob.filename}`,
        });
      } else {
        await setJobState({
          ...currentJob,
          status: "error",
          progress: 0,
          message: dlResult.error,
          error: dlResult.error,
        });
      }
      return;
    }

    if (msg.type === "error") {
      finished = true;
      closeNativePort();
      await setJobState({
        ...currentJob,
        status: "error",
        progress: 0,
        message: msg.error || "Conversion failed",
        error: msg.error || "Conversion failed",
      });
    }
  });

  port.onDisconnect.addListener(async () => {
    if (activePort === port) {
      activePort = null;
    }
    if (!finished) {
      const errMsg =
        chrome.runtime.lastError?.message ||
        "Native host disconnected. Run server/install_native_host.bat first.";
      await setJobState({
        ...currentJob,
        status: "error",
        progress: 0,
        message: errMsg,
        error: errMsg,
      });
    }
  });

  port.postMessage({
    cmd: "convert",
    url: payload.url,
    title: payload.title || "",
    speed: payload.speed,
    bitrate: payload.bitrate,
    preserve_pitch: payload.preservePitch,
  });

  return { ok: true, mode: "native" };
}

async function pollHttpJob(jobId) {
  stopHttpPolling();
  try {
    const res = await fetch(`${HTTP_FALLBACK_URL}/status/${encodeURIComponent(jobId)}`);
    if (!res.ok) throw new Error(`Server returned HTTP ${res.status}`);
    const data = await res.json();

    if (data.status === "done") {
      await chrome.downloads.download({
        url: `${HTTP_FALLBACK_URL}/download/${encodeURIComponent(jobId)}`,
        filename: data.filename || "youtube-audio.mp3",
        saveAs: false,
      });
      await setJobState({
        ...data,
        message: `Downloaded: ${data.filename}`,
      });
      return;
    }

    await setJobState(data);
    if (data.status === "error") return;
    pollTimer = setTimeout(() => pollHttpJob(jobId), POLL_INTERVAL_MS);
  } catch (err) {
    await setJobState({
      job_id: jobId,
      status: "error",
      progress: 0,
      message: "Lost connection to local converter server.",
      error: err instanceof Error ? err.message : String(err),
    });
  }
}

async function startHttpFallbackConversion(payload) {
  const initialJob = {
    status: "queued",
    progress: 2,
    message: "Sending request to local server...",
    title: payload.title || "",
    filename: "",
    error: "",
  };
  await setJobState(initialJob);

  const res = await fetch(`${HTTP_FALLBACK_URL}/convert`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      url: payload.url,
      title: payload.title || "",
      speed: payload.speed,
      bitrate: payload.bitrate,
      preserve_pitch: payload.preservePitch,
    }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.job_id) {
    const errMsg = data.error || `Server error (HTTP ${res.status})`;
    await setJobState({ ...initialJob, status: "error", progress: 0, message: errMsg, error: errMsg });
    return { ok: false, error: errMsg };
  }
  pollHttpJob(data.job_id);
  return { ok: true, mode: "http", jobId: data.job_id };
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg?.type === "CHECK_HEALTH") {
    checkHealth().then(sendResponse);
    return true;
  }

  if (msg?.type === "START_JOB") {
    checkHealth()
      .then((health) => {
        if (health.mode === "http") {
          return startHttpFallbackConversion(msg.payload);
        }
        return startNativeConversion(msg.payload);
      })
      .then(sendResponse)
      .catch(async (err) => {
        const errMsg = err instanceof Error ? err.message : String(err);
        await setJobState({
          status: "error",
          progress: 0,
          message: errMsg,
          error: errMsg,
        });
        sendResponse({ ok: false, error: errMsg });
      });
    return true;
  }

  if (msg?.type === "GET_STATE") {
    chrome.storage.local.get("activeJob").then(({ activeJob }) => {
      sendResponse({ job: activeJob || null });
    });
    return true;
  }

  if (msg?.type === "CLEAR_JOB") {
    stopHttpPolling();
    closeNativePort();
    setJobState(null).then(() => sendResponse({ ok: true }));
    return true;
  }

  return false;
});
