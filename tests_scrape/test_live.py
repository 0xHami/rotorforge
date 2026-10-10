"""Live smoke tests (SCR-005, SCR-006, SCR-025): a handful of polite requests to hosts the register permits, through the real
fetcher and a real undetected-chromedriver session. They run only with `pytest tests_scrape --live` on a KRC machine with
Chrome/Chromium installed (CHROME_BINARY, UC_PROFILE_DIR; the snap Chromium needs a profile under ~/snap/chromium/common)."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from rotorforge_engine.catalog.ingest.html_tables import parse_component_page
from rotorforge_scrape import jobs
from rotorforge_scrape.browser import UCSession, detect_block

from .fakes import settings_for

pytestmark = pytest.mark.live
KDE_PRODUCT = "https://www.kdedirect.com/products/kde6213xf-108"


def test_live_http_structured_endpoint_and_capture(tmp_path):
    rt = jobs.runtime(settings_for(tmp_path))
    r = rt.fetcher.fetch("https://www.kdedirect.com/products.json?limit=1")
    assert r.status == 200 and r.capture is not None and Path(r.capture.path).exists() and r.rule.publisher == "KDE Direct"
    assert rt.fetcher.robots.allowed("https://www.kdedirect.com/products.json")


def test_live_fx(tmp_path):
    rep = jobs.refresh_fx(rt=jobs.runtime(settings_for(tmp_path)))
    assert rep.get("date") and rep["currencies"] > 20


def test_live_uc_session_reads_the_same_spec_tables(tmp_path):
    s = settings_for(tmp_path)
    s.chrome_binary = os.environ.get("CHROME_BINARY", "/snap/bin/chromium")
    s.uc_profile_dir = Path(os.environ.get("UC_PROFILE_DIR", os.path.expanduser("~/snap/chromium/common/rotorforge-profile")))
    sess = UCSession(s)
    try:
        page = sess.get(KDE_PRODUCT, wait_for="table")
    finally:
        sess.close()
    assert detect_block(None, page.title, page.html) is None and page.screenshot_png and "KDE6213XF-108" in page.title
    fields, _unmapped, _tables = parse_component_page(page.html, "motor", "KDE Direct", "KDE6213XF-108", None)
    assert fields["kv"] == 108 and fields["mass_g"] > 0
