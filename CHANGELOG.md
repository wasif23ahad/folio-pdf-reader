# Changelog

## Unreleased

- Keep the **Folio was updated** window on the screen. A long list of changes now scrolls inside the window, which used to grow past the bottom edge and leave its OK button out of reach.

## 1.0.1

Major cross-platform upgrade turning Folio into a versatile offline read-aloud platform for Linux and Windows.

- Read Microsoft Word (`.docx`), Markdown (`.md`, `.markdown`), and plain text (`.txt`) documents alongside PDFs, with automatic Table of Contents, synchronized sentence highlighting, listening resume, and chaptered M4B audiobook export.
- Paste any text, notes, or chat transcript in the new **Paste & Listen** studio, with automatic live **MD Preview**, smart row-by-row Markdown table narration paired with column headers, thorough Markdown/symbol speech cleanup, full-sentence warm-amber highlighting, optional distinct Kokoro voices per chat speaker, one-click clipboard playback, and audiobook export.
- Start from a clean, distraction-free **Welcome Setup** wizard (name, theme, default voice with live voice sample preview, speed, and memory mode) and a modern **Home Dashboard** with quick actions, Favorites, Recent documents, and format filters.
- Customize **Light**, **Dark**, or **Follow System** themes (including optional inverted night-reading PDF pages), default voices/models with sample preview, startup view, and RAM behavior from the new **Settings** page.
- Lower memory usage through lazy on-demand OCR workers, memory-budgeted page caches, instant zero-reload Kokoro speaker switching, Low-RAM ONNX session mode, idle model unloading with OS memory reclamation, and a one-click **Free Cached Memory Now** control.
- Install and update Folio on Linux with one command via the self-hosted Flatpak repository or `install-linux.sh`, and run Folio natively on Windows 10 and 11 as standalone `Folio.exe` (with Winget release support).
- Read wrapped LaTeX prose as whole sentences with continuous highlighting, restore independent reading and listening positions per file, import UTF-8 Piper voices on any platform, cancel audiobook exports promptly, and receive release & post-update notices.

## 0.1.0

First public source release for Linux desktops.

- Read the original PDF with synchronized sentence highlighting, selection playback, and continuous page-by-page narration.
- Listen with four offline Kokoro English voices or import a compatible Piper model.
- Recognize scanned pages locally and export chaptered M4B audiobooks.
- Open Folio from the app menu or a PDF's **Open With** menu. The desktop entry and application icon identify the reader in the dock.
