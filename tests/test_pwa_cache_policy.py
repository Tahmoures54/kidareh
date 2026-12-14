"""Regression tests for the service worker's navigation cache policy."""

import re
from pathlib import Path


SERVICE_WORKER = Path(__file__).resolve().parents[1] / "static" / "sw.js"


def test_session_aware_navigations_are_network_only():
    source = SERVICE_WORKER.read_text(encoding="utf-8")

    navigation = re.search(
        r"async function navigationNetworkOnly\(request\)\s*\{(?P<body>.*?)\n\}",
        source,
        flags=re.DOTALL,
    )
    assert navigation, "navigationNetworkOnly must be defined"
    body = navigation.group("body")

    assert "fetch(request)" in body
    assert 'caches.match("/static/offline.html")' in body
    assert "cache.put" not in body
    assert "caches.open" not in body
    assert "cache.match(request)" not in body


def test_all_html_navigations_use_the_network_only_handler():
    source = SERVICE_WORKER.read_text(encoding="utf-8")

    assert 'if (request.mode === "navigate") {' in source
    assert "event.respondWith(navigationNetworkOnly(request));" in source
    assert "event.respondWith(networkFirst(" not in source
    assert "event.respondWith(navigationNetworkOnly(request));" in source
    assert "event.respondWith(staleWhileRevalidate(event, request, SHELL_CACHE));" in source


def test_authenticated_pages_and_api_are_not_intercepted():
    source = SERVICE_WORKER.read_text(encoding="utf-8")

    assert "const PRIVATE_PATH =" in source
    assert "const API_PATH = /^\\/api\\//;" in source
    assert "if (PRIVATE_PATH.test(url.pathname) || API_PATH.test(url.pathname)) return;" in source


def test_previous_runtime_html_cache_is_retired():
    source = SERVICE_WORKER.read_text(encoding="utf-8")

    cache_version = re.search(r'const CACHE_VERSION = "v(\\d+)";', source)
    assert cache_version, "service-worker shell cache version must be declared"
    assert int(cache_version.group(1)) >= 11
    assert "RUNTIME_CACHE" not in source
