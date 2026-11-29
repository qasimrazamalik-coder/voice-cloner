import pytest
from voice_cloner import launch


def test_tunnel_url_is_found_in_cloudflared_output():
    line = "2026-11-29T07:00:00Z INF |  https://quiet-river-1234.trycloudflare.com                    |"
    assert launch.tunnel_url_from(line) == "https://quiet-river-1234.trycloudflare.com"
    assert launch.tunnel_url_from("INF Requesting new quick Tunnel on trycloudflare.com...") is None
    assert launch.tunnel_url_from("https://evil.example.com/x.trycloudflare.com.evil") is None


def test_connect_link_keeps_secrets_in_the_fragment():
    link = launch.connect_link("https://studio.vercel.app/some/path?x=1", "https://a-b.trycloudflare.com", "k/e y")
    assert link == "https://studio.vercel.app/#api=https%3A%2F%2Fa-b.trycloudflare.com&key=k%2Fe%20y"
    assert "?" not in link.split("#")[0].replace("https://", "")


def test_only_http_origins_are_accepted():
    for bad in ("javascript:alert(1)", "ftp://x", "not a url", ""):
        with pytest.raises(ValueError): launch.origin_of(bad)


def test_cors_adds_the_studio_once_and_keeps_defaults():
    v = launch.cors_with("", "https://studio.vercel.app")
    assert v.split(",") == ["http://localhost:3000", "http://127.0.0.1:3000", "https://studio.vercel.app"]
    assert launch.cors_with(v, "https://studio.vercel.app") == v


def test_keys_are_long_and_unique():
    a, b = launch.new_key(), launch.new_key()
    assert a != b and len(a) >= 30


def test_missing_cloudflared_explains_what_to_do(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path)); monkeypatch.chdir(tmp_path)
    with pytest.raises(RuntimeError, match="cloudflared is not installed"): launch.start_tunnel(8000)
