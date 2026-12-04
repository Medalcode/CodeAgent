import json
import os
import platform
import sqlite3
import threading
import time
from typing import Any

from sdd_contract.task_types import is_lifecycle_transition_allowed, normalize_lifecycle_status


def _resolve_default_db_path() -> str:
    env_path = os.getenv("CODEAGENT_DB_PATH")
    if env_path:
        return env_path

    package_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    workspace_dir = os.path.dirname(package_dir)
    for base_dir in (workspace_dir, package_dir):
        if os.path.exists(os.path.join(base_dir, ".git")) or os.path.exists(os.path.join(base_dir, "AGENTS.md")):
            return os.path.join(base_dir, "codeagent_desktop.db")

    if platform.system() == "Windows":
        appdata = os.environ.get("APPDATA") or os.path.expanduser("~\\AppData\\Roaming")
        target_dir = os.path.join(appdata, "CodeAgent", "database")
    elif platform.system() == "Darwin":
        target_dir = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "CodeAgent", "database")
    else:
        target_dir = os.path.join(os.path.expanduser("~"), ".config", "CodeAgent", "database")

    os.makedirs(target_dir, exist_ok=True)
    return os.path.join(target_dir, "codeagent_desktop.db")

DB_FILE_PATH = _resolve_default_db_path()
_DB_LOCK = threading.Lock()


class DatabaseManager:
    """Gestor de almacenamiento persistente SQLite multihilo seguro para CodeAgent v6.0."""

    def __init__(self, db_path: str = DB_FILE_PATH):
        self.db_path = db_path
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        # WAL mode para lecturas y escrituras multihilo no bloqueantes
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_db(self) -> None:
        with _DB_LOCK, self._get_connection() as conn:
            cursor = conn.cursor()

            # Tabla de Tareas
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                project_path TEXT NOT NULL,
                goal TEXT NOT NULL,
                execution_level TEXT NOT NULL,
                status TEXT NOT NULL,
                current_state TEXT NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );
            """)
            # Additive migration: an attempt is the lease held by one worker.
            # SQLite has no portable ADD COLUMN IF NOT EXISTS syntax.
            columns = {row[1] for row in cursor.execute("PRAGMA table_info(tasks)")}
            if "attempt_id" not in columns:
                cursor.execute("ALTER TABLE tasks ADD COLUMN attempt_id TEXT")

            # Tabla de Checkpoints de Estado
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS checkpoints (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT NOT NULL,
                state TEXT NOT NULL,
                plan TEXT,
                failed_verification_json TEXT,
                replans_count INTEGER DEFAULT 0,
                created_at REAL NOT NULL,
                FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE
            );
            """)

            # Tabla de Eventos (Event Sourcing Stream)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                timestamp REAL NOT NULL,
                FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE
            );
            """)

            # Tabla de Métricas Cuantitativas
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT NOT NULL,
                metric_key TEXT NOT NULL,
                metric_value REAL NOT NULL,
                created_at REAL NOT NULL,
                FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE
            );
            """)

            self._migrate_tasks_table(cursor)
            conn.commit()

    @staticmethod
    def _migrate_tasks_table(cursor: sqlite3.Cursor) -> None:
        """Additive, idempotent migrations for lifecycle/block/attempt fields."""
        cursor.execute("PRAGMA table_info(tasks)")
        existing = {row[1] for row in cursor.fetchall()}
        additions = {
            "attempt_id": "TEXT",
            "execution_generation": "INTEGER NOT NULL DEFAULT 1",
            "block_code": "TEXT",
            "block_description": "TEXT",
            "block_evidence_json": "TEXT",
            "blocked_at": "REAL",
        }
        for column, ddl in additions.items():
            if column not in existing:
                cursor.execute(f"ALTER TABLE tasks ADD COLUMN {column} {ddl}")

    # --- OPERACIONES DE TAREAS ---
    def create_task(
        self,
        task_id: str,
        project_path: str,
        goal: str,
        execution_level: str,
        status: str = "CREATED",
        attempt_id: str | None = None,
    ) -> dict[str, Any]:
        now = time.time()
        with _DB_LOCK, self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO tasks (
                    id, project_path, goal, execution_level, status, current_state,
                    created_at, updated_at, attempt_id, execution_generation
                )
                VALUES (?, ?, ?, ?, ?, 'INIT', ?, ?, ?, 1)
                """,
                (task_id, project_path, goal, execution_level, status, now, now, attempt_id)
            )
            conn.commit()
        return self.get_task(task_id)

    def update_task_status(
        self,
        task_id: str,
        status: str,
        current_state: str | None = None,
        expected_statuses: tuple[str, ...] | None = None,
        expected_attempt_id: str | None = None,
        block_info: dict[str, Any] | None = None,
        clear_block: bool = False,
    ) -> bool:
        """Update task status and return whether the row was actually changed.

        When ``expected_statuses`` is provided the update is a compare-and-set:
        it only applies if the persisted status is still one of the expected
        values. ``expected_attempt_id`` prevents stale workers from a previous
        execution generation from overwriting a resumed task.
        """
        target = normalize_lifecycle_status(status)
        if target is None:
            return False
        now = time.time()
        with _DB_LOCK, self._get_connection() as conn:
            cursor = conn.cursor()
            row = cursor.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if not row:
                return False
            current = row[0]
            if not is_lifecycle_transition_allowed(current, target) and current != status:
                return False
            block_clause = ""
            block_args: tuple[Any, ...] = ()
            if block_info and target.value == "BLOCKED":
                block_clause = (
                    ", block_code = ?, block_description = ?, block_evidence_json = ?, blocked_at = ?"
                )
                block_args = (
                    block_info.get("code"),
                    block_info.get("description"),
                    json.dumps(block_info.get("evidence"), ensure_ascii=False)
                    if block_info.get("evidence") is not None else None,
                    now,
                )
            elif clear_block:
                block_clause = (
                    ", block_code = NULL, block_description = NULL, block_evidence_json = NULL, blocked_at = NULL"
                )
            attempt_clause = " AND attempt_id = ?" if expected_attempt_id is not None else ""
            attempt_args: tuple[Any, ...] = (expected_attempt_id,) if expected_attempt_id is not None else ()
            if expected_statuses:
                placeholders = ", ".join("?" for _ in expected_statuses)
                if current_state:
                    cursor.execute(
                        f"UPDATE tasks SET status = ?, current_state = ?, updated_at = ?{block_clause} "
                        f"WHERE id = ? AND status IN ({placeholders}){attempt_clause}",
                        (status, current_state, now, *block_args, task_id, *expected_statuses, *attempt_args),
                    )
                else:
                    cursor.execute(
                        f"UPDATE tasks SET status = ?, updated_at = ?{block_clause} "
                        f"WHERE id = ? AND status IN ({placeholders}){attempt_clause}",
                        (status, now, *block_args, task_id, *expected_statuses, *attempt_args),
                    )
            elif current_state:
                cursor.execute(
                    f"UPDATE tasks SET status = ?, current_state = ?, updated_at = ?{block_clause} "
                    f"WHERE id = ?{attempt_clause}",
                    (status, current_state, now, *block_args, task_id, *attempt_args)
                )
            else:
                cursor.execute(
                    f"UPDATE tasks SET status = ?, updated_at = ?{block_clause} WHERE id = ?{attempt_clause}",
                    (status, now, *block_args, task_id, *attempt_args)
                )
            changed = cursor.rowcount > 0
            conn.commit()
            return changed

    def claim_task_attempt(self, task_id: str, attempt_id: str, expected_statuses: tuple[str, ...]) -> bool:
        """Atomically grant a new worker ownership of a recoverable task."""
        now = time.time()
        placeholders = ", ".join("?" for _ in expected_statuses)
        with _DB_LOCK, self._get_connection() as conn:
            cursor = conn.execute(
                f"UPDATE tasks SET status = 'RUNNING', attempt_id = ?, updated_at = ?, "
                f"block_code = NULL, block_description = NULL, block_evidence_json = NULL, blocked_at = NULL "
                f"WHERE id = ? AND status IN ({placeholders})",
                (attempt_id, now, task_id, *expected_statuses),
            )
            conn.commit()
            return cursor.rowcount > 0

    def finalize_task_attempt(
        self, *, task_id: str, attempt_id: str, status: str, checkpoint_state: str,
        checkpoint_plan: str | None, failed_verification: dict | None, replans_count: int,
        event_type: str, event_payload: dict[str, Any],
        block_info: dict[str, Any] | None = None,
    ) -> bool:
        """Commit terminal state, recovery evidence and event as one SQLite transaction."""
        if status not in {"COMPLETED", "FAILED", "BLOCKED", "CANCELLED"}:
            raise ValueError(f"not a terminal task status: {status}")
        now = time.time()
        failed_json = json.dumps(failed_verification, ensure_ascii=False) if failed_verification else None
        block_clause = ""
        block_args: tuple[Any, ...] = ()
        if status == "BLOCKED" and block_info:
            block_clause = (
                ", block_code = ?, block_description = ?, block_evidence_json = ?, blocked_at = ?"
            )
            block_args = (
                block_info.get("code"),
                block_info.get("description"),
                json.dumps(block_info.get("evidence"), ensure_ascii=False)
                if block_info.get("evidence") is not None else None,
                now,
            )
        with _DB_LOCK, self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                f"UPDATE tasks SET status = ?, current_state = ?, updated_at = ?{block_clause} "
                "WHERE id = ? AND status = 'RUNNING' AND attempt_id = ?",
                (status, checkpoint_state, now, *block_args, task_id, attempt_id),
            )
            if cursor.rowcount != 1:
                conn.rollback()
                return False
            cursor.execute(
                "INSERT INTO checkpoints (task_id, state, plan, failed_verification_json, replans_count, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (task_id, checkpoint_state, checkpoint_plan, failed_json, replans_count, now),
            )
            cursor.execute(
                "INSERT INTO events (task_id, event_type, payload_json, timestamp) VALUES (?, ?, ?, ?)",
                (task_id, event_type, json.dumps(event_payload, ensure_ascii=False), now),
            )
            conn.commit()
            return True

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
            row = cursor.fetchone()
            if not row:
                return None
            return dict(row)

    def list_tasks(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,))
            rows = cursor.fetchall()
            return [dict(r) for r in rows]

    # --- OPERACIONES DE CHECKPOINTS ---
    def save_checkpoint(self, task_id: str, state: str, plan: str | None, failed_verification: dict | None, replans_count: int) -> int:
        now = time.time()
        failed_json = json.dumps(failed_verification, ensure_ascii=False) if failed_verification else None
        with _DB_LOCK, self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO checkpoints (task_id, state, plan, failed_verification_json, replans_count, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (task_id, state, plan, failed_json, replans_count, now)
            )
            conn.commit()
            return cursor.lastrowid

    def get_latest_checkpoint(self, task_id: str) -> dict[str, Any] | None:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM checkpoints WHERE task_id = ? ORDER BY id DESC LIMIT 1", (task_id,))
            row = cursor.fetchone()
            if not row:
                return None
            data = dict(row)
            if data.get("failed_verification_json"):
                try:
                    data["failed_verification"] = json.loads(data["failed_verification_json"])
                except Exception:
                    data["failed_verification"] = None
            return data

    # --- OPERACIONES DE EVENTOS (EVENT SOURCING) ---
    def record_event(self, task_id: str, event_type: str, payload: dict[str, Any]) -> int:
        now = time.time()
        payload_json = json.dumps(payload, ensure_ascii=False)
        with _DB_LOCK, self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO events (task_id, event_type, payload_json, timestamp)
                VALUES (?, ?, ?, ?)
                """,
                (task_id, event_type, payload_json, now)
            )
            conn.commit()
            return cursor.lastrowid

    def get_task_events(self, task_id: str, since_id: int = 0) -> list[dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM events WHERE task_id = ? AND id > ? ORDER BY id ASC",
                (task_id, since_id)
            )
            rows = cursor.fetchall()
            events = []
            for r in rows:
                item = dict(r)
                try:
                    item["payload"] = json.loads(item["payload_json"])
                except Exception:
                    item["payload"] = {}
                events.append(item)
            return events


_global_db_manager: DatabaseManager | None = None

def get_db_manager() -> DatabaseManager:
    global _global_db_manager
    current_env_path = os.getenv("CODEAGENT_DB_PATH")
    target_path = current_env_path if current_env_path else DB_FILE_PATH
    if _global_db_manager is None or _global_db_manager.db_path != target_path:
        _global_db_manager = DatabaseManager(db_path=target_path)
    return _global_db_manager
