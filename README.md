# OFFAI Studio — Private Offline Local AI

<p align="center">
  <img src="FRONTEND/assets/offai-banner.svg" alt="OFFAI Studio Banner" width="100%" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Offline-100%25%20Local-38bdf8?style=for-the-badge" alt="100% Offline" />
  <img src="https://img.shields.io/badge/GPU-Vulkan%20Accelerated-6366f1?style=for-the-badge" alt="Vulkan GPU" />
  <img src="https://img.shields.io/badge/Storage-Google%20Drive%20H%3A%5C-22c55e?style=for-the-badge" alt="Drive Storage" />
  <img src="https://img.shields.io/badge/Retention-24h%20Auto--Purge-f59e0b?style=for-the-badge" alt="24h Auto Purge" />
</p>

**OFFAI Studio** is a fast, glassmorphic Windows desktop AI assistant that runs **100% offline** on your own hardware using `llama.cpp` Vulkan GPU acceleration, stores all data and models cleanly on your Google Drive (`H:\My Drive\OFFAI`), remembers key points across sessions, and includes silent local screen reading and human-approved CMD laptop control.

---

## Architecture

<p align="center">
  <img src="FRONTEND/assets/offai-architecture.svg" alt="OFFAI Architecture Diagram" width="100%" />
</p>

---

## Key Capabilities

| Feature | Description |
| :--- | :--- |
| **Desktop App Experience** | Launches in standalone frameless app mode via Windows Search (**"OFFAI"**) or `Run_OFFAI.bat` with custom icon. |
| **Frosted Glass UI & Animations** | Animated aurora background, blurred glass chat composer, wave typing indicators, and smooth message transitions. |
| **Upgraded 3B + 1B Models** | Defaults to **Qwen2.5-3B-Instruct (Q4_K_M)** for deep Q&A, coding, and reasoning, with instant switching to **Llama-3.2-1B** in Settings. |
| **Key-Point Long-Term Memory** | Automatically distills important user facts and preferences into persistent memory, surviving chat cleanup. |
| **24-Hour Auto-Purge** | Automatically deletes conversations older than 1 day on startup and hourly, keeping storage clean. |
| **Silent Screen Share + OCR** | Share any window locally and click **Capture Screen** — Windows WinRT OCR reads screen text *without* cluttering your chat history. |
| **Human-Approved CMD Control** | Switch to **Mode: Laptop CMD** to generate Windows commands and execute them only after your explicit confirmation. |
| **Strict Google Drive Storage** | All models, SQLite history, key-point memory, exports, and logs are stored in `H:\My Drive\OFFAI\`. |

---

## Project Structure

```text
OFFAI/
├── BACKEND/
│   ├── config.json          # Auto-tuned hardware & model settings
│   ├── hardware.py          # CPU, RAM & Vulkan GPU profiler
│   ├── ocr_screen.ps1       # Built-in Windows WinRT OCR (0 extra MB)
│   ├── server.py            # Stdlib HTTP/SSE server + llama-server manager
│   ├── storage.py           # SQLite chat history (24h purge) + key-point memory
│   └── runtime/             # Prebuilt llama.cpp binaries (gitignored)
├── FRONTEND/
│   ├── assets/              # SVG banner, architecture diagram, logo & .ico
│   ├── index.html           # Desktop app layout & modals
│   ├── style.css            # Aurora animations & frosted glassmorphism
│   └── app.js               # SSE streaming, silent OCR, CMD runner, TTS
├── Install_Desktop_App.ps1  # Registers OFFAI in Windows Start Menu & Desktop
├── OFFAI-Launcher.vbs       # Silent windowless desktop launcher
├── Run_OFFAI.bat            # One-click Windows launcher (space-safe)
└── README.md
```

---

## Quick Start

1. **Launch as Desktop App:** Press `Win`, type **OFFAI**, and press `Enter` (or double-click `Run_OFFAI.bat`).
2. **Switch Models / Settings:** Open **Settings** in the sidebar to switch between `qwen2.5-3b-instruct-q4_k_m.gguf` and `Llama-3.2-1B-Instruct-Q4_K_M.gguf`.
3. **Manage Memory:** Click **Memory** in the sidebar to view, add, or delete persistent key points.

---

## Known Limits

1. **Offline Knowledge Cutoff:** OFFAI has no internet access and cannot look up live web pages or breaking news.
2. **Screen Sharing via OCR:** Uses built-in Windows text OCR rather than a 7+ GB vision model, so it reads visible text on screen rather than interpreting photos or icons.
3. **Hardware Bounds:** Optimized for 4 GB VRAM + 8 GB RAM (`4,096` token context window).
