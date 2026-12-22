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
