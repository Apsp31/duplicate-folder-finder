"""
Folder similarity analysis.

Steps
-----
1. Compare every non-ancestor/descendant pair using Jaccard similarity on
   their frozenset[FileRecord].  An early-rejection size check skips pairs
   whose file-count ratio could never reach the threshold.
2. Group matching pairs via union-find.
3. Within each group, keep only top-level folders (remove any folder whose
   ancestor is also in the group) — satisfying the "top-level only" requirement.
4. Return groups sorted by total size (largest first).
"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .scanner import FileRecord, FolderFingerprint


@dataclass
class DuplicatePair:
    folder_a: FolderFingerprint
    folder_b: FolderFingerprint
    similarity: float
    common: frozenset      # frozenset[FileRecord] present in both
    only_in_a: frozenset   # frozenset[FileRecord] exclusive to A
    only_in_b: frozenset   # frozenset[FileRecord] exclusive to B


@dataclass
class DuplicateGroup:
    folders: list[FolderFingerprint]
    pairs: list[DuplicatePair]

    @property
    def best_similarity(self) -> float:
        return max((p.similarity for p in self.pairs), default=0.0)

    @property
    def total_size(self) -> int:
        return sum(f.total_size for f in self.folders)


# ── Jaccard ───────────────────────────────────────────────────────────────────

def _jaccard(
    a: FolderFingerprint, b: FolderFingerprint
) -> tuple[float, frozenset, frozenset, frozenset]:
    common = a.files & b.files
    union_size = len(a.files) + len(b.files) - len(common)
    if union_size == 0:
        return 0.0, frozenset(), frozenset(), frozenset()
    return (
        len(common) / union_size,
        common,
        a.files - common,
        b.files - common,
    )


# ── Union-Find ────────────────────────────────────────────────────────────────

class _UF:
    def __init__(self, keys):
        self._p = {k: k for k in keys}

    def find(self, x):
        while self._p[x] != x:
            self._p[x] = self._p[self._p[x]]
            x = self._p[x]
        return x

    def union(self, x, y):
        px, py = self.find(x), self.find(y)
        if px != py:
            self._p[px] = py


# ── Public entry point ────────────────────────────────────────────────────────

def find_duplicates(
    fingerprints: list[FolderFingerprint],
    threshold: float = 0.85,
    progress_cb: Callable[[str, int, int], None] | None = None,
) -> list[DuplicateGroup]:
    """Return duplicate groups where every pair exceeds *threshold* similarity."""
    n = len(fingerprints)
    if n < 2:
        return []

    total_pairs = n * (n - 1) // 2
    if progress_cb:
        progress_cb(f"Comparing {n:,} folders ({total_pairs:,} pairs)…", 0, total_pairs)

    fp_by_path: dict[Path, FolderFingerprint] = {fp.path: fp for fp in fingerprints}
    pairs: list[DuplicatePair] = []
    done = 0

    for i in range(n):
        a = fingerprints[i]
        for j in range(i + 1, n):
            b = fingerprints[j]
            done += 1
            if done % 5000 == 0 and progress_cb:
                progress_cb(
                    f"Comparing folders… {done:,}/{total_pairs:,}", done, total_pairs
                )

            # Skip ancestor/descendant pairs — they share files by definition.
            if a.path.is_relative_to(b.path) or b.path.is_relative_to(a.path):
                continue

            # Early rejection: if counts are too imbalanced, Jaccard can't reach threshold.
            if a.file_count == 0 or b.file_count == 0:
                continue
            if min(a.file_count, b.file_count) / max(a.file_count, b.file_count) < threshold * 0.4:
                continue

            sim, common, only_a, only_b = _jaccard(a, b)
            if sim >= threshold:
                pairs.append(DuplicatePair(a, b, sim, common, only_a, only_b))

    if not pairs:
        if progress_cb:
            progress_cb("No duplicate groups found.", 0, 0)
        return []

    # ── Group via union-find ──────────────────────────────────────────────────
    uf = _UF(fp.path for fp in fingerprints)
    for p in pairs:
        uf.union(p.folder_a.path, p.folder_b.path)

    groups_raw: dict[Path, dict] = {}
    for p in pairs:
        root = uf.find(p.folder_a.path)
        g = groups_raw.setdefault(root, {"paths": set(), "pairs": []})
        g["paths"].add(p.folder_a.path)
        g["paths"].add(p.folder_b.path)
        g["pairs"].append(p)

    # ── Filter to top-level folders only ─────────────────────────────────────
    groups: list[DuplicateGroup] = []
    for raw in groups_raw.values():
        all_paths = raw["paths"]
        top_paths = {
            p for p in all_paths
            if not any(p != q and p.is_relative_to(q) for q in all_paths)
        }
        if len(top_paths) < 2:
            continue

        top_fps = [fp_by_path[p] for p in top_paths if p in fp_by_path]
        top_pairs = [
            p for p in raw["pairs"]
            if p.folder_a.path in top_paths and p.folder_b.path in top_paths
        ]
        if top_pairs:
            groups.append(DuplicateGroup(folders=top_fps, pairs=top_pairs))

    groups.sort(key=lambda g: g.total_size, reverse=True)

    if progress_cb:
        progress_cb(f"Found {len(groups)} duplicate group(s).", total_pairs, total_pairs)
    return groups
