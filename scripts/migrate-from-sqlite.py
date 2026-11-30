"""Migrate current data from local SQLite (menu.db) into Supabase via RPC.

Usage:
    SUPABASE_URL=https://xxxx.supabase.co SUPABASE_SECRET_KEY=sb_secret_... python scripts/migrate-from-sqlite.py
"""
import json
import os
import sqlite3
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
DB_PATH = HERE / "menu.db"

TABLES = {
    "permissiongroup": [
        "permissiongroupid", "permissioncategoryid", "permissiongrouptype",
        "permissiongrouporder", "permissiongroupicon", "permissiongroupparam",
        "permissiongrouptranslate", "permissiongroupcontroller", "deleted",
        "hideselectmenu",
    ],
    "permissiongroupname": [
        "permissiongroupnameid", "permissiongroupid", "permissiongroupname", "langid",
    ],
    "permissionitem": [
        "permissionitemid", "permissiongroupid", "permissionitemparam",
        "permissionitemtranslate", "permissionitemcontroller", "permissionitemurl",
        "permissionitemorder", "permissionitemidparent", "permissionitemassign",
        "permissionshoptype", "permissionfeature", "remark", "systemedition",
        "programtypeid", "deleted", "permissionitemicon",
    ],
    "permissionitemname": [
        "permissionitemnameid", "permissionitemid", "permissionitemname", "langid",
    ],
}

BLUECARD_COLS = [
    "enabled", "url", "timeout_default", "timeout_insert_transpos",
    "timeout_3", "timeout_4", "earn_retry", "settlement_retry",
    "settlement_lookback_days", "store_forward_interval",
]


def call_rpc(base_url: str, secret_key: str, fn: str, payload: dict):
    url = f"{base_url.rstrip('/')}/rest/v1/rpc/{fn}"
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "apikey": secret_key,
            "Authorization": f"Bearer {secret_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"RPC {fn} failed (HTTP {e.code}): {body}") from e


def main():
    base_url = os.environ.get("SUPABASE_URL", "").strip()
    secret_key = (
        os.environ.get("SUPABASE_SECRET_KEY")
        or os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
        or ""
    ).strip()

    if not base_url or not secret_key:
        sys.exit("Please set SUPABASE_URL and SUPABASE_SECRET_KEY environment variables.")
    if not DB_PATH.exists():
        sys.exit(f"SQLite database not found: {DB_PATH}")

    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        meta_version = con.execute("SELECT version FROM meta").fetchone()["version"]
        tables = {
            name: [
                dict(r)
                for r in con.execute(f"SELECT {','.join(cols)} FROM {name} ORDER BY rowid")
            ]
            for name, cols in TABLES.items()
        }
        bc_row = dict(con.execute("SELECT * FROM bluecard_setting WHERE id = 1").fetchone())
    finally:
        con.close()

    print("Loaded from SQLite:")
    for name, rows in tables.items():
        print(f"  {name}: {len(rows)} rows")
    print(f"  meta.version: {meta_version}")
    print(f"  bluecard_setting.version: {bc_row['version']}")

    res_data = call_rpc(
        base_url,
        secret_key,
        "menu_save_data",
        {"p_version": 0, "p_tables": tables, "p_force_version": meta_version},
    )
    print("Uploaded menu tables ->", res_data)

    bc_settings = {k: bc_row[k] for k in BLUECARD_COLS}
    res_bc = call_rpc(
        base_url,
        secret_key,
        "menu_save_bluecard",
        {"p_version": 0, "p_settings": bc_settings, "p_force_version": bc_row["version"]},
    )
    print("Uploaded bluecard_setting ->", res_bc)

    verify_data = call_rpc(base_url, secret_key, "menu_load_data", {})
    verify_bc = call_rpc(base_url, secret_key, "menu_load_bluecard", {})
    print("Verified Supabase data:")
    print(f"  version: {verify_data['version']}")
    for name in TABLES:
        print(f"  {name}: {len(verify_data['tables'][name])} rows")
    print(f"  bluecard_setting: version={verify_bc['version']}, url={verify_bc['settings']['url']}")


if __name__ == "__main__":
    main()
