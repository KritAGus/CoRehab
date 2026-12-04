"""Read backend/.env into the environment (used by test_server.py and llm_scenarios.py)."""
import os

ENV_INFO = {"file": None, "keys": []}


def load_env(path):
    """Read KEY=value lines from backend/.env (never committed: .env is in .gitignore).
    Copes with Windows Notepad files (BOM, CRLF, UTF-16), quotes, spaces and 'export KEY=...'."""
    if not os.path.isfile(path):
        return
    raw = open(path, "rb").read()
    text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig", errors="replace")
    ENV_INFO["file"] = path
    for line in text.splitlines():
        line = line.strip().lstrip("\ufeff")
        if line.lower().startswith("export "):
            line = line[7:].strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'").strip()
        if v and not os.environ.get(k):          # a value in .env wins over an empty variable
            os.environ[k] = v
            ENV_INFO["keys"].append(k)
