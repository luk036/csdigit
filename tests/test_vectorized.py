import logging

import pytest

np = pytest.importorskip("numpy")

from csdigit.csd import to_csd, to_decimal  # noqa: E402
from csdigit.vectorized import to_csd_array, to_decimal_array  # noqa: E402


def test_to_csd_array_matches_scalar() -> None:
    values = np.array([28.5, -0.5, 0.0, -28.5, 0.25, 1024.75])
    for places in range(0, 5):
        expected = np.array([to_csd(float(value), places) for value in values])
        result = to_csd_array(values, places)
        assert np.array_equal(result, expected)


def test_to_csd_array_shape_and_scalar() -> None:
    values = np.array([[28.5, -0.5], [0.0, -28.5]])
    result = to_csd_array(values, 2)
    assert result.shape == values.shape
    assert result[0, 0] == "+00-00.+0"
    assert result[1, 1] == "-00+00.-0"
    assert to_csd_array(28.5, 2).item() == "+00-00.+0"


def test_to_csd_array_empty_and_invalid_places() -> None:
    empty = to_csd_array([], 2)
    assert empty.shape == (0,)
    with pytest.raises(ValueError, match="non-negative"):
        to_csd_array([1.0], -1)


def test_to_decimal_array_matches_scalar() -> None:
    strings = np.array(["+00-00.+", "0.-", "0", "0.0", "0.+", "-00+00.-0"])
    expected = np.array([to_decimal(str(item)) for item in strings])
    result = to_decimal_array(strings)
    assert np.allclose(result, expected)


def test_to_decimal_array_shape_and_scalar() -> None:
    strings = np.array([["+00-00.+", "0.-"], ["0", "0.+"]])
    result = to_decimal_array(strings)
    assert result.shape == strings.shape
    assert result[0, 0] == 28.5
    assert result[0, 1] == -0.5
    assert result[1, 0] == 0.0
    assert result[1, 1] == 0.5
    assert to_decimal_array("0.-").item() == -0.5


def test_to_decimal_array_empty() -> None:
    assert to_decimal_array([]).shape == (0,)


def test_to_decimal_array_unknown_character_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    result = to_decimal_array(["+00-00.+X"])
    assert result[0] == pytest.approx(28.5)
    assert "Encounter unknown character" in caplog.text


def test_roundtrip_vectorized() -> None:
    values = np.linspace(-100.0, 100.0, 41)
    csd_strings = to_csd_array(values, 4)
    restored = to_decimal_array(csd_strings)
    assert np.allclose(restored, values, atol=2.0**-3)
