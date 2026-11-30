"""Run the AWS launcher with its inherited secret descriptor protected on Linux."""

from ctypes import CDLL

from supercedric.in_browser import main

PR_SET_DUMPABLE = 4

if __name__ == "__main__":
    if CDLL(None, use_errno=True).prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) != 0:
        raise SystemExit("Could not protect the launcher process from inspection.")
    raise SystemExit(main())
