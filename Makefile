.PHONY: setup install-deps check run

UNAME := $(shell uname -s)

setup: install-deps
	uv sync
	@echo "Pre-downloading Whisper large-v2 model (~3GB, one-time)..."
	uv run python -c "from faster_whisper import WhisperModel; WhisperModel('large-v2')"
	@echo ""
	@echo "Done. Add GEMINI_API_KEY=your_key to ~/.env before running."

install-deps:
ifeq ($(UNAME), Darwin)
	brew install ffmpeg-full yt-dlp
else ifeq ($(UNAME), Linux)
	@if command -v apt-get > /dev/null; then \
		sudo apt-get install -y ffmpeg yt-dlp; \
	elif command -v dnf > /dev/null; then \
		sudo dnf install -y ffmpeg yt-dlp; \
	else \
		echo "Unsupported distro — install ffmpeg (with libass) and yt-dlp manually"; \
	fi
endif

check:
	uv run python -c "from main import _check_deps; _check_deps(); print('All dependencies OK')"

run:
	uv run main.py "$(URL)" \
		$(if $(LANGUAGE),--language $(LANGUAGE)) \
		$(if $(MODEL),--model $(MODEL)) \
		$(if $(GEMINI_MODEL),--gemini-model $(GEMINI_MODEL)) \
		$(if $(MAX_SIZE),--max-size $(MAX_SIZE)) \
		$(if $(INTERACTIVE),--interactive) \
		$(if $(FORCE),--force) \
		$(if $(KEEP_SRT),--keep-srt) \
		$(ARGS)
