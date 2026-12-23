"""Canonical product catalog, seller matching and local offer discovery."""
from __future__ import annotations

import json
import math
import re
import unicodedata
from datetime import datetime, timezone

from flask import Blueprint, jsonify, request

from ..core import current_user, csrf_valid, get_connection
from ..data_catalog import CATEGORY_ALLOWED_IDS
from ..modules.admin.service import is_super_admin
from ..services import rate_limits

bp = Blueprint("catalog", __name__)


def _normalize_name(value: str) -> str:
    value = unicodedata.normalize("NFKC", value or "").translate(
        str.maketrans({"ي": "ی", "ك": "ک", "ۀ": "ه", "ة": "ه"})
    ).casefold()
    value = re.sub(r"[\u200c\s]+", " ", value)
    value = re.sub(r"[^\w\u0600-\u06ff ]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def _admin_error():
    user = current_user()
    if not user:
        return None, (jsonify({"error": "authentication_required"}), 401)
    if not is_super_admin(user):
        return None, (jsonify({"error": "admin_required"}), 403)
    return user, None


def _valid_coordinates(lat, lon):
    return (
        lat is not None and lon is not None
        and -90 <= lat <= 90 and -180 <= lon <= 180
    )


def _distance_km(lat1, lon1, lat2, lon2):
    radius = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.asin(min(1.0, math.sqrt(a)))


def _freshness(updated_at):
    value = str(updated_at or "").strip()
    if not value:
        return {"state": "unknown", "age_hours": None}
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        age = max(0.0, (datetime.now(timezone.utc) - parsed.astimezone(timezone.utc)).total_seconds() / 3600)
    except (TypeError, ValueError):
        return {"state": "unknown", "age_hours": None}
    state = "fresh" if age <= 24 else "recent" if age <= 24 * 7 else "stale"
    return {"state": state, "age_hours": round(age, 1)}


@bp.post("/api/catalog/products")
def create_catalog_product():
    actor, error = _admin_error()
    if error:
        return error
    if not csrf_valid():
        return jsonify({"error": "csrf_failed"}), 400

    payload = request.get_json(silent=True) or {}
    name = payload.get("canonical_name")
    category = payload.get("category")
    if not isinstance(name, str) or not 2 <= len(name.strip()) <= 180:
        return jsonify({"error": "invalid_canonical_name"}), 400
    if not isinstance(category, str) or category.strip() not in CATEGORY_ALLOWED_IDS:
        return jsonify({"error": "invalid_category"}), 400

    fields = {}
    for key, limit in (("brand", 100), ("model", 120), ("variant", 120), ("description", 2000)):
        value = payload.get(key, "")
        if not isinstance(value, str) or len(value.strip()) > limit:
            return jsonify({"error": "invalid_" + key}), 400
        fields[key] = value.strip()
    attributes = payload.get("attributes", {})
    if not isinstance(attributes, dict) or len(attributes) > 40:
        return jsonify({"error": "invalid_attributes"}), 400
    try:
        attributes_json = json.dumps(attributes, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_attributes"}), 400
    normalized = _normalize_name(" ".join(filter(None, [fields["brand"], name.strip(), fields["model"], fields["variant"]])))
    if len(normalized) < 2:
        return jsonify({"error": "invalid_canonical_name"}), 400

    try:
        with get_connection() as db:
            inserted = db.execute(
                """INSERT INTO catalog_products
                   (canonical_name, normalized_name, brand, model, variant, category,
                    description, attributes_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING id""",
                (name.strip(), normalized, fields["brand"], fields["model"], fields["variant"],
                 category.strip(), fields["description"], attributes_json),
            ).fetchone()
    except Exception as exc:
        if "uq_catalog_products_normalized_name" in str(exc) or "unique" in str(exc).lower():
            return jsonify({"error": "duplicate_catalog_product"}), 409
        raise
    return jsonify({"ok": True, "product_id": int(inserted["id"])}), 201


@bp.get("/api/catalog/products")
def search_catalog_products():
    query = request.args.get("q", "").strip()[:100]
    category = request.args.get("category", "").strip()[:60]
    city = request.args.get("city", "").strip()[:80]
    limit = min(50, max(1, request.args.get("limit", 20, type=int) or 20))
    where = ["p.status='active'"]
    params = []
    if query:
        normalized = _normalize_name(query)
        term = "%" + normalized + "%"
        where.append("(p.normalized_name LIKE ? OR LOWER(p.canonical_name) LIKE ? OR LOWER(p.brand) LIKE ? OR LOWER(p.model) LIKE ?)")
        params.extend([term, "%" + query.lower() + "%", "%" + query.lower() + "%", "%" + query.lower() + "%"])
    if category:
        where.append("p.category=?")
        params.append(category)
    if city:
        where.append("""EXISTS (
            SELECT 1 FROM listing_product_matches m
            JOIN listings l ON l.id=m.listing_id
            JOIN stores city_store ON city_store.id=l.store_id
              AND city_store.in_person=1 AND city_store.moderation_status='active'
            WHERE m.product_id=p.id AND m.status='approved' AND l.city=?
        )""")
        params.append(city)
    params.append(limit)
    with get_connection() as db:
        rows = db.execute(
            f"""SELECT p.id,p.canonical_name,p.brand,p.model,p.variant,p.category,
                       p.description,p.attributes_json,
                       COUNT(s.id) AS offer_count,
                       MIN(CASE WHEN s.id IS NOT NULL THEN l.price END) AS min_price,
                       MAX(CASE WHEN s.id IS NOT NULL THEN l.price END) AS max_price,
                       MAX(CASE WHEN s.id IS NOT NULL THEN l.price_updated_at END) AS latest_price_update
                FROM catalog_products p
                LEFT JOIN listing_product_matches m
                  ON m.product_id=p.id AND m.status='approved'
                LEFT JOIN listings l
                  ON l.id=m.listing_id AND l.availability_status<>'out_of_stock'
                LEFT JOIN stores s
                  ON s.id=l.store_id AND s.in_person=1 AND s.moderation_status='active'
                WHERE {' AND '.join(where)}
                GROUP BY p.id
                ORDER BY offer_count DESC, p.canonical_name ASC
                LIMIT ?""",
            params,
        ).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        try:
            item["attributes"] = json.loads(item.pop("attributes_json") or "{}")
        except (TypeError, ValueError):
            item["attributes"] = {}
            item.pop("attributes_json", None)
        item["offer_count"] = int(item["offer_count"] or 0)
        items.append(item)
    response = jsonify({"items": items, "count": len(items), "query": query, "category": category, "city": city})
    response.headers["Cache-Control"] = "public, max-age=15, stale-while-revalidate=30"
    return response


@bp.get("/api/catalog/products/<int:product_id>/offers")
def list_product_offers(product_id):
    lat = request.args.get("lat", type=float)
    lon = request.args.get("lon", type=float)
    has_location = lat is not None or lon is not None
    if has_location and not _valid_coordinates(lat, lon):
        return jsonify({"error": "invalid_coordinates"}), 400
    radius_km = min(100.0, max(1.0, request.args.get("radius_km", 25.0, type=float) or 25.0))
    city = request.args.get("city", "").strip()[:80]
    sort = request.args.get("sort", "recommended").strip().lower()
    if sort not in {"recommended", "price", "distance", "freshness", "stock"}:
        return jsonify({"error": "invalid_sort"}), 400

    where = [
        "p.id=?",
        "p.status='active'",
        "m.status='approved'",
        "l.availability_status<>'out_of_stock'",
        "s.in_person=1",
        "s.moderation_status='active'",
    ]
    params = [product_id]
    if city:
        where.append("l.city=?")
        params.append(city)
    if has_location:
        delta_lat = radius_km / 111.0
        cos_lat = max(0.01, abs(math.cos(math.radians(lat))))
        delta_lon = radius_km / (111.0 * cos_lat)
        where.extend([
            "s.latitude IS NOT NULL", "s.longitude IS NOT NULL",
            "s.latitude BETWEEN ? AND ?", "s.longitude BETWEEN ? AND ?",
        ])
        params.extend([lat - delta_lat, lat + delta_lat, lon - delta_lon, lon + delta_lon])

    with get_connection() as db:
        product = db.execute(
            "SELECT id,canonical_name,brand,model,variant,category FROM catalog_products WHERE id=? AND status='active'",
            (product_id,),
        ).fetchone()
        if not product:
            return jsonify({"error": "catalog_product_not_found"}), 404
        rows = db.execute(
            f"""SELECT l.id AS listing_id,l.title,l.price,l.city,l.description,
                       l.availability_status,l.price_updated_at,l.stock_updated_at,l.stock_quantity,
                       l.latitude AS listing_latitude,l.longitude AS listing_longitude,
                       s.id AS store_id,s.name AS store_name,s.address,s.hours,
                       s.latitude AS store_latitude,s.longitude AS store_longitude,
                       s.badge_until
                FROM listing_product_matches m
                JOIN listings l ON l.id=m.listing_id
                JOIN stores s ON s.id=l.store_id
                JOIN catalog_products p ON p.id=m.product_id
                WHERE {' AND '.join(where)}
                ORDER BY l.price ASC, l.id DESC
                LIMIT 250""",
            params,
        ).fetchall()

    offers = []
    for row in rows:
        item = dict(row)
        item["distance_km"] = None
        if has_location and item["store_latitude"] is not None and item["store_longitude"] is not None:
            item["distance_km"] = round(_distance_km(lat, lon, float(item["store_latitude"]), float(item["store_longitude"])), 2)
            if item["distance_km"] > radius_km:
                continue
        item["price_freshness"] = _freshness(item.get("price_updated_at"))
        item["stock_freshness"] = _freshness(item.get("stock_updated_at"))
        # Availability is a seller claim, not a platform-verified stock count.
        item["seller_reports_in_stock"] = item.get("availability_status") == "in_stock"
        item["stock_quantity"] = item.get("stock_quantity") if item["seller_reports_in_stock"] else None
        # A paid blue badge must never be presented as identity verification.
        item.pop("badge_until", None)
        item.pop("listing_latitude", None)
        item.pop("listing_longitude", None)
        offers.append(item)

    if sort == "price":
        offers.sort(key=lambda item: (item["price"], item["distance_km"] if item["distance_km"] is not None else float("inf")))
    elif sort == "distance":
        offers.sort(key=lambda item: (item["distance_km"] if item["distance_km"] is not None else float("inf"), item["price"]))
    elif sort == "freshness":
        offers.sort(key=lambda item: (
            item["price_freshness"]["age_hours"] if item["price_freshness"]["age_hours"] is not None else float("inf"),
            item["price"],
        ))
    elif sort == "stock":
        offers.sort(key=lambda item: (
            item["stock_freshness"]["age_hours"] if item["stock_freshness"]["age_hours"] is not None else float("inf"),
            item["price"],
        ))
    else:
        # Transparent, deterministic ordering: confirmed stock, freshness, then price/distance.
        offers.sort(key=lambda item: (
            not item["seller_reports_in_stock"],
            item["stock_freshness"]["age_hours"] if item["stock_freshness"]["age_hours"] is not None else float("inf"),
            item["price_freshness"]["age_hours"] if item["price_freshness"]["age_hours"] is not None else float("inf"),
            item["distance_km"] if item["distance_km"] is not None else float("inf"),
            item["price"],
        ))
    response = jsonify({
        "product": dict(product),
        "items": offers,
        "count": len(offers),
        "sort": sort,
        "nearby": has_location,
        "radius_km": radius_km if has_location else None,
    })
    response.headers["Cache-Control"] = "public, max-age=10, stale-while-revalidate=20"
    return response


@bp.post("/api/catalog/listings/<int:listing_id>/match")
def submit_listing_match(listing_id):
    user = current_user()
    if not user:
        return jsonify({"error": "authentication_required"}), 401
    if not csrf_valid():
        return jsonify({"error": "csrf_failed"}), 400
    payload = request.get_json(silent=True) or {}
    product_id = payload.get("product_id")
    if not isinstance(product_id, int) or product_id < 1:
        return jsonify({"error": "invalid_product_id"}), 400
    try:
        rate_limits.enforce("catalog_match_submit", user, limit=30, window_seconds=3600)
    except rate_limits.RateLimitExceeded as exc:
        return rate_limits.error_response(exc, "ثبت تطبیق کالا موقتاً محدود شده است.")

    with get_connection() as db:
        listing = db.execute(
            """SELECT l.id,l.owner_id,s.owner_id AS store_owner_id
               FROM listings l LEFT JOIN stores s ON s.id=l.store_id
               WHERE l.id=?""",
            (listing_id,),
        ).fetchone()
        if not listing:
            return jsonify({"error": "listing_not_found"}), 404
        if int(user["id"]) not in {listing["owner_id"], listing["store_owner_id"]}:
            return jsonify({"error": "listing_owner_required"}), 403
        product = db.execute(
            "SELECT id FROM catalog_products WHERE id=? AND status='active'",
            (product_id,),
        ).fetchone()
        if not product:
            return jsonify({"error": "catalog_product_not_found"}), 404
        db.execute(
            """INSERT INTO listing_product_matches
               (listing_id,product_id,status,submitted_by,reviewed_by,review_note,created_at,updated_at)
               VALUES (?,?,'pending',?,NULL,'',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)
               ON CONFLICT(listing_id) DO UPDATE SET
                 product_id=excluded.product_id,status='pending',
                 submitted_by=excluded.submitted_by,reviewed_by=NULL,
                 review_note='',updated_at=CURRENT_TIMESTAMP""",
            (listing_id, product_id, user["id"]),
        )
        match = db.execute(
            "SELECT id,status FROM listing_product_matches WHERE listing_id=?",
            (listing_id,),
        ).fetchone()
    return jsonify({"ok": True, "match": dict(match), "message": "تطبیق برای بررسی مدیر ارسال شد."}), 202


@bp.get("/api/catalog/listings/<int:listing_id>/match")
def get_listing_match(listing_id):
    user = current_user()
    if not user:
        return jsonify({"error": "authentication_required"}), 401
    with get_connection() as db:
        row = db.execute(
            """SELECT m.id,m.status,m.review_note,m.updated_at,
                      p.id AS product_id,p.canonical_name,p.brand,p.model,p.variant
               FROM listings l
               LEFT JOIN stores s ON s.id=l.store_id
               LEFT JOIN listing_product_matches m ON m.listing_id=l.id
               LEFT JOIN catalog_products p ON p.id=m.product_id
               WHERE l.id=? AND (l.owner_id=? OR s.owner_id=?)""",
            (listing_id, user["id"], user["id"]),
        ).fetchone()
    if not row:
        return jsonify({"error": "listing_not_found_or_forbidden"}), 404
    if row["id"] is None:
        return jsonify({"match": None})
    return jsonify({"match": dict(row)})


@bp.patch("/api/admin/catalog/matches/<int:match_id>")
def review_listing_match(match_id):
    actor, error = _admin_error()
    if error:
        return error
    if not csrf_valid():
        return jsonify({"error": "csrf_failed"}), 400
    payload = request.get_json(silent=True) or {}
    status = payload.get("status")
    note = payload.get("note", "")
    if status not in {"approved", "rejected"}:
        return jsonify({"error": "invalid_review_status"}), 400
    if not isinstance(note, str) or len(note.strip()) > 500:
        return jsonify({"error": "invalid_review_note"}), 400
    with get_connection() as db:
        updated = db.execute(
            """UPDATE listing_product_matches
               SET status=?,reviewed_by=?,review_note=?,updated_at=CURRENT_TIMESTAMP
               WHERE id=? RETURNING id,listing_id,product_id,status,reviewed_by,updated_at""",
            (status, actor["id"], note.strip(), match_id),
        ).fetchone()
    if not updated:
        return jsonify({"error": "match_not_found"}), 404
    return jsonify({"ok": True, "match": dict(updated)})


@bp.get("/api/admin/catalog/matches")
def list_pending_matches():
    _, error = _admin_error()
    if error:
        return error
    limit = min(100, max(1, request.args.get("limit", 30, type=int) or 30))
    with get_connection() as db:
        rows = db.execute(
            """SELECT m.id,m.listing_id,m.product_id,m.status,m.submitted_by,m.created_at,
                      l.title AS listing_title,l.category,l.city,l.price,
                      p.canonical_name,p.brand,p.model
               FROM listing_product_matches m
               JOIN listings l ON l.id=m.listing_id
               JOIN catalog_products p ON p.id=m.product_id
               WHERE m.status='pending'
               ORDER BY m.created_at ASC,m.id ASC LIMIT ?""",
            (limit,),
        ).fetchall()
    return jsonify({"items": [dict(row) for row in rows], "count": len(rows)})
