from __future__ import annotations

from freestudio_runtime import LOCKED_FREECHAIN_VERSION, __version__


def main() -> None:
    print(f"freestudio-runtime {__version__} (freechain {LOCKED_FREECHAIN_VERSION})")


if __name__ == "__main__":
    main()
