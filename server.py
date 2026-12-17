import json
import os
import sqlite3
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "baba_tea.db")
SEED_PATH = os.path.join(BASE_DIR, "menu.json")
KITCHEN_PIN = os.environ.get("KITCHEN_PIN", "1234")

ALLOWED_STATIC_FILES = {
    "/",
    "/index.html",
    "/styles.css",
    "/app.js",
    "/manifest.json",
    "/sw.js",
    "/menu.json",
}
BLOCKED_EXTENSIONS = (".py", ".db", ".sqlite", ".yaml", ".yml", ".log", ".env", ".sh", ".md")


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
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
        if length > 100_000:
            raise ValueError("Payload too large")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def _require_kitchen_pin(self):
        pin = (self.headers.get("X-Kitchen-Pin") or "").strip()
        if pin != KITCHEN_PIN:
            self._send_json({"error": "Unauthorized: valid Kitchen PIN required"}, status=401)
            return False
        return True

    def _is_safe_static_path(self, path):
        if ".." in path or "/." in path:
            return False
        lower = path.lower()
        if lower.endswith(BLOCKED_EXTENSIONS):
            return False
        if path in ALLOWED_STATIC_FILES:
            return True
        if path.startswith("/images/") and not path.endswith("/"):
            return True
        return False

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path.endswith("/api/menu"):
            conn = get_db()
            rows = conn.execute("SELECT * FROM menu_items ORDER BY id ASC").fetchall()
            conn.close()
            self._send_json({"items": [dict(r) for r in rows]})
            return

        if path.endswith("/api/orders"):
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

        if not self._is_safe_static_path(path):
            self._send_json({"error": "Not found"}, status=404)
            return

        if path == "/":
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path.endswith("/api/kitchen/verify"):
            try:
                data = self._read_json()
                pin = str(data.get("pin") or "").strip()
                if pin == KITCHEN_PIN:
                    self._send_json({"ok": True})
                else:
                    self._send_json({"error": "Incorrect PIN"}, status=401)
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/orders"):
            try:
                data = self._read_json()
                raw_items = data.get("items", [])
                if not isinstance(raw_items, list) or not raw_items:
                    self._send_json({"error": "Cart is empty"}, status=400)
                    return

                customer_name = str(data.get("customer_name") or "").strip()
                customer_phone = str(data.get("customer_phone") or "").strip()
                table_or_address = str(data.get("table_or_address") or "").strip()
                order_mode = str(data.get("order_mode") or "Delivery").strip()
                payment_method = str(data.get("payment_method") or "UPI").strip()

                if not customer_name or not customer_phone or not table_or_address:
                    self._send_json({"error": "Name, phone, and address/table are required"}, status=400)
                    return
                if order_mode not in ("Delivery", "Dine-In", "Takeaway"):
                    order_mode = "Delivery"
                if payment_method not in ("UPI", "Cash", "Card"):
                    payment_method = "UPI"

                conn = get_db()
                cur = conn.cursor()

                # Server-side price, existence, stock, and quantity verification
                verified_items = []
                subtotal = 0
                for entry in raw_items:
                    item_id = int(entry.get("id", 0))
                    qty = int(entry.get("qty", 0))
                    if qty < 1 or qty > 50:
                        conn.close()
                        self._send_json({"error": "Invalid item quantity (must be 1-50)"}, status=400)
                        return
                    row = cur.execute(
                        "SELECT id, name, price, in_stock FROM menu_items WHERE id = ?",
                        (item_id,),
                    ).fetchone()
                    if not row:
                        conn.close()
                        self._send_json({"error": f"Menu item {item_id} not found"}, status=400)
                        return
                    if not row["in_stock"]:
                        conn.close()
                        self._send_json({"error": f"{row['name']} is currently out of stock"}, status=400)
                        return
                    note = str(entry.get("note") or "").strip()[:120]
                    unit_price = int(row["price"])
                    subtotal += unit_price * qty
                    verified_items.append({
                        "id": row["id"],
                        "name": row["name"],
                        "price": unit_price,
                        "qty": qty,
                        "note": note,
                    })

                total = subtotal
                now = int(time.time())
                order_code = f"BTS-{now % 10000:04d}"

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
                        customer_name[:80],
                        customer_phone[:20],
                        order_mode,
                        table_or_address[:200],
                        payment_method,
                        json.dumps(verified_items, ensure_ascii=False),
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

        if path.endswith("/api/orders/status"):
            if not self._require_kitchen_pin():
                return
            try:
                data = self._read_json()
                order_id = int(data["id"])
                status = data["status"]
                if status not in ("Placed", "Preparing", "Ready", "Delivered", "Cancelled"):
                    self._send_json({"error": "Invalid status"}, status=400)
                    return
                conn = get_db()
                cur = conn.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
                conn.commit()
                updated = cur.rowcount
                conn.close()
                if not updated:
                    self._send_json({"error": "Order not found"}, status=404)
                    return
                self._send_json({"ok": True})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/menu/toggle"):
            if not self._require_kitchen_pin():
                return
            try:
                data = self._read_json()
                item_id = int(data["id"])
                in_stock = 1 if data.get("in_stock") else 0
                conn = get_db()
                cur = conn.execute("UPDATE menu_items SET in_stock = ? WHERE id = ?", (in_stock, item_id))
                conn.commit()
                updated = cur.rowcount
                conn.close()
                if not updated:
                    self._send_json({"error": "Menu item not found"}, status=404)
                    return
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
