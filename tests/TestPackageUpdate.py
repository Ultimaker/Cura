# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import io
import json
from typing import Optional
from unittest.mock import MagicMock, patch
import zipfile

import pytest

from UM.TaskManagement.HttpRequestManager import HttpRequestManager
from UM.Version import Version
from cura.CuraApplication import CuraApplication
from cura.CuraPackageManager import CuraPackageManager
from cura.Settings.CuraContainerRegistry import CuraContainerRegistry
from plugins.Marketplace.LocalPackageList import LocalPackageList


def _packageInfo(version: str) -> dict:
    return {"package_id": "plugin", "package_type": "plugin", "package_version": version, "display_name": "Plugin"}


def _packageFile(version: str) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("package.json", json.dumps(_packageInfo(version)))
    return data.getvalue()


@pytest.fixture()
def package_manager(application: MagicMock, tmp_path) -> CuraPackageManager:
    """A package manager with version 1.0.0 of a plugin installed, for which version 2.0.0 is available."""
    with patch("UM.PackageManager.Resources") as resources:
        resources.getAllPathsForType.return_value = []
        for path_function in ("getDataStoragePath", "getConfigStoragePath", "getCacheStoragePath", "getStoragePath"):
            getattr(resources, path_function).return_value = str(tmp_path)
        application.getPluginRegistry.return_value.isActivePlugin.return_value = True
        manager = CuraPackageManager(application)
        application.getPackageManager.return_value = manager
        manager._installed_package_dict["plugin"] = {"package_info": _packageInfo("1.0.0")}
        manager.addAvailablePackageVersion("plugin", Version("2.0.0"))
        yield manager


@pytest.mark.parametrize("downloaded, is_queued", [
    pytest.param(None, False, id = "download failed"),
    pytest.param(b"<html>Not a package</html>", False, id = "invalid package"),
    pytest.param(_packageFile("2.0.0"), True, id = "download finished")
])
def test_updatePackage(application: MagicMock, package_manager: CuraPackageManager, downloaded: Optional[bytes],
                       is_queued: bool) -> None:
    http = MagicMock()
    with (patch.object(CuraApplication, "getInstance", return_value = application),
          patch.object(CuraContainerRegistry, "getInstance"),
          patch.object(HttpRequestManager, "getInstance", return_value = http)):
        packages = LocalPackageList()
        packages.updatePackages()
        package = packages.getPackageModel("plugin")

        package.update()

        # Nothing may change until the download is complete. This also determines if the user is asked to restart Cura.
        assert not package_manager.hasPackagesToRemoveOrInstall
        assert package.busy

        request = http.get.call_args.kwargs
        if downloaded is None:
            request["error_callback"](MagicMock(), MagicMock())
        else:
            request["callback"](MagicMock(read = io.BytesIO(downloaded).read))

        assert not package.busy
        assert not package_manager.getToRemovePackageIDs()
        assert ("plugin" in package_manager.getPackagesToInstall()) == is_queued
        assert package_manager.hasPackagesToRemoveOrInstall == is_queued
        assert package.canUpdate != is_queued
