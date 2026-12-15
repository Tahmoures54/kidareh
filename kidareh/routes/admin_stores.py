"""Owner and super-admin controls for store moderation."""
import json
from flask import Blueprint, jsonify, request
from ..core import current_user, csrf_valid, get_connection
from ..modules.admin.service import is_super_admin, is_platform_owner, platform_role

bp = Blueprint("admin_stores", __name__)


def ensure_tables():
    """Idempotently add reversible store moderation state and its audit trail."""
    with get_connection() as db:
        is_postgres = getattr(db, "dialect_name", "") == "postgresql"
        if is_postgres:
            columns = {row["column_name"] for row in db.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name='stores'"
            ).fetchall()}
        else:
            columns = {row["name"] for row in db.execute("PRAGMA table_info(stores)").fetchall()}
        additions = {
            "moderation_status": "TEXT NOT NULL DEFAULT 'active'",
            "suspended_at": "TEXT NOT NULL DEFAULT ''",
            "suspended_by": "INTEGER",
            "suspension_reason": "TEXT NOT NULL DEFAULT ''",
            "deleted_at": "TEXT NOT NULL DEFAULT ''",
        }
        for name, declaration in additions.items():
            if name not in columns:
                db.execute(f"ALTER TABLE stores ADD COLUMN {name} {declaration}")
        db.execute("CREATE INDEX IF NOT EXISTS idx_stores_moderation_status_id ON stores(moderation_status,id DESC)")
        identity = "BIGSERIAL PRIMARY KEY" if is_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
        db.execute(f"""CREATE TABLE IF NOT EXISTS admin_audit_log (
            id {identity},
            actor_id INTEGER NOT NULL,
            action TEXT NOT NULL,
            target_type TEXT NOT NULL,
            target_id INTEGER NOT NULL,
            reason TEXT NOT NULL,
            metadata_json TEXT NOT NULL DEFAULT '{{}}',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_admin_audit_target ON admin_audit_log(target_type,target_id,id DESC)")


def _admin_error():
    user = current_user()
    if not user:
        return None, (jsonify({"error": "authentication_required"}), 401)
    if not is_super_admin(user):
        return None, (jsonify({"error": "admin_required", "message": "دسترسی مدیر ارشد لازم است."}), 403)
    return user, None


@bp.get("/api/admin/stores")
def list_admin_stores():
    user, error = _admin_error()
    if error:
        return error
    query = request.args.get("q", "").strip()[:100]
    status = request.args.get("status", "all")
    if status not in {"all", "active", "suspended", "deleted"}:
        return jsonify({"error": "invalid_status"}), 400
    page = max(1, request.args.get("page", 1, type=int) or 1)
    limit = min(100, max(1, request.args.get("limit", 25, type=int) or 25))
    where, params = ["1=1"], []
    if status != "all":
        where.append("s.moderation_status=?")
        params.append(status)
    if query:
        term = f"%{query}%"
        where.append("(s.name LIKE ? OR s.city LIKE ? OR u.name LIKE ? OR u.phone LIKE ?)")
        params.extend([term, term, term, term])
    params.extend([limit, (page - 1) * limit])
    with get_connection() as db:
        rows = db.execute(f"""SELECT s.id,s.name,s.city,s.moderation_status,
            s.suspended_at,s.suspension_reason,s.deleted_at,s.created_at,
            u.id AS owner_id,u.name AS owner_name,u.phone AS owner_phone
            FROM stores s LEFT JOIN users u ON u.id=s.owner_id
            WHERE {' AND '.join(where)}
            ORDER BY s.id DESC LIMIT ? OFFSET ?""", params).fetchall()
        total = db.execute(f"""SELECT COUNT(*) FROM stores s
            LEFT JOIN users u ON u.id=s.owner_id
            WHERE {' AND '.join(where)}""", params[:-2]).fetchone()[0]
    return jsonify({"items": [dict(row) for row in rows], "total": total, "page": page, "limit": limit,
                    "platform_role": platform_role(user)})


@bp.patch("/api/admin/stores/<int:store_id>")
def moderate_store(store_id):
    actor, error = _admin_error()
    if error:
        return error
    if not csrf_valid():
        return jsonify({"error": "csrf_failed"}), 400
    payload = request.get_json(silent=True) or {}
    action = payload.get("action")
    reason = payload.get("reason")
    if action not in {"suspend", "restore", "delete"}:
        return jsonify({"error": "invalid_action"}), 400
    if not isinstance(reason, str) or not 5 <= len(reason.strip()) <= 500:
        return jsonify({"error": "reason_required", "message": "دلیل اقدام باید بین ۵ تا ۵۰۰ نویسه باشد."}), 400
    if action == "delete" and not is_platform_owner(actor):
        return jsonify({"error": "owner_required", "message": "حذف نرم فروشگاه فقط در اختیار مالک پلتفرم است."}), 403
    with get_connection() as db:
        store = db.execute("SELECT id,owner_id,moderation_status FROM stores WHERE id=?", (store_id,)).fetchone()
        if not store:
            return jsonify({"error": "store_not_found"}), 404
        owner = db.execute("SELECT phone FROM users WHERE id=?", (store["owner_id"],)).fetchone() if store["owner_id"] else None
        from ..modules.admin.service import is_platform_owner_phone
        if owner and is_platform_owner_phone(owner["phone"]):
            return jsonify({"error": "protected_store", "message": "فروشگاه متعلق به مالک پلتفرم قابل مدیریت از این مسیر نیست."}), 403
        if action == "suspend":
            if store["moderation_status"] == "deleted":
                return jsonify({"error": "store_deleted", "message": "فروشگاه حذف نرم شده و قابل تعلیق نیست."}), 409
            db.execute("""UPDATE stores SET moderation_status='suspended',
                suspended_at=CURRENT_TIMESTAMP,suspended_by=?,suspension_reason=?,deleted_at=''
                WHERE id=?""", (actor["id"], reason.strip(), store_id))
        elif action == "restore":
            if store["moderation_status"] == "deleted" and not is_platform_owner(actor):
                return jsonify({"error": "owner_required", "message": "بازیابی فروشگاه حذف نرم‌شده فقط در اختیار مالک پلتفرم است."}), 403
            db.execute("""UPDATE stores SET moderation_status='active',deleted_at='',
                suspended_at='',suspended_by=NULL,suspension_reason='' WHERE id=?""", (store_id,))
        else:
            db.execute("""UPDATE stores SET moderation_status='deleted',deleted_at=CURRENT_TIMESTAMP,
                suspended_at='',suspended_by=NULL,suspension_reason=? WHERE id=?""", (reason.strip(), store_id))
        db.execute("""INSERT INTO admin_audit_log(actor_id,action,target_type,target_id,reason,metadata_json)
            VALUES(?,?,?,?,?,?)""", (actor["id"], action, "store", store_id, reason.strip(),
                                      json.dumps({"previous_status": store["moderation_status"]}, ensure_ascii=False)))
    return jsonify({"ok": True, "store_id": store_id, "status": "deleted" if action == "delete" else ("suspended" if action == "suspend" else "active")})


@bp.get("/api/admin/audit-log")
def list_admin_audit_log():
    _, error = _admin_error()
    if error:
        return error
    target_type = request.args.get("target_type", "").strip()
    target_id = request.args.get("target_id", type=int)
    page = max(1, request.args.get("page", 1, type=int) or 1)
    limit = min(100, max(1, request.args.get("limit", 25, type=int) or 25))
    where, params = ["1=1"], []
    if target_type in {"store", "listing", "user"}:
        where.append("a.target_type=?")
        params.append(target_type)
    if target_id and target_id > 0:
        where.append("a.target_id=?")
        params.append(target_id)
    params.extend([limit, (page - 1) * limit])
    with get_connection() as db:
        rows = db.execute(f"""SELECT a.id,a.actor_id,a.action,a.target_type,a.target_id,
            a.reason,a.created_at,u.name AS actor_name,u.phone AS actor_phone
            FROM admin_audit_log a LEFT JOIN users u ON u.id=a.actor_id
            WHERE {' AND '.join(where)} ORDER BY a.id DESC LIMIT ? OFFSET ?""", params).fetchall()
        total = db.execute(f"""SELECT COUNT(*) FROM admin_audit_log a
            WHERE {' AND '.join(where)}""", params[:-2]).fetchone()[0]
    return jsonify({"items": [dict(row) for row in rows], "total": total, "page": page, "limit": limit})
