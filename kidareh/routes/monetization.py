from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

from flask import Blueprint, current_app, jsonify, redirect, request, url_for

from ..core import current_user, csrf_valid, get_connection

bp = Blueprint("monetization", __name__)

PACKAGES = [
    {"id": "trial_boost_3d", "name": "شروع دیده‌شدن", "price": 9000, "days": 3, "icon": "✨", "tag": "شروع کم‌هزینه", "description": "اولویت موقت نمایش کالاها در نتایج مرتبط.", "features": ["اولویت نمایش کالاها", "مناسب برای آزمودن تبلیغ"]},
    {"id": "search_boost_7d", "name": "نشان ویژه جست‌وجو", "price": 49000, "days": 7, "icon": "🚀", "tag": "پیشنهاد محبوب", "description": "نمایش برجسته‌تر کالاهای فروشگاه در بازه هفت‌روزه.", "features": ["اولویت نمایش کالاها", "مدت ۷ روز"]},
    {"id": "search_boost_30d", "name": "نشان ویژه جست‌وجو", "price": 149000, "days": 30, "icon": "📈", "tag": "یک‌ماهه", "description": "یک ماه فرصت بیشتر برای دیده‌شدن کالاها.", "features": ["اولویت نمایش کالاها", "مدت ۳۰ روز"]},
    {"id": "market_story_1d", "name": "استوری بازار", "price": 19000, "days": 1, "icon": "📣", "tag": "۲۴ ساعته", "description": "معرفی فروشگاه در جایگاه استوری بازار شهر.", "features": ["جایگاه معرفی محلی", "مدت ۲۴ ساعت"]},
    {"id": "market_story_7d", "name": "استوری بازار", "price": 89000, "days": 7, "icon": "📣", "tag": "۷ روزه", "description": "معرفی فروشگاه در جایگاه استوری بازار شهر.", "features": ["جایگاه معرفی محلی", "مدت ۷ روز"]},
    {"id": "homepage_banner_7d", "name": "بنر فروشگاه", "price": 99000, "days": 7, "icon": "🖼️", "tag": "تبلیغ محلی", "description": "درخواست حضور فروشگاه در جایگاه بنر شهر؛ با برچسب تبلیغ.", "features": ["جایگاه بنر تبلیغاتی", "مدت ۷ روز"]},
    {"id": "visibility_bundle_7d", "name": "بسته دیده‌شدن", "price": 149000, "days": 7, "icon": "🌟", "tag": "بسته ترکیبی", "description": "ترکیبی از اولویت جست‌وجو و جایگاه‌های معرفی محلی.", "features": ["اولویت نمایش کالاها", "استوری و بنر محلی", "مدت ۷ روز"]},
    {"id": "store_banner_24h", "name": "کارت بنر ۲۴ ساعته", "price": 19000, "days": 1, "icon": "🖼️", "tag": "جایگاه محدود", "description": "معرفی فروشگاه در بنر چرخشی کی‌داره؛ حداکثر ۱۰ کارت فعال.", "features": ["نمایش در بنر بالای فهرست فروشگاه‌ها", "اعتبار ۲۴ ساعت پس از پرداخت موفق", "نمایش با برچسب تبلیغ"]},
    {"id": "blue_tick_30d", "name": "تیک آبی فروشگاه", "price": 79000, "days": 30, "icon": "☑️", "tag": "اعتماد بیشتر", "description": "نشان زمان‌دار فروشگاه. این نشان به‌تنهایی به معنی ضمانت کی‌داره نیست.", "features": ["نمایش نشان کنار نام فروشگاه", "مدت ۳۰ روز"]},
]

TAG_PACKAGES = [
    {"id": "listing_tag_sale", "name": "تگ حراج", "price": 19000, "days": 7, "icon": "🔥", "tag": "جلب توجه", "label": "حراج", "description": "اعتبار خرید تا ۳۰ روز پس از پرداخت قابل مصرف است؛ تگ پس از اعمال ۷ روز نمایش داده می‌شود.", "features": ["خرید تعداد دلخواه", "مصرف یک اعتبار هنگام اعمال روی کالا", "اعتبار خرید: ۳۰ روز از پرداخت", "نمایش تگ: ۷ روز از زمان اعمال"]},
    {"id": "listing_tag_special", "name": "تگ فروش ویژه", "price": 29000, "days": 7, "icon": "⭐", "tag": "ویژه", "label": "فروش ویژه", "description": "اعتبار خرید تا ۳۰ روز پس از پرداخت قابل مصرف است؛ تگ پس از اعمال ۷ روز نمایش داده می‌شود.", "features": ["خرید تعداد دلخواه", "مصرف یک اعتبار هنگام اعمال روی کالا", "اعتبار خرید: ۳۰ روز از پرداخت", "نمایش تگ: ۷ روز از زمان اعمال"]},
    {"id": "listing_tag_discount", "name": "تگ تخفیف‌دار", "price": 15000, "days": 7, "icon": "％", "tag": "اقتصادی", "label": "تخفیف‌دار", "description": "اعتبار خرید تا ۳۰ روز پس از پرداخت قابل مصرف است؛ تگ پس از اعمال ۷ روز نمایش داده می‌شود.", "features": ["خرید تعداد دلخواه", "مصرف یک اعتبار هنگام اعمال روی کالا", "اعتبار خرید: ۳۰ روز از پرداخت", "نمایش تگ: ۷ روز از زمان اعمال"]},
]
TAG_LABELS = {p["id"]: p["label"] for p in TAG_PACKAGES}
BANNER_PACKAGE_ID = "store_banner_24h"
BANNER_SLOT_LIMIT = 10
BANNER_CAMPAIGNS = {
    "always_on": "بنر عمومی کی‌داره",
    "spring": "جشنواره بهاره",
    "autumn": "جشنواره پاییزه",
    "winter": "جشنواره زمستانه",
    "black_friday": "بلک فرایدی",
    "festival": "جشنواره ویژه",
}
BANNER_PACKAGE = next(package for package in PACKAGES if package["id"] == BANNER_PACKAGE_ID)


def _process_banner_queue(db, now: str) -> None:
    """Expire completed banners and promote paid queue entries into free slots."""
    db.execute(
        """UPDATE monetization_orders SET status='expired'
           WHERE package_id=? AND status='active' AND id IN
             (SELECT order_id FROM monetization_banner_slots
              WHERE order_id IS NOT NULL AND expires_at<>'' AND expires_at<=?)""",
        (BANNER_PACKAGE_ID, now),
    )
    db.execute("UPDATE store_promotions SET status='expired' WHERE status='active' AND ends_at<=?", (now,))
    db.execute("UPDATE monetization_banner_slots SET order_id=NULL, expires_at='' WHERE expires_at<>'' AND expires_at<=?", (now,))
    free_slots = db.execute(
        "SELECT slot_no FROM monetization_banner_slots WHERE order_id IS NULL OR expires_at='' ORDER BY slot_no"
    ).fetchall()
    for free in free_slots:
        queued = db.execute(
            """SELECT id, store_id, user_id, campaign_key FROM monetization_orders
               WHERE package_id=? AND status='queued' ORDER BY paid_at ASC, id ASC LIMIT 1""",
            (BANNER_PACKAGE_ID,),
        ).fetchone()
        if not queued:
            break
        claim = db.execute("UPDATE monetization_orders SET status='activating' WHERE id=? AND status='queued'", (queued["id"],))
        if claim.rowcount != 1:
            continue
        ends = (datetime.fromisoformat(now) + timedelta(hours=24)).isoformat()
        assigned = db.execute(
            """UPDATE monetization_banner_slots SET order_id=?, expires_at=?
               WHERE slot_no=? AND (order_id IS NULL OR expires_at='' OR expires_at<=?)""",
            (queued["id"], ends, free["slot_no"], now),
        )
        if assigned.rowcount != 1:
            db.execute("UPDATE monetization_orders SET status='queued' WHERE id=? AND status='activating'", (queued["id"],))
            continue
        db.execute(
            """INSERT INTO store_promotions
               (store_id,user_id,package_id,starts_at,ends_at,status,campaign_key,banner_slot_no)
               VALUES (?,?,?,?,?,'active',?,?)""",
            (queued["store_id"], queued["user_id"], BANNER_PACKAGE_ID, now, ends, queued["campaign_key"], free["slot_no"]),
        )
        db.execute("UPDATE monetization_orders SET status='active', banner_slot_no=? WHERE id=? AND status='activating'", (free["slot_no"], queued["id"]))


def _banner_wait_estimate(db, now: str) -> dict:
    """Estimate the next available start using active slot expirations and FIFO orders."""
    _process_banner_queue(db, now)
    slots = db.execute(
        "SELECT expires_at FROM monetization_banner_slots WHERE order_id IS NOT NULL AND expires_at>?",
        (now,),
    ).fetchall()
    queued_count = db.execute(
        "SELECT COUNT(*) AS n FROM monetization_orders WHERE package_id=? AND status='queued'",
        (BANNER_PACKAGE_ID,),
    ).fetchone()["n"]
    releases = sorted(datetime.fromisoformat(row["expires_at"]) for row in slots)
    for _ in range(queued_count):
        if not releases:
            break
        next_release = releases.pop(0) + timedelta(hours=24)
        releases.append(next_release)
        releases.sort()
    if not releases:
        return {"queued": queued_count, "estimated_start_at": now, "estimated_wait_minutes": 0}
    estimate = releases[0]
    return {"queued": queued_count, "estimated_start_at": estimate.isoformat(),
            "estimated_wait_minutes": max(0, int((estimate - datetime.fromisoformat(now)).total_seconds() // 60))}

def _expire_tag_credit_lots(db, user_id: int, now: str) -> None:
    """Expire unused purchased credits after 30 days and record the balance loss."""
    expired = db.execute(
        """SELECT id, store_id, package_id, source_order_id, quantity_remaining
           FROM tag_credit_lots
           WHERE user_id=? AND quantity_remaining>0 AND expires_at<>'' AND expires_at<=?""",
        (user_id, now),
    ).fetchall()
    for lot in expired:
        quantity = int(lot["quantity_remaining"] or 0)
        if quantity <= 0:
            continue
        changed = db.execute(
            "UPDATE tag_credit_lots SET quantity_remaining=0 WHERE id=? AND quantity_remaining=?",
            (lot["id"], quantity),
        )
        if changed.rowcount == 1:
            db.execute(
                """INSERT INTO tag_credit_ledger
                   (user_id,store_id,package_id,delta,reason,order_id)
                   VALUES (?,?,?,?,?,?)""",
                (user_id, lot["store_id"], lot["package_id"], -quantity, "expired", lot["source_order_id"]),
            )


def ensure_tables():
    with get_connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS monetization_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, store_id INTEGER NOT NULL,
            package_id TEXT NOT NULL, listing_id INTEGER, amount_toman INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
            gateway_ref TEXT NOT NULL DEFAULT '', gateway_code TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, paid_at TEXT NOT NULL DEFAULT ''
            )""")
        order_columns = db.column_names("monetization_orders")
        if "listing_id" not in order_columns:
            db.execute("ALTER TABLE monetization_orders ADD COLUMN listing_id INTEGER")
        if "campaign_key" not in order_columns:
            db.execute("ALTER TABLE monetization_orders ADD COLUMN campaign_key TEXT NOT NULL DEFAULT ''")
        if "banner_slot_no" not in order_columns:
            db.execute("ALTER TABLE monetization_orders ADD COLUMN banner_slot_no INTEGER")
        if "quantity" not in order_columns:
            db.execute("ALTER TABLE monetization_orders ADD COLUMN quantity INTEGER NOT NULL DEFAULT 1")
        db.execute("""CREATE TABLE IF NOT EXISTS tag_credit_lots (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, store_id INTEGER NOT NULL,
            package_id TEXT NOT NULL, source_order_id INTEGER NOT NULL UNIQUE,
            quantity_remaining INTEGER NOT NULL, expires_at TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        credit_columns = db.column_names("tag_credit_lots")
        if "expires_at" not in credit_columns:
            db.execute("ALTER TABLE tag_credit_lots ADD COLUMN expires_at TEXT NOT NULL DEFAULT ''")
        legacy_lots = db.execute(
            "SELECT id, created_at FROM tag_credit_lots WHERE expires_at='' OR expires_at IS NULL"
        ).fetchall()
        for legacy_lot in legacy_lots:
            try:
                purchased_at = datetime.fromisoformat(str(legacy_lot["created_at"]).replace("Z", "+00:00"))
                if purchased_at.tzinfo is None:
                    purchased_at = purchased_at.replace(tzinfo=timezone.utc)
                credit_expiry = (purchased_at + timedelta(days=30)).isoformat()
            except (TypeError, ValueError):
                credit_expiry = datetime.now(timezone.utc).isoformat()
            db.execute(
                "UPDATE tag_credit_lots SET expires_at=? WHERE id=? AND (expires_at='' OR expires_at IS NULL)",
                (credit_expiry, legacy_lot["id"]),
            )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_tag_credit_lots_available "
            "ON tag_credit_lots(user_id, store_id, package_id, expires_at)"
        )
        db.execute("""CREATE TABLE IF NOT EXISTS tag_credit_ledger (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, store_id INTEGER NOT NULL,
            package_id TEXT NOT NULL, delta INTEGER NOT NULL, reason TEXT NOT NULL,
            listing_id INTEGER, order_id INTEGER, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        db.execute("""CREATE TABLE IF NOT EXISTS listing_tags (
            id INTEGER PRIMARY KEY AUTOINCREMENT, listing_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
            tag_type TEXT NOT NULL, starts_at TEXT NOT NULL, ends_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active', order_id INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        db.execute("DROP INDEX IF EXISTS idx_listing_tags_order")
        db.execute("CREATE INDEX IF NOT EXISTS idx_listing_tags_order ON listing_tags(order_id)")
        db.execute("UPDATE listing_tags SET status='expired' WHERE status='active' AND ends_at<=?", (datetime.now(timezone.utc).isoformat(),))
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_listing_tags_one_active ON listing_tags(listing_id) WHERE status='active'")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_monetization_gateway_ref ON monetization_orders(gateway_ref) WHERE gateway_ref <> ''")
        db.execute("""CREATE TABLE IF NOT EXISTS store_promotions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, store_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
            package_id TEXT NOT NULL, starts_at TEXT NOT NULL, ends_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        promotion_columns = db.column_names("store_promotions")
        if "campaign_key" not in promotion_columns:
            db.execute("ALTER TABLE store_promotions ADD COLUMN campaign_key TEXT NOT NULL DEFAULT ''")
        if "banner_slot_no" not in promotion_columns:
            db.execute("ALTER TABLE store_promotions ADD COLUMN banner_slot_no INTEGER")
        db.execute("""CREATE TABLE IF NOT EXISTS monetization_banner_slots (
            slot_no INTEGER PRIMARY KEY, order_id INTEGER, expires_at TEXT NOT NULL DEFAULT '')""")
        for slot_no in range(1, BANNER_SLOT_LIMIT + 1):
            db.execute(
                "INSERT INTO monetization_banner_slots (slot_no, order_id, expires_at) VALUES (?, NULL, '') ON CONFLICT(slot_no) DO NOTHING",
                (slot_no,),
            )
        columns = db.column_names("stores")
        if "badge_until" not in columns:
            db.execute("ALTER TABLE stores ADD COLUMN badge_until TEXT NOT NULL DEFAULT ''")
        listing_columns = db.column_names("listings")
        if "featured_until" not in listing_columns:
            db.execute("ALTER TABLE listings ADD COLUMN featured_until TEXT NOT NULL DEFAULT ''")
        now = datetime.now(timezone.utc).isoformat()
        # Clear legacy pre-payment reservations while migrating to paid FIFO queueing.
        db.execute("""UPDATE monetization_banner_slots SET order_id=NULL, expires_at=''
                      WHERE order_id IN (SELECT id FROM monetization_orders
                                         WHERE package_id=? AND status='pending')""", (BANNER_PACKAGE_ID,))
        db.execute("UPDATE listings SET featured=0 WHERE featured=1 AND featured_until<>'' AND featured_until<?", (now,))
        db.execute("UPDATE store_promotions SET status='expired' WHERE status='active' AND ends_at<?", (now,))

ZIBAL_REQUEST_URL = "https://gateway.zibal.ir/v1/request"
ZIBAL_VERIFY_URL = "https://gateway.zibal.ir/v1/verify"
ZIBAL_START_URL = "https://gateway.zibal.ir/start"


def zibal_merchant() -> str:
    return os.environ.get("ZIBAL_MERCHANT", "").strip() or os.environ.get("ZIBAL_MERCHANT_ID", "").strip()


def zibal_request(url: str, payload: dict) -> dict:
    merchant = zibal_merchant()
    if not merchant:
        raise RuntimeError("درگاه زیبال پیکربندی نشده است. متغیر ZIBAL_MERCHANT را در تنظیمات سرور ثبت کنید.")
    body = json.dumps({"merchant": merchant, **payload}).encode("utf-8")
    req = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            data = json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        current_app.logger.warning("Zibal request failed (%s): %s", exc.code, detail)
        raise RuntimeError("زیبال درخواست پرداخت را نپذیرفت؛ لطفاً بعداً تلاش کنید.") from exc
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        current_app.logger.warning("Zibal connection/response error: %s", exc)
        raise RuntimeError("ارتباط با درگاه زیبال برقرار نشد.") from exc
    if not isinstance(data, dict):
        raise RuntimeError("پاسخ نامعتبر از درگاه زیبال دریافت شد.")
    return data

# The /monetization page itself is served by the pages blueprint so that every
# marketplace page shares one renderer (see kidareh/routes/pages.py).
@bp.get("/api/monetization/packages")
def packages():
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as db:
        _process_banner_queue(db, now)
        occupied = db.execute(
            "SELECT COUNT(*) AS count FROM monetization_banner_slots WHERE order_id IS NOT NULL AND expires_at>?",
            (now,),
        ).fetchone()["count"]
        wait = _banner_wait_estimate(db, now)
    return jsonify({
        "items": PACKAGES + TAG_PACKAGES,
        "tag_items": TAG_PACKAGES,
        "banner_campaigns": BANNER_CAMPAIGNS,
        "banner_capacity": {"limit": BANNER_SLOT_LIMIT, "occupied": occupied, "available": max(0, BANNER_SLOT_LIMIT - occupied), **wait},
        "currency": "تومان",
        "payment_enabled": bool(zibal_merchant()),
    })

@bp.get("/api/my/listings")
def my_listings_for_tags():
    user = current_user()
    if not user:
        return jsonify({"error": "authentication_required"}), 401
    if user.get("role") != "seller":
        return jsonify({"error": "seller_account_required"}), 403
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as db:
        _expire_tag_credit_lots(db, user["id"], now)
        db.execute("UPDATE listing_tags SET status='expired' WHERE user_id=? AND status='active' AND ends_at<=?", (user["id"], now))
        rows = db.execute(
            """SELECT l.id, l.title, l.price, l.city,
                      (SELECT lt.tag_type FROM listing_tags lt WHERE lt.listing_id=l.id AND lt.status='active' AND lt.ends_at>? ORDER BY lt.ends_at DESC LIMIT 1) AS active_tag,
                      (SELECT lt.ends_at FROM listing_tags lt WHERE lt.listing_id=l.id AND lt.status='active' AND lt.ends_at>? ORDER BY lt.ends_at DESC LIMIT 1) AS tag_ends_at
               FROM listings l WHERE l.owner_id=? ORDER BY l.id DESC LIMIT 100""",
            (now, now, user["id"]),
        ).fetchall()
    with get_connection() as db:
        credits = db.execute(
            """SELECT package_id, SUM(quantity_remaining) AS quantity
               FROM tag_credit_lots WHERE user_id=? AND quantity_remaining>0 AND expires_at>?
               GROUP BY package_id""",
            (user["id"], now),
        ).fetchall()
    return jsonify({"items": [dict(row) for row in rows], "tag_labels": TAG_LABELS,
                    "tag_credits": {row["package_id"]: row["quantity"] for row in credits}})


@bp.get("/api/monetization/orders")
def my_orders():
    user = current_user()
    if not user:
        return jsonify({"error": "authentication_required"}), 401
    if user.get("role") != "seller":
        return jsonify({"error": "seller_account_required"}), 403
    with get_connection() as db:
        rows = db.execute("SELECT id, package_id, campaign_key, quantity, amount_toman, status, created_at, paid_at FROM monetization_orders WHERE user_id=? ORDER BY id DESC LIMIT 30", (user["id"],)).fetchall()
    return jsonify({"items": [dict(r) for r in rows]})

@bp.post("/api/monetization/orders")
def create_order():
    user = current_user()
    if not user:
        return jsonify({"error": "authentication_required", "message": "برای خرید بسته وارد حساب فروشنده شوید."}), 401
    if user.get("role") != "seller":
        return jsonify({"error": "seller_account_required", "message": "خرید بسته فقط برای حساب فروشنده فعال است."}), 403
    if not csrf_valid():
        return jsonify({"error": "csrf_failed"}), 400
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = {}
    all_packages = PACKAGES + TAG_PACKAGES
    package = next((p for p in all_packages if p["id"] == payload.get("package_id")), None)
    if not package:
        return jsonify({"error": "invalid_package", "message": "بسته انتخاب‌شده معتبر نیست."}), 400
    if not zibal_merchant():
        return jsonify({"error": "payment_unavailable", "message": "درگاه زیبال پیکربندی نشده است."}), 503
    listing_id = None
    is_listing_tag = package["id"] in TAG_LABELS
    try:
        quantity = int(payload.get("quantity", 1)) if is_listing_tag else 1
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_quantity", "message": "تعداد اعتبار معتبر نیست."}), 400
    if is_listing_tag and not 1 <= quantity <= 500:
        return jsonify({"error": "invalid_quantity", "message": "تعداد هر سفارش باید بین ۱ تا ۵۰۰ باشد."}), 400
    amount_toman = package["price"] * quantity
    campaign_key = str(payload.get("campaign_key") or "").strip()
    if package["id"] == BANNER_PACKAGE_ID:
        if campaign_key not in BANNER_CAMPAIGNS:
            return jsonify({"error": "invalid_campaign", "message": "جشنواره انتخاب‌شده معتبر نیست."}), 400
    else:
        campaign_key = ""
    with get_connection() as db:
        store = db.execute("SELECT id FROM stores WHERE owner_id=?", (user["id"],)).fetchone()
        if not store:
            return jsonify({"error": "store_required", "message": "ابتدا از بخش فروشگاه من، فروشگاه خود را بسازید."}), 409
        store_id = store["id"]
        cursor = db.execute(
            """INSERT INTO monetization_orders
               (user_id, store_id, package_id, listing_id, amount_toman, status, campaign_key, quantity)
               VALUES (?, ?, ?, ?, ?, 'pending', ?, ?) RETURNING id""",
            (user["id"], store_id, package["id"], listing_id, amount_toman, campaign_key, quantity),
        )
        order_id = cursor.fetchone()["id"]
        # Banner capacity is not reserved before payment; a paid order joins the FIFO queue.
    callback_url = url_for("monetization.payment_callback", order_id=order_id, _external=True)
    try:
        result = zibal_request(ZIBAL_REQUEST_URL, {
            "amount": amount_toman * 10,
            "callbackUrl": callback_url,
            "orderId": f"kidareh-{order_id}",
            "description": f"خرید {package['name']} از کی‌داره - سفارش {order_id}",
            "mobile": user["phone"],
        })
        track_id = str(result.get("trackId", "")).strip()
        if result.get("result") != 100 or not track_id:
            raise RuntimeError(str(result.get("message") or "درخواست پرداخت در زیبال ناموفق بود."))
        with get_connection() as db:
            db.execute("UPDATE monetization_orders SET gateway_code=? WHERE id=? AND status='pending'", (track_id, order_id))
        return jsonify({
            "success": True,
            "order_id": order_id,
            "redirect_url": f"{ZIBAL_START_URL}/{track_id}",
        })
    except RuntimeError as exc:
        with get_connection() as db:
            db.execute("UPDATE monetization_orders SET status='failed' WHERE id=? AND status='pending'", (order_id,))
        # The merchant is configured (the pre-check above passed), so the failure
        # is in the gateway call itself, not in the configuration. Returning
        # "payment_unavailable" here would be misleading: monitoring and users
        # would both interpret it as "no merchant configured". ``gateway_error``
        # is the accurate code.
        return jsonify({"error": "gateway_error", "message": str(exc)}), 503


@bp.get("/monetization/callback")
def payment_callback():
    order_id = request.args.get("order_id", type=int)
    track_id = (request.args.get("trackId") or request.args.get("trackid") or "").strip()
    success = request.args.get("success")
    status = request.args.get("status")
    if success == "0" or status == "3":
        # A cancellation query must match the order's gateway track ID; never
        # let an unauthenticated arbitrary order_id release another seller's slot.
        if order_id and track_id and track_id.isdigit():
            now_cancelled = datetime.now(timezone.utc).isoformat()
            with get_connection() as db:
                matching = db.execute(
                    "SELECT id FROM monetization_orders WHERE id=? AND status='pending' AND gateway_code=?",
                    (order_id, track_id),
                ).fetchone()
                if matching:
                    db.execute("UPDATE monetization_orders SET status='cancelled' WHERE id=?", (order_id,))
        return redirect(url_for("pages.monetization_page", payment="cancelled"))
    if not order_id or not track_id or not track_id.isdigit():
        return redirect(url_for("pages.monetization_page", payment="unverified"))
    with get_connection() as db:
        order = db.execute("SELECT * FROM monetization_orders WHERE id=?", (order_id,)).fetchone()
    if not order or str(order["gateway_code"]) != track_id:
        return redirect(url_for("pages.monetization_page", payment="unverified"))
    if order["status"] in ("queued", "active"):
        return redirect(url_for("pages.seller_tags_page", payment="queued" if order["status"] == "queued" else "success", campaign="banner"))
    if order["status"] == "paid":
        if order["package_id"] in TAG_LABELS:
            return redirect(url_for("pages.seller_tags_page", payment="success"))
        return redirect(url_for("pages.monetization_page", payment="success"))
    if order["status"] != "pending":
        return redirect(url_for("pages.monetization_page", payment="unverified"))
    package = next((p for p in PACKAGES + TAG_PACKAGES if p["id"] == order["package_id"]), None)
    if not package:
        return redirect(url_for("pages.monetization_page", payment="unverified"))
    try:
        result = zibal_request(ZIBAL_VERIFY_URL, {"trackId": int(track_id)})
    except RuntimeError:
        return redirect(url_for("pages.monetization_page", payment="unverified"))
    if result.get("result") not in (100, 201):
        return redirect(url_for("pages.monetization_page", payment="unverified"))
    # Do not grant paid features unless the gateway explicitly confirms both
    # the exact amount (Rials) and the merchant-generated order ID.
    verified_amount = result.get("amount")
    if (
        isinstance(verified_amount, bool)
        or not isinstance(verified_amount, (int, str))
        or not str(verified_amount).isdigit()
        or int(verified_amount) != int(order["amount_toman"]) * 10
    ):
        current_app.logger.warning("Zibal amount missing/invalid/mismatched for monetization order %s", order_id)
        return redirect(url_for("pages.monetization_page", payment="unverified"))
    expected_order_id = f"kidareh-{order_id}"
    verified_order_id = result.get("orderId")
    if not isinstance(verified_order_id, (str, int)) or str(verified_order_id) != expected_order_id:
        current_app.logger.warning("Zibal order ID missing/invalid/mismatched for monetization order %s", order_id)
        return redirect(url_for("pages.monetization_page", payment="unverified"))
    now = datetime.now(timezone.utc)
    starts = now.isoformat()
    ends = (now + timedelta(days=package["days"])).isoformat()
    ref_id = str(result.get("refNumber") or track_id)
    with get_connection() as db:
        updated = db.execute(
            "UPDATE monetization_orders SET status='paid', gateway_ref=?, paid_at=CURRENT_TIMESTAMP WHERE id=? AND status='pending' AND gateway_code=?",
            (ref_id, order_id, track_id),
        )
        if updated.rowcount != 1:
            return redirect(url_for("pages.monetization_page", payment="unverified"))
        if package["id"] == BANNER_PACKAGE_ID:
            db.execute("UPDATE monetization_orders SET status='queued', paid_at=? WHERE id=? AND status='paid'", (starts, order_id))
            _process_banner_queue(db, starts)
        elif package["id"] in TAG_LABELS:
            db.execute(
                """INSERT INTO tag_credit_lots
                   (user_id,store_id,package_id,source_order_id,quantity_remaining,expires_at)
                   VALUES (?,?,?,?,?,?)""",
                (order["user_id"], order["store_id"], package["id"], order_id, int(order["quantity"] or 1), (now + timedelta(days=30)).isoformat()),
            )
            db.execute(
                """INSERT INTO tag_credit_ledger
                   (user_id,store_id,package_id,delta,reason,order_id)
                   VALUES (?,?,?,?,?,?)""",
                (order["user_id"], order["store_id"], package["id"], int(order["quantity"] or 1), "purchase", order_id),
            )
        else:
            db.execute(
                """INSERT INTO store_promotions
                   (store_id,user_id,package_id,starts_at,ends_at,status,campaign_key)
                   VALUES (?,?,?,?,?,'active',?)""",
                (order["store_id"], order["user_id"], package["id"], starts, ends, order["campaign_key"]),
            )
        if package["id"] == "blue_tick_30d":
            db.execute("UPDATE stores SET badge_until=? WHERE id=?", (ends, order["store_id"]))
        if package["id"] in ("trial_boost_3d", "search_boost_7d", "search_boost_30d", "visibility_bundle_7d"):
            db.execute("UPDATE listings SET featured=1, featured_until=? WHERE store_id=?", (ends, order["store_id"]))
    if package["id"] == BANNER_PACKAGE_ID:
        with get_connection() as db:
            final_order = db.execute("SELECT status FROM monetization_orders WHERE id=?", (order_id,)).fetchone()
        return redirect(url_for("pages.seller_tags_page", payment="success" if final_order and final_order["status"] == "active" else "queued", campaign="banner"))
    return redirect(url_for("pages.seller_tags_page", payment="success") if package["id"] in TAG_LABELS else url_for("pages.monetization_page", payment="success"))

@bp.post("/api/listing-tags/apply")
def apply_listing_tag():
    user = current_user()
    if not user:
        return jsonify({"error": "authentication_required"}), 401
    if user.get("role") != "seller":
        return jsonify({"error": "seller_account_required"}), 403
    if not csrf_valid():
        return jsonify({"error": "csrf_failed"}), 400
    payload = request.get_json(silent=True) or {}
    try:
        listing_id = int(payload.get("listing_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "listing_required", "message": "کالا را انتخاب کنید."}), 400
    package_id = str(payload.get("package_id") or "")
    if package_id not in TAG_LABELS:
        return jsonify({"error": "invalid_tag", "message": "نوع برچسب معتبر نیست."}), 400
    now = datetime.now(timezone.utc)
    starts = now.isoformat()
    ends = (now + timedelta(days=7)).isoformat()
    with get_connection() as db:
        _expire_tag_credit_lots(db, user["id"], starts)
        listing = db.execute("SELECT id, store_id FROM listings WHERE id=? AND owner_id=?", (listing_id, user["id"])).fetchone()
        if not listing or not listing["store_id"]:
            return jsonify({"error": "listing_forbidden", "message": "فقط کالای متعلق به فروشگاه خودتان را می‌توانید برچسب بزنید."}), 403
        db.execute(
            "UPDATE listing_tags SET status='expired' WHERE listing_id=? AND status='active' AND ends_at<=?",
            (listing_id, starts),
        )
        active = db.execute(
            "SELECT id FROM listing_tags WHERE listing_id=? AND status='active' AND ends_at>? LIMIT 1",
            (listing_id, starts),
        ).fetchone()
        if active:
            return jsonify({"error": "tag_already_active", "message": "این کالا هنوز برچسب فعال دارد."}), 409
        lot = db.execute(
            """SELECT id, source_order_id FROM tag_credit_lots
               WHERE user_id=? AND store_id=? AND package_id=? AND quantity_remaining>0
                 AND expires_at>? ORDER BY expires_at ASC, created_at ASC, id ASC LIMIT 1""",
            (user["id"], listing["store_id"], package_id, starts),
        ).fetchone()
        if not lot:
            return jsonify({"error": "insufficient_tag_credit", "message": "اعتبار این نوع برچسب کافی نیست. ابتدا اعتبار تهیه کنید."}), 409
        consumed = db.execute("UPDATE tag_credit_lots SET quantity_remaining=quantity_remaining-1 WHERE id=? AND quantity_remaining>0", (lot["id"],))
        if consumed.rowcount != 1:
            return jsonify({"error": "insufficient_tag_credit", "message": "اعتبار برچسب در دسترس نیست؛ دوباره تلاش کنید."}), 409
        inserted = db.execute(
            """INSERT INTO listing_tags (listing_id,user_id,tag_type,starts_at,ends_at,status,order_id)
               VALUES (?,?,?,?,?,'active',?)
               ON CONFLICT(listing_id) WHERE status='active' DO NOTHING RETURNING id""",
            (listing_id, user["id"], package_id, starts, ends, lot["source_order_id"]),
        ).fetchone()
        if not inserted:
            db.execute("UPDATE tag_credit_lots SET quantity_remaining=quantity_remaining+1 WHERE id=?", (lot["id"],))
            return jsonify({"error": "tag_already_active", "message": "این کالا هم‌زمان برچسب دیگری دریافت کرده است."}), 409
        db.execute(
            """INSERT INTO tag_credit_ledger (user_id,store_id,package_id,delta,reason,listing_id,order_id)
               VALUES (?,?,?,?,?,?,?)""",
            (user["id"], listing["store_id"], package_id, -1, "apply", listing_id, lot["source_order_id"]),
        )
    return jsonify({"success": True, "ends_at": ends, "message": "برچسب با موفقیت برای ۷ روز فعال شد."})


@bp.get("/api/monetization/status")
def monetization_status():
    user = current_user()
    if not user:
        return jsonify({"error": "authentication_required"}), 401
    if user.get("role") != "seller":
        return jsonify({"error": "seller_account_required"}), 403
    # ends_at is stored as an ISO-8601 string, so it must be compared with an
    # ISO-8601 "now": SQLite's CURRENT_TIMESTAMP uses a different format and
    # sorts incorrectly against ISO values within the same day.
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as db:
        _process_banner_queue(db, now)
        store = db.execute("SELECT id, badge_until FROM stores WHERE owner_id=?", (user["id"],)).fetchone()
        promos = db.execute(
            """SELECT package_id, campaign_key, banner_slot_no, starts_at, ends_at
               FROM store_promotions
               WHERE user_id=? AND status='active' AND ends_at>? ORDER BY ends_at DESC""",
            (user["id"], now),
        ).fetchall()
    with get_connection() as db:
        _expire_tag_credit_lots(db, user["id"], now)
        queued = db.execute(
            """SELECT o.id, o.campaign_key, o.paid_at, o.amount_toman,
                      (SELECT COUNT(*) FROM monetization_orders q
                       WHERE q.package_id=o.package_id AND q.status='queued'
                         AND (q.paid_at<o.paid_at OR (q.paid_at=o.paid_at AND q.id<=o.id))) AS queue_position
               FROM monetization_orders o WHERE o.user_id=? AND o.package_id=? AND o.status='queued'
               ORDER BY o.paid_at ASC, o.id ASC""",
            (user["id"], BANNER_PACKAGE_ID),
        ).fetchall()
        credits = db.execute(
            """SELECT package_id, SUM(quantity_remaining) AS quantity
               FROM tag_credit_lots WHERE user_id=? AND quantity_remaining>0 AND expires_at>? GROUP BY package_id""",
            (user["id"], now),
        ).fetchall()
    return jsonify({
        "store": dict(store) if store else None,
        "tag_credits": {row["package_id"]: row["quantity"] for row in credits},
        "banner_queue": [
            {**dict(row), "campaign_label": BANNER_CAMPAIGNS.get(row["campaign_key"], "بنر عمومی کی‌داره")}
            for row in queued
        ],
        "promotions": [
            {**dict(p), "campaign_label": BANNER_CAMPAIGNS.get(p["campaign_key"], "")}
            for p in promos
        ],
    })


@bp.get("/api/monetization/sponsored")
def sponsored_stores():
    city = request.args.get("city", "").strip()[:60]
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as db:
        _process_banner_queue(db, now)
    sql = """SELECT s.id, s.name, s.city, s.description, p.package_id, p.ends_at,
                    p.campaign_key, p.banner_slot_no,
                    (SELECT l.image_path FROM listings l
                     WHERE l.store_id=s.id AND l.image_path IS NOT NULL AND l.image_path<>''
                     ORDER BY l.id DESC LIMIT 1) AS image_path
             FROM store_promotions p JOIN stores s ON s.id=p.store_id
             WHERE p.status='active' AND p.ends_at>? AND p.package_id=?"""
    args = [now, BANNER_PACKAGE_ID]
    if city:
        sql += " AND s.city=?"
        args.append(city)
    sql += " ORDER BY p.banner_slot_no ASC, p.created_at DESC LIMIT 10"
    with get_connection() as db:
        rows = db.execute(sql, args).fetchall()
    items = []
    for row in rows[:BANNER_SLOT_LIMIT]:
        item = dict(row)
        item["placement_label"] = "تبلیغ"
        item["campaign_label"] = BANNER_CAMPAIGNS.get(item.get("campaign_key"), "بنر کی‌داره")
        items.append(item)
    return jsonify({"items": items, "limit": BANNER_SLOT_LIMIT})
