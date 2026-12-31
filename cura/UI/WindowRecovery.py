# Cura is released under the terms of the LGPLv3 or higher.

from PyQt6.QtCore import QRect, Qt
from PyQt6.QtWidgets import QMessageBox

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


def confirmWindowReset(app: QtApplication) -> bool:
    """Offer to reset the window if the user holds Shift.

    Ask this before loading the QML. Loading it starts a timer that shows the main window, even while a dialog is open.
    """
    if app.splash:
        app.splash.hideRecoveryHint()  # Holding Shift has no effect after this.
    if not app.queryKeyboardModifiers() & Qt.KeyboardModifier.ShiftModifier:
        return False

    dialog = QMessageBox(app.splash)
    dialog.setWindowTitle(catalog.i18nc("@title:window", "Window Recovery"))
    dialog.setText(catalog.i18nc("@info", "Open Cura on the primary monitor?"))
    dialog.setInformativeText(catalog.i18nc("@info", "This resets the window size and position. Your printers and profiles will stay the same."))
    dialog.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    dialog.button(QMessageBox.StandardButton.Yes).setText(catalog.i18nc("@action:button", "Reset Window"))
    dialog.button(QMessageBox.StandardButton.No).setText(catalog.i18nc("@action:button", "Keep Position"))
    return dialog.exec() == QMessageBox.StandardButton.Yes


def prepareWindowForStartup(app: QtApplication, reset: bool) -> None:
    """Adjust the restored window before Qt shows it and initializes the scene graph."""
    window = app.getMainWindow()
    primary = app.primaryScreen()
    if window is None or primary is None:
        return

    available = primary.availableGeometry()
    if reset:
        # Leave space for the title bar and frame on smaller screens.
        bounds = QRect(0, 0, min(MainWindow.DEFAULT_WINDOW_WIDTH, available.width() * 9 // 10),
                       min(MainWindow.DEFAULT_WINDOW_HEIGHT, available.height() * 9 // 10))
        bounds.moveCenter(available.center())
        window.setWindowState(Qt.WindowState.WindowNoState)
        window.setGeometry(bounds)
        return

    saved = window.geometry()
    target = app.screenAt(saved.center())
    if target is None or target == primary or not _isNahimicRunning():
        return

    # With Nahimic, creating the OpenGL surface on a secondary monitor can hang
    # before the first frame. Moving an already rendering window there works.
    maximized = window.windowState() == Qt.WindowState.WindowMaximized
    initial = QRect(saved)
    initial.setSize(saved.size().boundedTo(available.size()))
    initial.moveCenter(available.center())
    window.setGeometry(initial)

    def restorePosition() -> None:
        if app.screenAt(saved.center()) != target:
            return
        if maximized:
            window.showNormal()
        window.setGeometry(saved)
        if maximized:
            window.showMaximized()

    # Move on the GUI thread after presentation, outside the render callback.
    connection = Qt.ConnectionType(Qt.ConnectionType.QueuedConnection.value | Qt.ConnectionType.SingleShotConnection.value)
    window.frameSwapped.connect(restorePosition, type = connection)
