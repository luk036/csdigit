"""
CSD Multiplier — Verilog Code Generation

Translates a Canonical Signed Digit (CSD) string into a synthesizable Verilog
module that implements constant multiplication using only shift-and-add/subtract
operations. When the CSD string contains repeated patterns, LCSRe (Longest
Common Substring with Repeated Elements) is used to share hardware via a
sub-expression wire.
"""

from dataclasses import dataclass
from typing import Iterable, Optional, Union

from csdigit.lcsre import longest_repeated_substring


@dataclass(frozen=True)
class MultiplierSpec:
    """Specification for one CSD constant-multiplier output.

    Groups the four values that describe a single multiplied output of
    :func:`generate_csd_multipliers`: the output port name, the CSD
    coefficient string, the input bit width, and the highest power of two.

    :param name: Output port name in the generated Verilog module
    :param csd: CSD coefficient string (only '+', '-', '0')
    :param input_width: Bit width of the input signal ``x``
    :param max_power: Highest power of two (must equal ``len(csd) - 1``)

    Examples:
        >>> spec = MultiplierSpec("h0", "+0-", 8, 2)
        >>> spec.name
        'h0'
        >>> spec.csd
        '+0-'
    """

    name: str
    csd: str
    input_width: int
    max_power: int


def validate_csd(csd: str, max_power: int, *, context: str = "") -> None:
    """Validate a CSD string against ``max_power``.

    :param csd: CSD string to validate
    :param max_power: Highest power of two; ``len(csd)`` must equal ``max_power + 1``
    :param context: Optional suffix appended to error messages (e.g. which
        coefficient failed) to make multi-coefficient errors actionable
    :raises ValueError: If the length doesn't match or the string contains
        characters other than '+', '-', or '0'

    Examples:
        >>> validate_csd("+0-", 2)
        >>> validate_csd("+0-", 3)
        Traceback (most recent call last):
            ...
        ValueError: CSD length 3 doesn't match max_power=3 (should be max_power+1)
    """
    suffix = f" {context}" if context else ""
    if len(csd) != max_power + 1:
        raise ValueError(
            f"CSD length {len(csd)} doesn't match max_power={max_power} "
            f"(should be max_power+1){suffix}"
        )
    if not all(ch in "+-0" for ch in csd):
        raise ValueError(f"CSD string can only contain '+', '-', or '0'{suffix}")


def _normalize_specs(
    coeffs: Iterable[Union[MultiplierSpec, tuple[str, str, int, int]]],
) -> list[MultiplierSpec]:
    """Coerce tuples and specs into a uniform list of :class:`MultiplierSpec`.

    Examples:
        >>> specs = _normalize_specs([("h0", "+0-", 8, 2)])
        >>> specs[0].name
        'h0'
    """
    return [
        spec if isinstance(spec, MultiplierSpec) else MultiplierSpec(*spec)
        for spec in coeffs
    ]


def _build_range_expr(csd: str, start: int, length: int, max_power: int) -> str:
    """Build a flat Verilog expression for csd[start:start+length].

    Returns empty string if the range has no non-zero digits.

    Examples:
        >>> _build_range_expr("+0-", 0, 3, 2)
        'x_shift2 - x_shift0'
        >>> _build_range_expr("000", 0, 3, 2)
        ''
    """
    expr_parts: list[str] = []
    for i in range(start, start + length):
        power = max_power - i
        ch = csd[i]
        if ch == "+":
            expr_parts.append(f"x_shift{power}")
        elif ch == "-":
            expr_parts.append(f"-x_shift{power}")
    if not expr_parts:
        return ""

    # Build signed expression: first term without sign prefix, rest with signs
    result = expr_parts[0]
    for part in expr_parts[1:]:
        if part.startswith("-"):
            result += " - " + part[1:]
        else:
            result += " + " + part
    return result


def _find_pattern_occurrences(csd: str, pattern: str) -> list[int]:
    """Find all non-overlapping positions of |pattern| in |csd|.

    Examples:
        >>> _find_pattern_occurrences("+0-0+0-0", "+0-0")
        [0, 4]
    """
    positions: list[int] = []
    pos = 0
    while True:
        pos = csd.find(pattern, pos)
        if pos == -1:
            break
        positions.append(pos)
        pos += len(pattern)
    return positions


def generate_csd_multiplier(csd: str, input_width: int, max_power: int) -> str:
    """
    Generate Verilog code for a CSD multiplier module with LCSRe optimization.

    When the CSD string contains repeated non-overlapping patterns (detected
    via the longest_repeated_substring algorithm), the generated Verilog
    factors out a shared sub-expression wire — reducing the number of adders.

    Args:
        csd: CSD string (e.g., "+00-00+0+")
        input_width: Bit width of the input signal x
        max_power: Highest power of two in the CSD (must be len(csd)-1)

    Returns:
        Verilog module code as a string

    Raises:
        ValueError: If csd length doesn't match max_power+1 or the string
                    contains characters other than '+', '-', '0'

    Examples:
        >>> code = generate_csd_multiplier("000", 8, 2)
        >>> "assign result = 0;" in code
        True
        >>> code = generate_csd_multiplier("+0-0+0-0", 8, 7)
        >>> "LCSRe" in code
        True
        >>> code = generate_csd_multiplier("-0-", 8, 2)
        >>> "-x_shift2" in code
        True
        >>> code = generate_csd_multiplier("+0-0", 8, 3)
        >>> "x_shift3 - x_shift1" in code
        True
        >>> generate_csd_multiplier("+x", 8, 1)
        Traceback (most recent call last):
            ...
        ValueError: CSD string can only contain '+', '-', or '0'
        >>> generate_csd_multiplier("+0-", 8, 3)
        Traceback (most recent call last):
            ...
        ValueError: CSD length 3 doesn't match max_power=3 (should be max_power+1)
    """
    validate_csd(csd, max_power)

    # Parse CSD and collect non-zero terms
    terms: list[tuple[int, str]] = []
    for index, ch in enumerate(csd):
        power = max_power - index
        if ch == "+":
            terms.append((power, "add"))
        elif ch == "-":
            terms.append((power, "sub"))

    output_width = input_width + max_power

    # --- module header ---
    verilog = f"""
module csd_multiplier (
    input signed [{input_width - 1}:0] x,      // Input value
    output signed [{output_width - 1}:0] result // Result of multiplication
);"""

    # --- wire declarations (deduplicated powers) ---
    if terms:
        verilog += "\n\n    // Create shifted versions of input"
        for p in sorted({p for p, _op in terms}, reverse=True):
            verilog += (
                f"\n    wire signed [{output_width - 1}:0] x_shift{p} = x <<< {p};"
            )

    # --- detect LCSRe optimization opportunity ---
    repeated = longest_repeated_substring(csd)
    use_opt = False
    pat_positions: list[int] = []
    if repeated and len(repeated) > 1:
        pat_nnz = repeated.count("+") + repeated.count("-")
        if pat_nnz >= 2:
            pat_positions = _find_pattern_occurrences(csd, repeated)
            use_opt = len(pat_positions) >= 2

    # --- combinational logic ---
    if not terms:
        verilog += "\n\n    // CSD implementation"
        verilog += "\n    assign result = 0;"
    elif use_opt:
        # --- LCSRe-optimized path: share repeated sub-expression ---
        base_pos = pat_positions[0]
        pat_expr = _build_range_expr(csd, base_pos, len(repeated), max_power)
        verilog += f'\n\n    // LCSRe: repeated pattern "{repeated}"'
        verilog += f"\n    wire signed [{output_width - 1}:0] _pat = {pat_expr};"

        expr_parts: list[str] = []
        cur = 0
        for pos in pat_positions:
            # prefix/gap before this occurrence
            if pos > cur:
                gap_expr = _build_range_expr(csd, cur, pos - cur, max_power)
                if gap_expr:
                    expr_parts.append(gap_expr)

            # the pattern occurrence (shifted if not the first)
            shift = pos - base_pos
            if shift == 0:
                expr_parts.append("_pat")
            else:
                expr_parts.append(f"(_pat >>> {shift})")

            cur = pos + len(repeated)

        # suffix after the last occurrence
        if cur < len(csd):
            suffix_expr = _build_range_expr(csd, cur, len(csd) - cur, max_power)
            if suffix_expr:
                expr_parts.append(suffix_expr)

        # Join all parts with " + ", but handle leading minus terms correctly
        # (first part might start with "-" from a negative gap term)
        result_expr = " + ".join(expr_parts)
        verilog += "\n\n    // CSD implementation (LCSRe optimized)"
        verilog += f"\n    assign result = {result_expr};"
    else:
        # --- flat path (no repeated pattern) ---
        first_power, first_op = terms[0]
        if first_op == "sub":
            expr = f"-x_shift{first_power}"
        else:
            expr = f"x_shift{first_power}"

        for power, operation in terms[1:]:
            if operation == "add":
                expr += f" + x_shift{power}"
            else:
                expr += f" - x_shift{power}"

        verilog += "\n\n    // CSD implementation"
        verilog += f"\n    assign result = {expr};"

    verilog += "\nendmodule\n"
    return verilog


# ---------------------------------------------------------------------------
# Cross-CSE: multiple CSD multipliers sharing sub-expressions
# ---------------------------------------------------------------------------


def _find_cross_patterns(
    csd_list: list[str], min_nnz: int = 2
) -> dict[str, list[tuple[int, int]]]:
    """Find substrings (NNZ >= min_nnz) appearing in >= 2 CSD strings.

    Returns dict mapping pattern -> [(csd_idx, position), ...].

    Examples:
        >>> cross = _find_cross_patterns(["+0-0+0-0", "+0-0+0-0+0-0"])
        >>> "+0-" in cross, len(cross["+0-"])
        (True, 5)
    """
    patterns: dict[str, list[tuple[int, int]]] = {}
    for ci, csd in enumerate(csd_list):
        n = len(csd)
        for i in range(n):
            for j in range(i + 2, n + 1):
                sub = csd[i:j]
                nnz = sub.count("+") + sub.count("-")
                if nnz >= min_nnz:
                    patterns.setdefault(sub, []).append((ci, i))
    # Keep only patterns crossing >= 2 different CSD strings
    return {
        sub: occ for sub, occ in patterns.items() if len({ci for ci, _ in occ}) >= 2
    }


def _build_coeff_expr(
    csd: str,
    max_power: int,
    pattern: Optional[str],
    base_pos: int,
    cse_name: str,
) -> str:
    """Build a single coefficient's expression, using shared CSE wire if applicable.

    The expression is: gap_terms + shifted_cse + gap_terms + ...

    Examples:
        >>> _build_coeff_expr("+0-", 2, None, 0, "")
        'x_shift2 - x_shift0'
        >>> _build_coeff_expr("+0-0+0-0", 7, "+0-0", 0, "_cse_0")
        '_cse_0 + (_cse_0 >>> 4)'
        >>> _build_coeff_expr("000", 2, None, 0, "")
        ''
    """
    if pattern is None:
        # Flat expression (no CSE)
        return _build_range_expr(csd, 0, len(csd), max_power)

    parts: list[str] = []
    cur = 0
    positions = _find_pattern_occurrences(csd, pattern)
    for pos in positions:
        # gap before this occurrence
        if pos > cur:
            gap = _build_range_expr(csd, cur, pos - cur, max_power)
            if gap:
                parts.append(gap)
        # CSE reference
        shift = pos - base_pos
        if shift == 0:
            parts.append(cse_name)
        else:
            parts.append(f"({cse_name} >>> {shift})")
        cur = pos + len(pattern)
    # suffix
    if cur < len(csd):
        gap = _build_range_expr(csd, cur, len(csd) - cur, max_power)
        if gap:
            parts.append(gap)

    if not parts:
        return ""
    return " + ".join(parts)


def generate_csd_multipliers(
    coeffs: Iterable[Union[MultiplierSpec, tuple[str, str, int, int]]],
    module_name: str = "csd_filter",
) -> str:
    """Generate a Verilog module with multiple CSD multipliers and cross-CSE.

    When the same CSD substring appears in multiple coefficients, a shared
    sub-expression wire is created — reducing total adder count across the
    entire filter.

    All coefficients must share the same ``input_width`` and ``max_power``
    so that the same bit position encodes the same power of two across all
    multipliers.  If a coefficient is narrower, pad its CSD with leading
    ``'0'`` characters.

    Args:
        coeffs: Coefficients to realise. Each entry is either a
                :class:`MultiplierSpec` or a legacy
                ``(output_name, csd_str, input_width, max_power)`` tuple.
                All entries **must** share the same input_width and max_power.
        module_name: Name for the generated Verilog module.

    Returns:
        Verilog module code as a string

    Examples:
        >>> code = generate_csd_multipliers(
        ...     [("h0", "0000+0-0+0-0", 8, 11), ("h1", "+0-0+0-0+0-0", 8, 11)]
        ... )
        >>> "module csd_filter" in code
        True
        >>> "Cross-CSE" in code
        True
        >>> "h0 = 0;" in generate_csd_multipliers([("h0", "000", 8, 2)])
        True
        >>> generate_csd_multipliers([])
        Traceback (most recent call last):
            ...
        ValueError: At least one coefficient is required
        >>> generate_csd_multipliers(
        ...     [("h0", "+0-", 8, 2), ("h1", "+0-", 9, 2)]
        ... )  # doctest: +ELLIPSIS
        Traceback (most recent call last):
            ...
        ValueError: All coefficients must share the same input_width and max_power ...
    """
    specs = _normalize_specs(coeffs)
    if not specs:
        raise ValueError("At least one coefficient is required")

    # --- validation & uniform width enforcement ---
    input_width = specs[0].input_width
    max_power = specs[0].max_power

    for spec in specs:
        if spec.input_width != input_width or spec.max_power != max_power:
            raise ValueError(
                "All coefficients must share the same input_width and max_power "
                f"for cross-CSE.  Got ({spec.input_width},{spec.max_power}) for "
                f"'{spec.name}', expected ({input_width},{max_power}). "
                "Pad narrower CSDs with leading '0' characters."
            )
        validate_csd(spec.csd, max_power, context=f"for coefficient '{spec.name}'")

    output_width = input_width + max_power

    # --- collect all x_shift powers needed ---
    all_powers: set[int] = set()
    for spec in specs:
        for idx, ch in enumerate(spec.csd):
            if ch != "0":
                all_powers.add(max_power - idx)
    all_powers_sorted = sorted(all_powers, reverse=True)

    # --- find best cross-CSD pattern ---
    csd_strings = [spec.csd for spec in specs]
    cross = _find_cross_patterns(csd_strings)

    best_pattern: Optional[str] = None
    best_occurrences: list[tuple[int, int]] = []
    if cross:

        def _scores(item: tuple[str, list[tuple[int, int]]]) -> int:
            sub, occ = item
            nnz = sub.count("+") + sub.count("-")
            return (nnz - 1) * (len(occ) - 1)

        best_pattern, best_occurrences = max(cross.items(), key=_scores)

    # --- determine base position for the CSE wire ---
    cse_base_pos = 0
    if best_pattern and best_occurrences:
        cse_base_pos = min(pos for _, pos in best_occurrences)

    # --- build Verilog ---
    verilog = f"\nmodule {module_name} ("
    verilog += f"\n    input signed [{input_width - 1}:0] x,      // Input value"

    for spec in specs:
        ow = spec.input_width + spec.max_power
        verilog += f"\n    output signed [{ow - 1}:0] {spec.name}"

    verilog += "\n);"

    # x_shift wires (use output_width for all)
    if all_powers:
        verilog += "\n\n    // Create shifted versions of input"
        for p in all_powers_sorted:
            verilog += (
                f"\n    wire signed [{output_width - 1}:0] x_shift{p} = x <<< {p};"
            )

    cse_name = "_cse_0"
    if best_pattern:
        cse_expr = _build_range_expr(
            best_pattern, 0, len(best_pattern), max_power - cse_base_pos
        )
        verilog += f'\n\n    // Cross-CSE: shared pattern "{best_pattern}"'
        verilog += f"\n    wire signed [{output_width - 1}:0] {cse_name} = {cse_expr};"

    # Per-coefficient assignments
    for idx, spec in enumerate(specs):
        verilog += f"\n\n    // {spec.name}: {spec.csd}"
        ow = spec.input_width + spec.max_power

        if best_pattern and any(ci == idx for ci, _ in best_occurrences):
            expr = _build_coeff_expr(
                spec.csd, max_power, best_pattern, cse_base_pos, cse_name
            )
        else:
            expr = _build_coeff_expr(spec.csd, max_power, None, 0, "")

        if not expr:
            verilog += f"\n    wire signed [{ow - 1}:0] {spec.name} = 0;"
        else:
            verilog += f"\n    wire signed [{ow - 1}:0] {spec.name} = {expr};"

    verilog += "\nendmodule\n"
    return verilog


# Example usage
if __name__ == "__main__":
    # No repeated pattern
    print("=== +00-00+0 (no repeat) ===")
    print(generate_csd_multiplier("+00-00+0", 8, 7))

    # Repeated pattern "+0-0" — optimized with _pat wire
    print("=== +0-0+0-0 (repeat: +0-0) ===")
    print(generate_csd_multiplier("+0-0+0-0", 8, 7))

    # Triple repeat
    print("=== +0-0+0-0+0-0 (triple repeat) ===")
    print(generate_csd_multiplier("+0-0+0-0+0-0", 8, 11))

    # Longer pattern
    print("=== +00-00+00-00 (repeat: +00-00) ===")
    print(generate_csd_multiplier("+00-00+00-00", 8, 11))

    # All zeros
    print("=== 000 (all zeros) ===")
    print(generate_csd_multiplier("000", 8, 2))

    # Leading minus — also has sign fix
    print("=== -0- (no repeat benefit) ===")
    print(generate_csd_multiplier("-0-", 8, 2))

    # --- Cross-CSE demo ---
    print("\n===== Cross-CSE Demo =====")
    verilog = generate_csd_multipliers(
        [
            ("h0", "+0-0+0-0", 8, 7),
            ("h1", "+0-0+0-0+0-0", 8, 11),
            ("h2", "+00-00+00-00", 8, 11),
            ("h3", "-0+0-0+", 8, 5),
        ],
        module_name="fir_taps",
    )
    print(verilog)
