"""
Optional NumPy-backed vectorized CSD conversion utilities.

This module provides array-friendly counterparts to :func:`csdigit.csd.to_csd`
and :func:`csdigit.csd.to_decimal`. NumPy is an optional dependency; install it
with ``pip install csdigit[numpy]``.

Functions:
    to_csd_array: Convert an array of decimal values to CSD strings.
    to_decimal_array: Convert an array of CSD strings to decimal numbers.
"""

from __future__ import annotations

import logging
from math import ldexp
from typing import Any

try:
    import numpy as np
except ImportError as exc:  # pragma: no cover
    raise ImportError(
        "NumPy is required for csdigit.vectorized. "
        "Install it with 'pip install csdigit[numpy]'."
    ) from exc


def to_csd_array(decimal_values: Any, places: int) -> np.ndarray:
    """Vectorized version of :func:`csdigit.csd.to_csd`.

    Converts an array-like of decimal values to Canonical Signed Digit (CSD)
    strings using NumPy operations across the input array.

    :param decimal_values: Array-like of decimal values to convert.
    :type decimal_values: Any
    :param places: Number of fractional digits to include.
    :type places: int
    :return: NumPy string array with the same shape as ``decimal_values``.
    :rtype: numpy.ndarray

    Examples:
        >>> to_csd_array([28.5, -0.5], 2)
        array(['+00-00.+0', '0.-0'], dtype='<U9')
    """
    if places < 0:
        raise ValueError("places must be non-negative")

    values = np.asarray(decimal_values, dtype=float)
    flat = values.ravel()
    count = flat.size
    if count == 0:
        return np.asarray([], dtype=str).reshape(values.shape)

    abs_val = np.abs(flat)
    small = abs_val < 1.0
    mant, exp = np.frexp(np.where(small, 1.0, abs_val * 1.5))
    remainder = np.where(small, 0, np.where(mant == 0.5, exp - 1, exp)).astype(int)

    prefix_width = max(int(remainder.max()), 1)
    width = prefix_width + 1 + places
    chars = np.full((count, width), " ", dtype="<U1")
    chars[:, prefix_width] = "."

    # Values with |x| < 1.0 get a single leading zero before the decimal point.
    zero_prefix = remainder == 0
    chars[zero_prefix, prefix_width - 1] = "0"

    work = flat.copy()
    for column in range(prefix_width):
        exponent = prefix_width - 1 - column
        active = remainder > exponent
        power_of_two = ldexp(1.0, exponent)
        determinant = 1.5 * work
        positive = active & (determinant > power_of_two)
        negative = active & (determinant < -power_of_two)
        zero = active & ~positive & ~negative
        chars[positive, column] = "+"
        chars[negative, column] = "-"
        chars[zero, column] = "0"
        work[positive] -= power_of_two
        work[negative] += power_of_two

    for digit in range(1, places + 1):
        column = prefix_width + digit
        power_of_two = ldexp(1.0, -digit)
        determinant = 1.5 * work
        positive = determinant > power_of_two
        negative = determinant < -power_of_two
        zero = ~positive & ~negative
        chars[positive, column] = "+"
        chars[negative, column] = "-"
        chars[zero, column] = "0"
        work[positive] -= power_of_two
        work[negative] += power_of_two

    converted = ["".join(row).lstrip(" ") for row in chars]
    return np.asarray(converted, dtype=str).reshape(values.shape)


def to_decimal_array(csd_strings: Any) -> np.ndarray:
    """Vectorized version of :func:`csdigit.csd.to_decimal`.

    Converts an array-like of CSD strings to decimal numbers using NumPy
    operations across the input array.

    :param csd_strings: Array-like of CSD strings to convert.
    :type csd_strings: Any
    :return: NumPy float array with the same shape as ``csd_strings``.
    :rtype: numpy.ndarray

    Examples:
        >>> to_decimal_array(["+00-00.+", "0.-", "0"])
        array([28.5, -0.5,  0. ])
    """
    strings = np.asarray(csd_strings, dtype=str)
    flat = strings.ravel()
    count = flat.size
    if count == 0:
        return np.asarray([], dtype=float).reshape(strings.shape)

    widths = np.char.str_len(flat)
    max_width = int(widths.max())
    if max_width == 0:
        return np.zeros(strings.shape, dtype=float)

    padded = np.char.ljust(flat, max_width)
    chars = padded.view("U1").reshape(count, max_width)
    signs = np.zeros((count, max_width), dtype=float)
    signs[chars == "+"] = 1.0
    signs[chars == "-"] = -1.0

    dot_mask = chars == "."
    has_dot = dot_mask.any(axis=1)
    dot_index = np.where(has_dot, np.argmax(dot_mask, axis=1), widths)

    columns = np.arange(max_width)[None, :]
    valid = columns < widths[:, None]
    # Integer digits have exponents dot_index-1..0; fractional digits have
    # exponents -1.. down to the end of the string.
    integer_exponents = dot_index[:, None] - 1 - columns
    exponents = np.where(columns < dot_index[:, None], integer_exponents, dot_index[:, None] - columns)
    exponents = np.where(valid & (signs != 0), exponents, -10000)
    values = np.sum(signs * np.exp2(exponents), axis=1)

    # Preserve the scalar warning for unknown non-zero, non-dot characters.
    unknown = valid & ~np.isin(chars, ["+", "-", "0", ".", " "])
    for position in zip(*np.nonzero(unknown)):
        row, column = position
        logging.info(f"Encounter unknown character {flat[row][column]}")

    return values.reshape(strings.shape)
