# Cura is released under the terms of the LGPLv3 or higher.

from pathlib import Path
from unittest.mock import patch

import pytest

from UM.Application import Application
from UM.Resources import Resources
from cura.CuraActions import CuraActions


@pytest.mark.parametrize("system", ["Windows", "Linux"])
def test_showConfigurationFolder(application, tmp_path, system):
    config = tmp_path / "Joséphine #1" / "100%20 Cura" / "5.4"
    data = tmp_path / "data" / "5.4"

    with patch.object(Application, "getInstance", return_value = application):
        actions = CuraActions()

    with patch("cura.CuraActions.platform.system", return_value = system), \
            patch.object(Resources, "getConfigStoragePath", return_value = str(config)), \
            patch.object(Resources, "getDataStoragePath", return_value = str(data)), \
            patch("cura.CuraActions.QDesktopServices.openUrl") as open_url:
        actions.showConfigurationFolder()

    urls = [call.args[0] for call in open_url.call_args_list]
    expected = [config, data] if system == "Linux" else [config]
    assert all(url.isLocalFile() for url in urls)
    assert [Path(url.toLocalFile()) for url in urls] == expected
