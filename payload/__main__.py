import os
import sys

from payload import __version__
from payload.core import config_path
from payload.server import run


def main():
    # An installed app has no console; send messages and crashes to a log file.
    if sys.stdout is None or sys.stderr is None:
        log = open(os.path.join(config_path().parent, ".payload.log"), "w",
                   encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log
    if "--version" in sys.argv:
        print(__version__)
        return
    run(open_browser="--no-browser" not in sys.argv,
        idle_exit="--no-idle-exit" not in sys.argv)


if __name__ == "__main__":
    main()
