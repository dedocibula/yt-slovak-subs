# yt-slovak-subs

Downloads a YouTube video, transcribes it with Whisper, translates the subtitles to Slovak with Gemini, and burns them into the final `.mp4`.

```
YouTube URL → yt-dlp → faster-whisper → Gemini → ffmpeg → video_sk.mp4
```

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/) — Python package manager
- **ffmpeg-full** (requires libass for subtitle burn-in): `brew install ffmpeg-full`
- **yt-dlp**: `brew install yt-dlp`
- A Gemini API key in `~/.env`:

```
GEMINI_API_KEY=your_key_here
```

## Setup

```bash
# 1. System dependencies
brew install ffmpeg-full yt-dlp

# 2. Python dependencies
git clone <repo>
cd yt-slovak-subs
uv sync

# 3. Pre-download Whisper model (one-time, ~3GB for large-v2, happens silently otherwise)
uv run python -c "from faster_whisper import WhisperModel; WhisperModel('large-v2')"
```

Add your Gemini API key to `~/.env` — the tool checks for it on every run.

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

For old French films (pre-1970), `large-v2` is strongly recommended — `medium` struggles with archaic vocabulary and period-specific pronunciation.
