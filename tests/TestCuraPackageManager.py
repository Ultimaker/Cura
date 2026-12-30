# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import patch

import pytest

from cura.CuraPackageManager import CuraPackageManager


@pytest.mark.parametrize("package_type, files, reusable", [
    ("plugin", [], False),
    ("plugin", ["plugin.json"], False),
    ("plugin", ["__init__.py"], False),
    ("plugin", ["plugin.json", "__init__.py"], True),
    ("plugin", ["Example/plugin.json", "Example/__init__.py"], True),
    ("material", [], True),
])
def test_reinstallPackage(application, tmp_path, package_type, files, reusable):
    application.getPluginRegistry.return_value.isActivePlugin.return_value = False
    with patch("UM.PackageManager.Resources") as resources:
        resources.getDataStoragePath.return_value = str(tmp_path)
        resources.getConfigStoragePath.return_value = str(tmp_path)
        resources.getStoragePath.return_value = str(tmp_path / "plugins")
        manager = CuraPackageManager(application)

    manager._installed_package_dict["Example"] = {"package_info": {"package_id": "Example", "package_type": package_type}}
    for filename in files:
        path = tmp_path / "plugins" / "Example" / filename
        path.parent.mkdir(parents = True, exist_ok = True)
        path.touch()

    manager.removePackage("Example")
    assert manager.reinstallPackage("Example") is reusable
    assert ("Example" in manager.getAllInstalledPackageIDs()) is reusable
