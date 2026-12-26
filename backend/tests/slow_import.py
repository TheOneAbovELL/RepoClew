"""A module that takes long to load in a parsing process."""

import multiprocessing
import time

if multiprocessing.parent_process() is not None:
    time.sleep(1)


def answer() -> int:
    return 42
