# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import MagicMock, patch

import pytest
from PyQt6.QtCore import QCoreApplication

from UM.Version import Version
from cura.CuraApplication import CuraApplication
from cura.CuraPackageManager import CuraPackageManager
from cura.Settings.CuraContainerRegistry import CuraContainerRegistry
from plugins.Marketplace.LocalPackageList import LocalPackageList


@pytest.fixture()
def package_manager(application: MagicMock) -> CuraPackageManager:
    with patch("UM.PackageManager.Resources"):
        manager = CuraPackageManager(application)
    application.getPackageManager.return_value = manager
    manager._installed_package_dict["plugin"] = {
        "package_info": {"package_id": "plugin", "package_type": "plugin", "package_version": "1.0.0"}
    }
    manager._bundled_package_dict["material"] = {
        "package_info": {"package_id": "material", "package_type": "material", "package_version": "1.0.0"}
    }
    return manager


@pytest.mark.parametrize("already_known", [False, True])
def test_manage_updates(application: MagicMock, package_manager: CuraPackageManager, already_known: bool) -> None:
    app = QCoreApplication.instance() or QCoreApplication([])
    with (patch.object(CuraApplication, "getInstance", return_value = application),
          patch.object(CuraContainerRegistry, "getInstance"),
          patch.object(LocalPackageList, "checkForUpdates")):
        packages = LocalPackageList()
        counts: list[int] = []
        packages.hasUpdatablePackagesChanged.connect(lambda: counts.append(packages.updatablePackagesCount))
        if already_known:
            package_manager.addAvailablePackageVersion("material", Version("2.0.0"))
        packages.updatePackages()
        if not already_known:
            assert counts[-1] == 0
            package_manager.addAvailablePackageVersion("material", Version("2.0.0"))
        app.processEvents()

        assert counts[-1] == 1
        assert packages.hasUpdatablePackages
        assert packages.getItem(0)["package"].packageId == "material"
        package_manager.addAvailablePackageVersion("plugin", Version("2.0.0"))
        app.processEvents()
        assert counts[-1] == 2
        assert packages.getItem(0)["package"].sectionTitle == packages.getItem(1)["package"].sectionTitle


def test_queued_update_leaves_other_updates_available(package_manager: CuraPackageManager) -> None:
    package_manager.addAvailablePackageVersion("plugin", Version("2.0.0"))
    package_manager.addAvailablePackageVersion("material", Version("2.0.0"))
    package_manager.getPackagesToInstall()["material"] = {
        "package_info": {"package_id": "material", "package_type": "material", "package_version": "2.0.0"}
    }
    package_manager.installedPackagesChanged.emit()
    assert package_manager.packagesWithUpdate == {"plugin"}
