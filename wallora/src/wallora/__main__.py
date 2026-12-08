"""Allow ``python -m wallora`` to behave like the ``wallora`` command."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
