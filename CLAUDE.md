# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Running the app

```bash
pip install -r requirements.txt
python main.py
```

## Building a portable single-file executable

```bash
pip install pyinstaller
pyinstaller build.spec
# Output: dist/duplicate-folder-finder  (Linux)
#         dist/duplicate-folder-finder.exe  (Windows)
```

## Architecture

```
core/hasher.py      FileHasher — xxhash file hashing with a persistent SQLite cache
                    (~/.duplicate-finder/hash_cache.db). Thread-safe via threading.local
                    connections + WAL mode.

core/scanner.py     FolderScanner.scan() — walks a directory tree (skipping hidden/system
                    entries), hashes files in a ThreadPoolExecutor, then builds recursive
                    FolderFingerprint objects bottom-up in O(total_files) time.
                    Each fingerprint is a frozenset[FileRecord(rel_path, size, hash)].

core/comparator.py  find_duplicates() — pairwise Jaccard similarity on fingerprint sets.
                    Skips ancestor/descendant pairs. Groups matches with union-find.
                    Filters each group to top-level folders only. Returns DuplicateGroup
                    list sorted by total size.

core/trash.py       TrashManager — moves folders to ~/.duplicate-finder/trash/<uuid>/
                    with a JSON manifest for restore. Supports restore() and
                    permanently_delete().

gui/main_window.py  QMainWindow with a QTabWidget (Scan / Results / Trash tabs).
gui/scan_page.py    Directory picker, threshold slider (50–100%), thread-count spinner,
                    progress bar. Runs scanning in a QThread (_ScanWorker).
gui/results_page.py Group list (left) + pair list + folder tree (right). "Resolve" opens
                    DetailDialog.
gui/detail_dialog.py Three-column diff (only-A | common | only-B). Keep A/B radio buttons,
                    optional merge checkbox. Calls TrashManager on confirm.
gui/trash_dialog.py Table of trashed items. Restore and permanently-delete actions.
```

## Key design decisions

- **Similarity**: Jaccard index on `frozenset[FileRecord]`. Two records match when
  `(rel_path, size, hash)` are identical — same content at the same relative path.
- **Top-level only**: after grouping, any folder whose ancestor is also in the group
  is filtered out so only the outermost duplicates are reported.
- **Merge option**: when trashing, unique files from the discarded folder can be
  copied into the kept folder first (same relative paths, no overwrites).
- **Cache invalidation**: cache key is `(resolved_path, mtime, size)`. Stale entries
  accumulate harmlessly; `FileHasher.prune_stale()` cleans them on demand.
- **Thread count**: default 4 workers. For spinning disks use 1 (sequential I/O is
  faster on HDDs); for NVMe SSDs use 8+.

## Runtime data locations

| Purpose | Path |
|---|---|
| Hash cache | `~/.duplicate-finder/hash_cache.db` |
| Trash storage | `~/.duplicate-finder/trash/<uuid>/` |
| Trash manifest | `~/.duplicate-finder/trash_manifest.json` |
