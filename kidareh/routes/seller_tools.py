from datetime import datetime, timezone
from flask import Blueprint, jsonify, request

from ..core import current_user, csrf_valid, get_connection

bp = Blueprint("seller_tools", __name__)


@bp.route("/api/seller/transactions", methods=["GET", "POST"])
def seller_transactions():
    user = current_user()
    if not user:
        return jsonify({"error": "authentication_required"}), 401
    if user.get("role") != "seller":
        return jsonify({"error": "seller_account_required"}), 403
    with get_connection() as connection:
        store = connection.execute("SELECT id FROM stores WHERE owner_id=?", (user["id"],)).fetchone()
        if store is None:
            return jsonify({"error": "store_required", "message": "ابتدا فروشگاهت را بساز."}), 409
        if request.method == "GET":
            now = datetime.now(timezone.utc)
            month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()
            totals = connection.execute(
                """SELECT
                    COALESCE(SUM(CASE WHEN kind='sale' THEN amount ELSE 0 END), 0) AS sales,
                    COALESCE(SUM(CASE WHEN kind='expense' THEN amount ELSE 0 END), 0) AS expenses
                   FROM seller_transactions WHERE owner_id=? AND store_id=? AND created_at>=?""",
                (user["id"], store["id"], month_start),
            ).fetchone()
            rows = connection.execute(
                """SELECT id, kind, amount, note, created_at FROM seller_transactions
                   WHERE owner_id=? AND store_id=? ORDER BY created_at DESC, id DESC LIMIT 30""",
                (user["id"], store["id"]),
            ).fetchall()
            sales, expenses = int(totals["sales"] or 0), int(totals["expenses"] or 0)
            return jsonify({"summary":{"sales":sales,"expenses":expenses,"net":sales-expenses},"items":[dict(row) for row in rows]})
        if not csrf_valid():
            return jsonify({"error": "csrf_failed"}), 400
        payload = request.get_json(silent=True) or {}
        if set(payload) - {"kind", "amount", "note"}:
            return jsonify({"error": "invalid_payload"}), 400
        kind = payload.get("kind")
        if kind not in {"sale", "expense"}:
            return jsonify({"error":"invalid_transaction_kind","message":"نوع ثبت معتبر نیست."}),400
        raw_amount = payload.get("amount")
        try:
            amount = int(raw_amount)
        except (TypeError, ValueError):
            amount = 0
        if isinstance(raw_amount, bool) or not 1 <= amount <= 10**12:
            return jsonify({"error":"invalid_amount","message":"مبلغ باید بیشتر از صفر و حداکثر یک تریلیون تومان باشد."}),400
        note = payload.get("note", "")
        if not isinstance(note, str) or len(note.strip()) > 120:
            return jsonify({"error":"invalid_note","message":"توضیح حداکثر ۱۲۰ نویسه باشد."}),400
        created_at = datetime.now(timezone.utc).isoformat()
        cursor = connection.execute(
            """INSERT INTO seller_transactions (store_id,owner_id,kind,amount,note,created_at)
               VALUES (?,?,?,?,?,?) RETURNING id""",
            (store["id"],user["id"],kind,amount,note.strip(),created_at),
        )
        return jsonify({"ok":True,"id":cursor.fetchone()["id"],"created_at":created_at}),201
