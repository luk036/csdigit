"""
Command-line interface for CSD conversion.

Provides a CLI wrapper around the csdigit library, allowing conversion
between decimal numbers and Canonical Signed Digit (CSD) representation
from the terminal.

Supported conversions:
    - Decimal float to CSD (--to_csd / -c)
    - Decimal float to CSD with limited non-zero digits (--to_csdnnz / -f)
    - CSD string to decimal (--to_decimal / -d)

Usage:
    python -m csdigit.cli --to_csd 28.5
    python -m csdigit.cli --to_decimal "+00-00.+"
    python -m csdigit.cli --to_csdnnz 28.5 --nnz 4
"""

import argparse
import logging
import sys
from typing import List

from csdigit import __version__
from csdigit.csd import to_csd, to_csdnnz, to_decimal

__author__ = "Wai-Shing Luk"
__copyright__ = "Wai-Shing Luk"
__license__ = "MIT"

# Initialize logger for the module
_logger = logging.getLogger(__name__)


def parse_args(args: List[str]) -> argparse.Namespace:
    """Parse command line parameters

    Args:
      args (List[str]): command line parameters as list of strings
          (for example  ``["--help"]``).

    Returns:
      :obj:`argparse.Namespace`: command line parameters namespace

    Examples:
        >>> args = parse_args(["-c", "28.5"])
        >>> args.decimal, args.places, args.csdstr
        (28.5, 4, '')
    """
    # Create argument parser with program description
    parser = argparse.ArgumentParser(description="Converts a decimal to a CSD format")

    # Add version information argument
    parser.add_argument(
        "--version",
        action="version",
        version="csdigit {ver}".format(ver=__version__),
    )

    # Add conversion options with type checking and default values
    parser.add_argument(
        "-c",
        "--to_csd",
        dest="decimal",
        help="a decimal number",
        type=float,
        metavar="FLOAT",
        default=float("Inf"),  # Use infinity as sentinel value
    )
    parser.add_argument(
        "-f",
        "--to_csdnnz",
        dest="decimal2",
        help="a decimal number",
        type=float,
        metavar="FLOAT",
        default=float("Inf"),
    )
    parser.add_argument(
        "-d",
        "--to_decimal",
        dest="csdstr",
        help="a CSD string",
        type=str,
        metavar="STR",
        default="",  # Empty string as sentinel value
    )

    # Add precision control parameters
    parser.add_argument(
        "-p",
        "--places",
        dest="places",
        help="How many places",
        type=int,
        metavar="INT",
        default=4,
    )
    parser.add_argument(
        "-z",
        "--nnz",
        dest="nnz",
        help="How many non-zeros",
        type=int,
        metavar="INT",
        default=4,
    )

    # Add logging level control arguments
    parser.add_argument(
        "-v",
        "--verbose",
        dest="loglevel",
        help="set loglevel to INFO",
        action="store_const",
        const=logging.INFO,
    )
    parser.add_argument(
        "-vv",
        "--very-verbose",
        dest="loglevel",
        help="set loglevel to DEBUG",
        action="store_const",
        const=logging.DEBUG,
    )
    return parser.parse_args(args)


def setup_logging(loglevel: int) -> None:
    """Setup basic logging

    Args:
      loglevel (int): minimum loglevel for emitting messages

    Examples:
        >>> setup_logging(logging.INFO)
    """
    # Configure logging format and output stream
    logformat = "[%(asctime)s] %(levelname)s:%(name)s:%(message)s"
    logging.basicConfig(
        level=loglevel,
        stream=sys.stdout,
        format=logformat,
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def main(args: List[str]) -> None:
    """Wrapper allowing :func:`main` to be called with string arguments in a CLI fashion

    Instead of returning the value from :func:`main`, it prints the result to the
    ``stdout`` in a nicely formatted message.

    Args:
      args (List[str]): command line parameters as list of strings
          (for example  ``["--verbose", "42"]``).

    Examples:
        >>> main(["-c", "28.5", "-p", "4"])
        +00-00.+000
        >>> main(["-f", "28.5", "-z", "4"])
        +00-00.+
        >>> main(["-d", "+00-00.+"])
        28.5
    """
    parsed_args = parse_args(args)
    setup_logging(parsed_args.loglevel)
    _logger.debug("Starting crazy calculations...")

    # Check which conversion option was specified and execute corresponding function
    if parsed_args.decimal != float("Inf"):
        ans = to_csd(parsed_args.decimal, parsed_args.places)
        print(f"{ans}")
    if parsed_args.decimal2 != float("Inf"):
        ans = to_csdnnz(parsed_args.decimal2, parsed_args.nnz)
        print(f"{ans}")
    if parsed_args.csdstr != "":
        print(f"{to_decimal(parsed_args.csdstr)}")

    _logger.info("Script ends here")


def run() -> None:
    """Calls :func:`main` passing the CLI arguments extracted from :obj:`sys.argv`

    This function can be used as entry point to create console scripts with setuptools.

    Examples:
        >>> import sys
        >>> old_argv = sys.argv
        >>> sys.argv = ["prog", "-d", "+00-00.+"]
        >>> run()
        28.5
        >>> sys.argv = old_argv
    """
    # Pass all arguments except the script name
    main(sys.argv[1:])


if __name__ == "__main__":
    # Guard clause to prevent script execution when imported as module
    # https://docs.python.org/3/library/__main__.html

    # After installing your project with pip, users can also run your Python
    # modules as scripts via the ``-m`` flag, as defined in PEP 338::
    #
    #     python -m csdigit.cli --to_csd 42
    #
    run()
