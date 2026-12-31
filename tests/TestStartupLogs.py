# Cura is released under the terms of the LGPLv3 or higher.

from pathlib import Path
from unittest.mock import patch

import pytest

from UM.Platform import Platform
from cura.Utils.StartupLogs import openLogStreams


@pytest.mark.parametrize("denied", [
    set(),
    {"stderr.log"},
    {"stdout.log"},
    {"stdout.log", "stderr.log"},
])
def test_windowsStartupLogs(tmp_path, denied):
    for name in denied:
        (tmp_path / name).write_text("existing log")

    def openFile(path, *args, **kwargs):
        if Path(path).name in denied:
            raise PermissionError(path)
        return open(path, *args, **kwargs)

    with patch.object(Platform, "isWindows", return_value = True), \
            patch("cura.Utils.StartupLogs.open", openFile):
        stdout, stderr = openLogStreams(str(tmp_path))

    with stdout, stderr:
        # faulthandler requires a real file descriptor even in a windowed build.
        assert stderr.fileno() >= 0
        stdout.write("output")
        stderr.write("error")

    for name in denied:
        assert (tmp_path / name).read_text() == "existing log"
    if "stdout.log" not in denied:
        assert (tmp_path / "stdout.log").read_text() == ("outputerror" if denied else "output")
    if "stderr.log" not in denied:
        assert (tmp_path / "stderr.log").read_text() == ("outputerror" if denied else "error")
