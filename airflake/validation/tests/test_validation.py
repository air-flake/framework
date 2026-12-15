from airflake.validation import (
    AnyOf,
    ExactMatch,
    ListOf,
    Nested,
    Optional,
    RegExMatch,
    TypeOf,
)


def test_typeof_rejects_bool_as_int() -> None:
    req = TypeOf(int)
    assert req.validate(42).valid is True
    assert req.validate(True).valid is False


def test_exact_match_strict_types() -> None:
    req = ExactMatch(1)
    assert req.validate(1).valid is True
    assert req.validate(True).valid is False


def test_nested_and_list_recursion() -> None:
    schema = Nested(
        {
            "username": RegExMatch(r"[a-zA-Z0-9_]{3,16}"),
            "role": AnyOf("admin", "member"),
            "bio": Optional(str),
            "scores": ListOf(int, min_items=1),
            "meta": {"verified": bool},  # auto-coerced to Nested
        }
    )

    ok_payload = {
        "username": "FluffyCZ",
        "role": "admin",
        "scores": [10, 20],
        "meta": {"verified": True},
    }
    assert schema.validate(ok_payload).valid is True

    bad_payload = {
        "username": "x",
        "role": "guest",
        "scores": [10, "bad"],
        "meta": {"verified": "yes"},
        "extra": 123,
    }
    res = schema.validate(bad_payload)
    assert res.valid is False
    paths = {issue.path for issue in res.issues}
    assert paths == {
        "$.username",
        "$.role",
        "$.scores[1]",
        "$.meta.verified",
        "$.extra",
    }
