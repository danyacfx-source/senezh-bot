"""Check the running Discord client via the local panel, without sending messages."""
import json
import sqlite3
from pathlib import Path
from urllib.request import ProxyHandler, build_opener


def main():
    opener = build_opener(ProxyHandler({}))
    with opener.open("http://127.0.0.1:17890/api/status", timeout=4) as response:
        state = json.load(response)
    if not (state.get("ok") and state.get("bot_online") and state.get("guild_id")):
        raise SystemExit("Discord client or guild not ready")
    database = Path("/app/data/senezh.db")
    connection = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=1)
    try:
        for table in ("tickets", "vacations", "tempvoice", "panel"):
            connection.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
    finally:
        connection.close()


if __name__ == "__main__":
    main()
