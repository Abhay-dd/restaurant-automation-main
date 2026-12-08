"""Save the database password into backend/.env without showing it anywhere.

Run from the project folder:  python3 backend/scripts/set_db_password.py

Asks twice with hidden typing, replaces the DB_PASSWORD= line in backend/.env and leaves every other line as it
was. The password is never printed, logged or written anywhere else. Standard library only.
"""
import getpass
import os
import sys
import tempfile
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
RISKY = {" ": "spaces", "#": "#", '"': "quotes", "'": "quotes", "\\": "backslashes", "\t": "tabs"}


def risky_characters(password: str) -> list[str]:
    return sorted({name for ch, name in RISKY.items() if ch in password})


def replace_password_line(text: str, password: str) -> str | None:
    """Return text with the DB_PASSWORD line replaced, or None if there is no such line."""
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        if line.lstrip().startswith("DB_PASSWORD="):
            ending = line[len(line.rstrip("\r\n")):] or "\n"
            lines[i] = f"DB_PASSWORD={password}{ending}"
            return "".join(lines)
    return None


def save(path: Path, text: str) -> None:
    """Write atomically, keeping the file private to you (mode 600)."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".env.tmp-")
    try:
        with os.fdopen(fd, "w", newline="") as f:
            f.write(text)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def main() -> int:
    if not ENV_FILE.exists():
        print(f"Could not find {ENV_FILE}. Nothing was changed.")
        return 1
    password = getpass.getpass("Supabase DB password: ")
    if not password:
        print("No password typed. Nothing was changed.")
        return 1
    if getpass.getpass("Supabase DB password again: ") != password:
        print("The two passwords do not match. Nothing was changed.")
        return 1
    if risky := risky_characters(password):
        print(f"Warning: the password contains {', '.join(risky)}, which .env files can misread.")
        print("Safer: reset it in Supabase (Project Settings > Database > Reset database password)")
        print("to letters and numbers only, then run this script again.")
        if input("Save it anyway? [y/N]: ").strip().lower() != "y":
            print("Nothing was changed.")
            return 1
    updated = replace_password_line(ENV_FILE.read_text(), password)
    if updated is None:
        print("backend/.env has no DB_PASSWORD= line. Nothing was changed.")
        return 1
    save(ENV_FILE, updated)
    print("Saved.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
