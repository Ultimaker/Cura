# Cura is released under the terms of the LGPLv3 or higher.

import os
from typing import Optional, TextIO

from UM.Platform import Platform


def openLogStreams(directory: str) -> tuple[TextIO, TextIO]:
    """Open the packaged GUI's stdout and stderr logs before the crash handler starts."""

    def openLog(filename: str) -> Optional[TextIO]:
        try:
            return open(os.path.join(directory, filename), "w", encoding = "utf-8")
        except PermissionError:
            if not Platform.isWindows():
                raise
            return None

    stdout = openLog("stdout.log")
    stderr = openLog("stderr.log")

    # Windows can deny access to a locked or read-only log. Share the writable
    # stream if possible. Even without either log, faulthandler needs a file descriptor.
    if stdout is None:
        stdout = stderr or open(os.devnull, "w", encoding = "utf-8")
    return stdout, stderr or stdout
