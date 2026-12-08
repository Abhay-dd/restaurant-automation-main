"""scripts/set_db_password.py: only the DB_PASSWORD line changes."""
from scripts.set_db_password import replace_password_line, risky_characters, save


def test_replaces_only_the_password_line(tmp_path):
    text = "# comment\nDB_HOST=h\nDB_PASSWORD=\nDB_NAME=postgres\nJWT_SECRET=x\n"
    out = replace_password_line(text, "Abc123xyz")
    assert out == "# comment\nDB_HOST=h\nDB_PASSWORD=Abc123xyz\nDB_NAME=postgres\nJWT_SECRET=x\n"
    assert replace_password_line("DB_PASSWORD=old", "new") == "DB_PASSWORD=new\n"
    assert replace_password_line("DB_HOST=h\n", "new") is None
    env = tmp_path / ".env"
    save(env, out)
    assert env.read_text() == out and env.stat().st_mode & 0o777 == 0o600


def test_flags_characters_env_files_misread():
    assert risky_characters("Abc123xyz") == []
    assert risky_characters('a b#c"d\\') == ["#", "backslashes", "quotes", "spaces"]
