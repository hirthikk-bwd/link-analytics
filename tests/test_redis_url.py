
import pytest

from app.cache import make_redis


def test_empty_url_disables_redis():
    assert make_redis("") is None


def test_url_without_scheme_gives_clear_error():
    with pytest.raises(ValueError, match="redis://"):
        make_redis("host.example.com:12345")
