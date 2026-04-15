import math

import pytest

from cryoopt.fingerprint_encoding import (
    canonical_json_bytes,
    canonical_json_fingerprint,
)
from cryoopt.io.fingerprint_encoding import (
    canonical_json_bytes as compatibility_json_bytes,
)


def test_objects_sort_normalized_keys_and_strings_use_nfc() -> None:
    composed = {"café": "résumé", "alpha": 1}
    decomposed = {"cafe\u0301": "re\u0301sume\u0301", "alpha": 1}

    assert canonical_json_bytes(composed) == canonical_json_bytes(decomposed)
    assert canonical_json_bytes(composed).startswith(b'{"alpha":1,"caf')


def test_io_compatibility_export_uses_the_foundation_encoder() -> None:
    assert compatibility_json_bytes is canonical_json_bytes


def test_arrays_preserve_declared_order() -> None:
    assert canonical_json_fingerprint([1, 2]) != canonical_json_fingerprint([2, 1])


def test_binary64_encoding_is_exact_and_normalizes_negative_zero() -> None:
    assert canonical_json_bytes(1.0) == b'"f64:3ff0000000000000"'
    assert canonical_json_bytes(-0.0) == canonical_json_bytes(0.0)


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_nonfinite_binary64_is_rejected(value: float) -> None:
    with pytest.raises(ValueError, match="finite binary64"):
        canonical_json_bytes(value)


@pytest.mark.parametrize("value", [(1, 2), {1, 2}, b"bytes"])
def test_unsupported_values_are_rejected(value: object) -> None:
    with pytest.raises(TypeError, match="unsupported canonical JSON type"):
        canonical_json_bytes(value)


def test_non_string_object_key_is_rejected() -> None:
    with pytest.raises(TypeError, match="object keys must be strings"):
        canonical_json_bytes({1: "value"})


def test_keys_that_collide_after_nfc_are_rejected() -> None:
    with pytest.raises(ValueError, match="collide after NFC"):
        canonical_json_bytes({"café": 1, "cafe\u0301": 2})
