"""Start a PolyGen training worker."""
import argparse
import logging
import os
import sys

from .runner import run_worker


def main():
    parser = argparse.ArgumentParser(description="PolyGen remote tabular training worker")
    parser.add_argument("--api-base", default=os.getenv("POLYGEN_API_BASE_URL", ""))
    parser.add_argument("--worker-token", default=os.getenv("POLYGEN_WORKER_TOKEN", ""))
    parser.add_argument("--worker-id", default=os.getenv("POLYGEN_WORKER_ID", ""))
    parser.add_argument("--lease-seconds", type=int, default=int(os.getenv("POLYGEN_WORKER_LEASE_SECONDS", "120")))
    parser.add_argument("--poll-seconds", type=float, default=float(os.getenv("POLYGEN_WORKER_POLL_SECONDS", "5")))
    parser.add_argument("--once", action="store_true", help="Claim at most one run and exit")
    parser.add_argument("--log-level", default=os.getenv("POLYGEN_WORKER_LOG_LEVEL", "INFO"))
    args = parser.parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    if not args.api_base or not args.worker_token:
        parser.error("Set POLYGEN_API_BASE_URL and POLYGEN_WORKER_TOKEN or pass the matching command-line options")
    if not 30 <= args.lease_seconds <= 600:
        parser.error("--lease-seconds must be between 30 and 600")
    if args.poll_seconds < 1 or args.poll_seconds > 300:
        parser.error("--poll-seconds must be between 1 and 300")

    try:
        run_worker(
            args.api_base, args.worker_token, args.worker_id or None,
            args.lease_seconds, args.poll_seconds, args.once,
        )
    except Exception:
        logging.getLogger("polygen.worker").exception("Worker stopped with an unrecoverable error")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
