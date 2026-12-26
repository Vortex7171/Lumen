from lumen.security import (
    code_digest,
    normalize_code,
    secure_equal,
    valid_access_code,
    valid_host_id,
)


def test_access_code_normalization_and_validation():
    assert normalize_code("abcd efgh jklm") == "ABCDEFGHJKLM"
    assert valid_access_code("ABCD-EFGH-JKLM")
    assert not valid_access_code("ABCD-IO01-KLMN")
    assert not valid_access_code("short")


def test_host_id_validation():
    assert valid_host_id("a1b2c3d4e5f6")
    assert not valid_host_id("../secret")
    assert not valid_host_id("short")


def test_code_digest_is_keyed_and_constant_time_comparable():
    pepper = b"a-test-pepper"
    digest = code_digest("ABCD-EFGH-JKLM", pepper)
    assert secure_equal(digest, code_digest("abcd-efgh-jklm", pepper))
    assert not secure_equal(digest, code_digest("ABCD-EFGJ-KLMN", pepper))
    assert digest != code_digest("ABCD-EFGH-JKLM", b"different")


def test_new_access_code_is_valid_and_uses_three_groups():
    from lumen.config import new_access_code

    code = new_access_code()
    assert valid_access_code(code)
    assert len(code.replace("-", "")) == 12
