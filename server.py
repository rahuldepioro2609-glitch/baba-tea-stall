import csv
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import smtplib
import sqlite3
import threading
import time
from email.message import EmailMessage
from datetime import datetime, timezone, timedelta
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen

try:
    import psycopg2
    import psycopg2.extras
    HAS_PG = True
except ImportError:
    HAS_PG = False

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "baba_tea.db")
SEED_PATH = os.path.join(BASE_DIR, "menu.json")
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
ADMIN_PHONES = {
    re.sub(r"\D", "", p)[-10:]
    for p in os.environ.get("ADMIN_PHONES", "7440872021").split(",")
    if len(re.sub(r"\D", "", p)) >= 10
}
ADMIN_EMAILS = {
    e.strip().lower()
    for e in os.environ.get("ADMIN_EMAILS", "pradeepgit999@gmail.com").split(",")
    if "@" in e
}
SMTP_HOST = os.environ.get("SMTP_HOST", "smtp.gmail.com").strip()
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587") or 587)
SMTP_USER = os.environ.get("SMTP_USER", "").strip()
SMTP_PASS = os.environ.get("SMTP_PASS", "").strip()
SMTP_FROM = os.environ.get("SMTP_FROM", SMTP_USER).strip()
BREVO_API_KEY = os.environ.get("BREVO_API_KEY", "").strip()
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "").strip()
EMAIL_FROM = os.environ.get("EMAIL_FROM", SMTP_FROM or SMTP_USER).strip()
FAST2SMS_API_KEY = os.environ.get("FAST2SMS_API_KEY", "").strip()
TWOFACTOR_API_KEY = os.environ.get("TWOFACTOR_API_KEY", "").strip()
IST = timezone(timedelta(hours=5, minutes=30))
ORDER_ACCEPT_LIMIT_SECONDS = 300  # 5 minutes for admin to verify/accept

USE_PG = bool(DATABASE_URL and HAS_PG)

ALLOWED_STATIC_FILES = {
    "/",
    "/index.html",
    "/styles.css",
    "/app.js",
    "/manifest.json",
    "/sw.js",
    "/menu.json",
    "/qr.html",
    "/privacy.html",
    "/terms.html",
    "/delete-account.html",
}
BLOCKED_EXTENSIONS = (".py", ".db", ".sqlite", ".wal", ".shm", ".yaml", ".yml", ".log", ".env", ".sh", ".md", ".txt")

COMBO_SEED_ITEMS = [
    {
        "name": "☕ कुल्हड़ चाय + मसाला मैगी कॉम्बो",
        "category": "🔥 Combo Deals",
        "price": 59,
        "description": "1 गरमा-गरम कुल्हड़ चाय + 1 मसाला मैगी (Save ₹11)",
        "rating": 4.9,
        "bestseller": 1,
        "veg": 1,
        "image_url": "./images/dish_18.jpg",
        "customizable": 0,
        "in_stock": 1,
    },
    {
        "name": "🍛 शाही पनीर + 4 तवा रोटी + रायता कॉम्बो",
        "category": "🔥 Combo Deals",
        "price": 139,
        "description": "Half शाही पनीर + 4 फ्रेश तवा रोटी + बूंदी रायता (Save ₹26)",
        "rating": 4.9,
        "bestseller": 1,
        "veg": 1,
        "image_url": "./images/dish_5.jpg",
        "customizable": 0,
        "in_stock": 1,
    },
    {
        "name": "🍛 दाल फ्राई + जीरा राइस कॉम्बो",
        "category": "🔥 Combo Deals",
        "price": 109,
        "description": "Half दाल फ्राई + Half जीरा राइस (Save ₹21)",
        "rating": 4.8,
        "bestseller": 1,
        "veg": 1,
        "image_url": "./images/dish_2.jpg",
        "customizable": 0,
        "in_stock": 1,
    },
    {
        "name": "☕ 2 स्पेशल चाय + 2 नमकीन कॉम्बो",
        "category": "🔥 Combo Deals",
        "price": 45,
        "description": "दोस्तों के साथ चाय-नाश्ता कॉम्बो (Save ₹10)",
        "rating": 4.8,
        "bestseller": 1,
        "veg": 1,
        "image_url": "./images/dish_19.jpg",
        "customizable": 0,
        "in_stock": 1,
    },
]


class DBConn:
    """Unified wrapper supporting PostgreSQL (Supabase/Neon) and local SQLite."""

    def __init__(self):
        self.is_pg = USE_PG
        if self.is_pg:
            self._conn = psycopg2.connect(DATABASE_URL)
        else:
            self._conn = sqlite3.connect(DB_PATH, timeout=15)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")

    def _adapt(self, sql):
        if not self.is_pg:
            return sql
        return sql.replace("?", "%s")

    def execute(self, sql, params=()):
        q = self._adapt(sql)
        if self.is_pg:
            cur = self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            cur.execute(q, params)
            return cur
        return self._conn.execute(q, params)

    def fetchone(self, sql, params=()):
        row = self.execute(sql, params).fetchone()
        return dict(row) if row is not None else None

    def fetchall(self, sql, params=()):
        return [dict(r) for r in self.execute(sql, params).fetchall()]

    def scalar(self, sql, params=()):
        row = self.execute(sql, params).fetchone()
        if row is None:
            return 0
        if isinstance(row, dict):
            return next(iter(row.values()))
        return row[0]

    def insert_returning_id(self, sql, params=()):
        if self.is_pg:
            cur = self.execute(sql + " RETURNING id", params)
            return cur.fetchone()["id"]
        cur = self.execute(sql, params)
        return cur.lastrowid

    def upsert(self, table, key_cols, data):
        cols = list(data.keys())
        vals = [data[c] for c in cols]
        placeholders = ", ".join(["?"] * len(cols))
        col_list = ", ".join(cols)
        if self.is_pg:
            conflict = ", ".join(key_cols)
            updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c not in key_cols)
            sql = f"INSERT INTO {table} ({col_list}) VALUES ({placeholders}) ON CONFLICT ({conflict}) DO UPDATE SET {updates}"
        else:
            sql = f"INSERT OR REPLACE INTO {table} ({col_list}) VALUES ({placeholders})"
        self.execute(sql, vals)

    def insert_ignore(self, table, key_cols, data):
        cols = list(data.keys())
        vals = [data[c] for c in cols]
        placeholders = ", ".join(["?"] * len(cols))
        col_list = ", ".join(cols)
        if self.is_pg:
            conflict = ", ".join(key_cols)
            sql = f"INSERT INTO {table} ({col_list}) VALUES ({placeholders}) ON CONFLICT ({conflict}) DO NOTHING"
        else:
            sql = f"INSERT OR IGNORE INTO {table} ({col_list}) VALUES ({placeholders})"
        self.execute(sql, vals)

    def commit(self):
        self._conn.commit()

    def close(self):
        self._conn.close()


def get_db():
    return DBConn()


def normalize_phone(raw):
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) >= 10:
        digits = digits[-10:]
    if len(digits) == 10 and digits[0] in "6789":
        return digits
    return ""


def is_admin_phone(phone):
    p = normalize_phone(phone)
    return bool(p and p in ADMIN_PHONES)


def is_admin_user(phone, email=""):
    if is_admin_phone(phone):
        return True
    e = str(email or "").strip().lower()
    return bool(e and e in ADMIN_EMAILS)


def normalize_email(raw):
    e = str(raw or "").strip().lower()
    if re.match(r"^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$", e):
        return e
    return ""


def hash_password(password):
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", str(password).encode("utf-8"), salt.encode("utf-8"), 120000).hex()
    return f"pbkdf2${salt}${dk}"


def verify_password(password, stored_hash):
    if not stored_hash or not stored_hash.startswith("pbkdf2$"):
        return False
    parts = stored_hash.split("$")
    if len(parts) != 3:
        return False
    _, salt, expected = parts
    dk = hashlib.pbkdf2_hmac("sha256", str(password).encode("utf-8"), salt.encode("utf-8"), 120000).hex()
    return hmac.compare_digest(dk, expected)


def _public_user(user):
    if not user:
        return None
    u = dict(user)
    u.pop("password_hash", None)
    return u


def send_email_otp(to_email, otp_code, purpose="verify"):
    subject = "Foodie Baba — Email Verification OTP" if purpose == "verify" else "Foodie Baba — Password Reset OTP"
    heading = "Verify Your Email" if purpose == "verify" else "Reset Your Password"
    plain = (
        f"Namaste!\n\n"
        f"Your Foodie Baba OTP is: {otp_code}\n"
        f"This code is valid for 10 minutes. Do not share it with anyone.\n\n"
        f"— Foodie Baba, Stanwada, Shivpuri"
    )
    html = f"""<!DOCTYPE html>
<html><body style="font-family:Arial,sans-serif;background:#F7F6F1;padding:24px;margin:0">
  <div style="max-width:440px;margin:0 auto;background:#ffffff;border-radius:16px;overflow:hidden;border:1px solid #E5E7EB">
    <div style="background:#0B3D2E;padding:20px;text-align:center;color:#ffffff">
      <h2 style="margin:0;font-size:22px">Foodie <span style="color:#FACC15">Baba</span></h2>
      <p style="margin:4px 0 0;font-size:12px;color:#D1FAE5">Stanwada, Shivpuri's Pure Veg Cafe &amp; Chai</p>
    </div>
    <div style="padding:24px;text-align:center;color:#111827">
      <h3 style="margin:0 0 8px">{heading}</h3>
      <p style="margin:0 0 18px;font-size:14px;color:#4B5563">Use the 6-digit OTP below (valid for 10 minutes):</p>
      <div style="display:inline-block;padding:12px 28px;border-radius:12px;background:#ECFDF5;border:1.5px solid #10B981;font-size:28px;font-weight:800;letter-spacing:8px;color:#0B3D2E">{otp_code}</div>
      <p style="margin:18px 0 0;font-size:12px;color:#6B7280">If you didn't request this, you can safely ignore this email.</p>
    </div>
  </div>
</body></html>"""

    sender_email = EMAIL_FROM or SMTP_USER
    last_err = ""

    # 1) Brevo HTTPS REST API (Port 443 — works on Render Free tier, sends to any email with free Gmail sender!)
    if BREVO_API_KEY and sender_email:
        try:
            payload = json.dumps({
                "sender": {"name": "Foodie Baba", "email": sender_email},
                "to": [{"email": to_email}],
                "subject": subject,
                "htmlContent": html,
                "textContent": plain,
            }).encode("utf-8")
            req = Request(
                "https://api.brevo.com/v3/smtp/email",
                data=payload,
                headers={"api-key": BREVO_API_KEY, "Content-Type": "application/json", "Accept": "application/json"},
                method="POST",
            )
            with urlopen(req, timeout=12) as resp:
                if 200 <= resp.status < 300:
                    return True, ""
                last_err = f"Brevo HTTP {resp.status}"
        except Exception as exc:
            err_body = ""
            if hasattr(exc, "read"):
                try:
                    err_body = exc.read().decode("utf-8", errors="ignore")[:180]
                except Exception:
                    pass
            last_err = f"Brevo: {err_body or exc}"[:180]
            print(f"[EMAIL] {last_err}", flush=True)

    # 2) Resend HTTPS REST API (Port 443 — works on Render Free tier)
    if RESEND_API_KEY:
        try:
            from_addr = sender_email if (sender_email and "@" in sender_email) else "onboarding@resend.dev"
            payload = json.dumps({
                "from": f"Foodie Baba <{from_addr}>",
                "to": [to_email],
                "subject": subject,
                "html": html,
                "text": plain,
            }).encode("utf-8")
            req = Request(
                "https://api.resend.com/emails",
                data=payload,
                headers={"Authorization": f"Bearer {RESEND_API_KEY}", "Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(req, timeout=12) as resp:
                if 200 <= resp.status < 300:
                    return True, ""
                last_err = f"Resend HTTP {resp.status}"
        except Exception as exc:
            err_body = ""
            if hasattr(exc, "read"):
                try:
                    err_body = exc.read().decode("utf-8", errors="ignore")[:180]
                except Exception:
                    pass
            last_err = f"Resend: {err_body or exc}"[:180]
            print(f"[EMAIL] {last_err}", flush=True)

    # 3) SMTP fallback (works locally or on paid Render plans; Render Free blocks ports 25/465/587)
    if SMTP_USER and SMTP_PASS:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = SMTP_FROM or SMTP_USER
        msg["To"] = to_email
        msg.set_content(plain)
        msg.add_alternative(html, subtype="html")
        try:
            if SMTP_PORT == 465:
                with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=12) as server:
                    server.login(SMTP_USER, SMTP_PASS)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=12) as server:
                    server.ehlo()
                    server.starttls()
                    server.ehlo()
                    server.login(SMTP_USER, SMTP_PASS)
                    server.send_message(msg)
            return True, ""
        except Exception as exc:
            last_err = f"SMTP: {str(exc)[:180]}"
            print(f"[EMAIL] {last_err}", flush=True)

    if not last_err:
        last_err = "Email provider configured nahi hai (BREVO_API_KEY + EMAIL_FROM set karein)."
    return False, last_err


def make_referral_code(phone):
    import hashlib
    p = normalize_phone(phone) or re.sub(r"\D", "", str(phone or ""))
    h = hashlib.sha1(f"fb-ref-{p}".encode("utf-8")).hexdigest()[:3].upper()
    return f"FB{p[-3:]}{h}"


def ensure_user_referral(db, user):
    if not user:
        return user
    code = (user.get("referral_code") or "").strip()
    if not code:
        code = make_referral_code(user["phone"])
        db.execute("UPDATE users SET referral_code = ? WHERE phone = ?", (code, user["phone"]))
        db.commit()
        user["referral_code"] = code
    return user


def auto_cancel_expired_orders(db):
    """Auto-cancel any 'Placed' order not verified/accepted by admin within 5 minutes."""
    now = int(time.time())
    cutoff = now - ORDER_ACCEPT_LIMIT_SECONDS
    expired = db.fetchall(
        "SELECT id, customer_phone, coins_used, coins_earned, cooking_instructions FROM orders WHERE status = 'Placed' AND created_at <= ?",
        (cutoff,),
    )
    if not expired:
        return 0
    note_tag = "Auto-cancelled: Admin did not verify within 5 mins"
    for row in expired:
        old_note = (row.get("cooking_instructions") or "").strip()
        new_note = old_note if note_tag in old_note else (f"{old_note} | {note_tag}" if old_note else note_tag)
        db.execute(
            "UPDATE orders SET status = 'Cancelled', cooking_instructions = ?, updated_at = ? WHERE id = ? AND status = 'Placed'",
            (new_note[:240], now, row["id"]),
        )
        c_phone = normalize_phone(row.get("customer_phone"))
        c_used = int(row.get("coins_used") or 0)
        c_earned = int(row.get("coins_earned") or 0)
        if c_phone and (c_used > 0 or c_earned > 0):
            u_row = db.fetchone("SELECT coins FROM users WHERE phone = ?", (c_phone,))
            if u_row:
                new_coins = max(0, int(u_row.get("coins") or 0) + c_used - c_earned)
                db.execute("UPDATE users SET coins = ? WHERE phone = ?", (new_coins, c_phone))
    db.commit()
    return len(expired)


def _fast2sms_post(payload_dict):
    endpoint = "".join(["https", "://", "www.fast2sms.com/dev/bulkV2"])
    payload = json.dumps(payload_dict).encode("utf-8")
    req = Request(
        endpoint,
        data=payload,
        headers={"authorization": FAST2SMS_API_KEY, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(req, timeout=8) as resp:
            raw = resp.read().decode("utf-8") or "{}"
            body = json.loads(raw)
            if resp.status == 200 and body.get("return") is True:
                return True, ""
            return False, str(body.get("message") or body.get("status_code") or raw)[:180]
    except Exception as e:
        err_body = ""
        if hasattr(e, "read"):
            try:
                err_body = e.read().decode("utf-8", errors="ignore")[:180]
            except Exception:
                pass
        return False, (err_body or str(e))[:180]


def send_sms_otp(phone10, otp_code):
    last_err = ""
    if FAST2SMS_API_KEY:
        # 1) Try Fast2SMS dedicated OTP route
        ok, err = _fast2sms_post({
            "route": "otp",
            "variables_values": otp_code,
            "numbers": phone10,
        })
        if ok:
            return True, "fast2sms_otp", ""
        print(f"[SMS] Fast2SMS otp route failed for {phone10}: {err}", flush=True)
        last_err = f"otp_route: {err}"

        # 2) Auto-fallback to Fast2SMS Quick SMS route (works without DLT OTP template)
        ok, err = _fast2sms_post({
            "route": "q",
            "message": f"Your Foodie Baba login OTP is {otp_code}. Valid for 5 minutes.",
            "language": "english",
            "flash": 0,
            "numbers": phone10,
        })
        if ok:
            return True, "fast2sms_q", ""
        print(f"[SMS] Fast2SMS q route failed for {phone10}: {err}", flush=True)
        last_err = f"q_route: {err}"

    if TWOFACTOR_API_KEY:
        try:
            endpoint = "".join(["https", "://", "2factor.in/API/V1/", TWOFACTOR_API_KEY, "/SMS/", phone10, "/", otp_code, "/OTP1"])
            with urlopen(Request(endpoint, method="GET"), timeout=8) as resp:
                raw = resp.read().decode("utf-8") or "{}"
                body = json.loads(raw)
                if resp.status == 200 and str(body.get("Status", "")).lower() == "success":
                    return True, "2factor", ""
                last_err = f"2factor: {raw[:160]}"
                print(f"[SMS] 2Factor failed for {phone10}: {last_err}", flush=True)
        except Exception as e:
            last_err = f"2factor: {str(e)[:160]}"
            print(f"[SMS] 2Factor error for {phone10}: {last_err}", flush=True)

    if not FAST2SMS_API_KEY and not TWOFACTOR_API_KEY:
        last_err = "No FAST2SMS_API_KEY or TWOFACTOR_API_KEY configured"
    return False, "failed", last_err


def send_sms_text(phone10, message):
    """Send transactional/order-update SMS via Fast2SMS only when ENABLE_ORDER_SMS=1."""
    if os.environ.get("ENABLE_ORDER_SMS", "").strip() != "1":
        return False
    phone10 = normalize_phone(phone10)
    if not phone10 or not FAST2SMS_API_KEY:
        return False
    try:
        endpoint = "".join(["https", "://", "www.fast2sms.com/dev/bulkV2"])
        payload = json.dumps({
            "route": "q",
            "message": str(message)[:160],
            "language": "english",
            "flash": 0,
            "numbers": phone10,
        }).encode("utf-8")
        req = Request(
            endpoint,
            data=payload,
            headers={"authorization": FAST2SMS_API_KEY, "Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req, timeout=6) as resp:
            if resp.status != 200:
                return False
            body = json.loads(resp.read().decode("utf-8") or "{}")
            return body.get("return") is True
    except Exception:
        return False


def init_db():
    db = get_db()
    pk = "SERIAL PRIMARY KEY" if db.is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"

    db.execute(
        f"""
        CREATE TABLE IF NOT EXISTS menu_items (
            id {pk},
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

    db.execute(
        f"""
        CREATE TABLE IF NOT EXISTS orders (
            id {pk},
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
            created_at BIGINT NOT NULL,
            updated_at BIGINT NOT NULL DEFAULT 0
        )
        """
    )

    if not db.is_pg:
        existing_cols = {r["name"] for r in db.fetchall("PRAGMA table_info(orders)")}
        for col, col_def in [
            ("payment_status", "TEXT NOT NULL DEFAULT 'Pending'"),
            ("cooking_instructions", "TEXT NOT NULL DEFAULT ''"),
            ("coupon_code", "TEXT NOT NULL DEFAULT ''"),
            ("coins_used", "INTEGER NOT NULL DEFAULT 0"),
            ("coins_earned", "INTEGER NOT NULL DEFAULT 0"),
            ("delivery_fee", "INTEGER NOT NULL DEFAULT 0"),
            ("updated_at", "INTEGER NOT NULL DEFAULT 0"),
        ]:
            if col not in existing_cols:
                db.execute(f"ALTER TABLE orders ADD COLUMN {col} {col_def}")

    if db.is_pg:
        db.execute("ALTER TABLE orders ADD COLUMN IF NOT EXISTS payment_utr TEXT NOT NULL DEFAULT ''")
    else:
        o_cols = {r["name"] for r in db.fetchall("PRAGMA table_info(orders)")}
        if "payment_utr" not in o_cols:
            db.execute("ALTER TABLE orders ADD COLUMN payment_utr TEXT NOT NULL DEFAULT ''")

    db.execute("CREATE INDEX IF NOT EXISTS idx_orders_created ON orders(created_at DESC)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_orders_phone ON orders(customer_phone)")

    db.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            phone TEXT PRIMARY KEY,
            name TEXT NOT NULL DEFAULT '',
            address TEXT NOT NULL DEFAULT '',
            coins INTEGER NOT NULL DEFAULT 25,
            referral_code TEXT NOT NULL DEFAULT '',
            referred_by TEXT NOT NULL DEFAULT '',
            created_at BIGINT NOT NULL,
            last_login BIGINT NOT NULL
        )
        """
    )
    if db.is_pg:
        db.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS referral_code TEXT NOT NULL DEFAULT ''")
        db.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS referred_by TEXT NOT NULL DEFAULT ''")
        db.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS email TEXT NOT NULL DEFAULT ''")
        db.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS password_hash TEXT NOT NULL DEFAULT ''")
        db.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified INTEGER NOT NULL DEFAULT 0")
    else:
        u_cols = {r["name"] for r in db.fetchall("PRAGMA table_info(users)")}
        if "referral_code" not in u_cols:
            db.execute("ALTER TABLE users ADD COLUMN referral_code TEXT NOT NULL DEFAULT ''")
        if "referred_by" not in u_cols:
            db.execute("ALTER TABLE users ADD COLUMN referred_by TEXT NOT NULL DEFAULT ''")
        if "email" not in u_cols:
            db.execute("ALTER TABLE users ADD COLUMN email TEXT NOT NULL DEFAULT ''")
        if "password_hash" not in u_cols:
            db.execute("ALTER TABLE users ADD COLUMN password_hash TEXT NOT NULL DEFAULT ''")
        if "email_verified" not in u_cols:
            db.execute("ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0")

    try:
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_unique_email ON users (LOWER(email)) WHERE email != ''")
    except Exception:
        pass

    db.execute(
        """
        CREATE TABLE IF NOT EXISTS email_otps (
            email TEXT PRIMARY KEY,
            purpose TEXT NOT NULL DEFAULT 'verify',
            otp_code TEXT NOT NULL,
            expires_at BIGINT NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            last_sent BIGINT NOT NULL DEFAULT 0
        )
        """
    )

    db.execute(
        """
        CREATE TABLE IF NOT EXISTS otp_sessions (
            phone TEXT PRIMARY KEY,
            otp_code TEXT NOT NULL,
            expires_at BIGINT NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            last_sent BIGINT NOT NULL DEFAULT 0
        )
        """
    )

    db.execute(
        """
        CREATE TABLE IF NOT EXISTS auth_tokens (
            token TEXT PRIMARY KEY,
            phone TEXT NOT NULL,
            expires_at BIGINT NOT NULL
        )
        """
    )

    db.execute(
        f"""
        CREATE TABLE IF NOT EXISTS reviews (
            id {pk},
            order_id INTEGER UNIQUE,
            order_code TEXT NOT NULL DEFAULT '',
            customer_name TEXT NOT NULL DEFAULT '',
            customer_phone TEXT NOT NULL DEFAULT '',
            rating INTEGER NOT NULL,
            comment TEXT NOT NULL DEFAULT '',
            created_at BIGINT NOT NULL
        )
        """
    )

    db.execute(
        """
        CREATE TABLE IF NOT EXISTS store_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )

    db.execute(
        f"""
        CREATE TABLE IF NOT EXISTS coupons (
            id {pk},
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
        "banner_text": "☕ Direct Cafe Order — Zero Platform Fees",
        "upi_id": "paytm.s3g26re@pty",
        "whatsapp_number": "917440872021",
    }
    for k, v in default_settings.items():
        db.insert_ignore("store_settings", ["key"], {"key": k, "value": v})
    db.execute("UPDATE store_settings SET value = 'Foodie Baba' WHERE key = 'store_name' AND value = 'Baba Tea Stall'")
    db.execute("UPDATE store_settings SET value = 'paytm.s3g26re@pty' WHERE key = 'upi_id' AND value = 'paytm.s20zz3s@pty'")

    if db.scalar("SELECT COUNT(*) FROM coupons") == 0:
        for cp in [
            ("BABA10", "percent", 10, 100, 50, "10% OFF on orders above ₹100 (up to ₹50)"),
            ("CHAI20", "flat", 20, 150, 20, "Flat ₹20 OFF on orders above ₹150"),
        ]:
            db.execute(
                """
                INSERT INTO coupons (code, discount_type, discount_value, min_order, max_discount, description, active)
                VALUES (?, ?, ?, ?, ?, ?, 1)
                """,
                cp,
            )

    catalog_row = db.fetchone("SELECT value FROM store_settings WHERE key = 'menu_catalog_version'")
    catalog_ver = catalog_row["value"] if catalog_row else ""
    if (catalog_ver != "baba_full_menu_v4" or db.scalar("SELECT COUNT(*) FROM menu_items") == 0) and os.path.exists(SEED_PATH):
        with open(SEED_PATH, encoding="utf-8") as f:
            seed_items = json.load(f)
        db.execute("DELETE FROM menu_items")
        for it in seed_items:
            db.execute(
                """
                INSERT INTO menu_items (name, category, price, description, rating, bestseller, veg, image_url, customizable, in_stock)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    it["name"], it["category"], it["price"], it.get("description", ""),
                    it.get("rating", 4.7), it.get("bestseller", 0), it.get("veg", 1),
                    it.get("image_url", "./images/baba-tea-icon-192.png"),
                    it.get("customizable", 0), it.get("in_stock", 1),
                ),
            )
        db.upsert("store_settings", ["key"], {"key": "menu_catalog_version", "value": "baba_full_menu_v4"})

    db.commit()
    db.close()


def load_store_settings(db):
    rows = db.fetchall("SELECT key, value FROM store_settings")
    s = {r["key"]: r["value"] for r in rows}
    rev = db.fetchone("SELECT COUNT(*) AS cnt, AVG(rating) AS avg_r FROM reviews")
    cnt = int(rev["cnt"]) if rev and rev["cnt"] else 0
    avg_rating = round(float(rev["avg_r"]), 1) if cnt > 0 and rev["avg_r"] is not None else 4.9
    return {
        "store_name": s.get("store_name", "Foodie Baba"),
        "is_open": s.get("is_open", "1") == "1",
        "prep_time": s.get("prep_time", "20–25 mins"),
        "delivery_fee": int(s.get("delivery_fee", "0") or 0),
        "banner_text": s.get("banner_text", ""),
        "upi_id": s.get("upi_id", "paytm.s3g26re@pty"),
        "whatsapp_number": s.get("whatsapp_number", "917440872021"),
        "avg_rating": avg_rating,
        "reviews_count": cnt,
        "db_engine": "postgres" if db.is_pg else "sqlite",
    }


def compute_coupon_discount(db, code, subtotal):
    code = (code or "").strip().upper()
    if not code:
        return "", 0, None
    row = db.fetchone("SELECT * FROM coupons WHERE UPPER(code) = ? AND active = 1", (code,))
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
        if length < 0 or length > 450_000:
            raise ValueError("Invalid payload length (max 450KB)")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def _get_auth_token(self, query_params=None):
        auth = (self.headers.get("Authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        if query_params and "token" in query_params:
            return (query_params["token"][0] or "").strip()
        return ""

    def _get_current_user(self, db, query_params=None):
        token = self._get_auth_token(query_params)
        if not token:
            return None
        now = int(time.time())
        user = db.fetchone(
            """
            SELECT u.* FROM auth_tokens t
            JOIN users u ON u.phone = t.phone
            WHERE t.token = ? AND t.expires_at > ?
            """,
            (token, now),
        )
        if not user:
            return None
        user["orders_count"] = int(
            db.scalar(
                "SELECT COUNT(*) FROM orders WHERE customer_phone LIKE ? AND status != 'Cancelled'",
                (f"%{user['phone']}%",),
            )
        )
        user = ensure_user_referral(db, user)
        user["is_admin"] = is_admin_user(user["phone"], user.get("email", ""))
        return _public_user(user)

    def _has_valid_pin(self, query_params=None):
        token = self._get_auth_token(query_params)
        if token:
            db = get_db()
            user = self._get_current_user(db, query_params)
            db.close()
            if user and user.get("is_admin"):
                return True
        return False

    def _require_kitchen_pin(self, query_params=None):
        if not self._has_valid_pin(query_params):
            self._send_json({"error": "Unauthorized: Admin login required"}, status=401)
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

        if path == "/.well-known/assetlinks.json":
            asset_path = os.path.join(BASE_DIR, ".well-known", "assetlinks.json")
            if os.path.exists(asset_path):
                with open(asset_path, "rb") as f:
                    body = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            self._send_json({"error": "Not found"}, status=404)
            return

        if path.endswith("/api/health"):
            db = get_db()
            items_cnt = int(db.scalar("SELECT COUNT(*) FROM menu_items"))
            store = load_store_settings(db)
            db.close()
            self._send_json({
                "status": "ok",
                "brand": store["store_name"],
                "menu_items": items_cnt,
                "is_open": store["is_open"],
                "db_engine": store["db_engine"],
                "sms_provider": "fast2sms" if FAST2SMS_API_KEY else ("2factor" if TWOFACTOR_API_KEY else "none"),
            })
            return

        if path.endswith("/api/auth/me"):
            db = get_db()
            user = self._get_current_user(db)
            db.close()
            if not user:
                self._send_json({"error": "Not logged in"}, status=401)
                return
            self._send_json({"user": user})
            return

        if path.endswith("/api/store"):
            db = get_db()
            store = load_store_settings(db)
            coupons = db.fetchall("SELECT * FROM coupons WHERE active = 1 ORDER BY min_order ASC")
            db.close()
            self._send_json({"store": store, "coupons": coupons})
            return

        if path.endswith("/api/reviews"):
            db = get_db()
            rows = db.fetchall("SELECT id, order_code, customer_name, rating, comment, created_at FROM reviews ORDER BY id DESC LIMIT 30")
            rev = db.fetchone("SELECT COUNT(*) AS cnt, AVG(rating) AS avg_r FROM reviews")
            db.close()
            cnt = int(rev["cnt"]) if rev and rev["cnt"] else 0
            self._send_json({
                "reviews": rows,
                "count": cnt,
                "avg_rating": round(float(rev["avg_r"]), 1) if cnt > 0 and rev["avg_r"] is not None else 4.9,
            })
            return

        if path.endswith("/api/menu"):
            db = get_db()
            rows = db.fetchall("SELECT * FROM menu_items ORDER BY id ASC")
            db.close()
            self._send_json({"items": rows})
            return

        if path.endswith("/api/coupons"):
            db = get_db()
            if self._has_valid_pin(qs):
                rows = db.fetchall("SELECT * FROM coupons ORDER BY id DESC")
            else:
                rows = db.fetchall("SELECT * FROM coupons WHERE active = 1 ORDER BY min_order ASC")
            db.close()
            self._send_json({"coupons": rows})
            return

        if path.endswith("/api/orders/export"):
            if not self._require_kitchen_pin(qs):
                return
            db = get_db()
            rows = db.fetchall("SELECT * FROM orders ORDER BY id DESC")
            db.close()
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow([
                "Order Code", "DateTime (IST)", "Customer", "Phone", "Mode",
                "Address/Table", "Items", "Subtotal", "Coupon Discount", "Coins Used",
                "Packing Fee", "Total", "Payment Method", "Payment Status", "Order Status", "Notes"
            ])
            def _csv_safe(v):
                s = str(v if v is not None else "")
                return "'" + s if s and s[0] in ("=", "+", "-", "@", "\t", "\r") else s

            for r in rows:
                items = json.loads(r["items_json"])
                items_str = "; ".join(f"{i['qty']}x {i['name']}" for i in items)
                dt_str = datetime.fromtimestamp(r["created_at"], IST).strftime("%Y-%m-%d %H:%M")
                writer.writerow([
                    _csv_safe(r["order_code"]), dt_str, _csv_safe(r["customer_name"]), _csv_safe(r["customer_phone"]),
                    _csv_safe(r["order_mode"]), _csv_safe(r["table_or_address"]), _csv_safe(items_str), r["subtotal"],
                    r["discount"], r["coins_used"], r["delivery_fee"], r["total"],
                    _csv_safe(r["payment_method"]), _csv_safe(r["payment_status"]), _csv_safe(r["status"]), _csv_safe(r["cooking_instructions"])
                ])
            self._send_csv(buf.getvalue(), "foodie_baba_orders.csv")
            return

        if path.endswith("/api/orders"):
            phone = (qs.get("phone", [""])[0] or "").strip()
            db = get_db()
            auto_cancel_expired_orders(db)
            auth_user = self._get_current_user(db, qs)
            is_admin = bool(auth_user and auth_user.get("is_admin"))
            if is_admin:
                if phone:
                    p10 = re.sub(r"\D", "", phone)[-10:]
                    rows = db.fetchall(
                        "SELECT * FROM orders WHERE customer_phone LIKE ? ORDER BY id DESC LIMIT 100",
                        (f"%{p10 or phone}%",),
                    )
                else:
                    rows = db.fetchall("SELECT * FROM orders ORDER BY id DESC LIMIT 100")
            else:
                target_phone = auth_user["phone"] if auth_user else ""
                if target_phone:
                    rows = db.fetchall(
                        "SELECT * FROM orders WHERE customer_phone LIKE ? ORDER BY id DESC LIMIT 50",
                        (f"%{target_phone}%",),
                    )
                else:
                    rows = []
            reviewed_map = {
                r["order_id"]: {"rating": r["rating"], "comment": r["comment"]}
                for r in db.fetchall("SELECT order_id, rating, comment FROM reviews")
            }
            db.close()
            orders = []
            for d in rows:
                d["items"] = json.loads(d.pop("items_json"))
                if d["id"] in reviewed_map:
                    d["review"] = reviewed_map[d["id"]]
                orders.append(d)
            self._send_json({"orders": orders})
            return

        if path.endswith("/api/analytics"):
            if not self._require_kitchen_pin(qs):
                return
            db = get_db()
            auto_cancel_expired_orders(db)
            rows = db.fetchall("SELECT * FROM orders ORDER BY id DESC")
            users_cnt = int(db.scalar("SELECT COUNT(*) FROM users"))
            recent_reviews = db.fetchall("SELECT * FROM reviews ORDER BY id DESC LIMIT 5")
            rev_agg = db.fetchone("SELECT COUNT(*) AS cnt, AVG(rating) AS avg_r FROM reviews")
            engine = "postgres" if db.is_pg else "sqlite"
            db.close()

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
                if int(r["created_at"]) >= start_of_day:
                    today_orders += 1
                    today_rev += int(r["total"])
                if r["status"] in ("Placed", "Approved", "Preparing"):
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
            rev_cnt = int(rev_agg["cnt"]) if rev_agg and rev_agg["cnt"] else 0
            self._send_json({
                "today_orders": today_orders,
                "today_revenue": today_rev,
                "total_orders": total_orders,
                "total_revenue": total_rev,
                "active_queue": active_queue,
                "avg_order_value": aov,
                "registered_users": users_cnt,
                "avg_rating": round(float(rev_agg["avg_r"]), 1) if rev_cnt > 0 and rev_agg["avg_r"] is not None else 4.9,
                "reviews_count": rev_cnt,
                "recent_reviews": recent_reviews,
                "top_customers": top_customers,
                "payment_split": payment_split,
                "mode_split": mode_split,
                "top_dishes": top_dishes,
                "db_engine": engine,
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

        if path.endswith("/api/auth/signup"):
            try:
                data = self._read_json()
                name = str(data.get("name") or "").strip()[:80]
                phone = normalize_phone(data.get("phone"))
                email = normalize_email(data.get("email"))
                password = str(data.get("password") or "")
                ref_in = re.sub(r"[^A-Za-z0-9]", "", str(data.get("referral_code") or "")).upper()[:12]
                if not name:
                    self._send_json({"error": "Kripya apna naam darj karein"}, status=400)
                    return
                if not phone:
                    self._send_json({"error": "Valid 10-digit mobile number darj karein"}, status=400)
                    return
                if not email:
                    self._send_json({"error": "Valid email address darj karein"}, status=400)
                    return
                if len(password) < 6:
                    self._send_json({"error": "Password kam se kam 6 characters ka hona chahiye"}, status=400)
                    return
                now = int(time.time())
                db = get_db()
                by_email = db.fetchone("SELECT * FROM users WHERE LOWER(email) = ?", (email,))
                if by_email:
                    if int(by_email.get("email_verified") or 0) == 1:
                        db.close()
                        self._send_json({"error": "Is email se account pehle se bana hai. Log In karein."}, status=409)
                        return
                    if by_email.get("phone") != phone:
                        db.close()
                        self._send_json({"error": "Yeh email kisi aur mobile number se registered hai."}, status=409)
                        return
                by_phone = db.fetchone("SELECT * FROM users WHERE phone = ?", (phone,))
                if by_phone:
                    if int(by_phone.get("email_verified") or 0) == 1:
                        db.close()
                        self._send_json({"error": "Is mobile number se account pehle se bana hai. Apne registered email se Log In karein."}, status=409)
                        return
                    existing_em = (by_phone.get("email") or "").strip().lower()
                    if existing_em and existing_em != email:
                        db.close()
                        self._send_json({"error": "Is mobile number se pehle se ek account bana hai."}, status=409)
                        return
                otp_row = db.fetchone("SELECT * FROM email_otps WHERE email = ?", (email,))
                if otp_row and now - int(otp_row.get("last_sent") or 0) < 30:
                    wait_s = 30 - (now - int(otp_row.get("last_sent") or 0))
                    db.close()
                    self._send_json({"error": f"Kripya {wait_s} second baad dubara koshish karein"}, status=429)
                    return
                pw_hash = hash_password(password)
                if by_phone:
                    db.execute(
                        "UPDATE users SET name = ?, email = ?, password_hash = ?, email_verified = 0, last_login = ? WHERE phone = ?",
                        (name, email, pw_hash, now, phone),
                    )
                else:
                    ref_code = make_referral_code(phone)
                    db.execute(
                        """
                        INSERT INTO users (phone, name, address, coins, referral_code, referred_by, email, password_hash, email_verified, created_at, last_login)
                        VALUES (?, ?, '', 25, ?, '', ?, ?, 0, ?, ?)
                        """,
                        (phone, name, ref_code, email, pw_hash, now, now),
                    )
                if ref_in:
                    u_row = db.fetchone("SELECT referred_by FROM users WHERE phone = ?", (phone,))
                    if u_row and not (u_row.get("referred_by") or "").strip():
                        referrer = db.fetchone("SELECT phone FROM users WHERE UPPER(referral_code) = ? AND phone != ?", (ref_in, phone))
                        if referrer:
                            db.execute("UPDATE users SET referred_by = ? WHERE phone = ?", (f"PENDING:{referrer['phone']}", phone))
                otp_code = f"{secrets.randbelow(900000) + 100000}"
                if otp_row:
                    db.execute(
                        "UPDATE email_otps SET purpose = 'verify', otp_code = ?, expires_at = ?, attempts = 0, last_sent = ? WHERE email = ?",
                        (otp_code, now + 600, now, email),
                    )
                else:
                    db.execute(
                        "INSERT INTO email_otps (email, purpose, otp_code, expires_at, attempts, last_sent) VALUES (?, 'verify', ?, ?, 0, ?)",
                        (email, otp_code, now + 600, now),
                    )
                db.commit()
                db.close()
                sent, err = send_email_otp(email, otp_code, "verify")
                if not sent:
                    self._send_json({"error": f"Verification email bhejne me dikkat aayi: {err}"}, status=502)
                    return
                self._send_json({"ok": True, "email": email, "message": "OTP sent to your email"})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/auth/login"):
            try:
                data = self._read_json()
                email = normalize_email(data.get("email"))
                password = str(data.get("password") or "")
                if not email or not password:
                    self._send_json({"error": "Email aur Password dono darj karein"}, status=400)
                    return
                now = int(time.time())
                db = get_db()
                user = db.fetchone("SELECT * FROM users WHERE LOWER(email) = ?", (email,))
                if not user or not verify_password(password, user.get("password_hash", "")):
                    db.close()
                    self._send_json({"error": "Email ya Password galat hai"}, status=401)
                    return
                if int(user.get("email_verified") or 0) != 1:
                    otp_code = f"{secrets.randbelow(900000) + 100000}"
                    otp_row = db.fetchone("SELECT * FROM email_otps WHERE email = ?", (email,))
                    if otp_row:
                        db.execute(
                            "UPDATE email_otps SET purpose = 'verify', otp_code = ?, expires_at = ?, attempts = 0, last_sent = ? WHERE email = ?",
                            (otp_code, now + 600, now, email),
                        )
                    else:
                        db.execute(
                            "INSERT INTO email_otps (email, purpose, otp_code, expires_at, attempts, last_sent) VALUES (?, 'verify', ?, ?, 0, ?)",
                            (email, otp_code, now + 600, now),
                        )
                    db.commit()
                    db.close()
                    sent, err = send_email_otp(email, otp_code, "verify")
                    if not sent:
                        self._send_json({"error": f"Email verify nahi hai aur OTP bhejne me error aaya: {err}"}, status=502)
                        return
                    self._send_json({"ok": False, "needs_verification": True, "email": email, "error": "Pehle email OTP se verify karein. Naya OTP bhej diya gaya hai."})
                    return
                token = secrets.token_hex(32)
                db.execute("INSERT INTO auth_tokens (token, phone, expires_at) VALUES (?, ?, ?)", (token, user["phone"], now + 86400 * 30))
                db.execute("UPDATE users SET last_login = ? WHERE phone = ?", (now, user["phone"]))
                db.commit()
                user["orders_count"] = int(db.scalar("SELECT COUNT(*) FROM orders WHERE customer_phone LIKE ? AND status != 'Cancelled'", (f"%{user['phone']}%",)))
                user = ensure_user_referral(db, user)
                user["is_admin"] = is_admin_user(user["phone"], user.get("email", ""))
                db.close()
                self._send_json({"ok": True, "token": token, "user": _public_user(user)})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/auth/verify-email"):
            try:
                data = self._read_json()
                email = normalize_email(data.get("email"))
                otp_in = re.sub(r"\D", "", str(data.get("otp") or ""))[:6]
                if not email or len(otp_in) != 6:
                    self._send_json({"error": "Valid email aur 6-digit OTP darj karein"}, status=400)
                    return
                now = int(time.time())
                db = get_db()
                otp_row = db.fetchone("SELECT * FROM email_otps WHERE email = ? AND purpose = 'verify'", (email,))
                if not otp_row:
                    db.close()
                    self._send_json({"error": "Pehle Sign Up karke OTP mangwayein"}, status=400)
                    return
                if int(otp_row["expires_at"]) < now:
                    db.close()
                    self._send_json({"error": "OTP expire ho gaya hai. Resend OTP dabayein."}, status=400)
                    return
                if int(otp_row["attempts"]) >= 5:
                    db.close()
                    self._send_json({"error": "Zyada galat attempts. Naya OTP mangwayein."}, status=429)
                    return
                if not hmac.compare_digest(str(otp_row["otp_code"]), otp_in):
                    db.execute("UPDATE email_otps SET attempts = attempts + 1 WHERE email = ?", (email,))
                    db.commit()
                    db.close()
                    self._send_json({"error": "Galat OTP. Dobara check karein."}, status=400)
                    return
                user = db.fetchone("SELECT * FROM users WHERE LOWER(email) = ?", (email,))
                if not user:
                    db.close()
                    self._send_json({"error": "Account nahi mila. Dobara Sign Up karein."}, status=404)
                    return
                referral_bonus = 0
                ref_by = str(user.get("referred_by") or "")
                if ref_by.startswith("PENDING:"):
                    referrer_phone = ref_by.split(":", 1)[1]
                    referrer = db.fetchone("SELECT phone FROM users WHERE phone = ?", (referrer_phone,))
                    if referrer:
                        referral_bonus = 25
                        db.execute("UPDATE users SET coins = coins + 25 WHERE phone = ?", (referrer_phone,))
                        db.execute("UPDATE users SET coins = coins + 25, referred_by = ? WHERE phone = ?", (referrer_phone, user["phone"]))
                    else:
                        db.execute("UPDATE users SET referred_by = '' WHERE phone = ?", (user["phone"],))
                db.execute("UPDATE users SET email_verified = 1, last_login = ? WHERE phone = ?", (now, user["phone"]))
                db.execute("DELETE FROM email_otps WHERE email = ?", (email,))
                token = secrets.token_hex(32)
                db.execute("INSERT INTO auth_tokens (token, phone, expires_at) VALUES (?, ?, ?)", (token, user["phone"], now + 86400 * 30))
                db.commit()
                updated = db.fetchone("SELECT * FROM users WHERE phone = ?", (user["phone"],))
                updated["orders_count"] = int(db.scalar("SELECT COUNT(*) FROM orders WHERE customer_phone LIKE ? AND status != 'Cancelled'", (f"%{updated['phone']}%",)))
                updated = ensure_user_referral(db, updated)
                updated["is_admin"] = is_admin_user(updated["phone"], updated.get("email", ""))
                db.close()
                self._send_json({"ok": True, "token": token, "user": _public_user(updated), "referral_bonus": referral_bonus})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/auth/resend-email-otp"):
            try:
                data = self._read_json()
                email = normalize_email(data.get("email"))
                purpose = "reset" if str(data.get("purpose") or "") == "reset" else "verify"
                if not email:
                    self._send_json({"error": "Valid email address darj karein"}, status=400)
                    return
                now = int(time.time())
                db = get_db()
                user = db.fetchone("SELECT phone FROM users WHERE LOWER(email) = ?", (email,))
                if not user:
                    db.close()
                    self._send_json({"error": "Is email se koi account nahi mila"}, status=404)
                    return
                otp_row = db.fetchone("SELECT * FROM email_otps WHERE email = ?", (email,))
                if otp_row and now - int(otp_row.get("last_sent") or 0) < 30:
                    wait_s = 30 - (now - int(otp_row.get("last_sent") or 0))
                    db.close()
                    self._send_json({"error": f"Kripya {wait_s} second baad dubara bhejein"}, status=429)
                    return
                otp_code = f"{secrets.randbelow(900000) + 100000}"
                if otp_row:
                    db.execute(
                        "UPDATE email_otps SET purpose = ?, otp_code = ?, expires_at = ?, attempts = 0, last_sent = ? WHERE email = ?",
                        (purpose, otp_code, now + 600, now, email),
                    )
                else:
                    db.execute(
                        "INSERT INTO email_otps (email, purpose, otp_code, expires_at, attempts, last_sent) VALUES (?, ?, ?, ?, 0, ?)",
                        (email, purpose, otp_code, now + 600, now),
                    )
                db.commit()
                db.close()
                sent, err = send_email_otp(email, otp_code, purpose)
                if not sent:
                    self._send_json({"error": f"Email bhejne me dikkat aayi: {err}"}, status=502)
                    return
                self._send_json({"ok": True, "email": email, "message": "OTP sent"})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/auth/forgot-password"):
            try:
                data = self._read_json()
                email = normalize_email(data.get("email"))
                if not email:
                    self._send_json({"error": "Valid email address darj karein"}, status=400)
                    return
                now = int(time.time())
                db = get_db()
                user = db.fetchone("SELECT phone FROM users WHERE LOWER(email) = ?", (email,))
                if not user:
                    db.close()
                    self._send_json({"error": "Is email se koi account nahi mila"}, status=404)
                    return
                otp_row = db.fetchone("SELECT * FROM email_otps WHERE email = ?", (email,))
                if otp_row and now - int(otp_row.get("last_sent") or 0) < 30:
                    wait_s = 30 - (now - int(otp_row.get("last_sent") or 0))
                    db.close()
                    self._send_json({"error": f"Kripya {wait_s} second baad dubara bhejein"}, status=429)
                    return
                otp_code = f"{secrets.randbelow(900000) + 100000}"
                if otp_row:
                    db.execute(
                        "UPDATE email_otps SET purpose = 'reset', otp_code = ?, expires_at = ?, attempts = 0, last_sent = ? WHERE email = ?",
                        (otp_code, now + 600, now, email),
                    )
                else:
                    db.execute(
                        "INSERT INTO email_otps (email, purpose, otp_code, expires_at, attempts, last_sent) VALUES (?, 'reset', ?, ?, 0, ?)",
                        (email, otp_code, now + 600, now),
                    )
                db.commit()
                db.close()
                sent, err = send_email_otp(email, otp_code, "reset")
                if not sent:
                    self._send_json({"error": f"Reset OTP bhejne me dikkat aayi: {err}"}, status=502)
                    return
                self._send_json({"ok": True, "email": email, "message": "Password reset OTP sent"})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/auth/reset-password"):
            try:
                data = self._read_json()
                email = normalize_email(data.get("email"))
                otp_in = re.sub(r"\D", "", str(data.get("otp") or ""))[:6]
                new_pw = str(data.get("new_password") or "")
                if not email or len(otp_in) != 6:
                    self._send_json({"error": "Valid email aur 6-digit OTP darj karein"}, status=400)
                    return
                if len(new_pw) < 6:
                    self._send_json({"error": "Naya password kam se kam 6 characters ka hona chahiye"}, status=400)
                    return
                now = int(time.time())
                db = get_db()
                otp_row = db.fetchone("SELECT * FROM email_otps WHERE email = ? AND purpose = 'reset'", (email,))
                if not otp_row:
                    db.close()
                    self._send_json({"error": "Pehle Forgot Password OTP mangwayein"}, status=400)
                    return
                if int(otp_row["expires_at"]) < now:
                    db.close()
                    self._send_json({"error": "OTP expire ho gaya hai"}, status=400)
                    return
                if int(otp_row["attempts"]) >= 5:
                    db.close()
                    self._send_json({"error": "Zyada galat attempts. Naya OTP mangwayein."}, status=429)
                    return
                if not hmac.compare_digest(str(otp_row["otp_code"]), otp_in):
                    db.execute("UPDATE email_otps SET attempts = attempts + 1 WHERE email = ?", (email,))
                    db.commit()
                    db.close()
                    self._send_json({"error": "Galat OTP"}, status=400)
                    return
                db.execute("UPDATE users SET password_hash = ?, email_verified = 1 WHERE LOWER(email) = ?", (hash_password(new_pw), email))
                db.execute("DELETE FROM email_otps WHERE email = ?", (email,))
                db.commit()
                db.close()
                self._send_json({"ok": True, "message": "Password updated! Ab login karein."})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/auth/send-otp"):
            try:
                data = self._read_json()
                phone = normalize_phone(data.get("phone"))
                if not phone:
                    self._send_json({"error": "Please enter a valid 10-digit Indian mobile number"}, status=400)
                    return
                now = int(time.time())
                db = get_db()
                prev = db.fetchone("SELECT last_sent FROM otp_sessions WHERE phone = ?", (phone,))
                if prev and (now - int(prev["last_sent"])) < 15:
                    wait_s = 15 - (now - int(prev["last_sent"]))
                    db.close()
                    self._send_json({"error": f"Please wait {wait_s}s before requesting another OTP"}, status=429)
                    return

                otp_code = f"{secrets.randbelow(900000) + 100000}"
                db.upsert("otp_sessions", ["phone"], {
                    "phone": phone,
                    "otp_code": otp_code,
                    "expires_at": now + 300,
                    "attempts": 0,
                    "last_sent": now,
                })
                existing_user = db.fetchone("SELECT name FROM users WHERE phone = ?", (phone,))
                db.commit()
                db.close()

                sent_real, mode, sms_err = send_sms_otp(phone, otp_code)
                if not sent_real:
                    try:
                        db_del = get_db()
                        db_del.execute("DELETE FROM otp_sessions WHERE phone = ?", (phone,))
                        db_del.commit()
                        db_del.close()
                    except Exception:
                        pass
                    self._send_json(
                        {
                            "ok": False,
                            "error": "SMS OTP send nahi ho paya. Thodi der baad dobara try karein.",
                            "sms_mode": mode,
                            "sms_sent": False,
                            "sms_error": sms_err,
                        },
                        status=502,
                    )
                    return

                existing_name = ((existing_user or {}).get("name") or "").strip()
                needs_name = (not is_admin_phone(phone)) and (not existing_user or existing_name in ("", "Foodie Guest"))
                resp = {
                    "ok": True,
                    "phone": phone,
                    "sms_mode": mode,
                    "sms_sent": True,
                    "is_existing_user": bool(existing_user),
                    "needs_name": needs_name,
                    "expires_in": 300,
                }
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
                ref_in = re.sub(r"[^A-Za-z0-9]", "", str(data.get("referral_code") or "")).upper()[:12]
                if not phone or len(otp) != 6:
                    self._send_json({"error": "Valid mobile number and 6-digit OTP required"}, status=400)
                    return

                now = int(time.time())
                db = get_db()
                sess = db.fetchone("SELECT * FROM otp_sessions WHERE phone = ?", (phone,))
                if not sess:
                    db.close()
                    self._send_json({"error": "OTP not requested or expired. Please request again."}, status=400)
                    return
                if now > int(sess["expires_at"]):
                    db.execute("DELETE FROM otp_sessions WHERE phone = ?", (phone,))
                    db.commit()
                    db.close()
                    self._send_json({"error": "OTP expired. Please request a new OTP."}, status=400)
                    return
                if int(sess["attempts"]) >= 5:
                    db.execute("DELETE FROM otp_sessions WHERE phone = ?", (phone,))
                    db.commit()
                    db.close()
                    self._send_json({"error": "Too many wrong attempts. Request a fresh OTP."}, status=429)
                    return
                if sess["otp_code"] != otp:
                    db.execute("UPDATE otp_sessions SET attempts = attempts + 1 WHERE phone = ?", (phone,))
                    db.commit()
                    db.close()
                    self._send_json({"error": "Galat OTP — please check and try again"}, status=400)
                    return

                existing = db.fetchone("SELECT * FROM users WHERE phone = ?", (phone,))
                db.execute("DELETE FROM otp_sessions WHERE phone = ?", (phone,))
                is_new = False
                referral_bonus = 0
                if existing:
                    new_name = name_in or existing["name"]
                    db.execute("UPDATE users SET name = ?, last_login = ? WHERE phone = ?", (new_name, now, phone))
                else:
                    is_new = True
                    referred_by = ""
                    if ref_in:
                        referrer = db.fetchone(
                            "SELECT phone, coins FROM users WHERE UPPER(referral_code) = ? AND phone != ?",
                            (ref_in, phone),
                        )
                        if referrer:
                            referred_by = referrer["phone"]
                            referral_bonus = 25
                            db.execute(
                                "UPDATE users SET coins = coins + 25 WHERE phone = ?",
                                (referrer["phone"],),
                            )
                    db.execute(
                        "INSERT INTO users (phone, name, address, coins, referral_code, referred_by, created_at, last_login) VALUES (?, ?, '', ?, ?, ?, ?, ?)",
                        (phone, name_in or "", 25 + referral_bonus, make_referral_code(phone), referred_by, now, now),
                    )

                token = secrets.token_urlsafe(32)
                db.execute(
                    "INSERT INTO auth_tokens (token, phone, expires_at) VALUES (?, ?, ?)",
                    (token, phone, now + 30 * 86400),
                )
                db.commit()
                user = db.fetchone("SELECT * FROM users WHERE phone = ?", (phone,))
                user["orders_count"] = int(
                    db.scalar(
                        "SELECT COUNT(*) FROM orders WHERE customer_phone LIKE ? AND status != 'Cancelled'",
                        (f"%{phone}%",),
                    )
                )
                user = ensure_user_referral(db, user)
                user["is_admin"] = is_admin_user(phone, user.get("email", ""))
                final_name = (user.get("name") or "").strip()
                needs_name = (not user["is_admin"]) and (final_name in ("", "Foodie Guest"))
                db.close()
                self._send_json({"ok": True, "token": token, "user": user, "is_new": is_new, "needs_name": needs_name, "referral_bonus": referral_bonus})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/auth/profile"):
            try:
                data = self._read_json()
                db = get_db()
                user = self._get_current_user(db)
                if not user:
                    db.close()
                    self._send_json({"error": "Login required"}, status=401)
                    return
                if "name" in data:
                    name = str(data.get("name") or "").strip()[:80]
                    if not name:
                        db.close()
                        self._send_json({"error": "Kripya apna naam darj karein"}, status=400)
                        return
                else:
                    name = str(user.get("name") or "").strip()[:80]
                address = str(data.get("address") if "address" in data else user["address"]).strip()[:200]
                ref_in = re.sub(r"[^A-Za-z0-9]", "", str(data.get("referral_code") or "")).upper()[:12]
                referral_bonus = 0
                if ref_in and not (user.get("referred_by") or "").strip():
                    referrer = db.fetchone(
                        "SELECT phone FROM users WHERE UPPER(referral_code) = ? AND phone != ?",
                        (ref_in, user["phone"]),
                    )
                    if referrer:
                        referral_bonus = 25
                        db.execute("UPDATE users SET coins = coins + 25 WHERE phone = ?", (referrer["phone"],))
                        db.execute("UPDATE users SET coins = coins + 25, referred_by = ? WHERE phone = ?", (referrer["phone"], user["phone"]))
                db.execute("UPDATE users SET name = ?, address = ? WHERE phone = ?", (name, address, user["phone"]))
                db.commit()
                updated = db.fetchone("SELECT * FROM users WHERE phone = ?", (user["phone"],))
                updated = ensure_user_referral(db, updated)
                updated["orders_count"] = user["orders_count"]
                updated["is_admin"] = is_admin_user(user["phone"], updated.get("email", ""))
                db.close()
                self._send_json({"ok": True, "user": _public_user(updated), "referral_bonus": referral_bonus})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/auth/logout"):
            token = self._get_auth_token()
            if token:
                db = get_db()
                db.execute("DELETE FROM auth_tokens WHERE token = ?", (token,))
                db.commit()
                db.close()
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
                db = get_db()
                auth_user = self._get_current_user(db)
                if not auth_user:
                    db.close()
                    self._send_json({"error": "Login required to submit review"}, status=401)
                    return
                order = db.fetchone("SELECT * FROM orders WHERE id = ?", (order_id,))
                if not order:
                    db.close()
                    self._send_json({"error": "Order not found"}, status=404)
                    return
                order_p10 = re.sub(r"\D", "", str(order.get("customer_phone") or ""))[-10:]
                if not auth_user.get("is_admin") and order_p10 != auth_user["phone"]:
                    db.close()
                    self._send_json({"error": "You can only review your own order"}, status=403)
                    return
                db.upsert("reviews", ["order_id"], {
                    "order_id": order["id"],
                    "order_code": order["order_code"],
                    "customer_name": order["customer_name"],
                    "customer_phone": order["customer_phone"],
                    "rating": rating,
                    "comment": comment,
                    "created_at": int(time.time()),
                })
                db.commit()
                db.close()
                self._send_json({"ok": True})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/kitchen/verify"):
            db = get_db()
            user = self._get_current_user(db)
            db.close()
            if user and user.get("is_admin"):
                self._send_json({"ok": True})
            else:
                self._send_json({"error": "Admin mobile OTP login required"}, status=403)
            return

        if path.endswith("/api/store"):
            if not self._require_kitchen_pin():
                return
            try:
                data = self._read_json()
                db = get_db()
                allowed = ("is_open", "prep_time", "delivery_fee", "banner_text", "upi_id", "whatsapp_number")
                for k in allowed:
                    if k in data:
                        val = "1" if (k == "is_open" and data[k]) else ("0" if k == "is_open" else str(data[k]).strip())
                        if k == "delivery_fee":
                            val = str(max(0, int(val or 0)))
                        db.upsert("store_settings", ["key"], {"key": k, "value": val})
                db.commit()
                store = load_store_settings(db)
                db.close()
                self._send_json({"ok": True, "store": store})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/coupons/validate"):
            try:
                data = self._read_json()
                subtotal = max(0, int(data.get("subtotal", 0)))
                db = get_db()
                code, disc, err = compute_coupon_discount(db, data.get("code"), subtotal)
                db.close()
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
                db = get_db()
                if action == "toggle":
                    cid = int(data["id"])
                    active = 1 if data.get("active") else 0
                    db.execute("UPDATE coupons SET active = ? WHERE id = ?", (active, cid))
                elif action == "delete":
                    cid = int(data["id"])
                    db.execute("DELETE FROM coupons WHERE id = ?", (cid,))
                else:
                    code = str(data.get("code") or "").strip().upper()
                    if not code or len(code) < 3:
                        db.close()
                        self._send_json({"error": "Coupon code must be at least 3 chars"}, status=400)
                        return
                    dtype = data.get("discount_type") if data.get("discount_type") in ("percent", "flat") else "flat"
                    dval = max(1, int(data.get("discount_value", 10)))
                    if dtype == "percent":
                        dval = min(100, dval)
                    min_ord = max(0, int(data.get("min_order", 0)))
                    max_disc = max(dval, int(data.get("max_discount", dval)))
                    desc = str(data.get("description") or f"{dval}{'%' if dtype=='percent' else '₹'} OFF (min ₹{min_ord})").strip()
                    db.execute(
                        """
                        INSERT INTO coupons (code, discount_type, discount_value, min_order, max_discount, description, active)
                        VALUES (?, ?, ?, ?, ?, ?, 1)
                        """,
                        (code, dtype, dval, min_ord, max_disc, desc),
                    )
                db.commit()
                rows = db.fetchall("SELECT * FROM coupons ORDER BY id DESC")
                db.close()
                self._send_json({"ok": True, "coupons": rows})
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
                safe_data_img = image_url.startswith(("data:image/jpeg;base64,", "data:image/png;base64,", "data:image/webp;base64,"))
                if not (image_url.startswith("./images/") or safe_data_img):
                    image_url = "./images/baba-tea-icon-192.png"
                bestseller = 1 if data.get("bestseller") else 0
                customizable = 1 if data.get("customizable") else 0
                desc = str(data.get("description") or f"Freshly prepared {name} at Foodie Baba.").strip()
                db = get_db()
                new_id = db.insert_returning_id(
                    """
                    INSERT INTO menu_items (name, category, price, description, rating, bestseller, veg, image_url, customizable, in_stock)
                    VALUES (?, ?, ?, ?, 4.8, ?, 1, ?, ?, 1)
                    """,
                    (name, category, price, desc, bestseller, image_url, customizable),
                )
                db.commit()
                row = db.fetchone("SELECT * FROM menu_items WHERE id = ?", (new_id,))
                db.close()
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
                image_url = str(data.get("image_url") or "").strip()
                safe_data_img = image_url.startswith(("data:image/jpeg;base64,", "data:image/png;base64,", "data:image/webp;base64,"))
                if image_url and not (image_url.startswith("./images/") or safe_data_img):
                    image_url = ""
                bestseller = 1 if data.get("bestseller") else 0
                in_stock_val = (1 if data.get("in_stock") else 0) if "in_stock" in data else None
                if not name or price < 1:
                    self._send_json({"error": "Valid name and price required"}, status=400)
                    return
                db = get_db()
                cur = db.execute(
                    """
                    UPDATE menu_items
                    SET name = ?, price = ?,
                        category = COALESCE(NULLIF(?, ''), category),
                        image_url = COALESCE(NULLIF(?, ''), image_url),
                        bestseller = ?,
                        in_stock = COALESCE(?, in_stock)
                    WHERE id = ?
                    """,
                    (name, price, category, image_url, bestseller, in_stock_val, item_id),
                )
                db.commit()
                updated = cur.rowcount
                db.close()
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
                db = get_db()
                cur = db.execute("DELETE FROM menu_items WHERE id = ?", (item_id,))
                db.commit()
                deleted = cur.rowcount
                db.close()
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
                db = get_db()
                cur = db.execute("UPDATE menu_items SET in_stock = ? WHERE id = ?", (in_stock, item_id))
                db.commit()
                updated = cur.rowcount
                db.close()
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
                db = get_db()
                store = load_store_settings(db)
                if not store["is_open"]:
                    db.close()
                    self._send_json({"error": "Foodie Baba is currently closed for new orders."}, status=403)
                    return

                raw_items = data.get("items", [])
                if not isinstance(raw_items, list) or not raw_items:
                    db.close()
                    self._send_json({"error": "Cart is empty"}, status=400)
                    return

                customer_name = str(data.get("customer_name") or "").strip()
                customer_phone = str(data.get("customer_phone") or "").strip()
                table_or_address = str(data.get("table_or_address") or "").strip()
                cooking_instructions = str(data.get("cooking_instructions") or "").strip()[:200]
                payment_utr = str(data.get("payment_utr") or "").strip()[:40]
                order_mode = str(data.get("order_mode") or "Dine-In").strip()
                payment_method = str(data.get("payment_method") or "UPI").strip()

                if not customer_name or not customer_phone or not table_or_address:
                    db.close()
                    self._send_json({"error": "Name, phone, and address/table are required"}, status=400)
                    return
                if order_mode not in ("Delivery", "Dine-In", "Takeaway"):
                    order_mode = "Dine-In"
                if payment_method not in ("UPI", "Cash", "Card"):
                    payment_method = "UPI"

                verified_items = []
                subtotal = 0
                for entry in raw_items:
                    item_id = int(entry.get("id", 0))
                    qty = int(entry.get("qty", 0))
                    if qty < 1 or qty > 50:
                        db.close()
                        self._send_json({"error": "Invalid item quantity (must be 1-50)"}, status=400)
                        return
                    row = db.fetchone(
                        "SELECT id, name, price, in_stock FROM menu_items WHERE id = ?",
                        (item_id,),
                    )
                    if not row:
                        db.close()
                        self._send_json({"error": f"Menu item {item_id} not found"}, status=400)
                        return
                    if not row["in_stock"]:
                        db.close()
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

                coupon_code, discount, coupon_err = compute_coupon_discount(db, data.get("coupon_code"), subtotal)
                if data.get("coupon_code") and coupon_err:
                    db.close()
                    self._send_json({"error": coupon_err}, status=400)
                    return

                auth_user = self._get_current_user(db)
                coins_used = 0
                coins_earned = 0
                if auth_user and data.get("use_coins"):
                    max_redeem = min(int(auth_user["coins"]), int(subtotal * 0.20))
                    coins_used = max(0, max_redeem)

                delivery_fee = store["delivery_fee"] if order_mode == "Takeaway" else 0
                total = max(0, subtotal - discount - coins_used + delivery_fee)
                if auth_user:
                    coins_earned = max(1, total // 10)
                    new_balance = max(0, int(auth_user["coins"]) - coins_used + coins_earned)
                    db.execute(
                        "UPDATE users SET coins = ?, name = COALESCE(NULLIF(?, ''), name), address = COALESCE(NULLIF(?, ''), address) WHERE phone = ?",
                        (new_balance, customer_name[:80], table_or_address[:200], auth_user["phone"]),
                    )

                now = int(time.time())
                order_code = f"FB-{now % 10000:04d}-{secrets.randbelow(90) + 10}"

                order_id = db.insert_returning_id(
                    """
                    INSERT INTO orders (
                        order_code, customer_name, customer_phone, order_mode,
                        table_or_address, payment_method, payment_status, payment_utr, cooking_instructions,
                        coupon_code, items_json, subtotal, discount, coins_used, coins_earned,
                        delivery_fee, total, status, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, 'Pending', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Placed', ?, ?)
                    """,
                    (
                        order_code,
                        customer_name[:80],
                        customer_phone[:20],
                        order_mode,
                        table_or_address[:200],
                        payment_method,
                        payment_utr,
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
                db.commit()
                out = db.fetchone("SELECT * FROM orders WHERE id = ?", (order_id,))
                updated_coins = None
                if auth_user:
                    updated_coins = int(db.scalar("SELECT coins FROM users WHERE phone = ?", (auth_user["phone"],)))
                db.close()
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
                if status not in ("Placed", "Approved", "Preparing", "Ready", "Served", "Delivered", "Cancelled"):
                    self._send_json({"error": "Invalid status"}, status=400)
                    return
                db = get_db()
                auto_cancel_expired_orders(db)
                ord_row = db.fetchone("SELECT id, order_code, customer_name, customer_phone, total, status, coins_used, coins_earned FROM orders WHERE id = ?", (order_id,))
                if not ord_row:
                    db.close()
                    self._send_json({"error": "Order not found"}, status=404)
                    return
                prev_status = ord_row.get("status") or ""
                if prev_status == "Cancelled" and status != "Cancelled":
                    db.close()
                    self._send_json({"error": "Yeh order cancel ho chuka hai (5 min verify limit expire ho gayi thi)."}, status=400)
                    return
                db.execute("UPDATE orders SET status = ?, updated_at = ? WHERE id = ?", (status, int(time.time()), order_id))
                if status == "Cancelled" and prev_status != "Cancelled":
                    c_phone = normalize_phone(ord_row.get("customer_phone"))
                    c_used = int(ord_row.get("coins_used") or 0)
                    c_earned = int(ord_row.get("coins_earned") or 0)
                    if c_phone and (c_used > 0 or c_earned > 0):
                        u_row = db.fetchone("SELECT coins FROM users WHERE phone = ?", (c_phone,))
                        if u_row:
                            adj = max(0, int(u_row["coins"] or 0) + c_used - c_earned)
                            db.execute("UPDATE users SET coins = ? WHERE phone = ?", (adj, c_phone))
                db.commit()
                db.close()
                oc = ord_row["order_code"]
                tot = ord_row["total"]
                sms_map = {
                    "Approved": f"Foodie Baba: Order {oc} APPROVED! Kitchen mein tayar hoga.",
                    "Ready": f"Foodie Baba: Order {oc} READY hai! Counter/Table par le lein.",
                    "Delivered": f"Foodie Baba: Order {oc} (Rs.{tot}) Delivered. Dhanyavaad!",
                    "Cancelled": f"Foodie Baba: Order {oc} cancelled. Help: +91 7440872021",
                }
                sms_sent = False
                if status in sms_map:
                    sms_sent = send_sms_text(ord_row["customer_phone"], sms_map[status])
                self._send_json({"ok": True, "sms_sent": sms_sent})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        if path.endswith("/api/orders/address"):
            try:
                data = self._read_json()
                order_id = int(data["id"])
                address = str(data.get("table_or_address") or "").strip()[:200]
                if not address:
                    self._send_json({"error": "Address / Table required"}, status=400)
                    return
                db = get_db()
                auth_user = self._get_current_user(db)
                if not auth_user:
                    db.close()
                    self._send_json({"error": "Login required to update address"}, status=401)
                    return
                order = db.fetchone("SELECT id, customer_phone, status FROM orders WHERE id = ?", (order_id,))
                if not order:
                    db.close()
                    self._send_json({"error": "Order not found"}, status=404)
                    return
                order_p10 = re.sub(r"\D", "", str(order.get("customer_phone") or ""))[-10:]
                if not auth_user.get("is_admin") and order_p10 != auth_user["phone"]:
                    db.close()
                    self._send_json({"error": "You can only edit your own order"}, status=403)
                    return
                if not auth_user.get("is_admin") and order.get("status") in ("Delivered", "Served", "Cancelled"):
                    db.close()
                    self._send_json({"error": "Cannot change address after order is completed"}, status=400)
                    return
                db.execute(
                    "UPDATE orders SET table_or_address = ?, updated_at = ? WHERE id = ?",
                    (address, int(time.time()), order_id),
                )
                db.commit()
                db.close()
                self._send_json({"ok": True, "table_or_address": address})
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
                db = get_db()
                cur = db.execute("UPDATE orders SET payment_status = ?, updated_at = ? WHERE id = ?", (pstatus, int(time.time()), order_id))
                db.commit()
                updated = cur.rowcount
                db.close()
                if not updated:
                    self._send_json({"error": "Order not found"}, status=404)
                    return
                self._send_json({"ok": True})
            except Exception as e:
                self._send_json({"error": str(e)}, status=400)
            return

        self._send_json({"error": "Not found"}, status=404)


def _start_expired_order_sweeper():
    def _loop():
        while True:
            time.sleep(30)
            try:
                db = get_db()
                auto_cancel_expired_orders(db)
                db.close()
            except Exception:
                pass
    t = threading.Thread(target=_loop, daemon=True)
    t.start()


if __name__ == "__main__":
    init_db()
    _start_expired_order_sweeper()
    port = int(os.environ.get("PORT", "5050"))
    server = ThreadingHTTPServer(("0.0.0.0", port), FoodieBabaHandler)
    print(f"Foodie Baba Order App running on port {port} (DB: {'postgres' if USE_PG else 'sqlite'})")
    server.serve_forever()
