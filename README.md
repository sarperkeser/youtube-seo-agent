# Multi-AI Video & Editing Analysis Studio

A desktop application and CLI pipeline built with Python and PyQt6 to automate deep video analysis, editing style reverse-engineering (Editing DNA), and YouTube SEO metadata generation. 

Unlike text-only tools that rely solely on subtitles, this system processes both **visual frames** and **spoken audio** to deliver timestamp-accurate reports, editing automation rules, and ready-to-publish YouTube packages.

---

## Key Features

* **Multi-AI Provider Support:**
  * **Google Gemini (Active):** Analyzes video and audio streams natively with automatic model fallback (`gemini-3-flash-preview`, `gemini-2.5-flash`, etc.).
  * **Anthropic Claude & Claude Code CLI (Active):** Extracts timestamped JPEG frames and generates a local speech transcript via `faster-whisper` for Vision-based analysis.
  * **OpenAI GPT:** UI and `.env` token management ready for upcoming integration.
* **Smart Video Preprocessing (`media_ingestor.py`):**
  * Supports both **local video files** (`.mp4`, `.mkv`, `.mov`, `.avi`) and **YouTube URLs** (including unlisted/private videos via `cookies.txt` using `yt-dlp`).
  * Compresses high-bitrate recordings into lightweight proxy files using FFmpeg (with NVIDIA NVENC hardware acceleration and CPU fallback).
  * **Burn-in Timecode (`HH:MM:SS`):** Renders a real-time clock onto the top-left corner of the proxy video so AI models read exact timestamps instead of guessing.
  * **Automatic Chunking:** Splits videos longer than 45 minutes into segments without re-encoding (`-c copy`) to stay within API context limits.
* **Built-in Resilience & Caching:**
  * Handles `429` (Rate Limit) and `503` (Server Overload) responses automatically with retry delays and model fallbacks.
  * Caches processed proxy videos and analysis outputs locally to avoid redundant bandwidth and token usage.
* **Desktop GUI (`gui_app.py`) & CLI Modes:**
  * Dark-themed PyQt6 interface with provider switching, secure `.env` API key storage, a scrollable prompt editor with presets, and a live embedded console.

---

## Project Structure

```text
youtube-seo-agent/
├── gui_app.py             # Main PyQt6 desktop application
├── main.py                # CLI workflow for gaming YouTube SEO (titles, descriptions, tags)
├── analyze_editing.py     # CLI workflow for video editing style & automation reports
├── agents.py              # Gemini API agents, model resolver, and error resilience logic
├── claude_provider.py     # Frame extraction, Whisper transcription, and Claude/CLI runner
├── media_ingestor.py      # yt-dlp downloader, FFmpeg proxy encoder, and chunk splitter
├── schemas.py             # Pydantic structured output schemas
├── requirements.txt       # Python dependencies
└── .env.example           # Template for environment variables
```

---

## Prerequisites

Before running the project, make sure the following tools are installed on your system:

1. **Python 3.11+**
2. **FFmpeg & FFprobe:** Must be installed and available in your system `PATH` (or placed in the application root directory).
3. **Claude Code CLI (Optional):** Required only if you plan to use a Claude Pro/Max subscription token (`sk-ant-oat...`) instead of a standard Anthropic API key (`sk-ant-api...`).

---

## Installation & Setup

1. **Clone the repository:**
   ```bash
   git clone [https://github.com/YOUR_USERNAME/YOUR_REPO_NAME.git](https://github.com/YOUR_USERNAME/YOUR_REPO_NAME.git)
   cd YOUR_REPO_NAME
   ```

2. **Create and activate a virtual environment:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. **Install the required Python packages:**
   ```powershell
   pip install -r requirements.txt
   ```

4. **Configure your API keys:**
   Copy `.env.example` to `.env` and add your keys (or enter and save them directly inside the desktop app):
   ```env
   GEMINI_API_KEY=your_gemini_api_key_here
   ANTHROPIC_API_KEY=your_anthropic_api_or_oauth_token_here
   OPENAI_API_KEY=your_openai_api_key_here
   ```

---

## Usage

### 1. Desktop Application (Recommended)
Launch the graphical user interface:
```powershell
python gui_app.py
```
1. Select your **AI Provider** from the top-left menu and save your API key.
2. Choose either a **YouTube URL** or a **Local Video File**.
3. Pick a prompt template (e.g., *Anime Editing Style & Automation Report* or *Gaming Video SEO*) and customize it in the scrollable editor on the right.
4. Click **Start Analysis** and monitor progress in the live console. When finished, click **Open Last Generated Report** to view the Markdown output.

### 2. Command-Line Scripts
* **Generate a YouTube Gaming SEO Package** (5 titles, 5 timestamped descriptions, and a 500-character packed tag block):
  ```powershell
  python main.py
  ```
* **Generate an Editing Style DNA Report:**
  ```powershell
  python analyze_editing.py
  ```

---

## Building a Standalone Windows Executable (`.exe`)

To package the desktop app for computers without Python installed:

1. **Build with PyInstaller:**
   ```powershell
   python -m PyInstaller --noconfirm --onedir --noconsole --name "VideoKurguStudyo" --paths . --hidden-import=schemas --collect-submodules=google.genai gui_app.py
   ```
2. **Bundle external binaries:**
   Copy `ffmpeg.exe`, `ffprobe.exe`, and `.venv\Scripts\yt-dlp.exe` into `dist\VideoKurguStudyo\` alongside `VideoKurguStudyo.exe`.

---

## Security & Privacy

* Sensitive files such as `.env`, `cookies.txt`, generated reports, and cached video files (`proxy_cache/`) are excluded via `.gitignore`.
* Never commit personal browser cookies or active API keys to version control.