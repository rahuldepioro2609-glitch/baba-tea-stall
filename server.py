import json
import os
import sqlite3
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "baba_tea.db")
SEED_PATH = os.path.join(BASE_DIR, "menu.json")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS menu_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            price INTEGER NOT NULL,
            description TEXT NOT NULL,
            rating REAL NOT NULL,
            bestseller INTEGER NOT NULL DEFAULT 0,
            veg INTEGER NOT NULL DEFAULT 1,
            image_url TEXT NOT NULL DEFAULT '',
            customizable INTEGER NOT NULL DEFAULT 0,
            in_stock INTEGER NOT NULL DEFAULT 1
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_code TEXT NOT NULL,
            customer_name TEXT NOT NULL,
            customer_phone TEXT NOT NULL,
            order_mode TEXT NOT NULL,
            table_or_address TEXT NOT NULL,
            payment_method TEXT NOT NULL,
            items_json TEXT NOT NULL,
            subtotal INTEGER NOT NULL,
            discount INTEGER NOT NULL,
            total INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'Placed',
            created_at INTEGER NOT NULL
        )
        """
    )
    count = cur.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0]
    if count == 0 and os.path.exists(SEED_PATH):
        with open(SEED_PATH, encoding="utf-8") as f:
            seed_items = json.load(f)
        cur.executemany(
            """
            INSERT INTO menu_items (name, category, price, description, rating, bestseller, veg, image_url, customizable, in_stock)
            VALUES (:name, :category, :price, :description, :rating, :bestseller, :veg, :image_url, :customizable, :in_stock)
            """,
            seed_items,
        )
    conn.commit()
    conn.close()


class BabaTeaHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=BASE_DIR, **kwargs)

    def _send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path.endswith("/api/menu"):
            conn = get_db()
            rows = conn.execute("SELECT * FROM menu_items ORDER BY id ASC").fetchall()
            conn.close()
            self._send_json({"items": [dict(r) for r in rows]})
            return
        if parsed.path.endswith("/api/orders"):
            conn = get_db()
            rows = conn.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 50").fetchall()
            conn.close()
            orders = []
            for r in rows:
                d = dict(r)
                d["items"] = json.loads(d.pop("items_json"))
                orders.append(d)
            self._send_json({"orders": orders})
            return
        if parsed.path == "/":
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path.endswith("/api/orders"):
            try:
                data = self._read_json()
                items = data.get("items", [])
                if not items:
                    self._send_json({"error": "Cart is empty"}, status=400)
                    return
                subtotal = sum(int(i["price"]) * int(i["qty"]) for i in items)
                total = subtotal
                now = int(time.time())
                order_code = f"BTS-{now % 10000:04d}"

                conn = get_db()
                cur = conn.cursor()
                cur.execute(
                    """
                    INSERT INTO orders (
                        order_code, customer_name, customer_phone, order_mode,
                        table_or_address, payment_method, items_json,
                        subtotal, discount, total, status, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 'Placed', ?)
                    """,
                    (
                        order_code,
                        (data.get("customer_name") or "Guest").strip(),
                        (data.get("customer_phone") or "").strip(),
                        data.get("order_mode") or "Delivery",
                        (data.get("table_or_address") or "").strip(),
                        data.get("payment_method") or "UPI",
                        json.dumps(items, ensure_ascii=False),
                        subtotal,
                        total,
                        now,
                    ),
                )
                order_id = cur.lastrowid
                conn.commit()
                row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
                conn.close()
                out = dict(row)
                out["items"] = json.loads(out.pop("items_json"))
                self._send_json({"order": out}, status=201)
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if parsed.path.endswith("/api/orders/status"):
            try:
                data = self._read_json()
                order_id = int(data["id"])
                status = data["status"]
                if status not in ("Placed", "Preparing", "Ready", "Delivered", "Cancelled"):
                    self._send_json({"error": "Invalid status"}, status=400)
                    return
                conn = get_db()
                conn.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
                conn.commit()
                conn.close()
                self._send_json({"ok": True})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if parsed.path.endswith("/api/menu/toggle"):
            try:
                data = self._read_json()
                item_id = int(data["id"])
                in_stock = 1 if data.get("in_stock") else 0
                conn = get_db()
                conn.execute("UPDATE menu_items SET in_stock = ? WHERE id = ?", (in_stock, item_id))
                conn.commit()
                conn.close()
                self._send_json({"ok": True})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        self._send_json({"error": "Not found"}, status=404)


if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", "5050"))
    server = ThreadingHTTPServer(("0.0.0.0", port), BabaTeaHandler)
    print(f"Baba Tea Stall Order App running on port {port}")
    server.serve_forever()
