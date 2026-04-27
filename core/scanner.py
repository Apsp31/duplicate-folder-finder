"""
Directory scanner that builds recursive folder fingerprints.

Algorithm
---------
1. Walk the tree with os.walk, skipping hidden/system entries.
2. Hash every file in a thread pool (uses FileHasher's SQLite cache).
3. Build recursive file sets bottom-up: each folder's set is its own direct
   files plus the (prefixed) sets of its direct children.  This is O(total_files)
   rather than O(folders × files).
4. Return a FolderFingerprint for every directory that has at least *min_files*
   files (recursively).

FileRecord equality is (rel_path, size, hash) so two folders match a record
only when the same content lives at the same relative path inside each.
"""
import os
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .hasher import FileHasher

# ── Hidden / system filter ────────────────────────────────────────────────────

_SKIP_NAMES: frozenset[str] = frozenset({
    ".DS_Store", "Thumbs.db", "desktop.ini",
    "$RECYCLE.BIN", "System Volume Information",
    "pagefile.sys", "hiberfil.sys", "swapfile.sys",
    ".Spotlight-V100", ".Trashes", ".fseventsd",
})


def _is_hidden_or_system(path: Path) -> bool:
    name = path.name
    if name.startswith(".") or name in _SKIP_NAMES:
        return True
    if sys.platform == "win32":
        try:
            import ctypes
            attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
            if attrs != 0xFFFFFFFF and (attrs & 0x02 or attrs & 0x04):  # HIDDEN | SYSTEM
                return True
        except Exception:
            pass
    return False


# ── Data types ────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class FileRecord:
    """Immutable record for a single file within a folder tree."""
    rel_path: str   # forward-slash relative path from the folder root
    size: int
    hash: str


@dataclass
class FolderFingerprint:
    path: Path
    files: frozenset   # frozenset[FileRecord]
    total_size: int

    @property
    def file_count(self) -> int:
        return len(self.files)


# ── Scanner ───────────────────────────────────────────────────────────────────

class FolderScanner:
    def __init__(self, hasher: FileHasher):
        self._hasher = hasher
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def scan(
        self,
        root: Path,
        progress_cb: Callable[[str, int, int], None] | None = None,
        min_files: int = 2,
        num_workers: int = 4,
    ) -> list[FolderFingerprint]:
        """Scan *root* and return fingerprints for all qualifying sub-folders."""
        self._cancel = False
        root = root.resolve()

        # ── Phase 1: discover all files ───────────────────────────────────────
        if progress_cb:
            progress_cb("Discovering files…", 0, 0)

        all_files: list[Path] = []
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            if self._cancel:
                return []
            dp = Path(dirpath)
            dirnames[:] = [d for d in dirnames if not _is_hidden_or_system(dp / d)]
            for fname in filenames:
                fp = dp / fname
                if not _is_hidden_or_system(fp):
                    all_files.append(fp)

        total = len(all_files)
        if progress_cb:
            progress_cb(f"Hashing {total:,} files…", 0, total)

        # ── Phase 2: hash all files (parallel) ────────────────────────────────
        # folder_direct[parent_dir] = list of FileRecord(filename, size, hash)
        folder_direct: dict[Path, list[FileRecord]] = defaultdict(list)
        done = 0

        def _hash_one(fp: Path):
            h = self._hasher.hash_file(fp)
            if h is None:
                return None, None
            try:
                size = fp.stat().st_size
            except OSError:
                return None, None
            return fp.parent, FileRecord(fp.name, size, h)

        workers = max(1, min(num_workers, total or 1))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_hash_one, fp): fp for fp in all_files}
            for future in as_completed(futures):
                if self._cancel:
                    pool.shutdown(wait=False, cancel_futures=True)
                    return []
                done += 1
                if progress_cb and done % 100 == 0:
                    progress_cb(f"Hashing files… {done:,}/{total:,}", done, total)
                parent, record = future.result()
                if record is not None:
                    folder_direct[parent].append(record)

        # ── Phase 3: build recursive file sets bottom-up ─────────────────────
        if progress_cb:
            progress_cb("Building folder fingerprints…", 0, 0)

        # Collect every directory up to (and including) root.
        all_dirs: set[Path] = set(folder_direct.keys())
        for d in list(all_dirs):
            p = d
            while True:
                all_dirs.add(p)
                if p == root:
                    break
                p = p.parent

        # Map parent → direct children (within our dir set).
        children: dict[Path, list[Path]] = defaultdict(list)
        for d in all_dirs:
            if d != root:
                children[d.parent].append(d)

        # Process deepest directories first so children are ready for parents.
        sorted_dirs = sorted(all_dirs, key=lambda p: len(p.parts), reverse=True)
        accumulated: dict[Path, list[FileRecord]] = {}

        for d in sorted_dirs:
            if self._cancel:
                return []
            records: list[FileRecord] = list(folder_direct.get(d, []))
            for child in children.get(d, []):
                prefix = child.name + "/"
                for r in accumulated.get(child, []):
                    records.append(FileRecord(prefix + r.rel_path, r.size, r.hash))
            accumulated[d] = records

        # ── Phase 4: build FolderFingerprint objects ──────────────────────────
        fingerprints: list[FolderFingerprint] = []
        for d, records in accumulated.items():
            if len(records) < min_files:
                continue
            fingerprints.append(FolderFingerprint(
                path=d,
                files=frozenset(records),
                total_size=sum(r.size for r in records),
            ))

        if progress_cb:
            progress_cb(
                f"Fingerprinted {len(fingerprints):,} folders", total, total
            )
        return fingerprints
