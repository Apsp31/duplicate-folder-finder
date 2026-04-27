"""
Safe deletion with restore support.

Trashed folders are moved to ~/.duplicate-finder/trash/<uuid>/.
A JSON manifest at ~/.duplicate-finder/trash_manifest.json records metadata
needed for restore.
"""
import json
import shutil
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

APP_DIR = Path.home() / ".duplicate-finder"
TRASH_DIR = APP_DIR / "trash"
MANIFEST_FILE = APP_DIR / "trash_manifest.json"


@dataclass
class TrashEntry:
    id: str
    original_path: str
    trashed_at: str      # ISO-8601
    trash_path: str
    size_bytes: int
    file_count: int


class TrashManager:
    def __init__(self):
        TRASH_DIR.mkdir(parents=True, exist_ok=True)
        self._entries: dict[str, TrashEntry] = {}
        self._load()

    # ── Persistence ───────────────────────────────────────────────────────────

    def _load(self) -> None:
        if not MANIFEST_FILE.exists():
            return
        try:
            data = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
            self._entries = {k: TrashEntry(**v) for k, v in data.items()}
        except Exception:
            self._entries = {}

    def _save(self) -> None:
        MANIFEST_FILE.write_text(
            json.dumps({k: asdict(v) for k, v in self._entries.items()}, indent=2),
            encoding="utf-8",
        )

    # ── Public API ────────────────────────────────────────────────────────────

    def move_to_trash(self, folder: Path) -> TrashEntry:
        """Move *folder* into the app trash. Returns the new TrashEntry."""
        folder = folder.resolve()
        entry_id = str(uuid.uuid4())
        dest = TRASH_DIR / entry_id

        total_size = 0
        file_count = 0
        for f in folder.rglob("*"):
            if f.is_file():
                try:
                    total_size += f.stat().st_size
                    file_count += 1
                except OSError:
                    pass

        shutil.move(str(folder), str(dest))

        entry = TrashEntry(
            id=entry_id,
            original_path=str(folder),
            trashed_at=datetime.now().isoformat(timespec="seconds"),
            trash_path=str(dest),
            size_bytes=total_size,
            file_count=file_count,
        )
        self._entries[entry_id] = entry
        self._save()
        return entry

    def restore(self, entry_id: str) -> tuple[bool, str]:
        """
        Restore a trashed folder to its original location.
        Returns (success, message).
        """
        entry = self._entries.get(entry_id)
        if not entry:
            return False, "Entry not found in manifest."

        src = Path(entry.trash_path)
        dst = Path(entry.original_path)

        if not src.exists():
            return False, "Trashed folder is missing from trash storage."
        if dst.exists():
            return False, f"Cannot restore — original path already occupied:\n{dst}"

        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        del self._entries[entry_id]
        self._save()
        return True, str(dst)

    def permanently_delete(self, entry_id: str) -> bool:
        """Permanently delete a trashed item. Returns True on success."""
        entry = self._entries.get(entry_id)
        if not entry:
            return False
        src = Path(entry.trash_path)
        if src.exists():
            shutil.rmtree(src, ignore_errors=True)
        del self._entries[entry_id]
        self._save()
        return True

    def list_entries(self) -> list[TrashEntry]:
        return sorted(self._entries.values(), key=lambda e: e.trashed_at, reverse=True)

    def get_entry(self, entry_id: str) -> TrashEntry | None:
        return self._entries.get(entry_id)
