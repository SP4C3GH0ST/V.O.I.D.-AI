"""`python -m void.pictures get <model>`: fetch a picture or video model and the engine, for the installer.

The same work as the button in Settings, Models, with the same checks: every file is pinned by its size and SHA-256.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from void.models import pc
from void.pictures.studio import Studio
from void.settings import get_settings


async def get(name: str) -> int:
    studio = Studio(get_settings().data_dir)
    model = studio.model(name)
    if model is None:
        print(f"{name} is not known here.")
        return 2
    if pc.country() in model.barred:
        print(f"The licence of {model.name} leaves out the country this PC is set to, so it is not fetched.")
        return 0
    if not studio.missing(model):
        print(f"{model.name} is here.")
        return 0
    work = studio.set_up(model)
    try:
        while not work.finished:
            await asyncio.sleep(1)
            if work.total:
                print(f"\r  {work.done / 1e9:.1f} of {work.total / 1e9:.1f} GB", end="", flush=True)
    finally:
        print()
        await studio.shutdown()
    print(work.error or f"{model.name} is ready.")
    return 1 if work.error else 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m void.pictures", description=__doc__)
    parser.add_argument("what", choices=["get"])
    parser.add_argument("model")
    return asyncio.run(get(parser.parse_args().model))


if __name__ == "__main__":
    sys.exit(main())
