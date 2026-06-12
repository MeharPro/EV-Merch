import os
import time
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Any, Optional

from flask import Flask, render_template, request, redirect, url_for, jsonify, send_from_directory, abort, session
from dotenv import load_dotenv

# Image generation utility from existing script
from main import generate_latest, NAME as DEFAULT_BACK_NAME

# ---- Database layer (Turso libsql preferred, fallback to local sqlite) ----
load_dotenv()
HAS_LIBSQL = False
try:
    from libsql_client import create_client, AuthToken  # type: ignore
except Exception:
    import sqlite3  # type: ignore
else:
    # Enable libsql only when both env vars are provided
    HAS_LIBSQL = bool(os.environ.get("TURSO_DATABASE_URL") and os.environ.get("TURSO_AUTH_TOKEN"))

DB_URL = os.environ.get("TURSO_DATABASE_URL")
DB_TOKEN = os.environ.get("TURSO_AUTH_TOKEN")

class DB:
    def __init__(self) -> None:
        # Prefer Turso only when properly configured; otherwise use local sqlite
        if HAS_LIBSQL:
            try:
                self.client = create_client(url=DB_URL, auth_token=AuthToken(DB_TOKEN))
                self.kind = "libsql"
            except Exception as e:
                # If Turso is configured but connection fails, do not silently fall back
                raise RuntimeError(f"Failed to connect to Turso libsql: {e}")
        else:
            import sqlite3  # type: ignore
            self.conn = sqlite3.connect("local.db", check_same_thread=False)
            self.conn.row_factory = sqlite3.Row
            self.kind = "sqlite"
        self._init_schema()

    def _init_schema(self) -> None:
        create_sql = """
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL,
            phone TEXT NOT NULL,
            back_text TEXT NOT NULL,
            size TEXT NOT NULL DEFAULT 'M',
            status TEXT NOT NULL DEFAULT 'pending',
            generated_image_path TEXT,
            created_at TEXT NOT NULL
        )
        """
        if self.kind == "libsql":
            self.client.execute(create_sql)
            # Migrate: ensure size column exists
            info = self.client.execute("PRAGMA table_info(orders)")
            cols = [row["name"] if isinstance(row, dict) else row[1] for row in info.rows]
            if "size" not in cols:
                self.client.execute("ALTER TABLE orders ADD COLUMN size TEXT NOT NULL DEFAULT 'M'")
        else:
            cur = self.conn.cursor()
            cur.execute(create_sql)
            # Migrate: ensure size column exists
            cur.execute("PRAGMA table_info(orders)")
            cols = [r[1] for r in cur.fetchall()]
            if "size" not in cols:
                cur.execute("ALTER TABLE orders ADD COLUMN size TEXT NOT NULL DEFAULT 'M'")
            self.conn.commit()

    def insert_order(self, full_name: str, email: str, phone: str, back_text: str, size: str) -> int:
        created_at = datetime.utcnow().isoformat()
        if self.kind == "libsql":
            self.client.execute(
                "INSERT INTO orders (full_name, email, phone, back_text, size, status, created_at) VALUES (?, ?, ?, ?, ?, 'pending', ?)",
                [full_name, email, phone, back_text, size, created_at],
            )
            # libsql doesn't return lastrowid directly; fetch last inserted id
            row = self.client.execute("SELECT last_insert_rowid() AS id").rows[0]
            return int(row["id"] if isinstance(row, dict) else row[0])
        else:
            cur = self.conn.cursor()
            cur.execute(
                "INSERT INTO orders (full_name, email, phone, back_text, size, status, created_at) VALUES (?, ?, ?, ?, ?, 'pending', ?)",
                (full_name, email, phone, back_text, size, created_at),
            )
            self.conn.commit()
            return int(cur.lastrowid)

    def list_orders(self) -> List[Dict[str, Any]]:
        if self.kind == "libsql":
            res = self.client.execute(
                "SELECT id, full_name, email, phone, back_text, size, status, generated_image_path, created_at FROM orders ORDER BY id DESC"
            )
            rows = []
            for r in res.rows:
                # rows may be dict-like depending on client; handle both dict/tuple
                if isinstance(r, dict):
                    rows.append(r)
                else:
                    rows.append({
                        "id": r[0], "full_name": r[1], "email": r[2], "phone": r[3],
                        "back_text": r[4], "size": r[5], "status": r[6], "generated_image_path": r[7],
                        "created_at": r[8],
                    })
            return rows
        else:
            cur = self.conn.cursor()
            cur.execute(
                "SELECT id, full_name, email, phone, back_text, size, status, generated_image_path, created_at FROM orders ORDER BY id DESC"
            )
            rows = cur.fetchall()
            return [dict(r) for r in rows]

    def get_order(self, order_id: int) -> Optional[Dict[str, Any]]:
        if self.kind == "libsql":
            res = self.client.execute(
                "SELECT id, full_name, email, phone, back_text, size, status, generated_image_path, created_at FROM orders WHERE id = ?",
                [order_id],
            )
            if not res.rows:
                return None
            r = res.rows[0]
            if isinstance(r, dict):
                return r
            return {
                "id": r[0], "full_name": r[1], "email": r[2], "phone": r[3],
                "back_text": r[4], "size": r[5], "status": r[6], "generated_image_path": r[7],
                "created_at": r[8],
            }
        else:
            cur = self.conn.cursor()
            cur.execute(
                "SELECT id, full_name, email, phone, back_text, size, status, generated_image_path, created_at FROM orders WHERE id = ?",
                (order_id,),
            )
            r = cur.fetchone()
            return dict(r) if r else None

    def mark_generated(self, order_id: int, image_path: str) -> None:
        if self.kind == "libsql":
            self.client.execute(
                "UPDATE orders SET status = 'generated', generated_image_path = ? WHERE id = ?",
                [image_path, order_id],
            )
        else:
            cur = self.conn.cursor()
            cur.execute(
                "UPDATE orders SET status = 'generated', generated_image_path = ? WHERE id = ?",
                (image_path, order_id),
            )
            self.conn.commit()


db = DB()

# ---- Flask app ----
app = Flask(__name__)
# Session/secret key for admin auth
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", os.urandom(24))
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")

BASE_DIR = Path(__file__).parent
IS_VERCEL = os.environ.get("VERCEL") == "1"
WRITABLE_ROOT = Path("/tmp") if IS_VERCEL else BASE_DIR
LATEST_DIR = WRITABLE_ROOT / "latest"
OUT_DIR = WRITABLE_ROOT / "out"

@app.route("/")
def index():
    # Ensure default images exist at first load
    try:
        if not (LATEST_DIR / "0_back.png").exists() or not (LATEST_DIR / "1_front.png").exists():
            generate_latest(DEFAULT_BACK_NAME)
    except Exception:
        # If generation fails, continue; client-side preview will attempt again
        pass
    # Start with current latest images and default name from generator script
    back_src = url_for("latest_file", filename="0_back.png") + f"?t={int(time.time())}"
    front_src = url_for("latest_file", filename="1_front.png") + f"?t={int(time.time())}"
    return render_template("index.html",
                           back_src=back_src,
                           front_src=front_src,
                           default_back_text=DEFAULT_BACK_NAME)

@app.route("/order", methods=["POST"])
def create_order():
    full_name = request.form.get("full_name", "").strip()
    email = request.form.get("email", "").strip()
    phone = request.form.get("phone", "").strip()
    back_text = request.form.get("back_text", "").strip().upper()
    size = request.form.get("size", "M").strip().upper()

    if size not in {"S", "M", "L", "XL"}:
        size = "M"

    if not (full_name and email and phone and back_text and size):
        # Basic validation
        return redirect(url_for("index"))

    order_id = db.insert_order(full_name, email, phone, back_text, size)
    return redirect(url_for("confirm", order_id=order_id))

@app.route("/confirm")
def confirm():
    order_id = request.args.get("order_id", type=int)
    order = db.get_order(order_id) if order_id else None
    return render_template("confirm.html", order_id=order_id, order=order)

@app.route("/preview", methods=["POST"])
def preview():
    data = request.get_json(silent=True) or {}
    text = str(data.get("back_text", "")).strip().upper()
    if not text:
        return jsonify({"error": "back_text required"}), 400
    # Generate preview into latest/0_back.png and refresh 1_front.png as constant
    latest_back_path = generate_latest(text)
    # Cache-bust the browser image sources
    ts = f"?t={int(time.time())}"
    back_url = url_for("latest_file", filename=latest_back_path.name) + ts
    front_url = url_for("latest_file", filename="1_front.png") + ts
    return jsonify({"back_url": back_url, "front_url": front_url})

# ---- Admin ----
@app.route("/admin", methods=["GET", "POST"])
def admin():
    error = None
    # Handle login submission
    if request.method == "POST":
        pwd = request.form.get("password", "")
        if ADMIN_PASSWORD and pwd == ADMIN_PASSWORD:
            session["is_admin"] = True
            return redirect(url_for("admin"))
        else:
            error = "Invalid password"
    # If not authenticated, show login form
    if not session.get("is_admin"):
        return render_template("admin_login.html", error=error)
    # Authenticated: show dashboard
    orders = db.list_orders()
    return render_template("admin.html", orders=orders)

@app.route("/admin/order/<int:order_id>/generate", methods=["POST"])
def admin_generate(order_id: int):
    if not session.get("is_admin"):
        return redirect(url_for("admin"))
    order = db.get_order(order_id)
    if not order:
        abort(404)
    text = str(order["back_text"]).strip().upper()
    # Generate and save to out/<text>.png as well as refresh latest/
    generate_latest(text)
    image_path = str((OUT_DIR / f"{text}.png").as_posix())
    db.mark_generated(order_id, image_path)
    return redirect(url_for("admin"))

@app.route("/admin/order/<int:order_id>/generate-download", methods=["POST"])
def admin_generate_download(order_id: int):
    if not session.get("is_admin"):
        return redirect(url_for("admin"))
    order = db.get_order(order_id)
    if not order:
        abort(404)
    text = str(order["back_text"]).strip().upper()
    latest_path = generate_latest(text)  # also writes to OUT_DIR/<text>.png
    out_path = OUT_DIR / f"{text}.png"
    file_path = out_path if out_path.exists() else latest_path
    return send_from_directory(file_path.parent, file_path.name, as_attachment=True, download_name=f"{text}.png")

# ---- Admin auth: logout ----
@app.route("/admin/logout")
def admin_logout():
    session.pop("is_admin", None)
    return redirect(url_for("admin"))

# ---- Static file serving for generated assets ----
@app.route("/latest/<path:filename>")
def latest_file(filename: str):
    # Serve from latest/ directory
    return send_from_directory(LATEST_DIR, filename)

@app.route("/out/<path:filename>")
def out_file(filename: str):
    # Serve final generated files if needed
    return send_from_directory(OUT_DIR, filename)

@app.route("/download/<path:filename>")
def download_file(filename: str):
    # Force download of generated files
    return send_from_directory(OUT_DIR, filename, as_attachment=True, download_name=filename)

if __name__ == "__main__":
    # Development server
    app.run(debug=True, host="127.0.0.1", port=5000)
