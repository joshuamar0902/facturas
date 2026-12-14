"""Cuentas de usuario: registro, inicio de sesión, sesiones y llaves de API (SQLite, solo stdlib).

- Contraseñas con scrypt (sal aleatoria por usuario).
- Sesiones y llaves de API se guardan como hash SHA-256: si alguien roba la base, no puede usarlas.
- El plan de cada usuario se activa con `python admin.py plan correo@x.com pro 30`
  (o, más adelante, desde el webhook de Stripe / Mercado Pago llamando a `set_plan`).
"""
import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[a-zA-Z]{2,24}$")
SESSION_DAYS = 30
PLANES_VALIDOS = ("gratis", "pro", "despacho")


class AccountError(ValueError):
    """Error que se puede mostrar tal cual al usuario."""


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def _hash_pw(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${dk.hex()}"


def _check_pw(password: str, stored: str) -> bool:
    try:
        _, salt, _dk = stored.split("$")
    except ValueError:
        return False
    return hmac.compare_digest(_hash_pw(password, bytes.fromhex(salt)), stored)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def validate_password(pw: str):
    if len(pw or "") < 8:
        raise AccountError("La contraseña debe tener al menos 8 caracteres.")
    if len(pw) > 200:
        raise AccountError("La contraseña es demasiado larga.")


class AccountStore:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                nombre TEXT NOT NULL DEFAULT '',
                pw TEXT NOT NULL,
                plan TEXT NOT NULL DEFAULT 'gratis',
                plan_hasta TEXT,
                api_key_hash TEXT UNIQUE,
                api_key_hint TEXT,
                creado TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expira TEXT NOT NULL
            );
        """)
        self._lock = threading.Lock()
        self.purge_sessions()

    # ------------------------------------------------------------ helpers
    def _q(self, sql: str, args=()):
        with self._lock:
            return self._db.execute(sql, args)

    @staticmethod
    def public(row) -> dict | None:
        if row is None:
            return None
        return {
            "id": row["id"], "email": row["email"], "nombre": row["nombre"],
            "plan": effective_plan(row), "plan_contratado": row["plan"], "plan_hasta": row["plan_hasta"],
            "llave_hint": row["api_key_hint"], "creado": row["creado"],
        }

    # ------------------------------------------------------------ usuarios
    def create_user(self, email: str, password: str, nombre: str = "") -> dict:
        email = normalize_email(email)
        if not EMAIL_RE.match(email):
            raise AccountError("Escribe un correo válido.")
        validate_password(password)
        nombre = (nombre or "").strip()[:80]
        try:
            cur = self._q("INSERT INTO users (email, nombre, pw, creado) VALUES (?, ?, ?, ?)",
                          (email, nombre, _hash_pw(password), _now().isoformat(timespec="seconds")))
        except sqlite3.IntegrityError:
            raise AccountError("Ya existe una cuenta con ese correo. Inicia sesión.")
        return self.get(cur.lastrowid)

    def get(self, user_id: int):
        return self._q("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()

    def by_email(self, email: str):
        return self._q("SELECT * FROM users WHERE email=?", (normalize_email(email),)).fetchone()

    def authenticate(self, email: str, password: str):
        row = self.by_email(email)
        if row is None:
            _hash_pw(password or "x")  # mismo tiempo de respuesta exista o no el correo
            return None
        return row if _check_pw(password or "", row["pw"]) else None

    def set_password(self, user_id: int, password: str):
        validate_password(password)
        self._q("UPDATE users SET pw=? WHERE id=?", (_hash_pw(password), user_id))
        self._q("DELETE FROM sessions WHERE user_id=?", (user_id,))

    def set_plan(self, email: str, plan: str, dias: int | None = None):
        if plan not in PLANES_VALIDOS:
            raise AccountError(f"Plan inválido: {plan}")
        row = self.by_email(email)
        if row is None:
            raise AccountError(f"No existe la cuenta {email}")
        hasta = None
        if plan != "gratis" and dias:
            # Si ya tenía el plan vigente, se suma a partir de su vencimiento.
            base = date.today()
            if row["plan"] == plan and row["plan_hasta"] and date.fromisoformat(row["plan_hasta"]) > base:
                base = date.fromisoformat(row["plan_hasta"])
            hasta = (base + timedelta(days=dias)).isoformat()
        self._q("UPDATE users SET plan=?, plan_hasta=? WHERE id=?", (plan, hasta, row["id"]))
        return self.get(row["id"])

    def list_users(self):
        return self._q("SELECT * FROM users ORDER BY id").fetchall()

    def delete_user(self, user_id: int):
        self._q("DELETE FROM sessions WHERE user_id=?", (user_id,))
        self._q("DELETE FROM users WHERE id=?", (user_id,))

    # ------------------------------------------------------------ llaves de API
    def new_api_key(self, user_id: int) -> str:
        key = "fx_" + secrets.token_urlsafe(24)
        self._q("UPDATE users SET api_key_hash=?, api_key_hint=? WHERE id=?", (_sha(key), key[:5] + "…" + key[-4:], user_id))
        return key

    def by_api_key(self, key: str):
        if not key:
            return None
        return self._q("SELECT * FROM users WHERE api_key_hash=?", (_sha(key.strip()),)).fetchone()

    # ------------------------------------------------------------ sesiones
    def new_session(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        expira = (_now() + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")
        self._q("INSERT INTO sessions (token_hash, user_id, expira) VALUES (?, ?, ?)", (_sha(token), user_id, expira))
        return token

    def by_session(self, token: str | None):
        if not token:
            return None
        return self._q(
            "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash=? AND s.expira > ?",
            (_sha(token), _now().isoformat(timespec="seconds")),
        ).fetchone()

    def end_session(self, token: str | None):
        if token:
            self._q("DELETE FROM sessions WHERE token_hash=?", (_sha(token),))

    def purge_sessions(self):
        self._q("DELETE FROM sessions WHERE expira <= ?", (_now().isoformat(timespec="seconds"),))


def effective_plan(row) -> str:
    """Plan vigente: si `plan_hasta` ya pasó, vuelve a gratis."""
    if row is None or row["plan"] not in PLANES_VALIDOS:
        return "gratis"
    if row["plan"] != "gratis" and row["plan_hasta"] and date.fromisoformat(row["plan_hasta"]) < date.today():
        return "gratis"
    return row["plan"]
