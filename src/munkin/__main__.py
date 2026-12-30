import sys

from . import process


def main() -> None:
    # --version and --help are over at once
    if not sys.argv[1:]:
        process.rename()
    # Only now, so that it is not loaded twice
    from . import app
    app.main()


if __name__ == "__main__":
    main()
