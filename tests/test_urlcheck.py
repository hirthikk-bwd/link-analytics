import pytest

from app.urlcheck import InvalidUrl, validate_url


@pytest.mark.parametrize("url", ["https://example.com/a?b=1", "http://sub.example.org"])
def test_accepts_public_urls(url):
    assert validate_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "",
        "ftp://example.com",
        "javascript:alert(1)",
        "http://localhost:8000",
        "http://127.0.0.1",
        "http://10.0.0.5/x",
        "http://169.254.169.254/latest",
        "http://user:pw@example.com",
        "http://intranet",
        "https://box.local",
        "https://example.com/" + "a" * 2100,
    ],
)
def test_rejects_unsafe_urls(url):
    with pytest.raises(InvalidUrl):
        validate_url(url)
