"""Create a trusted admin account from a controlled terminal, not an HTTP endpoint."""
import getpass
import re

from app.account_store import create_trusted_admin, init_db


def main():
    init_db()
    email = input("Admin email: ").strip().lower()
    password = getpass.getpass("Admin password (minimum 12 characters): ")
    confirm = getpass.getpass("Confirm password: ")
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise SystemExit("A valid email address is required.")
    if len(password) < 12 or len(password) > 256 or password != confirm:
        raise SystemExit("Passwords must match and be 12–256 characters.")
    try:
        account = create_trusted_admin(email, password)
    except Exception as exc:
        raise SystemExit(f"Could not create admin (email may already exist): {exc}")
    print(f"Created administrator account {account['email']} ({account['id']}).")
    print("Set is_verified=1 for this trusted provisioned admin; no public admin signup exists.")
    from app.account_store import connect
    with connect() as db:
        db.execute("UPDATE accounts SET is_verified=1 WHERE id=?", (account["id"],))


if __name__ == "__main__":
    main()
