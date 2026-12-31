"""Allow `python3 -m nyang_auto ...` execution."""

from nyang_auto.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
