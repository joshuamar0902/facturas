"""Administración de cuentas desde la terminal.

Uso:
  python admin.py lista
  python admin.py plan correo@cliente.com pro 30        # activa Pro por 30 días (se suma si ya lo tenía)
  python admin.py plan correo@cliente.com despacho      # Despacho sin vencimiento
  python admin.py plan correo@cliente.com gratis        # lo regresa a Gratis
  python admin.py password correo@cliente.com NuevaClave123
  python admin.py borrar correo@cliente.com

En Render: Shell del servicio > python admin.py ...  (usa el mismo DB_PATH que la app).
"""
import os
import sys
from pathlib import Path

from accounts import AccountError, AccountStore, effective_plan

DB_PATH = os.getenv("DB_PATH", str(Path(__file__).parent / "data" / "usage.db"))


def main(argv: list[str]) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # consola de Windows
    except (AttributeError, ValueError):
        pass
    if not argv:
        print(__doc__)
        return 1
    store = AccountStore(DB_PATH)
    cmd, args = argv[0], argv[1:]
    try:
        if cmd == "lista":
            rows = store.list_users()
            print(f"{'id':>4}  {'correo':<36} {'plan':<9} {'vence':<11} creado")
            for r in rows:
                plan = effective_plan(r)
                print(f"{r['id']:>4}  {r['email']:<36} {plan:<9} {r['plan_hasta'] or '—':<11} {r['creado'][:10]}")
            print(f"\n{len(rows)} cuenta(s)")
        elif cmd == "plan" and len(args) in (2, 3):
            dias = int(args[2]) if len(args) == 3 else None
            r = store.set_plan(args[0], args[1], dias)
            print(f"OK: {r['email']} → {r['plan']}" + (f" hasta {r['plan_hasta']}" if r["plan_hasta"] else " (sin vencimiento)"))
        elif cmd == "password" and len(args) == 2:
            r = store.by_email(args[0])
            if not r:
                raise AccountError(f"No existe la cuenta {args[0]}")
            store.set_password(r["id"], args[1])
            print(f"OK: contraseña cambiada para {r['email']} (se cerraron sus sesiones)")
        elif cmd == "borrar" and len(args) == 1:
            r = store.by_email(args[0])
            if not r:
                raise AccountError(f"No existe la cuenta {args[0]}")
            store.delete_user(r["id"])
            print(f"OK: cuenta {r['email']} borrada")
        else:
            print(__doc__)
            return 1
    except (AccountError, ValueError) as e:
        print(f"Error: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
