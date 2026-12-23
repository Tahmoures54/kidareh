"""Page rendering regression tests.

The original file had several leaks:

* ``app.config.update(TESTING=True)`` was not undone between tests.
* ``DATABASE_PATH`` was only patched on ``main``; ``kidareh.core`` and
  ``kidareh.schema_init`` kept the original path.
* ``_sign_in_test_seller`` never committed, and the DB connection context
  manager's behaviour was assumed rather than asserted.
* ``test_product_and_store_pages_include_ids`` and the search test relied on
  demo seed data without pinning it down — if seed was disabled (``LIARA_APP_ID``
  set on CI), the test crashed with ``TypeError: 'NoneType' is not subscriptable``.
* ``test_search_page_prefills_city...`` read ``static/js/pages.js`` via a
  relative path, breaking when pytest was invoked from another CWD.
"""
import importlib
from pathlib import Path

import main as app_module


# Env vars that the factory / initializer reads. Leaving them set (e.g. on
# Liara CI) flips behaviour into production mode and disables demo seed.
_ENV_VARS_TO_CLEAR = (
    "LIARA_APP_ID",
    "VERCEL",
    "KIDAREH_SEED_DEMO_DATA",
    "KAVENEGAR_API_KEY",
    "ADMIN_PHONE",
    "ZIBAL_MERCHANT",
    "ZIBAL_MERCHANT_ID",
    "SECRET_KEY",
)


# ---------------------------------------------------------------------------
# infrastructure helpers (not collected by pytest)
# ---------------------------------------------------------------------------
def _patch_db_path(monkeypatch, db_path):
    """Point every module that may own a ``DATABASE_PATH`` reference at the test DB."""
    monkeypatch.setattr(app_module, "DATABASE_PATH", db_path, raising=False)
    for module_name in ("kidareh.core", "kidareh.schema_init"):
        try:
            module = importlib.import_module(module_name)
        except Exception:
            continue
        monkeypatch.setattr(module, "DATABASE_PATH", db_path, raising=False)


def _setup(monkeypatch, tmp_path, filename="pages.sqlite3"):
    """Fresh DB, TESTING=True via monkeypatch.setitem, demo seed active by default."""
    for name in _ENV_VARS_TO_CLEAR:
        monkeypatch.delenv(name, raising=False)

    db_path = tmp_path / filename
    _patch_db_path(monkeypatch, db_path)
    monkeypatch.setitem(app_module.app.config, "TESTING", True)
    monkeypatch.setitem(app_module.app.config, "TESTING_OTP_CODE", False)

    app_module.initialize_database()
    return app_module.app.test_client()


def _ensure_demo_data():
    """Ensure at least one listing and store exist.

    Some tests query for the first row of ``listings``/``stores``. Demo seed
    normally provides those, but a hostile CI environment could disable it.
    Inserting a fallback guarantees the test can still exercise the page.
    """
    with app_module.get_connection() as connection:
        if connection.execute("SELECT 1 FROM listings LIMIT 1").fetchone():
            return
        user_id = connection.execute(
            "INSERT INTO users (name, phone, password_hash, role) VALUES (?, ?, ?, ?)",
            ("seed", "09120000000", "x", "seller"),
        ).lastrowid
        store_id = connection.execute(
            "INSERT INTO stores (owner_id, name, city) VALUES (?, ?, ?)",
            (user_id, "فروشگاه تست", "تهران"),
        ).lastrowid
        connection.execute(
            "INSERT INTO listings (title, category, city, price, owner_id, store_id)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            ("کالای تست", "home", "تهران", 1000, user_id, store_id),
        )
        connection.commit()


def _sign_in_test_seller(client):
    """Insert a seller and sign them in. Returns the new user id."""
    with app_module.get_connection() as connection:
        user_id = connection.execute(
            "INSERT INTO users (name, phone, password_hash, role) VALUES (?, ?, ?, ?)",
            ("فروشنده آزمایشی", "09129990001", "test-hash", "seller"),
        ).lastrowid
        connection.commit()
    with client.session_transaction() as session:
        session["user_id"] = user_id
        session["csrf_token"] = "test-token"
    client.environ_base["HTTP_X_CSRF_TOKEN"] = "test-token"
    return user_id


def _read_project_file(*parts):
    """Read a file under the project root regardless of the test's CWD."""
    return (Path(app_module.BASE_DIR).joinpath(*parts)).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# tests
# ---------------------------------------------------------------------------
def test_dedicated_marketplace_pages_render(monkeypatch, tmp_path):
    client = _setup(monkeypatch, tmp_path, "pages.sqlite3")
    _sign_in_test_seller(client)

    cases = [
        ("/search", "جست‌وجوی کالا"),
        ("/stores", "فروشگاه‌های شهر"),
        ("/seller", "پنل مدیریت فروشگاه"),
        ("/saved", "محصولات ذخیره‌شده"),
        ("/following", "فروشگاه‌های دنبال‌شده"),
    ]
    for path, expected in cases:
        response = client.get(path)
        assert response.status_code == 200, path
        assert expected.encode() in response.data, path
        assert b"templates" not in response.data


def test_product_and_store_pages_include_ids(monkeypatch, tmp_path):
    client = _setup(monkeypatch, tmp_path, "detail-pages.sqlite3")
    _ensure_demo_data()

    with app_module.get_connection() as connection:
        listing = connection.execute(
            "SELECT id FROM listings ORDER BY id LIMIT 1"
        ).fetchone()
        store = connection.execute(
            "SELECT id FROM stores ORDER BY id LIMIT 1"
        ).fetchone()
    assert listing is not None, "no listing available for product detail test"
    assert store is not None, "no store available for store detail test"

    product_response = client.get(f"/product/{listing['id']}")
    store_response = client.get(f"/store/{store['id']}")

    assert product_response.status_code == 200
    assert b"product-detail" in product_response.data
    assert store_response.status_code == 200
    assert b"store-detail" in store_response.data


def test_search_page_preserves_filters(monkeypatch, tmp_path):
    client = _setup(monkeypatch, tmp_path, "search-page.sqlite3")
    response = client.get(
        "/search?q=%DA%AF%D9%88%D8%B4%DB%8C&category=digital&city=%D8%AA%D9%87%D8%B1%D8%A7%D9%86"
    )
    assert response.status_code == 200
    # The form is re-rendered with the current filter values so a reload
    # preserves the query even when the result set is empty.
    assert "گوشی".encode() in response.data
    assert b"digital" in response.data
    assert "تهران".encode() in response.data


def test_seller_dashboard_has_storefront_first_layout_and_product_actions(monkeypatch, tmp_path):
    client = _setup(monkeypatch, tmp_path, "seller-dashboard.sqlite3")
    _sign_in_test_seller(client)
    response = client.get("/seller")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    for marker in (
        'class="seller-hero"',
        'class="seller-metrics"',
        'id="storePanel"',
        'id="myProductsPanel"',
        'id="addProductDialog"',
        'id="sellerProductForm"',
        'id="pageListings"',
        'id="sellerStoreMetric"',
        'id="sellerProductMetric"',
        'id="sellerPriceReview"',
    ):
        assert marker in html, marker
    seller_js = _read_project_file("static", "js", "seller.js")
    assert "30 * 24 * 60 * 60 * 1000" in seller_js
    assert "price_updated_at" in seller_js
    assert "needsReview > 0" in seller_js
    assert "seller-console" in html
    assert 'id="sellerStoreAvatar"' in html
    assert 'id="sellerWelcomeTitle">فروشگاه من</h1>' in html
    assert 'data-store-edit-actions' in html
    assert "عملکرد فروشگاه" in html
    assert "عملکرد ویترین" not in html
    assert "محصولات و خدمات فروشگاه" in html
    assert "اطلاعات فروشگاه" in html
    assert "فروشگاهت را بساز؛ مشتری منتظر است" not in html
    # The current console uses a dialog-based product form and large tap targets.
    dashboard_css = _read_project_file("static", "css", "seller-dashboard.css")
    compact = dashboard_css.replace(" ", "").replace("\n", "").replace("\t", "")
    assert ".seller-quick-link{display:flex" in compact
    assert "min-height:48px" in compact


def test_authenticated_users_are_redirected_away_from_login(monkeypatch, tmp_path):
    client = _setup(monkeypatch, tmp_path, "login-role-redirect.sqlite3")
    with app_module.get_connection() as connection:
        buyer_id = connection.execute(
            "INSERT INTO users (name, phone, password_hash, role) VALUES (?, ?, ?, ?)",
            ("خریدار آزمایشی", "09129990003", "test-hash", "buyer"),
        ).lastrowid
        connection.commit()
    with client.session_transaction() as session:
        session["user_id"] = buyer_id
    buyer_response = client.get("/login")
    assert buyer_response.status_code == 302
    assert buyer_response.headers["Location"].endswith("/account")


def test_seller_account_route_redirects_to_business_center(monkeypatch, tmp_path):
    client = _setup(monkeypatch, tmp_path, "seller-account-route.sqlite3")
    _sign_in_test_seller(client)
    response = client.get("/account")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/seller")


def test_buyer_cannot_open_seller_management_pages(monkeypatch, tmp_path):
    client = _setup(monkeypatch, tmp_path, "buyer-seller-route-guard.sqlite3")
    with app_module.get_connection() as connection:
        user_id = connection.execute(
            "INSERT INTO users (name, phone, password_hash, role) VALUES (?, ?, ?, ?)",
            ("خریدار آزمایشی", "09129990002", "test-hash", "buyer"),
        ).lastrowid
        connection.commit()
    with client.session_transaction() as session:
        session["user_id"] = user_id
    for path in ("/seller", "/seller/tags", "/monetization"):
        response = client.get(path)
        assert response.status_code == 302, path
        assert response.headers["Location"].endswith("/account"), path


def test_global_header_exposes_logout_controls_for_authenticated_users(monkeypatch, tmp_path):
    client = _setup(monkeypatch, tmp_path, "header-auth.sqlite3")
    response = client.get("/")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'id="headerLoginLink"' in html
    assert 'id="headerRegisterLink"' in html
    assert 'id="headerAccountLink"' in html
    assert 'id="headerLogoutButton"' in html


def test_homepage_city_privacy_and_compact_category_controls(monkeypatch, tmp_path):
    client = _setup(monkeypatch, tmp_path, "city-home.sqlite3")
    response = client.get("/")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'id="activeMarketCity"' in html
    assert 'class="home-location-bar"' in html
    assert 'id="marketCityCombobox"' in html
    assert 'id="findMyLocationButton"' in html
    assert html.index('class="home-location-bar"') < html.index('class="home-intro"')
    assert "فروشگاه داری؟ همین الان آنلاینش کن" in html
    assert "قبل از خرید اینترنتی، ببین کالای موردنظرت توی فروشگاه‌های شهر خودت پیدا می‌شه یا نه." in html
    assert 'href="/seller">فروشگاهم رو آنلاین می‌کنم' in html
    assert 'id="citySelect"' in html
    assert 'value="تهران"' in html
    assert 'id="marketListingsTitle">بازار تهران</h2>' in html
    assert 'class="header-search-link" href="/search"' not in html
    assert '>جست‌وجوی کالا</a>' in html
    assert 'id="searchForm"' not in html
    assert 'id="searchInput"' not in html
    assert 'id="categorySelect"' not in html
    assert 'id="nearbyListingsButton"' not in html
    assert 'class="market-location-bar"' not in html
    assert 'class="category-grid"' not in html


def test_homepage_geolocation_is_click_driven_and_uses_api_longitude_parameter():
    script = _read_project_file("static", "js", "app.js")
    assert 'findMyLocationButton?.addEventListener("click"' in script
    assert 'nearbyListingsButton?.addEventListener("click"' in script
    assert 'params.set("lon", String(userCoords.lng))' in script
    assert "getCurrentPosition(" in script
    assert 'searchForm.insertAdjacentElement("afterend", nearbyButton)' not in script


def test_market_city_title_tracks_selected_city_and_defaults_to_tehran():
    script = _read_project_file("static", "js", "app.js")
    assert 'const city = citySelect?.value.trim() || "تهران"' in script
    assert 'marketListingsTitle.textContent = "بازار " + city' in script
    assert 'localStorage.getItem("kidareh.marketCity")' in script


def test_city_combobox_uses_full_location_api_and_starts_with_popular_cities(monkeypatch, tmp_path):
    client = _setup(monkeypatch, tmp_path, "location-combobox.sqlite3")

    popular = client.get("/api/locations")
    assert popular.status_code == 200
    popular_data = popular.get_json()
    assert "تهران" in [item["name"] for item in popular_data["items"]]
    assert all(item["type"] == "city" for item in popular_data["items"])

    searched = client.get("/api/locations?kind=city&q=تهران")
    assert searched.status_code == 200
    searched_items = searched.get_json()["items"]
    assert any(item["name"] == "تهران" for item in searched_items)
    assert all(item["type"] == "city" for item in searched_items)

    # The city picker intentionally excludes villages, urban zones, and county centres.
    assert client.get("/api/locations?kind=village&q=تهران").get_json()["items"] == []
    zones = client.get("/api/locations?q=اراک%201").get_json()["items"]
    assert all(item["type"] == "city" for item in zones)
    points = client.get("/api/locations?kind=point&q=اراک").get_json()["items"]
    assert any(item["type"] == "important_point" and item.get("latitude") for item in points)

    html = client.get("/").get_data(as_text=True)
    assert 'id="marketCityOptions" role="listbox"' in html
    assert 'id="toggleMarketCityPicker"' in html
    assert 'aria-controls="marketCityOptions"' in html
    assert 'id="citySelect" list=' not in html

    register_html = client.get("/register").get_data(as_text=True)
    assert 'id="registerPhone"' in register_html
    assert 'id="registerPhoneForm"' in register_html
    assert 'id="registerTerms"' not in register_html
    assert 'type="checkbox"' not in register_html
    assert "با وارد کردن شماره تلفن و ادامه" in register_html
    assert 'href="/terms"' in register_html
    assert 'href="/privacy"' in register_html
    with client.session_transaction() as browser_session:
        browser_session["auth_flow_id"] = "pending-profile-flow"
    profile_html = client.get("/register/profile").get_data(as_text=True)
    assert 'id="profileCity"' not in profile_html
    assert 'name="city"' not in profile_html
    assert "شهر بازار همان انتخاب صفحه اصلی است" in profile_html
    seller_template = _read_project_file("templates", "pages", "seller", "dashboard.html")
    assert 'name="city"' in seller_template
    assert 'list="iranCityOptions"' in seller_template
    assert "data-iran-location" in seller_template


def test_category_options_are_shared_across_search_seller_and_registration(monkeypatch, tmp_path):
    client = _setup(monkeypatch, tmp_path, "shared-categories.sqlite3")
    _sign_in_test_seller(client)

    pages = {
        "/search": ('id="pageCategory"', "مواد غذایی، خواربار و خشکبار", "everyday_goods"),
        "/seller": ('name="category"', "مواد غذایی، خواربار و خشکبار", "everyday_goods"),
    }
    home = client.get("/").get_data(as_text=True)
    assert 'id="categorySelect"' not in home

    for path, markers in pages.items():
        response = client.get(path)
        html = response.get_data(as_text=True)
        assert response.status_code == 200, path
        assert all(marker in html for marker in markers), path
        assert 'value="food"' in html, path
        assert 'value="fresh_produce"' in html, path


def test_homepage_uses_seller_focused_hero_and_image_promo_carousel(monkeypatch, tmp_path):
    client = _setup(monkeypatch, tmp_path, "seller-hero.sqlite3")
    response = client.get("/")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "از فروشگاه‌های شهرت خرید کن" in html
    assert "و شهر را رونق بده" in html
    assert "فروشگاهت رو آنلاین کن!" in html
    assert "در چند دقیقه ویترین آنلاین خودت را در کی‌داره بساز" in html
    assert "قبل از خرید اینترنتی، ببین کالای موردنظرت توی فروشگاه‌های شهر خودت پیدا می‌شه یا نه." in html
    assert 'href="/seller">فروشگاهم رو آنلاین می‌کنم' in html
    assert 'id="homeRotatingMessage"' not in html
    assert 'id="homeMessageAction"' not in html
    assert 'class="market-ticker"' not in html
    assert 'id="marketTicker"' not in html
    assert 'class="market-location-bar"' not in html
    assert 'id="promoBanner"' not in html
    assert 'class="promo-banner-slide"' not in html
    assert 'id="homePromoVisual"' in html
    assert 'data-promo-slide' in html
    assert 'data-promo-pause' in html
    assert 'data-promo-prev' in html and 'data-promo-next' in html
    assert html.count("data-promo-slide") == 3

    template = _read_project_file("templates", "index.html")
    script = _read_project_file("static", "js", "home.js")
    assert 'id="homeRotatingMessage"' not in template
    assert 'id="homeMessageAction"' not in template
    assert "window.setInterval(" in script
    assert "const CYCLE_MS = 5200" in script
    assert 'visual.addEventListener("focusin"' in script
    assert 'visual.addEventListener("mouseenter"' in script
    assert 'visual.addEventListener("mouseleave"' in script
    assert "slide.inert = !isActive" in script
    assert "slide.setAttribute(\"aria-hidden\", String(!isActive))" in script
    assert "!focusStopped" in script and "!pointerPaused" in script

    mobile_css = _read_project_file("static", "css", "mobile-first.css")
    assert ".home-intro[data-home-carousel] .home-promo-controls .home-promo-dot" in mobile_css
    assert "min-width: 32px;" in mobile_css
    assert ".home-intro[data-home-carousel] .home-promo-link" in mobile_css
    assert "min-height: 48px;" in mobile_css
    assert "v=20261223-compact-hero" in html
    assert 'prefers-reduced-motion: reduce' in script
    assert 'dot.addEventListener("click"' in script


def test_help_and_policy_pages_render_and_link_from_footer(monkeypatch, tmp_path):
    client = _setup(monkeypatch, tmp_path, "help-policy-pages.sqlite3")

    pages = {
        "/help": "پرسش‌های پرتکرار",
        "/guide": "راهنمای استفاده از کی‌داره",
        "/safety": "راهنمای خرید امن",
        "/terms": "قوانین و مقررات استفاده",
        "/privacy": "حریم خصوصی در کی‌داره",
    }
    for path, expected in pages.items():
        response = client.get(path)
        html = response.get_data(as_text=True)
        assert response.status_code == 200, path
        assert expected in html, path
        assert 'class="footer-links"' in html, path
        assert f'href="{path}"' in html, path

    home = client.get("/").get_data(as_text=True)
    for path in pages:
        assert f'href="{path}"' in home


def test_header_navigation_search_link_routes_to_dedicated_search_page(monkeypatch, tmp_path):
    client = _setup(monkeypatch, tmp_path, "dedicated-search.sqlite3")
    home = client.get("/").get_data(as_text=True)
    search = client.get(
        "/search?q=%DA%AF%D9%88%D8%B4%DB%8C&category=digital&city=%D8%AA%D9%87%D8%B1%D8%A7%D9%86"
    ).get_data(as_text=True)

    assert 'class="header-search-link" href="/search"' not in home
    assert '>جست‌وجوی کالا</a>' in home
    assert '<nav class="desktop-nav" aria-label="ناوبری اصلی">' in home
    assert 'id="pageSearchForm"' in search
    assert 'id="pageQuery"' in search and 'value="گوشی"' in search
    assert 'name="category"' in search and "digital" in search
    assert 'id="pageCity"' in search and 'value="تهران"' in search


def test_search_page_prefills_city_from_saved_home_city_and_supports_scope_expansion():
    script = _read_project_file("static", "js", "pages.js")
    template = _read_project_file("templates", "pages", "catalog", "search.html")

    assert 'localStorage.getItem("kidareh.marketCity")' in script
    assert 'params.set("province", cityProvince)' in script
    assert 'params.set("scope", "country")' in script
    assert 'dataset.searchScope = "province"' in script
    assert 'dataset.searchScope = "country"' in script
    assert 'در این شهر نتیجه‌ای پیدا نشد' in script
    assert 'در استان ' in script

    assert "search-expansion" in template
    assert 'id="searchCityCombobox"' in template
    assert 'id="searchCityOptions" role="listbox"' in template
    assert 'id="toggleSearchCityPicker"' in template
    assert 'id="pageNearbySearchButton"' in template
    assert 'if (!paramsAtLoad.has("city"))' in script
    assert 'navigator.geolocation.getCurrentPosition' in script
    assert 'params.radius_km = String(selectedRadius())' in script
    assert 'id="pageNearbyRadius"' in template
    assert 'params.availability = availabilityInput.value' in script


def test_public_store_and_product_pages_expose_social_share_metadata_and_actions(monkeypatch, tmp_path):
    client = _setup(monkeypatch, tmp_path, "social-sharing.sqlite3")
    _ensure_demo_data()
    with app_module.get_connection() as connection:
        listing = connection.execute("SELECT id FROM listings ORDER BY id LIMIT 1").fetchone()
        store = connection.execute("SELECT id FROM stores ORDER BY id LIMIT 1").fetchone()
    assert listing is not None and store is not None

    product_html = client.get(f"/product/{listing['id']}").get_data(as_text=True)
    store_html = client.get(f"/store/{store['id']}").get_data(as_text=True)
    for html in (product_html, store_html):
        assert 'property="og:title"' in html
        assert 'property="og:description"' in html
        assert 'property="og:image"' in html
        assert 'name="twitter:image"' in html
        assert 'rel="canonical"' in html
    assert "ویترین فروشگاه" in store_html
    assert 'id="shareStore"' in store_html
    assert 'data-share-url="/product/' not in product_html  # product content is loaded from the public detail API
    pages_script = _read_project_file("static", "js", "pages.js")
    assert 'e.target.closest("[data-share-url]")' in pages_script
    assert 'data-share-url="/product/' in pages_script
    assert "navigator.share" in pages_script
    assert "navigator.clipboard.writeText(url)" in pages_script
    assert 'shareStore.dataset.shareTitle="ویترین "+s.name;' in pages_script

def test_buyer_registration_does_not_require_city_and_uses_optional_homepage_city(monkeypatch, tmp_path):
    client = _setup(monkeypatch, tmp_path, "buyer-city-optional.sqlite3")
    flow_id = "buyer-profile-without-city"
    with app_module.get_connection() as connection:
        connection.execute(
            """
            INSERT INTO auth_flows (
                id, phone, state, challenge_id, terms_accepted_at,
                expires_at, created_at, updated_at
            )
            VALUES (?, ?, 'profile_pending', ?, ?, ?, ?, ?)
            """,
            (flow_id, "09127770000", "challenge-unused", "accepted", 9999999999, 1, 1),
        )
        connection.commit()

    with client.session_transaction() as browser_session:
        browser_session["auth_flow_id"] = flow_id
        browser_session["csrf_token"] = "buyer-test-token"

    response = client.post(
        "/api/auth/complete-profile",
        json={"name": "خریدار آزمایشی", "role": "buyer"},
        headers={"X-CSRF-Token": "buyer-test-token"},
    )
    assert response.status_code == 200
    assert response.get_json()["user"]["city"] == ""

    with app_module.get_connection() as connection:
        user = connection.execute(
            "SELECT name, role, city FROM users WHERE phone = ?",
            ("09127770000",),
        ).fetchone()
    assert user["role"] == "buyer"
    assert user["city"] == ""


def test_buyer_account_does_not_expose_seller_dashboard_shortcut():
    template = _read_project_file("templates", "pages", "account", "profile.html")
    assert 'href="/seller"' not in template
    assert "کالاهای ذخیره‌شده" in template
    assert "فروشگاه‌های دنبال‌شده" in template
    assert "گفت‌وگوها" in template

def test_seller_business_center_records_inventory_and_cashbook(monkeypatch, tmp_path):
    client = _setup(monkeypatch, tmp_path, "seller-business-center.sqlite3")
    user_id = _sign_in_test_seller(client)
    with app_module.get_connection() as connection:
        store_id = connection.execute(
            "INSERT INTO stores (owner_id, name, city) VALUES (?, ?, ?)",
            (user_id, "فروشگاه حسابداری", "تهران"),
        ).lastrowid
        listing_id = connection.execute(
            "INSERT INTO listings (title, category, city, price, owner_id, store_id) VALUES (?, ?, ?, ?, ?, ?)",
            ("کالای موجودی", "home", "تهران", 10000, user_id, store_id),
        ).lastrowid
        connection.commit()

    dashboard = client.get("/seller").get_data(as_text=True)
    assert 'id="sellerInventoryPanel"' in dashboard
    assert 'id="sellerFinancePanel"' in dashboard
    assert 'id="sellerTransactionForm"' in dashboard

    saved_stock = client.patch(
        f"/api/listings/{listing_id}",
        json={"stock_quantity": 4},
        headers={"X-CSRF-Token": "test-token"},
    )
    assert saved_stock.status_code == 200
    assert saved_stock.get_json()["item"]["stock_quantity"] == 4

    sale = client.post(
        "/api/seller/transactions",
        json={"kind": "sale", "amount": 125000, "note": "فروش حضوری"},
        headers={"X-CSRF-Token": "test-token"},
    )
    expense = client.post(
        "/api/seller/transactions",
        json={"kind": "expense", "amount": 25000, "note": "بسته‌بندی"},
        headers={"X-CSRF-Token": "test-token"},
    )
    assert sale.status_code == 201
    assert expense.status_code == 201
    summary = client.get("/api/seller/transactions")
    assert summary.status_code == 200
    assert summary.get_json()["summary"]["sales"] == 125000
    assert summary.get_json()["summary"]["expenses"] == 25000
    assert summary.get_json()["summary"]["net"] == 100000


def test_store_setup_uses_category_dropdown_from_catalog(monkeypatch, tmp_path):
    client = _setup(monkeypatch, tmp_path, "store-category-dropdown.sqlite3")
    _sign_in_test_seller(client)

    response = client.get("/register/store")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert '<select class="auth-input" id="storeCategory" name="category" required>' in html
    assert 'دسته‌بندی فروشگاه را انتخاب کنید' in html
    assert 'کالاهای روزمره و سوپرمارکت' in html
    assert 'لوازم خانگی' in html
    assert '<input class="auth-input" id="storeCategory"' not in html
