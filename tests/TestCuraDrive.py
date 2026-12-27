# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import threading
from collections.abc import Iterator
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest
from PyQt6.QtCore import QCoreApplication, QObject, pyqtSignal

from UM.Preferences import Preferences
from UM.Signal import Signal
from UM.TaskManagement.HttpRequestManager import HttpRequestManager
from cura.CuraApplication import CuraApplication
from plugins.CuraDrive.src.CreateBackupJob import CreateBackupJob
from plugins.CuraDrive.src.DrivePluginExtension import DrivePluginExtension
from plugins.CuraDrive.src.Settings import Settings

Drive = tuple[DrivePluginExtension, MagicMock]
OLD_DATE = "01/01/2020 00:00:00"


class StartupSignals(QObject):
    engineCreatedSignal = pyqtSignal()
    initializationFinished = pyqtSignal()
    loginStateChanged = pyqtSignal(bool)


@pytest.fixture(scope="session")
def qt_application() -> QCoreApplication:
    # Destroying the application also deletes live QObjects in other tests.
    return QCoreApplication.instance() or QCoreApplication([])


@pytest.fixture
def drive(application: MagicMock, monkeypatch: pytest.MonkeyPatch, qt_application: QCoreApplication) -> Iterator[Drive]:
    signals = StartupSignals()
    application.engineCreatedSignal = signals.engineCreatedSignal
    application.initializationFinished = signals.initializationFinished
    account = application.getCuraAPI().account
    account.loginStateChanged = signals.loginStateChanged
    account.isLoggedIn = False
    application.getMainThread.return_value = threading.current_thread()
    monkeypatch.setattr(Signal, "_app", application)
    monkeypatch.setattr(CuraApplication, "getInstance", lambda: application)
    monkeypatch.setattr(HttpRequestManager, "getInstance", MagicMock())
    application.getPreferences.return_value = Preferences()
    extension = DrivePluginExtension()
    extension.toggleAutoBackup(True)
    application.getPreferences().setValue(Settings.AUTO_BACKUP_LAST_DATE_PREFERENCE_KEY, OLD_DATE)
    with patch.object(CreateBackupJob, "start", autospec=True) as start:
        yield extension, start


@pytest.mark.parametrize("login_first", [False, True])
def test_auto_backup_waits_for_startup_and_login(application: MagicMock, drive: Drive, login_first: bool) -> None:
    extension, start = drive
    account = application.getCuraAPI().account
    application.engineCreatedSignal.emit()
    if login_first:
        account.isLoggedIn = True
        account.loginStateChanged.emit(True)
    start.assert_not_called()

    application.initializationFinished.emit()
    start.assert_not_called()
    QCoreApplication.processEvents()
    if not login_first:
        start.assert_not_called()
        account.isLoggedIn = True
        account.loginStateChanged.emit(True)
    assert extension.isCreatingBackup
    account.loginStateChanged.emit(True)
    start.assert_called_once()


@pytest.mark.parametrize("enabled", [True, False])
def test_skip_recent_or_disabled_backup(application: MagicMock, drive: Drive, enabled: bool) -> None:
    extension, start = drive
    application.getCuraAPI().account.isLoggedIn = True
    extension.toggleAutoBackup(enabled)
    if enabled:
        today = datetime.now().strftime(extension.DATE_FORMAT)
        application.getPreferences().setValue(Settings.AUTO_BACKUP_LAST_DATE_PREFERENCE_KEY, today)
    application.initializationFinished.emit()
    QCoreApplication.processEvents()
    start.assert_not_called()


@pytest.mark.parametrize("status", [503, 200])
def test_only_successful_upload_updates_backup_date(application: MagicMock, drive: Drive, status: int) -> None:
    extension, start = drive
    preferences = application.getPreferences()
    key = Settings.AUTO_BACKUP_LAST_DATE_PREFERENCE_KEY
    http = HttpRequestManager.getInstance()
    backups = application.getCuraAPI().backups
    backups.shouldReinstallDownloadablePlugins.return_value = True
    backups.createBackup.return_value = (b"archive", {"cura_release": "dev"})
    extension.createBackup()
    assert preferences.getValue(key) == OLD_DATE
    job = start.call_args.args[0]

    def deliver_replies(timeout: float) -> bool:
        reply = MagicMock()
        reply.readAll.return_value = b'{"data":[]}'
        http.get.call_args.kwargs["callback"](reply)
        reply.attribute.return_value = 200
        reply.readAll.return_value = b'{"data":{"upload_url":"https://example.invalid/file"}}'
        http.put.call_args.kwargs["callback"](reply)
        assert http.put.call_args.kwargs["data"] == b"archive"
        assert preferences.getValue(key) == OLD_DATE
        reply.attribute.return_value = status
        http.put.call_args.kwargs["callback"](reply)
        return job._job_done.is_set()

    with patch("plugins.CuraDrive.src.CreateBackupJob.Message"), patch.object(job._job_done, "wait", deliver_replies):
        job.run()
    with patch("plugins.CuraDrive.src.DrivePluginExtension.Message"):
        job.finished.emit(job)
    assert not extension.isCreatingBackup
    assert (preferences.getValue(key) != OLD_DATE) == (status == 200)


def test_unfinished_plugin_lookup_is_not_a_success(application: MagicMock, drive: Drive) -> None:
    application.getCuraAPI().backups.shouldReinstallDownloadablePlugins.return_value = True
    job = CreateBackupJob("https://example.invalid/backups")
    with patch("plugins.CuraDrive.src.CreateBackupJob.Message"), patch.object(job._job_done, "wait", return_value=False):
        job.run()
    assert job.backup_upload_error_message
    HttpRequestManager.getInstance().get.call_args.kwargs["callback"](MagicMock())
    application.getCuraAPI().backups.createBackup.assert_not_called()
