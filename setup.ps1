Write-Host "Installing system dependencies via winget..."
winget install yt-dlp.yt-dlp
winget install Gyan.FFmpeg

Write-Host "Installing Python dependencies..."
uv sync

Write-Host "Pre-downloading Whisper model (large-v2, ~3GB, one-time)..."
uv run python -c "from faster_whisper import WhisperModel; WhisperModel('large-v2')"

Write-Host ""
Write-Host "Done. Add GEMINI_API_KEY=your_key to ~/.env before running."
