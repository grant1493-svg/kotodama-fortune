import json
import pytest
from unittest.mock import patch

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")

from app import app as flask_app


SAMPLE_FORTUNE = {
    "kotodama_analysis": "花の言霊は美しさと開花を示します",
    "today_message": "今日は素晴らしい一日です",
    "morning_message": "朝の光があなたを導きます",
    "scores": {"overall": 4, "love": 3, "work": 5, "money": 3},
    "lucky": {"color": "ピンク", "time": "午前10時", "place": "カフェ", "number": 7},
}

SAMPLE_STATS = {
    "date": "2026年05月05日", "date_iso": "2026-05-05",
    "weekday": "火曜日", "rokuyo": "大安", "sekki": "立夏",
    "is_holiday": True, "weather": "晴れ",
    "temperature": 22.5, "pressure": 1008.2, "humidity": 55,
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("FLASK_SECRET_KEY", "test-secret")
    flask_app.config["TESTING"] = True
    with flask_app.test_client() as c:
        yield c


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "ok"


def test_index_redirects_to_register(client):
    resp = client.get("/")
    assert resp.status_code == 302
    assert "/register" in resp.headers["Location"]


def test_register_get_returns_200(client):
    resp = client.get("/register")
    assert resp.status_code == 200
    assert "ことだま占い" in resp.data.decode("utf-8")


def test_register_post_sets_session_and_redirects(client):
    resp = client.post("/register", data={
        "sei": "田中", "mei": "花", "yomi": "たなか はな", "region": "東京"
    }, follow_redirects=False)
    assert resp.status_code == 302
    assert "/fortune" in resp.headers["Location"]


def test_fortune_without_session_redirects(client):
    resp = client.get("/fortune")
    assert resp.status_code == 302
    assert "/register" in resp.headers["Location"]


def test_fortune_with_session_returns_200(client):
    with client.session_transaction() as sess:
        sess["sei"] = "田中"
        sess["mei"] = "花"
        sess["yomi"] = "たなか はな"
        sess["region"] = "東京"

    with patch("app.get_cached", return_value=SAMPLE_FORTUNE), \
         patch("app.get_today_stats", return_value=SAMPLE_STATS):
        resp = client.get("/fortune")

    assert resp.status_code == 200
    assert "田中" in resp.data.decode("utf-8")


def test_privacy_returns_200(client):
    assert client.get("/privacy").status_code == 200


def test_tokushoho_returns_200(client):
    assert client.get("/tokushoho").status_code == 200


def test_disclaimer_returns_200(client):
    assert client.get("/disclaimer").status_code == 200


def test_full_fortune_flow(client):
    """Register → fortune page shows name and stats."""
    with patch("app.get_cached", return_value=None), \
         patch("app.get_today_stats", return_value=SAMPLE_STATS), \
         patch("app.generate_fortune", return_value=SAMPLE_FORTUNE), \
         patch("app.set_cached", return_value=None):

        client.post("/register", data={
            "sei": "山田", "mei": "桜", "yomi": "やまだ さくら", "region": "大阪"
        })
        resp = client.get("/fortune")

    body = resp.data.decode("utf-8")
    assert "山田" in body
    assert "桜" in body
    assert "大安" in body
    assert "今日は素晴らしい" in body


def test_fortune_shows_fallback_when_api_fails(client):
    with client.session_transaction() as sess:
        sess["sei"] = "田中"
        sess["mei"] = "花"
        sess["yomi"] = "たなか はな"
        sess["region"] = "東京"

    with patch("app.get_cached", return_value=None), \
         patch("app.get_today_stats", side_effect=Exception("network error")), \
         patch("app.generate_fortune", side_effect=Exception("API error")), \
         patch("app.set_cached", return_value=None):
        resp = client.get("/fortune")

    assert resp.status_code == 200
    body = resp.data.decode("utf-8")
    assert "田中" in body  # name still shown


def test_reset_clears_session(client):
    with client.session_transaction() as sess:
        sess["sei"] = "田中"
        sess["mei"] = "花"
    resp = client.get("/reset", follow_redirects=False)
    assert resp.status_code == 302
    with client.session_transaction() as sess:
        assert "sei" not in sess


def test_fortune_page_has_ogp_tags(client):
    with client.session_transaction() as sess:
        sess["sei"] = "田中"
        sess["mei"] = "花"
        sess["yomi"] = "たなか はな"
        sess["region"] = "東京"

    with patch("app.get_cached", return_value=SAMPLE_FORTUNE), \
         patch("app.get_today_stats", return_value=SAMPLE_STATS):
        resp = client.get("/fortune")

    html = resp.data.decode("utf-8")
    assert 'property="og:title"' in html
    assert 'name="twitter:card"' in html
    assert "summary_large_image" in html
    assert "/fortune/image.png" in html


def test_register_page_has_default_ogp(client):
    resp = client.get("/register")
    html = resp.data.decode("utf-8")
    assert 'property="og:title"' in html
    assert "ことだま占い" in html


def test_fortune_image_without_session_returns_404(client):
    resp = client.get("/fortune/image.png")
    assert resp.status_code == 404


def test_fortune_image_with_session_returns_png(client):
    with client.session_transaction() as sess:
        sess["sei"] = "田中"
        sess["mei"] = "花"
        sess["yomi"] = "たなか はな"
        sess["region"] = "東京"

    fake_png = b"\x89PNG\r\n\x1a\nfakedata"

    with patch("app.get_cached_image", return_value=None), \
         patch("app.get_cached", return_value=SAMPLE_FORTUNE), \
         patch("app.get_today_stats", return_value=SAMPLE_STATS), \
         patch("app.generate_fortune_image", return_value=fake_png), \
         patch("app.set_cached_image", return_value=None):
        resp = client.get("/fortune/image.png")

    assert resp.status_code == 200
    assert resp.content_type == "image/png"
    assert resp.data == fake_png


def test_fortune_image_returns_cached_png(client):
    with client.session_transaction() as sess:
        sess["sei"] = "田中"
        sess["mei"] = "花"
        sess["yomi"] = "たなか はな"
        sess["region"] = "東京"

    cached_png = b"\x89PNG\r\n\x1a\ncacheddata"

    with patch("app.get_cached_image", return_value=cached_png), \
         patch("app.get_today_stats", return_value=SAMPLE_STATS):
        resp = client.get("/fortune/image.png")

    assert resp.status_code == 200
    assert resp.data == cached_png


def test_name_page_known_name_returns_200(client):
    resp = client.get("/name/さくら")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8")
    assert "桜" in body
    assert "今すぐ" in body


def test_name_page_unknown_name_returns_404(client):
    resp = client.get("/name/ぞんざい")
    assert resp.status_code == 404


def test_name_page_has_ogp_title(client):
    resp = client.get("/name/さくら")
    html = resp.data.decode("utf-8")
    assert "言霊占い" in html
    assert 'property="og:title"' in html


def test_name_page_has_cta_link(client):
    resp = client.get("/name/さくら")
    html = resp.data.decode("utf-8")
    assert "/register" in html


def test_sitemap_returns_xml(client):
    resp = client.get("/sitemap.xml")
    assert resp.status_code == 200
    assert "xml" in resp.content_type
    body = resp.data.decode("utf-8")
    assert "<urlset" in body
    assert "/name/" in body


def test_sitemap_contains_all_50_names(client):
    resp = client.get("/sitemap.xml")
    body = resp.data.decode("utf-8")
    assert body.count("<loc>") >= 51  # 1 root + 50 name pages


def test_ads_txt_lists_publisher(client):
    resp = client.get("/ads.txt")
    assert resp.status_code == 200
    assert resp.content_type.startswith("text/plain")
    assert resp.data.decode() == "google.com, pub-1165244338225367, DIRECT, f08c47fec0942fa0\n"


def test_about_page_has_operator_and_contact(client):
    resp = client.get("/about")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8")
    assert "木花咲耶姫" in body
    assert "konohana3sakuyahime3@gmail.com" in body


def test_articles_index_links_every_article(client):
    from articles import ARTICLES
    body = client.get("/articles").data.decode("utf-8")
    for slug in ARTICLES:
        assert f"/articles/{slug}" in body


def test_article_page_returns_200(client):
    resp = client.get("/articles/what-is-kotodama")
    assert resp.status_code == 200
    assert "言霊" in resp.data.decode("utf-8")


def test_unknown_article_returns_404(client):
    assert client.get("/articles/nope").status_code == 404


def test_sitemap_includes_about_and_articles(client):
    body = client.get("/sitemap.xml").data.decode("utf-8")
    assert "/about</loc>" in body
    assert "/articles/rokuyo</loc>" in body


def test_pages_have_no_placeholder_ad_slots(client):
    with client.session_transaction() as sess:
        sess["sei"], sess["mei"], sess["yomi"] = "山田", "花子", "はなこ"
    with patch("app.get_today_stats", return_value=SAMPLE_STATS), \
         patch("app.analyze_name", return_value={}), \
         patch("app.generate_fortune", return_value=SAMPLE_FORTUNE), \
         patch("app.get_cached", return_value=None), \
         patch("app.set_cached"):
        pages = [client.get("/fortune"), client.get("/couple")]
    pages.append(client.get("/name/さくら"))
    for resp in pages:
        assert 'data-ad-slot="000000' not in resp.data.decode("utf-8")
