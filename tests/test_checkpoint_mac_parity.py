import hmac
import pytest
from pb_owner_native_page_checkpoint import _checkpoint_mac


@pytest.mark.parametrize("body", [b"", b"raw-native-page", bytes(range(256))*16384],
                         ids=["empty", "small", "4MiB"])
@pytest.mark.parametrize("context", [b"", b"native-raw-v1", b"geometry-stage-v1"])
def test_checkpoint_mac_preserves_existing_wire_format(context, body):
    key = bytes(range(32))
    expected = hmac.digest(key, context + body, "sha256")
    assert _checkpoint_mac(key, context, body) == expected
    assert _checkpoint_mac(key, context, body + b"x") != expected
