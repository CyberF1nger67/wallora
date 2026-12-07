"""Allow ``python -m wpe_linux`` to behave like the ``wpe-linux`` command."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
