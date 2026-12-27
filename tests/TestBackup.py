# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import io
from pathlib import Path
from typing import Iterator, Tuple
from unittest.mock import MagicMock, patch
from zipfile import ZipFile

import pytest

from UM.Platform import Platform
from UM.Resources import Resources

from cura.Backups.Backup import Backup


@pytest.fixture
def preferences_files(tmp_path: Path, application: MagicMock) -> Iterator[Tuple[Path, Path]]:
    """Set up separate config and data paths like on Linux.

    :return: The path to the preferences in use, and to where a back-up temporarily needs them to be.
    """

    application.getVersion.return_value = "5.13.0"
    application.getApplicationName.return_value = "cura"
    config_path = tmp_path / "config" / "5.13"
    data_path = tmp_path / "data" / "5.13"
    config_path.mkdir(parents = True)
    data_path.mkdir(parents = True)
    with patch.multiple(
        Resources,
        _Resources__config_storage_path = str(config_path),
        _Resources__data_storage_path = str(data_path),
        _Resources__cache_storage_path = str(tmp_path / "cache"),
        _Resources__paths = [str(data_path)]
    ), patch.object(Platform, "isLinux", return_value = True), \
            patch("cura.CuraApplication.CuraApplication.getInstance", return_value = application), \
            patch("UM.PluginRegistry.PluginRegistry.getInstance"):
        yield config_path / "cura.cfg", data_path / "cura.cfg"


def test_makeBackupRemovesCopiedPreferences(preferences_files: Tuple[Path, Path], application: MagicMock) -> None:
    preferences_file, copied_preferences_file = preferences_files
    preferences_file.write_text("my preferences", encoding = "utf-8")

    backup = Backup(application)
    backup.makeFromCurrent()

    assert backup.zip_file is not None
    assert ZipFile(io.BytesIO(backup.zip_file)).read("cura.cfg") == b"my preferences"
    assert preferences_file.read_text(encoding = "utf-8") == "my preferences"
    assert not copied_preferences_file.exists()


def test_makeBackupKeepsPreferencesInDataPath(preferences_files: Tuple[Path, Path], application: MagicMock) -> None:
    preferences_file, data_preferences_file = preferences_files
    data_preferences_file.write_text("my preferences", encoding = "utf-8")  # There are none in the config path.

    backup = Backup(application)
    backup.makeFromCurrent()

    assert backup.zip_file is not None
    assert ZipFile(io.BytesIO(backup.zip_file)).read("cura.cfg") == b"my preferences"
    assert data_preferences_file.read_text(encoding = "utf-8") == "my preferences"


def test_restoreMovesPreferences(preferences_files: Tuple[Path, Path], application: MagicMock) -> None:
    preferences_file, extracted_preferences_file = preferences_files
    preferences_file.write_text("changed preferences", encoding = "utf-8")
    zip_file = io.BytesIO()
    with ZipFile(zip_file, "w") as archive:
        archive.writestr("cura.cfg", "my preferences")

    assert Backup(application, zip_file.getvalue(), {"cura_release": "5.13.0"}).restore()

    assert preferences_file.read_text(encoding = "utf-8") == "my preferences"
    assert not extracted_preferences_file.exists()
