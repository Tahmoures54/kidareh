from pathlib import Path


def test_cross_page_responsive_stylesheet_is_loaded_after_page_styles():
    base = Path("templates/base.html").read_text(encoding="utf-8")
    mobile = base.index("css/mobile-first.css")
    responsive = base.index("css/responsive-all-pages.css")
    assert responsive > mobile


def test_responsive_styles_cover_narrow_layouts_and_touch_targets():
    css = Path("static/css/responsive-all-pages.css").read_text(encoding="utf-8")
    for expected in (
        "@media(max-width:899px)",
        "@media(max-width:600px)",
        "@media(max-width:380px)",
        "grid-template-columns:minmax(0,1fr)",
        "env(safe-area-inset-bottom",
        "overflow-x:auto",
        "min-height:var(--mobile-touch-size)",
        "prefers-reduced-motion:reduce",
    ):
        assert expected in css


def test_responsive_stylesheet_does_not_disable_zoom_or_hide_page_content():
    css = Path("static/css/responsive-all-pages.css").read_text(encoding="utf-8")
    assert "maximum-scale" not in css
    assert "user-scalable=no" not in css
    assert ".page-shell{display:none" not in css


def test_mobile_bottom_navigation_labels_can_wrap_on_narrow_screens():
    css = Path("static/css/responsive-all-pages.css").read_text(encoding="utf-8")
    assert ".mobile-nav-item>span:last-child{max-width:100%;white-space:normal;" in css
    assert "overflow-wrap:anywhere;line-height:1.2;text-align:center" in css
    assert ".mobile-nav-item>span:last-child{max-width:100%;white-space:nowrap}" not in css


def test_mobile_page_families_have_dedicated_responsive_rules():
    css = Path("static/css/responsive-all-pages.css").read_text(encoding="utf-8")
    required = (
        ".home-location-inner",
        ".page-search,.stores-search-form",
        ".product-detail-panel",
        ".stores-hero-inner",
        ".store-contact-details",
        ".auth-role-grid",
        ".admin-subnav",
        ".seller-identity-row",
    )
    for selector in required:
        assert selector in css, f"Missing mobile rule for {selector}"


def test_mobile_admin_and_auth_layouts_do_not_force_wide_columns():
    css = Path("static/css/responsive-all-pages.css").read_text(encoding="utf-8")
    assert ".auth-shell{width:100%;max-width:100%;grid-template-columns:minmax(0,1fr)" in css
    assert ".admin-dashboard{grid-template-columns:minmax(0,1fr);min-width:0}" in css
    assert ".admin-table-wrap{width:100%;max-width:100%;overflow-x:auto}" in css


def test_mobile_admin_dashboard_targets_its_rendered_table_wrapper():
    css = Path("static/css/responsive-all-pages.css").read_text(encoding="utf-8")
    communications = Path("static/js/communications.js").read_text(encoding="utf-8")
    assert 'class="table-wrap"' in communications
    assert ".table-wrap{max-width:100%;overflow-x:auto" in css
    assert ".table-wrap table{min-width:620px}" in css
