"""
Milestone: M9 - Command Line Interface and Safe Logging
Author: Ashish Srivastava
Date: 2026-12-12

This file lets a person use the library from a terminal without writing Python.
Once the package is installed, the `courier` command can run `courier track AWB1`,
`courier cancel AWB1` and `courier list --status IN_TRANSIT`. Each command creates a
FastShipClient, calls one method, and prints the result in a short readable line.

It is a separate file so that client.py stays a pure library with no printing or
argument reading. Only this file knows about the terminal, the screen and exit codes.
The entry point is main(), which is wired to the `courier` command in pyproject.toml.

An exit code is the number a program gives back to the shell when it ends. 0 means
success and any other number means failure. Scripts and CI tools read it. Here 0 is
success, 1 is a FastShip or configuration error, and 2 is a wrong command line
(argparse does that one by itself).
"""

from __future__ import annotations

import argparse
import logging
import sys

from .client import FastShipClient
from .errors import CourierError


def configure_logging(*, verbose: bool = False) -> None:
    """Turn on log output for the whole program.

    Called once at the start of main(). It calls logging.basicConfig(), which sets up
    the root logger so that messages from retry.py (logger names like
    courier_client.retry) are printed. Logging means writing messages about what the
    program is doing, with a level. Here each line shows the time, level, logger name
    and message. INFO is the normal level. With --verbose we use DEBUG, which shows
    more. Tokens and phone numbers are never passed to the logger, so they cannot appear.
    """
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def create_parser() -> argparse.ArgumentParser:
    """Describe the commands and options the terminal user is allowed to type.

    Called by main(). It returns the argparse parser, and main() then calls
    parser.parse_args(). argparse is Python's standard tool that reads the text typed
    after the program name, checks it, and builds a help message. It is a separate
    function so a test can build the parser without running a command.
    """
    parser = argparse.ArgumentParser(
        prog="courier",
        description="CLI tool for FastShip courier tracking and shipment management.",
    )
    # store_true makes this a simple on/off switch: --verbose gives True, else False.
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable HTTP request debug logging (secrets remain masked).",
    )
    # Subparsers give each word after "courier" (track, cancel, list) its own set of
    # options, like git does with commit and push. `dest="command"` stores the chosen
    # word in args.command, and required=True means a command must be given.
    subparsers = parser.add_subparsers(dest="command", required=True)

    # courier track <awb>  ->  client.track()
    track_parser = subparsers.add_parser("track", help="Track a shipment by AWB.")
    track_parser.add_argument("awb", help="Shipment air waybill identifier.")

    # courier cancel <awb>  ->  client.cancel_shipment()
    cancel_parser = subparsers.add_parser("cancel", help="Cancel a shipment by AWB.")
    cancel_parser.add_argument("awb", help="Shipment air waybill identifier.")

    # courier list [--status X] [--page-size N]  ->  client.iter_shipments()
    list_parser = subparsers.add_parser("list", help="List shipments across pages.")
    list_parser.add_argument(
        "--status",
        default=None,
        help="Optional status filter (e.g. CREATED, IN_TRANSIT, DELIVERED).",
    )
    list_parser.add_argument(
        "--page-size",
        type=int,
        default=20,
        help="Number of shipments per page when iterating.",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    """Run one courier command and return the exit code.

    This is the entry point of the `courier` command. It calls create_parser(), then
    configure_logging(), then FastShipClient.from_env() and one client method:
    track() gives a Tracking, cancel_shipment() returns a bool, and iter_shipments()
    gives Shipment objects one by one. Those call _request() and then
    request_with_retry().

    `argv` is the list of words typed after the program name. When it is None,
    argparse reads sys.argv, the real command line. Tests can pass their own list.
    It returns 0 on success and 1 when a CourierError or ValueError (for example a
    missing FASTSHIP_TOKEN) happens. If the typed arguments are wrong, argparse prints
    a usage message and ends the program with exit code 2 by itself.
    """
    parser = create_parser()
    args = parser.parse_args(argv)
    configure_logging(verbose=args.verbose)

    try:
        # The `with` statement runs FastShipClient.__enter__ first and __exit__ last.
        # __exit__ calls client.close(), even if an error is raised in the block.
        with FastShipClient.from_env() as client:
            if args.command == "track":
                tracking = client.track(args.awb)
                print(f"{tracking.awb} {tracking.status} {tracking.last_event}")
            elif args.command == "cancel":
                client.cancel_shipment(args.awb)
                print(f"Cancelled shipment {args.awb}")
            elif args.command == "list":
                count = 0
                # iter_shipments() is a generator, so pages are fetched only when the
                # loop needs the next item. The screen fills up as data arrives.
                for shipment in client.iter_shipments(
                    status=args.status, page_size=args.page_size
                ):
                    print(f"{shipment.awb} {shipment.status} {shipment.eta}")
                    count += 1
                if count == 0:
                    print("No shipments found.")
        return 0
    except (CourierError, ValueError) as exc:
        # Errors go to stderr, the separate error stream, so they do not mix with the
        # normal output when someone redirects stdout to a file.
        print(f"Error: {exc}", file=sys.stderr)
        return 1


# When run as `python -m courier_client.cli`, call main() and use its return value as
# the exit code. SystemExit hands that number to the shell.
if __name__ == "__main__":
    raise SystemExit(main())
