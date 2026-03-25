# yt-slovak-subs

Downloads a YouTube video, transcribes it with Whisper, translates the subtitles to Slovak with Gemini, and burns them into the final `.mp4`.

```
YouTube URL → yt-dlp → faster-whisper → Gemini → ffmpeg → video_sk.mp4
```

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/) — Python package manager
- A Gemini API key in `~/.env`:

```
GEMINI_API_KEY=your_key_here
```

## Setup

### macOS / Linux

```bash
# Install uv if not already present (macOS)
brew install uv

git clone <repo>
cd yt-slovak-subs
make setup
```

`make setup` installs system dependencies (`ffmpeg-full`, `yt-dlp`), runs `uv sync`, and pre-downloads the Whisper model. On Linux it uses `apt` or `dnf` automatically.

### Windows

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then:

```powershell
git clone <repo>
cd yt-slovak-subs
.\setup.ps1
```

WSL is also supported — follow the Linux path above inside WSL.

### All platforms

Add your Gemini API key to `~/.env`:

```
GEMINI_API_KEY=your_key_here
```

Verify everything is ready:

```bash
make check   # macOS/Linux
uv run python -c "from main import _check_deps; _check_deps(); print('All OK')"   # Windows
```

## Usage

```bash
uv run main.py <YouTube URL> [options]
```

### Options

| Flag | Default | Description |
|---|---|---|
| `--out-dir PATH` | `./output` | Where to save all output files |
| `--model SIZE` | `large-v2` | Whisper model: `tiny`, `base`, `small`, `medium`, `large-v2` |
| `--language CODE` | auto-detect | Source language: `fr`, `en`, etc. |
| `--max-size SIZE` | none | Reject videos larger than this, e.g. `2G`, `500M` |
| `--interactive` | off | Pause after transcription and translation for manual review |
| `--force` | off | Re-run all phases even if intermediate files already exist |
| `--gemini-model MODEL` | `gemini-2.5-flash` | Gemini model for translation |
| `--keep-srt` | off | Keep the `.srt` files after burn-in |

### Examples

```bash
# Basic — auto-detect language, large-v2 model
uv run main.py "https://youtu.be/..."

# Archaic French film — best quality model, pause to review each phase
uv run main.py "https://youtu.be/..." --language fr --gemini-model gemini-2.5-pro --interactive

# Quick test with a faster model
uv run main.py "https://youtu.be/..." --model medium

# Resume after a failed translation (reuses existing transcription)
uv run main.py "https://youtu.be/..."
# → "Found Le_Film.srt — skip transcription? [Y/n]"

# Force everything to re-run from scratch
uv run main.py "https://youtu.be/..." --force

# Keep the .srt files for external use
uv run main.py "https://youtu.be/..." --keep-srt
```

## Output

All files land in `--out-dir` (default `./output`):

```
output/
  Le_Film.mp4        ← downloaded video
  Le_Film.srt        ← transcription (deleted unless --keep-srt)
  Le_Film_sk.srt     ← Slovak translation (deleted unless --keep-srt)
  Le_Film_sk.mp4     ← final video with burned-in subtitles
```

## Whisper model tradeoffs

| Model | VRAM | Speed (CPU 50min) | Best for |
|---|---|---|---|
| `medium` | ~2 GB | ~25 min | Modern speech, fast iteration |
| `large-v2` | ~5 GB (int8) | ~90 min | Archaic language, noisy audio |

