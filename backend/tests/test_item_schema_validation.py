"""ItemDetailModal renders `url` unchanged into a real `<a href>` - these
guard against a javascript:/data: URL ever reaching that far, since React
doesn't sanitize attribute values the way it does text content.
"""

import pytest
from pydantic import ValidationError

from app.schemas import ItemCreate, ItemUpdate


@pytest.mark.parametrize("bad_url", ["javascript:alert(document.cookie)", "data:text/html,<script>1</script>", "vbscript:msgbox(1)"])
def test_item_create_rejects_non_http_url_schemes(bad_url):
    with pytest.raises(ValidationError):
        ItemCreate(name="Hammer", url=bad_url)


@pytest.mark.parametrize("bad_url", ["javascript:alert(1)", "data:text/html,1"])
def test_item_update_rejects_non_http_url_schemes(bad_url):
    with pytest.raises(ValidationError):
        ItemUpdate(url=bad_url)


@pytest.mark.parametrize("good_url", ["https://example.com", "http://example.com/item", None])
def test_item_create_accepts_http_urls_and_none(good_url):
    item = ItemCreate(name="Hammer", url=good_url)
    assert item.url == good_url
