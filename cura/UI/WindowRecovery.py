# Cura is released under the terms of the LGPLv3 or higher.

from PyQt6.QtCore import QRect, Qt
from PyQt6.QtWidgets import QCheckBox, QMessageBox

from UM.i18n import i18nCatalog
from UM.Qt.Bindings.MainWindow import MainWindow
from UM.Qt.QtApplication import QtApplication

catalog = i18nCatalog("cura")


def _isNahimicRunning() -> bool:
    """Query the service without starting it or requiring administrative access."""
    import ctypes
    from ctypes import wintypes

    services = ctypes.WinDLL("advapi32")
    services.OpenSCManagerW.restype = wintypes.HANDLE
    services.OpenServiceW.restype = wintypes.HANDLE
    manager = wintypes.HANDLE(services.OpenSCManagerW(None, None, 0x0001))  # SC_MANAGER_CONNECT
    if not manager:
        return False

    try:
        service = wintypes.HANDLE(services.OpenServiceW(manager, "NahimicService", 0x0004))  # SERVICE_QUERY_STATUS
        if not service:
            return False
        try:
            # SERVICE_STATUS contains seven DWORDs, with dwCurrentState second.
            status = (wintypes.DWORD * 7)()
            return bool(services.QueryServiceStatus(service, status)) and status[1] == 4  # SERVICE_RUNNING
        finally:
            services.CloseServiceHandle(service)
    finally:
        services.CloseServiceHandle(manager)


def offerWindowRecovery(app: QtApplication) -> None:
    """Offer recovery before QML creates the main window at its saved position."""
    primary = app.primaryScreen()
    if primary is None:
        return

    manual = bool(app.queryKeyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
    if not manual and len(app.screens()) < 2:
        return

    preferences = app.getPreferences()
    preferences.addPreference("cura/offer_nahimic_recovery", True)
    if not manual and not preferences.getValue("cura/offer_nahimic_recovery"):
        return

    # Register the same defaults as MainWindow so that a partially saved layout also works.
    preferences.addPreference("general/window_left", MainWindow.DEFAULT_WINDOW_LEFT)
    preferences.addPreference("general/window_top", MainWindow.DEFAULT_WINDOW_TOP)
    preferences.addPreference("general/window_width", MainWindow.DEFAULT_WINDOW_WIDTH)
    preferences.addPreference("general/window_height", MainWindow.DEFAULT_WINDOW_HEIGHT)
    preferences.addPreference("general/window_state", Qt.WindowState.WindowNoState.value)
    preferences.addPreference("general/restore_window_geometry", True)

    if manual:
        reason = catalog.i18nc("@info", "This resets the window size and position. Your printers and profiles will stay the same.")
    else:
        if not preferences.getValue("general/restore_window_geometry"):
            return
        saved = QRect(int(preferences.getValue("general/window_left")), int(preferences.getValue("general/window_top")),
                      int(preferences.getValue("general/window_width")), int(preferences.getValue("general/window_height")))
        screen = app.screenAt(saved.center())
        if screen is None or screen == primary or not _isNahimicRunning():
            return
        reason = catalog.i18nc("@info", "Nahimic is running. Cura may freeze when reopening on a secondary monitor.")

    dialog = QMessageBox(app.splash)
    dialog.setWindowTitle(catalog.i18nc("@title:window", "Window Recovery"))
    dialog.setText(catalog.i18nc("@info", "Open Cura on the primary monitor?"))
    dialog.setInformativeText(reason)
    dialog.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    dialog.button(QMessageBox.StandardButton.Yes).setText(catalog.i18nc("@action:button", "Reset Window"))
    dialog.button(QMessageBox.StandardButton.No).setText(catalog.i18nc("@action:button", "Keep Position"))
    if not manual:
        manual_only = QCheckBox(catalog.i18nc("@option:check", "Only ask when I hold Shift at startup"), dialog)
        dialog.setCheckBox(manual_only)

    answer = dialog.exec()
    if not manual and manual_only.isChecked():
        preferences.setValue("cura/offer_nahimic_recovery", False)
    if answer != QMessageBox.StandardButton.Yes:
        return

    # Leave space for the title bar and frame on smaller screens.
    available = primary.availableGeometry()
    window = QRect(0, 0, min(MainWindow.DEFAULT_WINDOW_WIDTH, available.width() * 9 // 10),
                   min(MainWindow.DEFAULT_WINDOW_HEIGHT, available.height() * 9 // 10))
    window.moveCenter(available.center())
    preferences.setValue("general/window_left", window.x())
    preferences.setValue("general/window_top", window.y())
    preferences.setValue("general/window_width", window.width())
    preferences.setValue("general/window_height", window.height())
    preferences.setValue("general/window_state", Qt.WindowState.WindowNoState.value)
