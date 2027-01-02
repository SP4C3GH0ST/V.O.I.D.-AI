"""`python -m void.personal --voice <folder> --pictures <folder>`: where fetched models go, for the installer."""

from __future__ import annotations

import argparse
from pathlib import Path

from void.personal.models import settle_in


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m void.personal", description=__doc__)
    parser.add_argument("--voice", type=Path)
    parser.add_argument("--pictures", type=Path)
    for kind, place in settle_in(**vars(parser.parse_args())).items():
        print(f"{kind}: {place or '-'}")


if __name__ == "__main__":
    main()
