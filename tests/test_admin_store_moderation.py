"""End-to-end tests for owner-managed store suspension and soft deletion."""
import importlib
import datetime as dt

import main as app_module

VERIFIED_AT = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc).isoformat()
CSRF_TOKEN = "moderation-test-token"


def _patch_db(monkeypatch, path):
    monkeypatch.setattr(app_module, "DATABASE_PATH", path, raising=False)
    for name in ("kidareh.core", "kidareh.schema_init"):
        module = importlib.import_module(name)
        monkeypatch.setattr(module, "DATABASE_PATH", path, raising=False)


def _login(client, user_id):
    with client.session_transaction() as session:
        session["user_id"] = user_id
        session["csrf_token"] = CSRF_TOKEN
    client.environ_base["HTTP_X_CSRF_TOKEN"] = CSRF_TOKEN


def _setup(monkeypatch, tmp_path):
    for key in ("ADMIN_PHONE", "SUPER_ADMIN_PHONES"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("PLATFORM_OWNER_PHONE", "09121112233")
    database = tmp_path / "moderation.sqlite3"
    _patch_db(monkeypatch, database)
    monkeypatch.setitem(app_module.app.config, "TESTING", True)
    monkeypatch.setitem(app_module.app.config, "TESTING_OTP_CODE", False)
    app_module.initialize_database()
    with app_module.get_connection() as db:
        owner_id = db.execute(
            "INSERT INTO users(name,phone,password_hash,role,phone_verified_at) VALUES(?,?,?,?,?)",
            ("Platform Owner", "09121112233", "test", "buyer", VERIFIED_AT),
        ).lastrowid
        seller_id = db.execute(
            "INSERT INTO users(name,phone,password_hash,role,phone_verified_at) VALUES(?,?,?,?,?)",
            ("Store Seller", "09129998877", "test", "seller", VERIFIED_AT),
        ).lastrowid
        store_id = db.execute(
            "INSERT INTO stores(owner_id,name,city,description) VALUES(?,?,?,?)",
            (seller_id, "فروشگاه آزمایشی", "تبریز", "فروشگاه نمونه"),
        ).lastrowid
        listing_id = db.execute(
            "INSERT INTO listings(owner_id,store_id,title,category,city,price,description) VALUES(?,?,?,?,?,?,?)",
            (seller_id, store_id, "کالای آزمایشی", "home", "تبریز", 100000, "توضیح آزمایشی"),
        ).lastrowid
        db.commit()
    client = app_module.app.test_client()
    return client, owner_id, seller_id, store_id, listing_id


def test_platform_owner_can_suspend_and_restore_store_without_admin_phone(monkeypatch, tmp_path):
    client, owner_id, _, store_id, _ = _setup(monkeypatch, tmp_path)
    _login(client, owner_id)
    response = client.patch(
        f"/api/admin/stores/{store_id}",
        json={"action": "suspend", "reason": "گزارش تخلف تأییدشده"},
    )
    assert response.status_code == 200
    assert response.get_json()["status"] == "suspended"
    with app_module.get_connection() as db:
        row = db.execute("SELECT moderation_status,suspension_reason FROM stores WHERE id=?", (store_id,)).fetchone()
        audit = db.execute("SELECT action,target_type,target_id FROM admin_audit_log ORDER BY id DESC LIMIT 1").fetchone()
    assert row["moderation_status"] == "suspended"
    assert row["suspension_reason"] == "گزارش تخلف تأییدشده"
    assert (audit["action"], audit["target_type"], audit["target_id"]) == ("suspend", "store", store_id)

    restored = client.patch(
        f"/api/admin/stores/{store_id}",
        json={"action": "restore", "reason": "رفع مشکل و تأیید مجدد"},
    )
    assert restored.status_code == 200
    assert restored.get_json()["status"] == "active"


def test_suspended_store_and_products_are_hidden_from_public_routes(monkeypatch, tmp_path):
    client, owner_id, _, store_id, listing_id = _setup(monkeypatch, tmp_path)
    _login(client, owner_id)
    suspended = client.patch(
        f"/api/admin/stores/{store_id}",
        json={"action": "suspend", "reason": "تخلف در محتوای ویترین"},
    )
    assert suspended.status_code == 200

    assert all(x["id"] != store_id for x in client.get("/api/stores").get_json()["items"])
    assert client.get(f"/api/stores/{store_id}").status_code == 404
    assert client.get(f"/store/{store_id}").status_code == 200  # generic page shell; metadata is not exposed
    assert all(x["id"] != listing_id for x in client.get("/api/listings").get_json()["items"])
    assert client.get(f"/api/listings/{listing_id}").status_code == 404
    assert client.get(f"/product/{listing_id}").status_code == 200  # generic page shell; metadata is not exposed


def test_soft_delete_preserves_store_and_listing_rows_and_is_owner_only(monkeypatch, tmp_path):
    client, owner_id, _, store_id, listing_id = _setup(monkeypatch, tmp_path)
    _login(client, owner_id)
    deleted = client.patch(
        f"/api/admin/stores/{store_id}",
        json={"action": "delete", "reason": "درخواست رسمی حذف فروشگاه"},
    )
    assert deleted.status_code == 200
    assert deleted.get_json()["status"] == "deleted"
    with app_module.get_connection() as db:
        store = db.execute("SELECT moderation_status,deleted_at FROM stores WHERE id=?", (store_id,)).fetchone()
        listing = db.execute("SELECT id FROM listings WHERE id=?", (listing_id,)).fetchone()
    assert store["moderation_status"] == "deleted"
    assert store["deleted_at"]
    assert listing is not None


def test_moderation_rejects_missing_reason_and_non_admin(monkeypatch, tmp_path):
    client, owner_id, seller_id, store_id, _ = _setup(monkeypatch, tmp_path)
    _login(client, seller_id)
    denied = client.patch(
        f"/api/admin/stores/{store_id}",
        json={"action": "suspend", "reason": "معتبر"},
    )
    assert denied.status_code == 403
    _login(client, owner_id)
    invalid = client.patch(
        f"/api/admin/stores/{store_id}",
        json={"action": "suspend", "reason": "نه"},
    )
    assert invalid.status_code == 400


def test_soft_deleted_store_can_only_be_recovered_by_platform_owner(monkeypatch, tmp_path):
    client, owner_id, _, store_id, _ = _setup(monkeypatch, tmp_path)
    _login(client, owner_id)
    deleted = client.patch(
        f"/api/admin/stores/{store_id}",
        json={"action": "delete", "reason": "حذف نرم برای تخلف تکراری"},
    )
    _login(client, owner_id)
    assert deleted.status_code == 200
    restored = client.patch(
        f"/api/admin/stores/{store_id}",
        json={"action": "restore", "reason": "اعتراض بررسی شد و تأیید شد"},
    )
    assert restored.status_code == 200
    with app_module.get_connection() as db:
        row = db.execute("SELECT moderation_status,deleted_at FROM stores WHERE id=?", (store_id,)).fetchone()
    assert row["moderation_status"] == "active"
    assert row["deleted_at"] == ""


def test_delegated_super_admin_can_suspend_but_cannot_delete(monkeypatch, tmp_path):
    client, _, _, store_id, _ = _setup(monkeypatch, tmp_path)
    monkeypatch.setenv("SUPER_ADMIN_PHONES", "09123334455")
    with app_module.get_connection() as db:
        admin_id = db.execute(
            "INSERT INTO users(name,phone,password_hash,role,phone_verified_at) VALUES(?,?,?,?,?)",
            ("Delegated Admin", "09123334455", "test", "buyer", VERIFIED_AT),
        ).lastrowid
        db.commit()
    _login(client, admin_id)
    denied = client.patch(
        f"/api/admin/stores/{store_id}",
        json={"action": "delete", "reason": "حذف نرم توسط مدیر ارشد"},
    )
    assert denied.status_code == 403
    suspended = client.patch(
        f"/api/admin/stores/{store_id}",
        json={"action": "suspend", "reason": "تعلیق توسط مدیر ارشد"},
    )
    assert suspended.status_code == 200


def test_verified_platform_owner_is_not_locked_out_by_stale_ban_flag(monkeypatch, tmp_path):
    client, owner_id, _, _, _ = _setup(monkeypatch, tmp_path)
    with app_module.get_connection() as db:
        db.execute("UPDATE users SET is_banned=1 WHERE id=?", (owner_id,))
        db.commit()
    _login(client, owner_id)
    response = client.get("/api/admin/stores")
    assert response.status_code == 200
    assert response.get_json()["platform_role"] == "owner"


def test_auth_me_exposes_server_verified_platform_role(monkeypatch, tmp_path):
    client, owner_id, seller_id, _, _ = _setup(monkeypatch, tmp_path)

    _login(client, owner_id)
    owner_state = client.get("/api/auth/me").get_json()
    assert owner_state["platform_role"] == "owner"

    _login(client, seller_id)
    seller_state = client.get("/api/auth/me").get_json()
    assert seller_state["platform_role"] is None
