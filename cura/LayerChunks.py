# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import TypeVar

T = TypeVar("T")


class LayerChunks:
    """To keep the processing of the big arrays of the toolpaths fast, the entries are processed by chunks of consecutive entries: each
    one is handled by a thread, and the temporary arrays only have its size."""

    Size: int = 1 << 22  # The number of entries of a chunk (4M)
    MaxWorkers: int = min(os.cpu_count() or 1, 8)  # More threads use more memory (60 to 100 MB of temporary arrays each) and are not faster, the work is limited by the memory speed

    @classmethod
    def map(cls, entry_count: int, function: Callable[[int, int], T]) -> list[T]:
        """Call a function with the first entry and the last one (excluded) of each chunk, in parallel when there are several chunks:
        numpy releases the GIL for the big arrays. The results are in the order of the chunks."""
        chunks = [(begin, min(begin + cls.Size, entry_count)) for begin in range(0, entry_count, cls.Size)]

        if len(chunks) <= 1:
            return [function(begin, end) for begin, end in chunks]

        with ThreadPoolExecutor(max_workers = min(len(chunks), cls.MaxWorkers)) as executor:
            return list(executor.map(lambda chunk: function(*chunk), chunks))
