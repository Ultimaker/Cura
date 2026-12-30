# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import os
from pathlib import Path
import re
import subprocess
import sys


def test_desktopFileName():
    """
    Linux desktops can only link Cura's windows to its launcher if the windows have the name of the launcher.
    """
    recipe = Path(__file__).parents[1] / "packaging" / "AppImage-builder" / "AppImageBuilder.yml.jinja"
    launcher_name = re.search(r"^ +id: (\S+)$", recipe.read_text(encoding = "utf-8"), re.MULTILINE).group(1)

    # There can be only one application object per process, so make the real one in a separate process.
    script = "from cura.CuraApplication import CuraApplication; print(CuraApplication().desktopFileName())"
    environment = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path), "QT_QPA_PLATFORM": "offscreen"}
    output = subprocess.check_output([sys.executable, "-c", script], env = environment, text = True)

    assert output.splitlines()[-1] == launcher_name
