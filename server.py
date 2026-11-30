"""Local server for menu-tree-management.html, storing data in SQLite.

    python server.py                  -> http://127.0.0.1:8765

Standard library only. menu.db is created from the four JSON files on the first run;
later runs reuse it and never re-import. To start over, move menu.db away and run again.
Listens on 127.0.0.1 only (this computer), with no login.
"""
import argparse
import json
import os
import re
import sqlite3
import sys
import webbrowser
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAGE = HERE / "menu-tree-management.html"
MAX_BODY = 10 * 1024 * 1024

# table -> columns in the same order as the JSON files. "i" = integer, "t" = text.
# The *name tables have no unique key on purpose: the source data repeats permissionitemnameid.
SCHEMA = {
    "permissiongroup": {
        "permissiongroupid": "i", "permissioncategoryid": "i", "permissiongrouptype": "i",
        "permissiongrouporder": "i", "permissiongroupicon": "t", "permissiongroupparam": "t",
        "permissiongrouptranslate": "t", "permissiongroupcontroller": "t", "deleted": "i",
        "hideselectmenu": "i",
    },
    "permissiongroupname": {
        "permissiongroupnameid": "i", "permissiongroupid": "i", "permissiongroupname": "t",
        "langid": "i",
    },
    "permissionitem": {
        "permissionitemid": "i", "permissiongroupid": "i", "permissionitemparam": "t",
        "permissionitemtranslate": "t", "permissionitemcontroller": "t", "permissionitemurl": "t",
        "permissionitemorder": "i", "permissionitemidparent": "i", "permissionitemassign": "i",
        "permissionshoptype": "t", "permissionfeature": "i", "remark": "t", "systemedition": "i",
        "programtypeid": "i", "deleted": "i", "permissionitemicon": "t",
    },
    "permissionitemname": {
        "permissionitemnameid": "i", "permissionitemid": "i", "permissionitemname": "t",
        "langid": "i",
    },
}
UNIQUE = {"permissiongroup": "permissiongroupid", "permissionitem": "permissionitemid"}

# Blue Card settings page: one row. column -> (default, minimum). Defaults follow the reference screen.
BLUECARD = {
    "enabled": (1, 0),
    "url": ("https://lmsapi.private.orcloudapp.pttor.com", None),
    "timeout_default": (15, 1),
    "timeout_insert_transpos": (15, 1),
    "timeout_3": (15, 1),
    "timeout_4": (15, 1),
    "earn_retry": (2, 0),
    "settlement_retry": (2, 0),
    "settlement_lookback_days": (60, 0),
    "store_forward_interval": (1200, 1),
}
MAX_SETTING = 999999


class BadData(ValueError):
    pass


def check_tables(tables):
    """Reject anything that SQLite would silently convert or drop."""
    if not isinstance(tables, dict) or set(tables) != set(SCHEMA):
        raise BadData("ต้องมีข้อมูลครบ 4 ตาราง")
    for name, cols in SCHEMA.items():
        rows = tables[name]
        if not isinstance(rows, list):
            raise BadData(f"{name}: ต้องเป็น array")
        for n, row in enumerate(rows, 1):
            if not isinstance(row, dict) or set(row) != set(cols):
                raise BadData(f"{name} แถว {n}: ชื่อคอลัมน์ไม่ตรงกับโครงสร้าง")
            for col, kind in cols.items():
                value = row[col]
                if value is not None and type(value) is not (int if kind == "i" else str):
                    raise BadData(f"{name} แถว {n} คอลัมน์ {col}: ชนิดข้อมูลไม่ถูกต้อง ({value!r})")


def connect(db):
    return closing(sqlite3.connect(db, timeout=10, isolation_level=None))


def check_bluecard(settings):
    if not isinstance(settings, dict) or set(settings) != set(BLUECARD):
        raise BadData("ข้อมูลตั้งค่า Blue Card ไม่ครบหรือมีฟิลด์เกิน")
    for key, (default, minimum) in BLUECARD.items():
        value = settings[key]
        if type(value) is not type(default):
            raise BadData(f"{key}: ชนิดข้อมูลไม่ถูกต้อง")
        if minimum is not None and not minimum <= value <= (1 if key == "enabled" else MAX_SETTING):
            raise BadData(f"{key}: ค่าอยู่นอกช่วงที่รับได้")
    url = settings["url"]
    if len(url) > 500 or (url and not re.fullmatch(r"https?://[^\s]+", url)):
        raise BadData("url: ต้องขึ้นต้นด้วย http:// หรือ https:// และไม่มีช่องว่าง")
    if settings["enabled"] and not url:
        raise BadData("url: ต้องระบุเมื่ออนุญาตให้ใช้ Blue Card")


def ensure_bluecard(db):
    """Create the settings table in new and existing databases; never overwrites saved values."""
    cols = ", ".join(f"{k} {'TEXT' if isinstance(d, str) else 'INTEGER'} NOT NULL" for k, (d, _) in BLUECARD.items())
    with connect(db) as con:
        con.execute("BEGIN IMMEDIATE")
        con.execute(
            f"CREATE TABLE IF NOT EXISTS bluecard_setting (id INTEGER PRIMARY KEY CHECK (id = 1), {cols}, "
            "version INTEGER NOT NULL, saved_at TEXT NOT NULL)"
        )
        marks = ",".join("?" * len(BLUECARD))
        con.execute(
            f"INSERT OR IGNORE INTO bluecard_setting (id, {','.join(BLUECARD)}, version, saved_at) "
            f"VALUES (1, {marks}, 1, datetime('now','localtime'))",
            [d for d, _ in BLUECARD.values()],
        )
        con.execute("COMMIT")


def load_bluecard(db):
    with connect(db) as con:
        con.row_factory = sqlite3.Row
        row = dict(con.execute("SELECT * FROM bluecard_setting WHERE id = 1").fetchone())
    return {"version": row["version"], "saved_at": row["saved_at"], "settings": {k: row[k] for k in BLUECARD}}


def save_bluecard(db, version, settings):
    """Returns (saved, current_version)."""
    check_bluecard(settings)
    with connect(db) as con:
        con.execute("BEGIN IMMEDIATE")
        current = con.execute("SELECT version FROM bluecard_setting WHERE id = 1").fetchone()[0]
        if version != current:
            con.execute("ROLLBACK")
            return False, current
        sets = ", ".join(f"{k} = ?" for k in BLUECARD)
        con.execute(
            f"UPDATE bluecard_setting SET {sets}, version = ?, saved_at = datetime('now','localtime') WHERE id = 1",
            [*(settings[k] for k in BLUECARD), current + 1],
        )
        con.execute("COMMIT")
    return True, current + 1


def write_rows(con, tables):
    for name, cols in SCHEMA.items():
        con.execute(f"DELETE FROM {name}")
        marks = ",".join("?" * len(cols))
        con.executemany(
            f"INSERT INTO {name} ({','.join(cols)}) VALUES ({marks})",
            [[row[c] for c in cols] for row in tables[name]],
        )


def create_db(db, source):
    tables = {}
    for name in SCHEMA:
        tables[name] = json.loads((source / f"{name}.json").read_text(encoding="utf-8-sig"))
    check_tables(tables)

    # Build under a temporary name so a failed import never leaves a half-made database.
    tmp = db.with_name(db.name + ".tmp")
    tmp.unlink(missing_ok=True)
    with connect(tmp) as con:
        con.execute("BEGIN")
        for name, cols in SCHEMA.items():
            defs = [f"{c} {'INTEGER' if k == 'i' else 'TEXT'}" for c, k in cols.items()]
            if name in UNIQUE:
                defs.append(f"UNIQUE ({UNIQUE[name]})")
            con.execute(f"CREATE TABLE {name} ({', '.join(defs)})")
        con.execute("CREATE TABLE meta (version INTEGER NOT NULL, saved_at TEXT NOT NULL)")
        con.execute("INSERT INTO meta VALUES (1, datetime('now','localtime'))")
        write_rows(con, tables)
        con.execute("COMMIT")
    os.replace(tmp, db)


def backup_db(db):
    target = db.with_name(db.name + ".bak")
    with connect(db) as src, connect(target) as dst:
        src.backup(dst)
    return target


def load(db):
    with connect(db) as con:
        con.row_factory = sqlite3.Row
        con.execute("BEGIN")  # one consistent snapshot across all tables
        version = con.execute("SELECT version FROM meta").fetchone()[0]
        tables = {
            name: [dict(r) for r in con.execute(f"SELECT {','.join(cols)} FROM {name} ORDER BY rowid")]
            for name, cols in SCHEMA.items()
        }
        con.execute("COMMIT")
    return {"version": version, "tables": tables}


def save(db, version, tables):
    """Replace all rows in one transaction. Returns (saved, current_version)."""
    check_tables(tables)
    with connect(db) as con:
        con.execute("BEGIN IMMEDIATE")
        current = con.execute("SELECT version FROM meta").fetchone()[0]
        if version != current:  # someone else saved since this page loaded
            con.execute("ROLLBACK")
            return False, current
        write_rows(con, tables)  # on error, closing without COMMIT rolls everything back
        con.execute("UPDATE meta SET version = ?, saved_at = datetime('now','localtime')", (current + 1,))
        con.execute("COMMIT")
    return True, current + 1


class Handler(BaseHTTPRequestHandler):
    db: Path

    def reply(self, status, body=b"", kind="application/json; charset=utf-8"):
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def local_host(self):
        # Blocks other websites that point their own domain name at 127.0.0.1.
        port = self.server.server_address[1]
        if self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return True
        self.reply(403, {"error": "forbidden host"})
        return False

    def do_GET(self):
        if not self.local_host():
            return
        path = self.path.split("?")[0]
        try:
            if path in ("/", "/" + PAGE.name):
                self.reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif path == "/api/data":
                self.reply(200, load(self.db))
            elif path == "/api/bluecard":
                self.reply(200, load_bluecard(self.db))
            elif path == "/favicon.ico":
                self.reply(204)
            else:
                self.reply(404, {"error": "not found"})
        except (OSError, sqlite3.Error) as e:
            self.reply(500, {"error": str(e)})

    def do_PUT(self):
        if not self.local_host():
            return
        routes = {"/api/data": (save, "tables"), "/api/bluecard": (save_bluecard, "settings")}
        if self.path not in routes:
            return self.reply(404, {"error": "not found"})
        # A JSON content type cannot be sent cross-site without a CORS preflight, which is not allowed here.
        if self.headers.get_content_type() != "application/json":
            return self.reply(415, {"error": "ต้องส่งเป็น application/json"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= MAX_BODY:
                return self.reply(413, {"error": "ขนาดข้อมูลไม่ถูกต้อง"})
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise BadData("รูปแบบข้อมูลไม่ถูกต้อง")
            store, field = routes[self.path]
            saved, version = store(self.db, body.get("version"), body.get(field))
        except (BadData, json.JSONDecodeError, sqlite3.IntegrityError, OverflowError) as e:
            return self.reply(400, {"error": str(e)})
        except (ValueError, sqlite3.Error) as e:
            return self.reply(500, {"error": str(e)})
        if not saved:
            return self.reply(409, {"error": "conflict", "version": version})
        print(f"saved {self.path} version {version}")
        self.reply(200, {"version": version})

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    # On Windows, address reuse would let a second copy bind the same port without an error.
    allow_reuse_address = False


def main():
    ap = argparse.ArgumentParser(description="Menu Tree Management + SQLite")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--db", type=Path, default=HERE / "menu.db")
    ap.add_argument("--source", type=Path, default=HERE, help="folder of the 4 JSON files (first run only)")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    try:
        server = Server(("127.0.0.1", args.port), Handler)
    except OSError as e:
        sys.exit(f"เปิด port {args.port} ไม่ได้ (อาจมี server เปิดอยู่แล้ว หรือใช้ --port อื่น): {e}")

    db = args.db.resolve()
    try:
        if db.exists():
            print(f"ใช้ฐานข้อมูลเดิม: {db}")
            print(f"สำรองก่อนเริ่มใช้งานไว้ที่: {backup_db(db)}")
        else:
            create_db(db, args.source)
            print(f"สร้างฐานข้อมูลใหม่จาก JSON: {db}")
        ensure_bluecard(db)  # after the backup, so menu.db.bak is the state before any change
    except (OSError, ValueError, sqlite3.Error) as e:
        sys.exit(f"เตรียมฐานข้อมูลไม่สำเร็จ: {e}")

    Handler.db = db
    url = f"http://127.0.0.1:{args.port}/"
    print(f"เปิดใช้งานที่ {url}  (กด Ctrl+C เพื่อหยุด)")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("หยุด server แล้ว")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
