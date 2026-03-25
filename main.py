import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from dotenv import load_dotenv
from faster_whisper import WhisperModel
from google import genai

load_dotenv(Path.home() / ".env")


# ---------------------------------------------------------------------------
# Pipeline stages
# ---------------------------------------------------------------------------

def download(url: str, out_dir: str, max_size: str | None = None) -> str:
    Path(out_dir).mkdir(parents=True, exist_ok=True)

    # yt-dlp writes its final path here after the merge step
    path_file = Path(tempfile.mktemp(suffix=".txt"))

    cmd = [
        "yt-dlp",
        "-f", "bestvideo+bestaudio",
        "--merge-output-format", "mp4",
        "-o", str(Path(out_dir) / "%(title)s.%(ext)s"),
        "--print-to-file", f"after_move:%(filepath)s", str(path_file),
    ]
    if max_size:
        cmd += ["--max-filesize", max_size]
    cmd.append(url)

    # stderr is piped so we can parse error messages; stdout is inherited so
    # yt-dlp's native progress output renders directly in the terminal
    proc = subprocess.Popen(cmd, stderr=subprocess.PIPE, text=True)
    stderr_lines: list[str] = []
    for line in proc.stderr:
        print(line, end="", file=sys.stderr, flush=True)   # display live
        stderr_lines.append(line)
    proc.wait()

    if proc.returncode != 0:
        stderr = "".join(stderr_lines)
        if any(p in stderr for p in ("Video unavailable", "Private video", "has been removed")):
            raise RuntimeError("Video is unavailable, private, or has been removed.")
        if "not available in your country" in stderr:
            raise RuntimeError("Video is geo-blocked in your region.")
        if "File is larger than" in stderr:
            raise RuntimeError(f"Video exceeds size limit ({max_size}). Use --max-size to adjust.")
        raise RuntimeError("Download failed. See output above for details.")

    if path_file.exists():
        downloaded = path_file.read_text().strip()
        path_file.unlink(missing_ok=True)
        if downloaded and Path(downloaded).exists():
            return downloaded

    # Fallback: find the newest mp4 in out_dir
    mp4s = sorted(Path(out_dir).glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not mp4s:
        raise RuntimeError("Download appeared to succeed but no .mp4 found in output directory.")
    return str(mp4s[0])


def transcribe(video_path: str, model_size: str = "large-v2", language: str | None = None) -> str:
    print(f"  Loading Whisper model '{model_size}'...", flush=True)
    model = WhisperModel(model_size, device="auto")
    print("  Transcribing...", flush=True)
    segments, _ = model.transcribe(
        video_path,
        language=language,
        beam_size=5,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
    )

    srt_path = Path(video_path).with_suffix(".srt")
    with open(srt_path, "w", encoding="utf-8") as f:
        for i, seg in enumerate(segments, start=1):
            start = _fmt_timestamp(seg.start)
            end = _fmt_timestamp(seg.end)
            f.write(f"{i}\n{start} --> {end}\n{seg.text.strip()}\n\n")
            print(f"\r  [{start} → {end}] {seg.text.strip()[:60]}", end="", flush=True)
    print()  # newline after last segment

    return str(srt_path)


def _translate_batch(client, texts: list[str], gemini_model: str) -> list[str]:
    """Translate a batch of subtitle texts, halving the chunk and retrying on count mismatch."""
    prompt = (
        "You are a professional subtitler translating film dialogue into Slovak.\n\n"
        "Instructions:\n"
        "- Translate each subtitle text into natural, fluent Slovak as a native speaker would say it.\n"
        "- Do NOT translate word-for-word. Prioritise natural Slovak phrasing and rhythm over literal accuracy.\n"
        "- For archaic, regional, or uncommon words/expressions: infer meaning from context and render "
        "the closest natural Slovak equivalent — preserve the register (formal/old-fashioned → elevated Slovak, "
        "colloquial → colloquial Slovak).\n"
        "- Preserve emotional tone: irony, tenderness, anger, etc. must come through in the Slovak.\n"
        "- Keep translations concise — subtitles must be readable on screen.\n"
        "- Each entry is separated by a blank line. Return the same number of entries in the same order.\n"
        "- Return ONLY the translated texts separated by blank lines, no commentary or preamble.\n\n"
        + "\n\n".join(texts)
    )
    response = client.models.generate_content(model=gemini_model, contents=prompt)
    if not response.text:
        result_texts = []
    else:
        result_texts = [b for b in response.text.strip().split("\n\n") if b.strip()]

    if len(result_texts) != len(texts):
        if len(texts) <= 5:
            finish = getattr(response.candidates[0], "finish_reason", "unknown") if response.candidates else "no candidates"
            raise ValueError(
                f"Text count mismatch at minimum chunk size: "
                f"sent {len(texts)}, got {len(result_texts)} back. "
                f"Finish reason: {finish}"
            )
        mid = len(texts) // 2
        print(f"  count mismatch ({len(result_texts)}/{len(texts)}) — retrying as two halves of {mid}")
        return _translate_batch(client, texts[:mid], gemini_model) + \
               _translate_batch(client, texts[mid:], gemini_model)

    return result_texts


def translate(srt_path: str, gemini_model: str = "gemini-2.5-flash", chunk_size: int = 80) -> str:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not set in ~/.env")
    client = genai.Client(api_key=api_key)
    raw = Path(srt_path).read_text(encoding="utf-8")

    # Parse SRT into structured records; timestamps are never sent to Gemini
    records: list[tuple[str, str, str]] = []  # (index_line, timestamp_line, text)
    for block in raw.strip().split("\n\n"):
        block = block.strip()
        if not block:
            continue
        parts = block.split("\n", 2)
        if len(parts) < 3:
            continue
        records.append((parts[0], parts[1], parts[2]))

    texts = [text for _, _, text in records]
    translated_texts: list[str] = []
    for i in range(0, len(texts), chunk_size):
        batch = texts[i : i + chunk_size]
        translated_texts.extend(_translate_batch(client, batch, gemini_model))
        print(f"  translated blocks {i + 1}–{min(i + chunk_size, len(texts))} / {len(texts)}")

    # Reassemble using original index numbers and timestamps
    sk_blocks = [
        f"{idx}\n{ts}\n{translated}"
        for (idx, ts, _), translated in zip(records, translated_texts)
    ]
    sk_path = Path(srt_path).with_name(Path(srt_path).stem + "_sk.srt")
    sk_path.write_text("\n\n".join(sk_blocks) + "\n", encoding="utf-8")
    return str(sk_path)


def burn(video_path: str, srt_path: str) -> str:
    import shutil
    out_path = Path(video_path).with_name(Path(video_path).stem + "_sk.mp4")
    # ffmpeg's subtitles filter parser chokes on spaces in paths regardless of
    # escaping — copy the SRT to a guaranteed space-free temp path
    tmp_srt = Path(tempfile.mktemp(suffix=".srt"))
    shutil.copy2(srt_path, tmp_srt)
    try:
        # ffmpeg 8.x filter parser requires filename= key with single-quoted path
        # to prevent the path from being parsed as filter key=value options
        srt_str = (
            str(tmp_srt)
            .replace("\\", "/")   # Windows backslashes → forward slashes
            .replace(":", "\\:")  # Drive letter colon on Windows (C: → C\:)
            .replace("'", "\\'")  # Single quotes
        )
        cmd = [
            "ffmpeg", "-y",
            "-loglevel", "error",       # only real errors go to stderr (inherited → terminal)
            "-i", video_path,
            "-vf", f"subtitles=filename='{srt_str}'",
            "-c:a", "copy",
            "-progress", "pipe:1",      # newline-delimited progress to stdout
            "-nostats",
            str(out_path),
        ]
        # stderr is inherited so errors print directly; stdout is piped for progress
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)
        for line in proc.stdout:
            if line.startswith("out_time="):
                t = line.split("=")[1].strip()
                print(f"\r  {t}", end="", flush=True)
        print()
        proc.wait()
        if proc.returncode != 0:
            raise RuntimeError("ffmpeg failed. See output above for details.")
    finally:
        tmp_srt.unlink(missing_ok=True)
    return str(out_path)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _fmt_timestamp(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int(round((seconds - int(seconds)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _ask(prompt: str) -> bool:
    """Return True to continue, False to stop."""
    try:
        answer = input(prompt).strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return answer in ("", "y", "yes")


def _skip_or_run(label: str, out_path: Path, force: bool, fn):
    """If out_path exists and not forced, offer to skip. Otherwise run fn()."""
    if out_path.exists() and not force:
        if _ask(f"  Found {out_path.name} — skip {label}? [Y/n]: "):
            print(f"  Skipping — using existing {out_path.name}")
            return str(out_path)
    return fn()


# ---------------------------------------------------------------------------
# Dependency check
# ---------------------------------------------------------------------------

def _check_deps():
    import shutil
    errors = []

    if not shutil.which("yt-dlp"):
        errors.append("yt-dlp not found on PATH  →  brew install yt-dlp")

    if not shutil.which("ffmpeg"):
        errors.append("ffmpeg not found on PATH  →  brew install ffmpeg-full")
    else:
        result = subprocess.run(["ffmpeg", "-filters"], capture_output=True, text=True)
        if "subtitles" not in result.stdout:
            errors.append(
                "ffmpeg is missing the subtitles filter (requires libass)  →  "
                "brew uninstall ffmpeg && brew install ffmpeg-full"
            )

    if not os.environ.get("GEMINI_API_KEY"):
        errors.append("GEMINI_API_KEY not set  →  add it to ~/.env")

    if errors:
        print("Missing dependencies:", file=sys.stderr)
        for e in errors:
            print(f"  • {e}", file=sys.stderr)
        sys.exit(1)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Download a YouTube video and burn in Slovak subtitles."
    )
    parser.add_argument("url", help="YouTube URL")
    parser.add_argument("--out-dir", default="./output", help="Output directory (default: ./output)")
    parser.add_argument("--model", default="large-v2", help="Whisper model size (default: large-v2)")
    parser.add_argument("--language", default=None, help="Source language code, e.g. fr, en (default: auto-detect)")
    parser.add_argument("--max-size", default=None, metavar="SIZE", help="Max video size for yt-dlp, e.g. 2G")
    parser.add_argument("--interactive", action="store_true", help="Pause for review after transcription and translation")
    parser.add_argument("--force", action="store_true", help="Re-run all phases even if intermediate files exist")
    parser.add_argument("--gemini-model", default="gemini-2.5-flash", help="Gemini model for translation (default: gemini-2.5-flash)")
    args = parser.parse_args()
    _check_deps()

    try:
        # [1/4] Download
        print("[1/4] Downloading...")
        video_path = download(args.url, args.out_dir, max_size=args.max_size)
        print(f"  Done → {video_path}")

        if args.interactive:
            print(f"\n  Review: {video_path}")
            if not _ask("  Continue to transcription? [Y/n]: "):
                print("Stopped. Re-run to resume from transcription.")
                sys.exit(0)

        # [2/4] Transcribe
        print("[2/4] Transcribing...")
        expected_srt = Path(video_path).with_suffix(".srt")
        srt_path = _skip_or_run(
            "transcription", expected_srt, args.force,
            lambda: transcribe(video_path, args.model, args.language),
        )
        print(f"  Done → {srt_path}")

        if args.interactive:
            print(f"\n  Review: {srt_path}")
            if not _ask("  Continue to translation? [Y/n]: "):
                print("Stopped. Re-run to resume from translation.")
                sys.exit(0)

        # [3/4] Translate
        print("[3/4] Translating...")
        expected_sk = Path(srt_path).with_name(Path(srt_path).stem + "_sk.srt")
        sk_path = _skip_or_run(
            "translation", expected_sk, args.force,
            lambda: translate(srt_path, args.gemini_model),
        )
        print(f"  Done → {sk_path}")

        if args.interactive:
            print(f"\n  Review: {sk_path}")
            if not _ask("  Continue to burn-in? [Y/n]: "):
                print("Stopped. Re-run to resume from burn-in.")
                sys.exit(0)

        # [4/4] Burn
        print("[4/4] Burning subtitles...")
        out_path = burn(video_path, sk_path)
        print(f"  Done → {out_path}")

        print(f"\nFinished: {out_path}")

    except (RuntimeError, ValueError) as e:
        print(f"\nError: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
