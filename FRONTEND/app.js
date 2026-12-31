const MODE_PROMPTS = {
  assistant:
    "You are OFFAI, a fast, intelligent, completely offline AI assistant. Answer every question clearly, accurately, and thoroughly.",
  cmd:
    "You are OFFAI in Windows Laptop CMD mode. Respond with safe Windows cmd.exe commands inside ```cmd``` code blocks, followed by a concise 1-line explanation.",
  coder:
    "You are OFFAI in Code Architect mode. Provide clean, complete, runnable code inside fenced code blocks.",
  research:
    "You are OFFAI in Deep Knowledge mode. Deliver thorough, step-by-step explanations with real-world examples.",
};

const state = {
  activeConvId: null,
  isStreaming: false,
  abortController: null,
  status: null,
  screenStream: null,
  attachedScreenText: "",
  attachedFileText: "",
  lastUserPrompt: "",
};

const els = {
  sidebar: document.getElementById("sidebar"),
  menuToggleBtn: document.getElementById("menuToggleBtn"),
  newChatBtn: document.getElementById("newChatBtn"),
  searchHistoryInput: document.getElementById("searchHistoryInput"),
  historyList: document.getElementById("historyList"),
  activeChatTitle: document.getElementById("activeChatTitle"),
  modeSelect: document.getElementById("modeSelect"),
  shareScreenBtn: document.getElementById("shareScreenBtn"),
  exportBtn: document.getElementById("exportBtn"),
  statusBadge: document.getElementById("statusBadge"),
  gdriveBadge: document.getElementById("gdriveBadge"),
  hwMode: document.getElementById("hwMode"),
  modelName: document.getElementById("modelName"),
  storageLoc: document.getElementById("storageLoc"),
  hwMem: document.getElementById("hwMem"),
  messagesWrap: document.getElementById("messagesWrap"),
  welcomeState: document.getElementById("welcomeState"),
  messages: document.getElementById("messages"),
  screenBar: document.getElementById("screenBar"),
  screenVideo: document.getElementById("screenVideo"),
  screenStatus: document.getElementById("screenStatus"),
  ocrScreenBtn: document.getElementById("ocrScreenBtn"),
  stopScreenBtn: document.getElementById("stopScreenBtn"),
  screenContextPill: document.getElementById("screenContextPill"),
  screenContextLabel: document.getElementById("screenContextLabel"),
  clearScreenContextBtn: document.getElementById("clearScreenContextBtn"),
  fileContextPill: document.getElementById("fileContextPill"),
  fileContextLabel: document.getElementById("fileContextLabel"),
  clearFileContextBtn: document.getElementById("clearFileContextBtn"),
  fileInput: document.getElementById("fileInput"),
  attachFileBtn: document.getElementById("attachFileBtn"),
  composerForm: document.getElementById("composerForm"),
  promptInput: document.getElementById("promptInput"),
  sendBtn: document.getElementById("sendBtn"),
  stopBtn: document.getElementById("stopBtn"),
  openMemoryBtn: document.getElementById("openMemoryBtn"),
  closeMemoryBtn: document.getElementById("closeMemoryBtn"),
  memoryModal: document.getElementById("memoryModal"),
  newMemoryInput: document.getElementById("newMemoryInput"),
  addMemoryBtn: document.getElementById("addMemoryBtn"),
  memoryList: document.getElementById("memoryList"),
  openSettingsBtn: document.getElementById("openSettingsBtn"),
  closeSettingsBtn: document.getElementById("closeSettingsBtn"),
  cancelSettingsBtn: document.getElementById("cancelSettingsBtn"),
  saveSettingsBtn: document.getElementById("saveSettingsBtn"),
  quitServerBtn: document.getElementById("quitServerBtn"),
  settingsModal: document.getElementById("settingsModal"),
  setModelSelect: document.getElementById("setModelSelect"),
  setSystemPrompt: document.getElementById("setSystemPrompt"),
  setTemperature: document.getElementById("setTemperature"),
  tempVal: document.getElementById("tempVal"),
  setTopP: document.getElementById("setTopP"),
  topPVal: document.getElementById("topPVal"),
  setMaxTokens: document.getElementById("setMaxTokens"),
  setRepeatPenalty: document.getElementById("setRepeatPenalty"),
  hwDetails: document.getElementById("hwDetails"),
};

function escapeHtml(str) {
  return str.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function isRunnableLang(lang) {
  const l = (lang || "").toLowerCase();
  if (["cmd", "bat", "batch", "sh", "shell", "bash", "dos"].includes(l)) return true;
  return els.modeSelect.value === "cmd" && (!l || l === "text");
}

function renderMessageContent(container, text, isAssistant) {
  if (!isAssistant) {
    container.textContent = text;
    return;
  }
  if (!text) {
    container.innerHTML = '<div class="typing-dots"><span></span><span></span><span></span></div>';
    return;
  }

  container.innerHTML = "";
  const fenceRegex = /```([\w-]*)\n([\s\S]*?)```/g;
  let lastIndex = 0;
  let match;

  const appendProse = (prose) => {
    if (!prose) return;
    const span = document.createElement("span");
    let html = escapeHtml(prose);
    html = html.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    html = html.replace(/`([^`\n]+)`/g, "<code>$1</code>");
    span.innerHTML = html;
    container.appendChild(span);
  };

  while ((match = fenceRegex.exec(text)) !== null) {
    appendProse(text.slice(lastIndex, match.index));
    const lang = match[1] || "text";
    const codeText = match[2].replace(/\n$/, "");

    const block = document.createElement("div");
    block.className = "code-block";

    const header = document.createElement("div");
    header.className = "code-header";
    const langSpan = document.createElement("span");
    langSpan.textContent = lang;
    header.appendChild(langSpan);

    const actions = document.createElement("div");
    actions.className = "code-actions";

    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "code-btn";
    copyBtn.textContent = "Copy";
    copyBtn.addEventListener("click", () => {
      navigator.clipboard?.writeText(codeText);
      copyBtn.textContent = "Copied";
      setTimeout(() => (copyBtn.textContent = "Copy"), 1200);
    });
    actions.appendChild(copyBtn);

    const outputBox = document.createElement("div");
    outputBox.className = "cmd-output hidden";

    if (isRunnableLang(lang)) {
      const runBtn = document.createElement("button");
      runBtn.type = "button";
      runBtn.className = "code-btn code-btn-run";
      runBtn.textContent = "Run in CMD";
      runBtn.addEventListener("click", () => executeCmdBlock(codeText, runBtn, outputBox));
      actions.appendChild(runBtn);
    }

    header.appendChild(actions);
    block.appendChild(header);

    const pre = document.createElement("pre");
    const codeEl = document.createElement("code");
    codeEl.textContent = codeText;
    pre.appendChild(codeEl);
    block.appendChild(pre);
    block.appendChild(outputBox);

    container.appendChild(block);
    lastIndex = fenceRegex.lastIndex;
  }

  appendProse(text.slice(lastIndex));
}

async function executeCmdBlock(command, runBtn, outputBox) {
  const singleLine = command.split("\n").map((s) => s.trim()).filter(Boolean).join(" && ");
  if (!confirm(`Run this command on your laptop via cmd.exe?\n\n${singleLine}`)) return;

  runBtn.disabled = true;
  runBtn.textContent = "Running...";
  outputBox.classList.remove("hidden");
  outputBox.textContent = "Executing...";

  try {
    const res = await fetch("/api/cmd/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ command: singleLine }),
    });
    const data = await res.json();
    const combined = [data.stdout, data.stderr].filter(Boolean).join("\n").trim() || "(no output)";

    outputBox.innerHTML = "";
    const meta = document.createElement("div");
    meta.className = "cmd-output-meta";
    meta.innerHTML = `<span>Exit code: ${data.returncode}</span>`;

    const askBtn = document.createElement("button");
    askBtn.type = "button";
    askBtn.className = "code-btn";
    askBtn.textContent = "Send output to OFFAI";
    askBtn.addEventListener("click", () => {
      sendMessage(`CMD output for \`${singleLine}\` (exit ${data.returncode}):\n\`\`\`\n${combined.slice(0, 3000)}\n\`\`\`\nSummarize or suggest next step.`);
    });
    meta.appendChild(askBtn);

    const pre = document.createElement("div");
    pre.textContent = combined;
    outputBox.appendChild(meta);
    outputBox.appendChild(pre);
  } catch (err) {
    outputBox.textContent = `Execution error: ${err.message}`;
  } finally {
    runBtn.disabled = false;
    runBtn.textContent = "Run in CMD";
  }
}

function scrollToBottom() {
  els.messagesWrap.scrollTop = els.messagesWrap.scrollHeight;
}

function appendMessage(role, content, metaText = "") {
  els.welcomeState.classList.add("hidden");
  const wrap = document.createElement("div");
  wrap.className = `msg ${role}`;

  const bubble = document.createElement("div");
  bubble.className = "msg-bubble";
  renderMessageContent(bubble, content, role === "assistant");

  const footer = document.createElement("div");
  footer.className = "msg-footer";

  const meta = document.createElement("span");
  meta.className = "msg-meta";
  meta.textContent = metaText;
  footer.appendChild(meta);

  if (role === "assistant") {
    const copyMsgBtn = document.createElement("button");
    copyMsgBtn.type = "button";
    copyMsgBtn.className = "msg-action";
    copyMsgBtn.textContent = "Copy";
    copyMsgBtn.addEventListener("click", () => {
      navigator.clipboard?.writeText(bubble.innerText);
      copyMsgBtn.textContent = "Copied";
      setTimeout(() => (copyMsgBtn.textContent = "Copy"), 1200);
    });

    const speakBtn = document.createElement("button");
    speakBtn.type = "button";
    speakBtn.className = "msg-action";
    speakBtn.textContent = "Speak";
    speakBtn.addEventListener("click", () => {
      if (!("speechSynthesis" in window)) return;
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(bubble.innerText);
      window.speechSynthesis.speak(u);
    });

    footer.appendChild(copyMsgBtn);
    footer.appendChild(speakBtn);
  }

  wrap.appendChild(bubble);
  wrap.appendChild(footer);
  els.messages.appendChild(wrap);
  scrollToBottom();
  return { wrap, bubble, meta };
}

async function fetchStatus() {
  try {
    const res = await fetch("/api/status");
    const data = await res.json();
    state.status = data;

    els.statusBadge.className = `badge status-badge ${data.status}`;
    if (data.status === "ready") {
      els.statusBadge.textContent = "Ready";
    } else if (data.status === "starting") {
      els.statusBadge.textContent = "Loading...";
      setTimeout(fetchStatus, 1000);
    } else {
      els.statusBadge.textContent = "Error";
      els.statusBadge.title = data.error || "Unknown error";
    }

    const hw = data.hardware || {};
    els.hwMode.textContent = hw.backend_mode || "CPU";
    els.modelName.textContent = data.model_name || "—";
    els.storageLoc.textContent = data.is_gdrive ? "H:\\My Drive\\OFFAI" : "Temp Local";
    els.storageLoc.title = data.storage_drive || "";
    els.hwMem.textContent = `${hw.total_ram_gb || "?"} GB / ${hw.gpu_vram_mb ? hw.gpu_vram_mb + " MB" : "No GPU"}`;

    if (data.is_gdrive) els.gdriveBadge.classList.remove("hidden");
    else els.gdriveBadge.classList.add("hidden");
  } catch {
    els.statusBadge.className = "badge status-badge error";
    els.statusBadge.textContent = "Disconnected";
  }
}

async function loadConversations() {
  const q = encodeURIComponent(els.searchHistoryInput.value.trim());
  const res = await fetch(`/api/conversations${q ? `?q=${q}` : ""}`);
  const data = await res.json();
  const list = data.conversations || [];
  els.historyList.innerHTML = "";

  for (const conv of list) {
    const li = document.createElement("li");
    li.className = `history-item ${conv.id === state.activeConvId ? "active" : ""}`;

    const span = document.createElement("span");
    span.className = "history-item-title";
    span.textContent = conv.title;
    span.title = conv.title;
    li.appendChild(span);

    const delBtn = document.createElement("button");
    delBtn.className = "history-del";
    delBtn.textContent = "✕";
    delBtn.title = "Delete chat";
    delBtn.addEventListener("click", async (e) => {
      e.stopPropagation();
      await fetch(`/api/conversations/${conv.id}`, { method: "DELETE" });
      if (state.activeConvId === conv.id) startNewChat();
      else loadConversations();
    });
    li.appendChild(delBtn);

    li.addEventListener("click", () => selectConversation(conv.id));
    els.historyList.appendChild(li);
  }
}

async function selectConversation(convId) {
  const res = await fetch(`/api/conversations/${convId}`);
  if (!res.ok) return;
  const conv = await res.json();
  state.activeConvId = conv.id;
  els.activeChatTitle.textContent = conv.title;
  els.exportBtn.classList.remove("hidden");
  els.messages.innerHTML = "";

  if (!conv.messages || conv.messages.length === 0) {
    els.welcomeState.classList.remove("hidden");
  } else {
    els.welcomeState.classList.add("hidden");
    for (const m of conv.messages) {
      const meta = m.role === "assistant" && m.tokens_per_sec > 0 ? `${m.tokens_per_sec} tok/s` : "";
      appendMessage(m.role, m.content, meta);
    }
  }
  loadConversations();
  els.sidebar.classList.remove("open");
}

function startNewChat() {
  state.activeConvId = null;
  els.activeChatTitle.textContent = "New Chat";
  els.exportBtn.classList.add("hidden");
  els.messages.innerHTML = "";
  els.welcomeState.classList.remove("hidden");
  loadConversations();
  els.promptInput.focus();
}

async function sendMessage(text) {
  const trimmed = text.trim();
  if (!trimmed && !state.attachedScreenText && !state.attachedFileText) return;
  if (state.isStreaming) return;

  if (state.status && state.status.status !== "ready") {
    appendMessage("assistant", state.status.error || "Model is still loading. Please wait a moment.");
    return;
  }

  const screenCtx = state.attachedScreenText;
  const fileCtx = state.attachedFileText;
  const displayMsg = trimmed || (screenCtx ? "Analyze what is on my screen." : "Analyze the attached file.");

  clearScreenContext();
  clearFileContext();

  state.isStreaming = true;
  els.sendBtn.classList.add("hidden");
  els.stopBtn.classList.remove("hidden");
  els.promptInput.value = "";
  els.promptInput.style.height = "auto";

  // Show ONLY clean user text (never raw OCR/file dump!)
  appendMessage("user", displayMsg);
  const assistantNode = appendMessage("assistant", "", "Thinking...");
  let rawBuffer = "";

  state.abortController = new AbortController();
  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        conversation_id: state.activeConvId,
        message: displayMsg,
        screen_context: screenCtx,
        file_context: fileCtx,
      }),
      signal: state.abortController.signal,
    });

    if (!res.ok) {
      const err = await res.json().catch(() => ({ error: "Request failed" }));
      assistantNode.bubble.textContent = err.error || "Request failed";
      assistantNode.meta.textContent = "Error";
      return;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let sseBuffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      sseBuffer += decoder.decode(value, { stream: true });
      const lines = sseBuffer.split("\n");
      sseBuffer = lines.pop() || "";

      for (const line of lines) {
        if (!line.startsWith("data:")) continue;
        const jsonStr = line.slice(5).trim();
        if (!jsonStr) continue;
        let evt;
        try {
          evt = JSON.parse(jsonStr);
        } catch {
          continue;
        }
        if (evt.type === "meta") {
          state.activeConvId = evt.conversation_id;
          els.activeChatTitle.textContent = evt.title || "Chat";
          els.exportBtn.classList.remove("hidden");
        } else if (evt.type === "delta") {
          rawBuffer += evt.content;
          renderMessageContent(assistantNode.bubble, rawBuffer, true);
          scrollToBottom();
        } else if (evt.type === "done") {
          assistantNode.meta.textContent = evt.tokens_per_sec > 0 ? `${evt.tokens_per_sec} tok/s` : "Done";
        } else if (evt.type === "error") {
          assistantNode.bubble.textContent = evt.error || "Inference error";
          assistantNode.meta.textContent = "Error";
        }
      }
    }
  } catch (err) {
    if (err.name === "AbortError") {
      assistantNode.meta.textContent = "Stopped";
    } else {
      assistantNode.bubble.textContent = `Connection error: ${err.message}`;
      assistantNode.meta.textContent = "Error";
    }
  } finally {
    state.isStreaming = false;
    state.abortController = null;
    els.sendBtn.classList.remove("hidden");
    els.stopBtn.classList.add("hidden");
    loadConversations();
    els.promptInput.focus();
  }
}

// Screen Share + Hidden Local OCR
async function startScreenShare() {
  if (state.screenStream) {
    stopScreenShare();
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false });
    state.screenStream = stream;
    els.screenVideo.srcObject = stream;
    els.screenBar.classList.remove("hidden");
    els.shareScreenBtn.textContent = "Sharing...";
    els.screenStatus.textContent = 'Click "Capture Screen" to let OFFAI read your screen silently.';

    const [track] = stream.getVideoTracks();
    if (track) track.addEventListener("ended", stopScreenShare);
  } catch (err) {
    if (err.name !== "AbortError" && err.name !== "NotAllowedError") {
      alert(`Screen share unavailable: ${err.message}`);
    }
  }
}

function stopScreenShare() {
  if (state.screenStream) {
    state.screenStream.getTracks().forEach((t) => t.stop());
    state.screenStream = null;
  }
  els.screenVideo.srcObject = null;
  els.screenBar.classList.add("hidden");
  els.shareScreenBtn.textContent = "Share Screen";
}

async function captureAndOcrScreen() {
  if (!state.screenStream || !els.screenVideo.videoWidth) {
    els.screenStatus.textContent = "Waiting for video frame...";
    return;
  }
  els.ocrScreenBtn.disabled = true;
  els.ocrScreenBtn.textContent = "Capturing...";
  els.screenStatus.textContent = "Reading screen silently via Windows OCR...";

  try {
    const canvas = document.createElement("canvas");
    canvas.width = els.screenVideo.videoWidth;
    canvas.height = els.screenVideo.videoHeight;
    canvas.getContext("2d").drawImage(els.screenVideo, 0, 0, canvas.width, canvas.height);
    const dataUrl = canvas.toDataURL("image/png");

    const res = await fetch("/api/screen/ocr", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ image_base64: dataUrl }),
    });
    const data = await res.json();
    if (!data.ok) {
      els.screenStatus.textContent = data.error || "OCR failed.";
      return;
    }
    const extracted = (data.text || "").trim();
    if (!extracted) {
      els.screenStatus.textContent = "No readable text detected on screen.";
      return;
    }
    state.attachedScreenText = extracted;
    els.screenContextLabel.textContent = "Screen context ready (hidden from chat)";
    els.screenContextPill.classList.remove("hidden");
    els.screenStatus.textContent = "Screen captured! Ask your question below.";
    els.promptInput.focus();
  } catch (err) {
    els.screenStatus.textContent = `Capture error: ${err.message}`;
  } finally {
    els.ocrScreenBtn.disabled = false;
    els.ocrScreenBtn.textContent = "Capture Screen";
  }
}

function clearScreenContext() {
  state.attachedScreenText = "";
  els.screenContextPill.classList.add("hidden");
}

function clearFileContext() {
  state.attachedFileText = "";
  els.fileContextPill.classList.add("hidden");
  els.fileInput.value = "";
}

// Memory Modal
async function loadMemories() {
  const res = await fetch("/api/memories");
  const data = await res.json();
  els.memoryList.innerHTML = "";
  const items = data.memories || [];
  if (items.length === 0) {
    const li = document.createElement("li");
    li.className = "memory-item";
    li.textContent = "No key points saved yet. OFFAI automatically remembers important facts you share.";
    els.memoryList.appendChild(li);
    return;
  }
  for (const m of items) {
    const li = document.createElement("li");
    li.className = "memory-item";
    const span = document.createElement("span");
    span.textContent = m.content;
    const del = document.createElement("button");
    del.className = "btn-icon";
    del.textContent = "✕";
    del.addEventListener("click", async () => {
      await fetch(`/api/memories/${m.id}`, { method: "DELETE" });
      loadMemories();
    });
    li.appendChild(span);
    li.appendChild(del);
    els.memoryList.appendChild(li);
  }
}

async function addMemoryManual() {
  const val = els.newMemoryInput.value.trim();
  if (!val) return;
  await fetch("/api/memories", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content: val, category: "manual" }),
  });
  els.newMemoryInput.value = "";
  loadMemories();
}

async function applyMode(mode) {
  const prompt = MODE_PROMPTS[mode] || MODE_PROMPTS.assistant;
  await fetch("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ system_prompt: prompt }),
  });
  await fetchStatus();
}

function openSettings() {
  if (!state.status) return;
  const s = state.status.settings || {};
  const hw = state.status.hardware || {};
  const models = state.status.models || [];

  els.setModelSelect.innerHTML = "";
  for (const m of models) {
    const opt = document.createElement("option");
    opt.value = m.path;
    opt.textContent = `${m.name} (${m.size_gb} GB - ${m.location})`;
    opt.selected = m.is_active;
    els.setModelSelect.appendChild(opt);
  }

  els.setSystemPrompt.value = s.system_prompt || "";
  els.setTemperature.value = s.temperature ?? 0.65;
  els.tempVal.textContent = els.setTemperature.value;
  els.setTopP.value = s.top_p ?? 0.9;
  els.topPVal.textContent = els.setTopP.value;
  els.setMaxTokens.value = s.max_tokens ?? 1024;
  els.setRepeatPenalty.value = s.repeat_penalty ?? 1.1;
  els.hwDetails.innerHTML = `
    <strong>Hardware &amp; Drive Storage</strong><br/>
    CPU: ${escapeHtml(hw.cpu_name || "Unknown")} (${hw.logical_cores || "?"} threads, using ${s.threads || "?"})<br/>
    GPU: ${escapeHtml(hw.gpu_name || "None")} (${hw.gpu_vram_mb || 0} MiB VRAM, layers=${s.gpu_layers ?? 0})<br/>
    Database: <code>${escapeHtml(state.status.storage_drive || "")}</code>
  `;
  els.settingsModal.classList.remove("hidden");
}

function closeSettings() {
  els.settingsModal.classList.add("hidden");
}

async function saveSettings() {
  const payload = {
    model_path: els.setModelSelect.value,
    system_prompt: els.setSystemPrompt.value.trim(),
    temperature: parseFloat(els.setTemperature.value),
    top_p: parseFloat(els.setTopP.value),
    max_tokens: parseInt(els.setMaxTokens.value, 10),
    repeat_penalty: parseFloat(els.setRepeatPenalty.value),
  };
  const res = await fetch("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  closeSettings();
  if (data.restarting) {
    els.statusBadge.className = "badge status-badge starting";
    els.statusBadge.textContent = "Switching model...";
    setTimeout(fetchStatus, 1500);
  } else {
    await fetchStatus();
  }
}

// Event listeners
els.menuToggleBtn.addEventListener("click", () => els.sidebar.classList.toggle("open"));
els.newChatBtn.addEventListener("click", startNewChat);
els.searchHistoryInput.addEventListener("input", loadConversations);
els.stopBtn.addEventListener("click", () => state.abortController?.abort());
els.shareScreenBtn.addEventListener("click", startScreenShare);
els.stopScreenBtn.addEventListener("click", stopScreenShare);
els.ocrScreenBtn.addEventListener("click", captureAndOcrScreen);
els.clearScreenContextBtn.addEventListener("click", clearScreenContext);
els.clearFileContextBtn.addEventListener("click", clearFileContext);
els.attachFileBtn.addEventListener("click", () => els.fileInput.click());
els.fileInput.addEventListener("change", async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  const text = await file.text();
  state.attachedFileText = `Filename: ${file.name}\n\n${text.slice(0, 4000)}`;
  els.fileContextLabel.textContent = `File: ${file.name}`;
  els.fileContextPill.classList.remove("hidden");
});

els.modeSelect.addEventListener("change", () => applyMode(els.modeSelect.value));
els.exportBtn.addEventListener("click", () => {
  if (state.activeConvId) window.location.href = `/api/conversations/${state.activeConvId}/export`;
});

els.openMemoryBtn.addEventListener("click", () => {
  loadMemories();
  els.memoryModal.classList.remove("hidden");
});
els.closeMemoryBtn.addEventListener("click", () => els.memoryModal.classList.add("hidden"));
els.addMemoryBtn.addEventListener("click", addMemoryManual);

els.openSettingsBtn.addEventListener("click", openSettings);
els.closeSettingsBtn.addEventListener("click", closeSettings);
els.cancelSettingsBtn.addEventListener("click", closeSettings);
els.saveSettingsBtn.addEventListener("click", saveSettings);
els.quitServerBtn.addEventListener("click", async () => {
  if (!confirm("Shut down the OFFAI local server and model?")) return;
  try {
    await fetch("/api/shutdown", { method: "POST" });
  } catch {}
  closeSettings();
  els.statusBadge.className = "badge status-badge error";
  els.statusBadge.textContent = "Stopped";
});
els.setTemperature.addEventListener("input", () => (els.tempVal.textContent = els.setTemperature.value));
els.setTopP.addEventListener("input", () => (els.topPVal.textContent = els.setTopP.value));

els.composerForm.addEventListener("submit", (e) => {
  e.preventDefault();
  sendMessage(els.promptInput.value);
});
els.promptInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendMessage(els.promptInput.value);
  }
});
els.promptInput.addEventListener("input", () => {
  els.promptInput.style.height = "auto";
  els.promptInput.style.height = Math.min(els.promptInput.scrollHeight, 170) + "px";
});

document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", async () => {
    if (chip.dataset.mode) {
      els.modeSelect.value = chip.dataset.mode;
      await applyMode(chip.dataset.mode);
    }
    sendMessage(chip.dataset.prompt || "");
  });
});

fetchStatus();
loadConversations();
