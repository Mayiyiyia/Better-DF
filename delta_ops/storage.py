"""配置持久化（JSON，原子写入 + 备份）。"""

from __future__ import annotations

import json
import shutil
import threading
from pathlib import Path

from .constants import ASSETS_DIR, CAPTURE_DIR, CONFIG_FILE, DATA_DIR, LOG_DIR, TEMPLATE_DIR
from .models import AppData, default_data
from .utils import atomic_write_text, now_iso


class Store:
    """线程安全的数据仓库。配置目录可由环境变量 DELTA_OPS_DATA 覆盖。"""

    def __init__(
        self,
        config_file: Path | None = None,
        template_dir: Path | None = None,
    ) -> None:
        self.config_file = Path(config_file or CONFIG_FILE)
        self.template_dir = Path(template_dir or TEMPLATE_DIR)
        self.backup_file = self.config_file.with_name(self.config_file.stem + ".backup.json")
        self._lock = threading.RLock()
        self._ensure_dirs()

    def _ensure_dirs(self) -> None:
        for path in (
            self.config_file.parent,
            self.template_dir,
            CAPTURE_DIR,
            LOG_DIR,
            ASSETS_DIR,
            DATA_DIR,
        ):
            try:
                path.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass

    def exists(self) -> bool:
        return self.config_file.exists()

    def load(self) -> AppData:
        with self._lock:
            if not self.config_file.exists():
                data = default_data()
                self.save(data)
                return data
            try:
                raw = json.loads(self.config_file.read_text(encoding="utf-8"))
                data = AppData.from_dict(raw)
                if not data.tasks:
                    data.tasks = default_data().tasks
                if not data.selected_task_id or not data.task_by_id(data.selected_task_id):
                    data.selected_task_id = data.tasks[0].id if data.tasks else ""
                return data
            except (json.JSONDecodeError, OSError, ValueError, TypeError):
                if self.backup_file.exists():
                    try:
                        raw = json.loads(self.backup_file.read_text(encoding="utf-8"))
                        return AppData.from_dict(raw)
                    except (json.JSONDecodeError, OSError, ValueError, TypeError):
                        pass
                data = default_data()
                self.save(data)
                return data

    def save(self, data: AppData) -> None:
        with self._lock:
            self._ensure_dirs()
            if self.config_file.exists():
                try:
                    shutil.copy2(self.config_file, self.backup_file)
                except OSError:
                    pass
            payload = data.to_dict()
            payload["saved_at"] = now_iso()
            atomic_write_text(
                self.config_file,
                json.dumps(payload, ensure_ascii=False, indent=2),
            )

    def export_copy(self, data: AppData, destination: Path) -> None:
        atomic_write_text(
            Path(destination),
            json.dumps(data.to_dict(), ensure_ascii=False, indent=2),
        )

    def import_copy(self, source: Path) -> AppData:
        raw = json.loads(Path(source).read_text(encoding="utf-8"))
        return AppData.from_dict(raw)

    def list_templates(self) -> list[Path]:
        if not self.template_dir.exists():
            return []
        files = [
            p
            for p in self.template_dir.iterdir()
            if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".bmp"}
        ]
        return sorted(files, key=lambda p: p.name.lower())

    def template_path(self, name: str) -> Path:
        return self.template_dir / name
