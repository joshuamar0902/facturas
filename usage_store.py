"""Contador de uso diario en SQLite: sobrevive reinicios y es atómico entre peticiones.

Para varios servidores a la vez cambia esto por Redis o PostgreSQL (misma interfaz).
"""
import sqlite3
import threading
from datetime import date
from pathlib import Path


class UsageStore:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS usage (dia TEXT, ident TEXT, n INTEGER NOT NULL, PRIMARY KEY (dia, ident))"
        )
        self._lock = threading.Lock()
        self.purge_old()

    def used(self, ident: str) -> int:
        with self._lock:
            row = self._db.execute(
                "SELECT n FROM usage WHERE dia=? AND ident=?", (date.today().isoformat(), ident)
            ).fetchone()
        return row[0] if row else 0

    def reserve(self, ident: str, amount: int, limit: int) -> tuple[bool, int]:
        """Suma `amount` si no se pasa de `limit`. Regresa (ok, usados_después)."""
        dia = date.today().isoformat()
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                row = self._db.execute("SELECT n FROM usage WHERE dia=? AND ident=?", (dia, ident)).fetchone()
                current = row[0] if row else 0
                if current + amount > limit:
                    self._db.execute("ROLLBACK")
                    return False, current
                self._db.execute(
                    "INSERT INTO usage (dia, ident, n) VALUES (?, ?, ?) "
                    "ON CONFLICT(dia, ident) DO UPDATE SET n = n + excluded.n",
                    (dia, ident, amount),
                )
                self._db.execute("COMMIT")
                return True, current + amount
            except Exception:
                self._db.execute("ROLLBACK")
                raise

    def purge_old(self):
        with self._lock:
            self._db.execute("DELETE FROM usage WHERE dia < ?", (date.today().isoformat(),))
