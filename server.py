import csv
import io
import json
import os
import re
import secrets
import sqlite3
import time
from datetime import datetime, timezone, timedelta
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "baba_tea.db")
SEED_PATH = os.path.join(BASE_DIR, "menu.json")
KITCHEN_PIN = os.environ.get("KITCHEN_PIN", "1234")
FAST2SMS_API_KEY = os.environ.get("FAST2SMS_API_KEY", "").strip()
IST = timezone(timedelta(hours=5, minutes=30))

ALLOWED_STATIC_FILES = {
    "/",
    "/index.html",
    "/styles.css",
    "/app.js",
    "/manifest.json",
    "/sw.js",
    "/menu.json",
}
BLOCKED_EXTENSIONS = (".py", ".db", ".sqlite", ".wal", ".shm", ".yaml", ".yml", ".log", ".env", ".sh", ".md")


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def normalize_phone(raw):
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) >= 10:
        digits = digits[-10:]
    if len(digits) == 10 and digits[0] in "6789":
        return digits
    return ""


def send_sms_otp(phone10, otp_code):
    if not FAST2SMS_API_KEY:
        return False, "demo"
    try:
        endpoint = "".join(["https", "://", "www.fast2sms.com/dev/bulkV2"])
        payload = json.dumps({
            "route": "otp",
            "variables_values": otp_code,
            "numbers": phone10,
        }).encode("utf-8")
        req = Request(
            endpoint,
            data=payload,
            headers={
                "authorization": FAST2SMS_API_KEY,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urlopen(req, timeout=8) as resp:
            return resp.status == 200, "sms"
    except Exception:
        return False, "demo"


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
            description TEXT NOT NULL DEFAULT '',
            rating REAL NOT NULL DEFAULT 4.7,
            bestseller INTEGER NOT NULL DEFAULT 0,
            veg INTEGER NOT NULL DEFAULT 1,
            image_url TEXT NOT NULL DEFAULT './images/baba-tea-icon-192.png',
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
            payment_status TEXT NOT NULL DEFAULT 'Pending',
            cooking_instructions TEXT NOT NULL DEFAULT '',
            coupon_code TEXT NOT NULL DEFAULT '',
            items_json TEXT NOT NULL,
            subtotal INTEGER NOT NULL,
            discount INTEGER NOT NULL DEFAULT 0,
            coins_used INTEGER NOT NULL DEFAULT 0,
            coins_earned INTEGER NOT NULL DEFAULT 0,
            delivery_fee INTEGER NOT NULL DEFAULT 0,
            total INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'Placed',
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL DEFAULT 0
        )
        """
    )

    existing_cols = {r[1] for r in cur.execute("PRAGMA table_info(orders)").fetchall()}
    migrations = [
        ("payment_status", "TEXT NOT NULL DEFAULT 'Pending'"),
        ("cooking_instructions", "TEXT NOT NULL DEFAULT ''"),
        ("coupon_code", "TEXT NOT NULL DEFAULT ''"),
        ("coins_used", "INTEGER NOT NULL DEFAULT 0"),
        ("coins_earned", "INTEGER NOT NULL DEFAULT 0"),
        ("delivery_fee", "INTEGER NOT NULL DEFAULT 0"),
        ("updated_at", "INTEGER NOT NULL DEFAULT 0"),
    ]
    for col, col_def in migrations:
        if col not in existing_cols:
            cur.execute(f"ALTER TABLE orders ADD COLUMN {col} {col_def}")

    cur.execute("CREATE INDEX IF NOT EXISTS idx_orders_created ON orders(created_at DESC)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_orders_phone ON orders(customer_phone)")

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            phone TEXT PRIMARY KEY,
            name TEXT NOT NULL DEFAULT '',
            address TEXT NOT NULL DEFAULT '',
            coins INTEGER NOT NULL DEFAULT 25,
            created_at INTEGER NOT NULL,
            last_login INTEGER NOT NULL
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS otp_sessions (
            phone TEXT PRIMARY KEY,
            otp_code TEXT NOT NULL,
            expires_at INTEGER NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            last_sent INTEGER NOT NULL DEFAULT 0
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS auth_tokens (
            token TEXT PRIMARY KEY,
            phone TEXT NOT NULL,
            expires_at INTEGER NOT NULL
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER UNIQUE,
            order_code TEXT NOT NULL DEFAULT '',
            customer_name TEXT NOT NULL DEFAULT '',
            customer_phone TEXT NOT NULL DEFAULT '',
            rating INTEGER NOT NULL,
            comment TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS store_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS coupons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            discount_type TEXT NOT NULL DEFAULT 'percent',
            discount_value INTEGER NOT NULL,
            min_order INTEGER NOT NULL DEFAULT 0,
            max_discount INTEGER NOT NULL DEFAULT 100,
            description TEXT NOT NULL DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1
        )
        """
    )

    default_settings = {
        "store_name": "Foodie Baba",
        "is_open": "1",
        "prep_time": "20–25 mins",
        "delivery_fee": "0",
        "banner_text": "🎉 खुशखबरी! सभी ऑर्डर पर Delivery बिल्कुल FREE है",
        "upi_id": "paytm.s20zz3s@pty",
        "whatsapp_number": "917440872021",
    }
    for k, v in default_settings.items():
        cur.execute("INSERT OR IGNORE INTO store_settings (key, value) VALUES (?, ?)", (k, v))
    cur.execute("UPDATE store_settings SET value = 'Foodie Baba' WHERE key = 'store_name' AND value = 'Baba Tea Stall'")

    if cur.execute("SELECT COUNT(*) FROM coupons").fetchone()[0] == 0:
        cur.executemany(
            """
            INSERT INTO coupons (code, discount_type, discount_value, min_order, max_discount, description, active)
            VALUES (?, ?, ?, ?, ?, ?, 1)
            """,
            [
                ("BABA10", "percent", 10, 100, 50, "10% OFF on orders above ₹100 (up to ₹50)"),
                ("CHAI20", "flat", 20, 150, 20, "Flat ₹20 OFF on orders above ₹150"),
            ],
        )

    if cur.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0] == 0 and os.path.exists(SEED_PATH):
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


def load_store_settings(conn):
    rows = conn.execute("SELECT key, value FROM store_settings").fetchall()
    s = {r["key"]: r["value"] for r in rows}
    rev = conn.execute("SELECT COUNT(*) as cnt, AVG(rating) as avg_r FROM reviews").fetchone()
    avg_rating = round(float(rev["avg_r"]), 1) if rev and rev["cnt"] > 0 else 4.9
    reviews_count = int(rev["cnt"]) if rev else 0
    return {
        "store_name": s.get("store_name", "Foodie Baba"),
        "is_open": s.get("is_open", "1") == "1",
        "prep_time": s.get("prep_time", "20–25 mins"),
        "delivery_fee": int(s.get("delivery_fee", "0") or 0),
        "banner_text": s.get("banner_text", ""),
        "upi_id": s.get("upi_id", "paytm.s20zz3s@pty"),
        "whatsapp_number": s.get("whatsapp_number", "917440872021"),
        "avg_rating": avg_rating,
        "reviews_count": reviews_count,
    }


def compute_coupon_discount(conn, code, subtotal):
    code = (code or "").strip().upper()
    if not code:
        return "", 0, None
    row = conn.execute("SELECT * FROM coupons WHERE UPPER(code) = ? AND active = 1", (code,)).fetchone()
    if not row:
        return "", 0, "Invalid or expired coupon code"
    if subtotal < int(row["min_order"]):
        return "", 0, f"Minimum order ₹{row['min_order']} required for {row['code']}"
    if row["discount_type"] == "percent":
        disc = round(subtotal * int(row["discount_value"]) / 100)
        disc = min(disc, int(row["max_discount"]))
    else:
        disc = int(row["discount_value"])
    disc = max(0, min(disc, subtotal))
    return row["code"], disc, None


class FoodieBabaHandler(SimpleHTTPRequestHandler):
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

    def _send_csv(self, csv_text, filename):
        body = csv_text.encode("utf-8-sig")
        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length > 200_000:
            raise ValueError("Payload too large")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def _get_auth_token(self):
        auth = (self.headers.get("Authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        return ""

    def _get_current_user(self, conn):
        token = self._get_auth_token()
        if not token:
            return None
        now = int(time.time())
        row = conn.execute(
            """
            SELECT u.* FROM auth_tokens t
            JOIN users u ON u.phone = t.phone
            WHERE t.token = ? AND t.expires_at > ?
            """,
            (token, now),
        ).fetchone()
        if not row:
            return None
        user = dict(row)
        cnt = conn.execute(
            "SELECT COUNT(*) FROM orders WHERE customer_phone LIKE ? AND status != 'Cancelled'",
            (f"%{user['phone']}%",),
        ).fetchone()[0]
        user["orders_count"] = cnt
        return user

    def _has_valid_pin(self, query_params=None):
        pin = (self.headers.get("X-Kitchen-Pin") or "").strip()
        if not pin and query_params and "pin" in query_params:
            pin = (query_params["pin"][0] or "").strip()
        return pin == KITCHEN_PIN

    def _require_kitchen_pin(self, query_params=None):
        if not self._has_valid_pin(query_params):
            self._send_json({"error": "Unauthorized: valid Kitchen PIN required"}, status=401)
            return False
        return True

    def _is_safe_static_path(self, path):
        if ".." in path or "/." in path:
            return False
        if path.lower().endswith(BLOCKED_EXTENSIONS):
            return False
        if path in ALLOWED_STATIC_FILES:
            return True
        if path.startswith("/images/") and not path.endswith("/"):
            return True
        return False

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path.endswith("/api/health"):
            conn = get_db()
            items_cnt = conn.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0]
            store = load_store_settings(conn)
            conn.close()
            self._send_json({"status": "ok", "brand": store["store_name"], "menu_items": items_cnt, "is_open": store["is_open"]})
            return

        if path.endswith("/api/auth/me"):
            conn = get_db()
            user = self._get_current_user(conn)
            conn.close()
            if not user:
                self._send_json({"error": "Not logged in"}, status=401)
                return
            self._send_json({"user": user})
            return

        if path.endswith("/api/store"):
            conn = get_db()
            store = load_store_settings(conn)
            coupons = [dict(r) for r in conn.execute("SELECT * FROM coupons WHERE active = 1 ORDER BY min_order ASC").fetchall()]
            conn.close()
            self._send_json({"store": store, "coupons": coupons})
            return

        if path.endswith("/api/reviews"):
            conn = get_db()
            rows = [dict(r) for r in conn.execute("SELECT * FROM reviews ORDER BY id DESC LIMIT 30").fetchall()]
            rev = conn.execute("SELECT COUNT(*) as cnt, AVG(rating) as avg_r FROM reviews").fetchone()
            conn.close()
            self._send_json({
                "reviews": rows,
                "count": int(rev["cnt"]) if rev else 0,
                "avg_rating": round(float(rev["avg_r"]), 1) if rev and rev["cnt"] > 0 else 4.9,
            })
            return

        if path.endswith("/api/menu"):
            conn = get_db()
            rows = conn.execute("SELECT * FROM menu_items ORDER BY id ASC").fetchall()
            conn.close()
            self._send_json({"items": [dict(r) for r in rows]})
            return

        if path.endswith("/api/coupons"):
            conn = get_db()
            if self._has_valid_pin(qs):
                rows = conn.execute("SELECT * FROM coupons ORDER BY id DESC").fetchall()
            else:
                rows = conn.execute("SELECT * FROM coupons WHERE active = 1 ORDER BY min_order ASC").fetchall()
            conn.close()
            self._send_json({"coupons": [dict(r) for r in rows]})
            return

        if path.endswith("/api/orders/export"):
            if not self._require_kitchen_pin(qs):
                return
            conn = get_db()
            rows = conn.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
            conn.close()
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow([
                "Order Code", "DateTime (IST)", "Customer", "Phone", "Mode",
                "Address/Table", "Items", "Subtotal", "Coupon Discount", "Coins Used",
                "Delivery Fee", "Total", "Payment Method", "Payment Status", "Order Status", "Notes"
            ])
            for r in rows:
                items = json.loads(r["items_json"])
                items_str = "; ".join(f"{i['qty']}x {i['name']}" for i in items)
                dt_str = datetime.fromtimestamp(r["created_at"], IST).strftime("%Y-%m-%d %H:%M")
                writer.writerow([
                    r["order_code"], dt_str, r["customer_name"], r["customer_phone"],
                    r["order_mode"], r["table_or_address"], items_str, r["subtotal"],
                    r["discount"], r["coins_used"], r["delivery_fee"], r["total"],
                    r["payment_method"], r["payment_status"], r["status"], r["cooking_instructions"]
                ])
            self._send_csv(buf.getvalue(), "foodie_baba_orders.csv")
            return

        if path.endswith("/api/orders"):
            phone = (qs.get("phone", [""])[0] or "").strip()
            conn = get_db()
            if phone:
                rows = conn.execute(
                    "SELECT * FROM orders WHERE customer_phone LIKE ? ORDER BY id DESC LIMIT 50",
                    (f"%{phone}%",),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 60").fetchall()
            reviewed_map = {
                r["order_id"]: {"rating": r["rating"], "comment": r["comment"]}
                for r in conn.execute("SELECT order_id, rating, comment FROM reviews").fetchall()
            }
            conn.close()
            orders = []
            for r in rows:
                d = dict(r)
                d["items"] = json.loads(d.pop("items_json"))
                if d["id"] in reviewed_map:
                    d["review"] = reviewed_map[d["id"]]
                orders.append(d)
            self._send_json({"orders": orders})
            return

        if path.endswith("/api/analytics"):
            if not self._require_kitchen_pin(qs):
                return
            conn = get_db()
            rows = conn.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
            users_cnt = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            recent_reviews = [dict(r) for r in conn.execute("SELECT * FROM reviews ORDER BY id DESC LIMIT 5").fetchall()]
            rev_agg = conn.execute("SELECT COUNT(*) as cnt, AVG(rating) as avg_r FROM reviews").fetchone()
            conn.close()

            now_ist = datetime.now(IST)
            start_of_day = int(now_ist.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())

            total_orders = 0
            total_rev = 0
            today_orders = 0
            today_rev = 0
            active_queue = 0
            payment_split = {"UPI": 0, "Cash": 0, "Card": 0}
            mode_split = {"Delivery": 0, "Dine-In": 0, "Takeaway": 0}
            dish_sales = {}
            cust_spend = {}

            for r in rows:
                if r["status"] == "Cancelled":
                    continue
                total_orders += 1
                total_rev += int(r["total"])
                if r["created_at"] >= start_of_day:
                    today_orders += 1
                    today_rev += int(r["total"])
                if r["status"] in ("Placed", "Preparing"):
                    active_queue += 1
                pm = r["payment_method"]
                payment_split[pm] = payment_split.get(pm, 0) + int(r["total"])
                om = r["order_mode"]
                mode_split[om] = mode_split.get(om, 0) + 1

                cph = r["customer_phone"]
                if cph not in cust_spend:
                    cust_spend[cph] = {"name": r["customer_name"], "phone": cph, "orders": 0, "spent": 0}
                cust_spend[cph]["orders"] += 1
                cust_spend[cph]["spent"] += int(r["total"])

                for it in json.loads(r["items_json"]):
                    nm = it["name"]
                    if nm not in dish_sales:
                        dish_sales[nm] = {"name": nm, "qty": 0, "revenue": 0}
                    dish_sales[nm]["qty"] += int(it["qty"])
                    dish_sales[nm]["revenue"] += int(it["qty"]) * int(it["price"])

            top_dishes = sorted(dish_sales.values(), key=lambda x: (-x["qty"], -x["revenue"]))[:6]
            top_customers = sorted(cust_spend.values(), key=lambda x: (-x["spent"], -x["orders"]))[:5]
            aov = round(total_rev / total_orders) if total_orders else 0
            self._send_json({
                "today_orders": today_orders,
                "today_revenue": today_rev,
                "total_orders": total_orders,
                "total_revenue": total_rev,
                "active_queue": active_queue,
                "avg_order_value": aov,
                "registered_users": users_cnt,
                "avg_rating": round(float(rev_agg["avg_r"]), 1) if rev_agg and rev_agg["cnt"] > 0 else 4.9,
                "reviews_count": int(rev_agg["cnt"]) if rev_agg else 0,
                "recent_reviews": recent_reviews,
                "top_customers": top_customers,
                "payment_split": payment_split,
                "mode_split": mode_split,
                "top_dishes": top_dishes,
            })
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

        if path.endswith("/api/auth/send-otp"):
            try:
                data = self._read_json()
                phone = normalize_phone(data.get("phone"))
                if not phone:
                    self._send_json({"error": "Please enter a valid 10-digit Indian mobile number"}, status=400)
                    return
                now = int(time.time())
                conn = get_db()
                prev = conn.execute("SELECT last_sent FROM otp_sessions WHERE phone = ?", (phone,)).fetchone()
                if prev and (now - int(prev["last_sent"])) < 15:
                    wait_s = 15 - (now - int(prev["last_sent"]))
                    conn.close()
                    self._send_json({"error": f"Please wait {wait_s}s before requesting another OTP"}, status=429)
                    return

                otp_code = f"{secrets.randbelow(900000) + 100000}"
                expires_at = now + 300
                conn.execute(
                    """
                    INSERT OR REPLACE INTO otp_sessions (phone, otp_code, expires_at, attempts, last_sent)
                    VALUES (?, ?, ?, 0, ?)
                    """,
                    (phone, otp_code, expires_at, now),
                )
                existing_user = conn.execute("SELECT name FROM users WHERE phone = ?", (phone,)).fetchone()
                conn.commit()
                conn.close()

                sent_real, mode = send_sms_otp(phone, otp_code)
                resp = {
                    "ok": True,
                    "phone": phone,
                    "sms_mode": mode,
                    "is_existing_user": bool(existing_user),
                    "expires_in": 300,
                }
                if not sent_real:
                    resp["demo_otp"] = otp_code
                self._send_json(resp)
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/auth/verify-otp"):
            try:
                data = self._read_json()
                phone = normalize_phone(data.get("phone"))
                otp = re.sub(r"\D", "", str(data.get("otp") or ""))
                name_in = str(data.get("name") or "").strip()[:80]
                if not phone or len(otp) != 6:
                    self._send_json({"error": "Valid mobile number and 6-digit OTP required"}, status=400)
                    return

                now = int(time.time())
                conn = get_db()
                sess = conn.execute("SELECT * FROM otp_sessions WHERE phone = ?", (phone,)).fetchone()
                if not sess:
                    conn.close()
                    self._send_json({"error": "OTP not requested or expired. Please request again."}, status=400)
                    return
                if now > int(sess["expires_at"]):
                    conn.execute("DELETE FROM otp_sessions WHERE phone = ?", (phone,))
                    conn.commit()
                    conn.close()
                    self._send_json({"error": "OTP expired. Please request a new OTP."}, status=400)
                    return
                if int(sess["attempts"]) >= 5:
                    conn.execute("DELETE FROM otp_sessions WHERE phone = ?", (phone,))
                    conn.commit()
                    conn.close()
                    self._send_json({"error": "Too many wrong attempts. Request a fresh OTP."}, status=429)
                    return
                if sess["otp_code"] != otp:
                    conn.execute("UPDATE otp_sessions SET attempts = attempts + 1 WHERE phone = ?", (phone,))
                    conn.commit()
                    conn.close()
                    self._send_json({"error": "Galat OTP — please check and try again"}, status=400)
                    return

                conn.execute("DELETE FROM otp_sessions WHERE phone = ?", (phone,))
                existing = conn.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
                is_new = False
                if existing:
                    new_name = name_in or existing["name"]
                    conn.execute(
                        "UPDATE users SET name = ?, last_login = ? WHERE phone = ?",
                        (new_name, now, phone),
                    )
                else:
                    is_new = True
                    conn.execute(
                        """
                        INSERT INTO users (phone, name, address, coins, created_at, last_login)
                        VALUES (?, ?, '', 25, ?, ?)
                        """,
                        (phone, name_in or "Foodie Guest", now, now),
                    )

                token = secrets.token_urlsafe(32)
                conn.execute(
                    "INSERT INTO auth_tokens (token, phone, expires_at) VALUES (?, ?, ?)",
                    (token, phone, now + 30 * 86400),
                )
                conn.commit()
                user = dict(conn.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone())
                cnt = conn.execute(
                    "SELECT COUNT(*) FROM orders WHERE customer_phone LIKE ? AND status != 'Cancelled'",
                    (f"%{phone}%",),
                ).fetchone()[0]
                user["orders_count"] = cnt
                conn.close()
                self._send_json({"ok": True, "token": token, "user": user, "is_new": is_new})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/auth/profile"):
            try:
                data = self._read_json()
                conn = get_db()
                user = self._get_current_user(conn)
                if not user:
                    conn.close()
                    self._send_json({"error": "Login required"}, status=401)
                    return
                name = str(data.get("name") or user["name"]).strip()[:80]
                address = str(data.get("address") if "address" in data else user["address"]).strip()[:200]
                conn.execute("UPDATE users SET name = ?, address = ? WHERE phone = ?", (name, address, user["phone"]))
                conn.commit()
                updated = dict(conn.execute("SELECT * FROM users WHERE phone = ?", (user["phone"],)).fetchone())
                updated["orders_count"] = user["orders_count"]
                conn.close()
                self._send_json({"ok": True, "user": updated})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/auth/logout"):
            token = self._get_auth_token()
            if token:
                conn = get_db()
                conn.execute("DELETE FROM auth_tokens WHERE token = ?", (token,))
                conn.commit()
                conn.close()
            self._send_json({"ok": True})
            return

        if path.endswith("/api/reviews"):
            try:
                data = self._read_json()
                order_id = int(data.get("order_id", 0))
                rating = int(data.get("rating", 0))
                comment = str(data.get("comment") or "").strip()[:240]
                if order_id < 1 or rating < 1 or rating > 5:
                    self._send_json({"error": "Valid order_id and rating (1-5) required"}, status=400)
                    return
                conn = get_db()
                order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
                if not order:
                    conn.close()
                    self._send_json({"error": "Order not found"}, status=404)
                    return
                conn.execute(
                    """
                    INSERT OR REPLACE INTO reviews (order_id, order_code, customer_name, customer_phone, rating, comment, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (order["id"], order["order_code"], order["customer_name"], order["customer_phone"], rating, comment, int(time.time())),
                )
                conn.commit()
                conn.close()
                self._send_json({"ok": True})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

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

        if path.endswith("/api/store"):
            if not self._require_kitchen_pin():
                return
            try:
                data = self._read_json()
                conn = get_db()
                allowed = ("is_open", "prep_time", "delivery_fee", "banner_text", "upi_id", "whatsapp_number")
                for k in allowed:
                    if k in data:
                        val = "1" if (k == "is_open" and data[k]) else ("0" if k == "is_open" else str(data[k]).strip())
                        if k == "delivery_fee":
                            val = str(max(0, int(val or 0)))
                        conn.execute("INSERT OR REPLACE INTO store_settings (key, value) VALUES (?, ?)", (k, val))
                conn.commit()
                store = load_store_settings(conn)
                conn.close()
                self._send_json({"ok": True, "store": store})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/coupons/validate"):
            try:
                data = self._read_json()
                subtotal = max(0, int(data.get("subtotal", 0)))
                conn = get_db()
                code, disc, err = compute_coupon_discount(conn, data.get("code"), subtotal)
                conn.close()
                if err:
                    self._send_json({"valid": False, "error": err}, status=400)
                    return
                self._send_json({"valid": True, "code": code, "discount": disc})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/coupons"):
            if not self._require_kitchen_pin():
                return
            try:
                data = self._read_json()
                action = data.get("action", "create")
                conn = get_db()
                if action == "toggle":
                    cid = int(data["id"])
                    active = 1 if data.get("active") else 0
                    conn.execute("UPDATE coupons SET active = ? WHERE id = ?", (active, cid))
                elif action == "delete":
                    cid = int(data["id"])
                    conn.execute("DELETE FROM coupons WHERE id = ?", (cid,))
                else:
                    code = str(data.get("code") or "").strip().upper()
                    if not code or len(code) < 3:
                        conn.close()
                        self._send_json({"error": "Coupon code must be at least 3 chars"}, status=400)
                        return
                    dtype = data.get("discount_type") if data.get("discount_type") in ("percent", "flat") else "flat"
                    dval = max(1, int(data.get("discount_value", 10)))
                    min_ord = max(0, int(data.get("min_order", 0)))
                    max_disc = max(dval, int(data.get("max_discount", dval)))
                    desc = str(data.get("description") or f"{dval}{'%' if dtype=='percent' else '₹'} OFF (min ₹{min_ord})").strip()
                    conn.execute(
                        """
                        INSERT INTO coupons (code, discount_type, discount_value, min_order, max_discount, description, active)
                        VALUES (?, ?, ?, ?, ?, ?, 1)
                        """,
                        (code, dtype, dval, min_ord, max_disc, desc),
                    )
                conn.commit()
                rows = [dict(r) for r in conn.execute("SELECT * FROM coupons ORDER BY id DESC").fetchall()]
                conn.close()
                self._send_json({"ok": True, "coupons": rows})
            except sqlite3.IntegrityError:
                self._send_json({"error": "Coupon code already exists"}, status=400)
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/menu"):
            if not self._require_kitchen_pin():
                return
            try:
                data = self._read_json()
                name = str(data.get("name") or "").strip()
                category = str(data.get("category") or "🍽️ अन्य आइटम").strip()
                price = int(data.get("price", 0))
                if not name or price < 1:
                    self._send_json({"error": "Valid item name and price required"}, status=400)
                    return
                image_url = str(data.get("image_url") or "./images/baba-tea-icon-192.png").strip()
                bestseller = 1 if data.get("bestseller") else 0
                customizable = 1 if data.get("customizable") else 0
                desc = str(data.get("description") or f"Freshly prepared {name} at Foodie Baba.").strip()
                conn = get_db()
                cur = conn.cursor()
                cur.execute(
                    """
                    INSERT INTO menu_items (name, category, price, description, rating, bestseller, veg, image_url, customizable, in_stock)
                    VALUES (?, ?, ?, ?, 4.8, ?, 1, ?, ?, 1)
                    """,
                    (name, category, price, desc, bestseller, image_url, customizable),
                )
                new_id = cur.lastrowid
                conn.commit()
                row = dict(conn.execute("SELECT * FROM menu_items WHERE id = ?", (new_id,)).fetchone())
                conn.close()
                self._send_json({"ok": True, "item": row}, status=201)
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/menu/update"):
            if not self._require_kitchen_pin():
                return
            try:
                data = self._read_json()
                item_id = int(data["id"])
                name = str(data.get("name") or "").strip()
                price = int(data.get("price", 0))
                category = str(data.get("category") or "").strip()
                bestseller = 1 if data.get("bestseller") else 0
                in_stock = 1 if data.get("in_stock", True) else 0
                if not name or price < 1:
                    self._send_json({"error": "Valid name and price required"}, status=400)
                    return
                conn = get_db()
                cur = conn.execute(
                    """
                    UPDATE menu_items
                    SET name = ?, price = ?, category = COALESCE(NULLIF(?, ''), category), bestseller = ?, in_stock = ?
                    WHERE id = ?
                    """,
                    (name, price, category, bestseller, in_stock, item_id),
                )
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

        if path.endswith("/api/menu/delete"):
            if not self._require_kitchen_pin():
                return
            try:
                data = self._read_json()
                item_id = int(data["id"])
                conn = get_db()
                cur = conn.execute("DELETE FROM menu_items WHERE id = ?", (item_id,))
                conn.commit()
                deleted = cur.rowcount
                conn.close()
                if not deleted:
                    self._send_json({"error": "Menu item not found"}, status=404)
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

        if path.endswith("/api/orders"):
            try:
                data = self._read_json()
                conn = get_db()
                store = load_store_settings(conn)
                if not store["is_open"]:
                    conn.close()
                    self._send_json({"error": "Foodie Baba is currently closed for new orders."}, status=403)
                    return

                raw_items = data.get("items", [])
                if not isinstance(raw_items, list) or not raw_items:
                    conn.close()
                    self._send_json({"error": "Cart is empty"}, status=400)
                    return

                customer_name = str(data.get("customer_name") or "").strip()
                customer_phone = str(data.get("customer_phone") or "").strip()
                table_or_address = str(data.get("table_or_address") or "").strip()
                cooking_instructions = str(data.get("cooking_instructions") or "").strip()[:200]
                order_mode = str(data.get("order_mode") or "Delivery").strip()
                payment_method = str(data.get("payment_method") or "UPI").strip()

                if not customer_name or not customer_phone or not table_or_address:
                    conn.close()
                    self._send_json({"error": "Name, phone, and address/table are required"}, status=400)
                    return
                if order_mode not in ("Delivery", "Dine-In", "Takeaway"):
                    order_mode = "Delivery"
                if payment_method not in ("UPI", "Cash", "Card"):
                    payment_method = "UPI"

                cur = conn.cursor()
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

                coupon_code, discount, coupon_err = compute_coupon_discount(conn, data.get("coupon_code"), subtotal)
                if data.get("coupon_code") and coupon_err:
                    conn.close()
                    self._send_json({"error": coupon_err}, status=400)
                    return

                # Loyalty Coins redemption & earning for logged-in user
                auth_user = self._get_current_user(conn)
                coins_used = 0
                coins_earned = 0
                if auth_user and data.get("use_coins"):
                    max_redeem = min(int(auth_user["coins"]), int(subtotal * 0.20))
                    coins_used = max(0, max_redeem)

                delivery_fee = store["delivery_fee"] if order_mode == "Delivery" else 0
                total = max(0, subtotal - discount - coins_used + delivery_fee)
                if auth_user:
                    coins_earned = max(1, total // 10)
                    new_balance = max(0, int(auth_user["coins"]) - coins_used + coins_earned)
                    conn.execute(
                        "UPDATE users SET coins = ?, name = COALESCE(NULLIF(?, ''), name), address = COALESCE(NULLIF(?, ''), address) WHERE phone = ?",
                        (new_balance, customer_name[:80], table_or_address[:200], auth_user["phone"]),
                    )

                now = int(time.time())
                order_code = f"FB-{now % 10000:04d}"

                cur.execute(
                    """
                    INSERT INTO orders (
                        order_code, customer_name, customer_phone, order_mode,
                        table_or_address, payment_method, payment_status, cooking_instructions,
                        coupon_code, items_json, subtotal, discount, coins_used, coins_earned,
                        delivery_fee, total, status, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, 'Pending', ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Placed', ?, ?)
                    """,
                    (
                        order_code,
                        customer_name[:80],
                        customer_phone[:20],
                        order_mode,
                        table_or_address[:200],
                        payment_method,
                        cooking_instructions,
                        coupon_code,
                        json.dumps(verified_items, ensure_ascii=False),
                        subtotal,
                        discount,
                        coins_used,
                        coins_earned,
                        delivery_fee,
                        total,
                        now,
                        now,
                    ),
                )
                order_id = cur.lastrowid
                conn.commit()
                row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
                updated_coins = None
                if auth_user:
                    updated_coins = conn.execute("SELECT coins FROM users WHERE phone = ?", (auth_user["phone"],)).fetchone()["coins"]
                conn.close()
                out = dict(row)
                out["items"] = json.loads(out.pop("items_json"))
                self._send_json({"order": out, "user_coins": updated_coins}, status=201)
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
                cur = conn.execute(
                    "UPDATE orders SET status = ?, updated_at = ? WHERE id = ?",
                    (status, int(time.time()), order_id),
                )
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

        if path.endswith("/api/orders/payment"):
            if not self._require_kitchen_pin():
                return
            try:
                data = self._read_json()
                order_id = int(data["id"])
                pstatus = data.get("payment_status")
                if pstatus not in ("Pending", "Paid"):
                    self._send_json({"error": "Invalid payment_status"}, status=400)
                    return
                conn = get_db()
                cur = conn.execute(
                    "UPDATE orders SET payment_status = ?, updated_at = ? WHERE id = ?",
                    (pstatus, int(time.time()), order_id),
                )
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

        self._send_json({"error": "Not found"}, status=404)


if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", "5050"))
    server = ThreadingHTTPServer(("0.0.0.0", port), FoodieBabaHandler)
    print(f"Foodie Baba Order App running on port {port}")
    server.serve_forever()
