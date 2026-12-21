# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import json
import os
import tempfile
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from PyQt6.QtCore import pyqtProperty, pyqtSignal, pyqtSlot, Qt
from PyQt6.QtNetwork import QNetworkReply

from UM.i18n import i18nCatalog
from UM.Logger import Logger
from UM.Qt.ListModel import ListModel
from UM.TaskManagement.HttpRequestManager import HttpRequestData, HttpRequestManager
from UM.Version import Version as UMVersion

from cura.UI.MorePrintersSource import (
    DEFAULT_MORE_PRINTERS_SOURCE_URL,
    MORE_PRINTERS_SOURCE_PREFERENCE,
    MORE_PRINTERS_URL_ENV_VAR,
    PrinterPackageEntry,
    formatDisplaySourceUrl,
    isNewerVersion,
    loadLocalSource,
    normalizeSourceUrl,
    parseGitHubReleasesJson,
    readPackageArchiveMetadata,
)

if TYPE_CHECKING:
    from PyQt6.QtCore import QObject

catalog = i18nCatalog("cura")

_DISK_WRITE_BUFFER_SIZE = 256 * 1024
_GITHUB_ASSETS_PAGE_SIZE = 100
_GITHUB_EMBEDDED_ASSETS_THRESHOLD = 30
_GITHUB_MAX_ASSET_PAGES = 15

_ROLE_NAMES = (
    "entry_id",
    "package_id",
    "display_name",
    "version",
    "manufacturer",
    "author",
    "description",
    "release_url",
    "is_installed",
    "is_to_be_installed",
    "can_update",
    "is_compatible",
    "is_downloading",
    "download_progress",
    "item_error",
)


def _formatRemoteError(status_code: int, rate_limit_remaining: str) -> str:
    if status_code == 403 and rate_limit_remaining == "0":
        return catalog.i18nc("@info:error", "Too many requests right now. Please try again in a few minutes or use Marketplace.")
    if status_code == 401:
        return catalog.i18nc("@info:error", "This link requires sign-in and cannot be loaded here. Try a public link or use Marketplace.")
    if status_code == 404:
        return catalog.i18nc("@info:error", "We couldn't find any printers at this link. Please check the link or browse Marketplace instead.")
    if status_code > 0:
        return catalog.i18nc("@info:error", "Unable to load printers right now. Please try again later or use Marketplace.")
    return catalog.i18nc("@info:error", "Unable to connect. Check your internet connection and try again, or use Marketplace.")


class MorePrintersModel(ListModel):
    """Qt ListModel for discovering, SDK-filtering, and installing additional printer plugins."""

    sourceUrlChanged = pyqtSignal()
    searchFilterChanged = pyqtSignal()
    isLoadingChanged = pyqtSignal()
    errorMessageChanged = pyqtSignal()
    restartRequiredChanged = pyqtSignal()
    incompatibleCountChanged = pyqtSignal()

    def __init__(self, parent: Optional["QObject"] = None) -> None:
        super().__init__(parent)
        for offset, role_name in enumerate(_ROLE_NAMES, start = 1):
            self.addRoleName(Qt.ItemDataRole.UserRole + offset, role_name)

        from cura.CuraApplication import CuraApplication
        app = CuraApplication.getInstance()
        self._package_manager = app.getPackageManager()
        self._preferences = app.getPreferences()

        env_url = os.environ.get(MORE_PRINTERS_URL_ENV_VAR, "").strip()
        pref_url = str(self._preferences.getValue(MORE_PRINTERS_SOURCE_PREFERENCE) or "").strip()
        self._source_url: str = formatDisplaySourceUrl(env_url or pref_url or DEFAULT_MORE_PRINTERS_SOURCE_URL)
        self._search_filter: str = ""
        self._is_loading: bool = False
        self._error_message: str = ""
        self._incompatible_count: int = 0

        self._all_entries: List[PrinterPackageEntry] = []
        self._list_request: Optional[HttpRequestData] = None
        self._download_requests: Dict[str, HttpRequestData] = {}
        self._download_progress: Dict[str, float] = {}
        self._item_errors: Dict[str, str] = {}
        self._staged_entry_ids: Dict[str, str] = {}

        self._package_manager.installedPackagesChanged.connect(self._onInstalledPackagesChanged)
        if self._source_url:
            self.refresh()

    def __del__(self) -> None:
        try:
            self._package_manager.installedPackagesChanged.disconnect(self._onInstalledPackagesChanged)
        except Exception:
            pass
        self.cleanUpRequests()

    @pyqtProperty(str, constant = True)
    def defaultSourceUrl(self) -> str:
        return DEFAULT_MORE_PRINTERS_SOURCE_URL

    @pyqtProperty(str, notify = sourceUrlChanged)
    def sourceUrl(self) -> str:
        return self._source_url

    @pyqtProperty(str, notify = searchFilterChanged)
    def searchFilter(self) -> str:
        return self._search_filter

    @searchFilter.setter
    def searchFilter(self, value: str) -> None:
        if value != self._search_filter:
            self._search_filter = value
            self.searchFilterChanged.emit()
            self._rebuildVisibleItems()

    @pyqtProperty(bool, notify = isLoadingChanged)
    def isLoading(self) -> bool:
        return self._is_loading

    @pyqtProperty(str, notify = errorMessageChanged)
    def errorMessage(self) -> str:
        return self._error_message

    @pyqtProperty(int, notify = incompatibleCountChanged)
    def incompatibleCount(self) -> int:
        return self._incompatible_count

    @pyqtProperty(bool, notify = restartRequiredChanged)
    def restartRequired(self) -> bool:
        return bool(self._package_manager.hasPackagesToRemoveOrInstall)

    def _setLoading(self, value: bool) -> None:
        if self._is_loading != value:
            self._is_loading = value
            self.isLoadingChanged.emit()

    def _setError(self, value: str) -> None:
        if self._error_message != value:
            self._error_message = value
            self.errorMessageChanged.emit()

    @pyqtSlot()
    def cleanUpRequests(self) -> None:
        http = HttpRequestManager.getInstance()
        if self._list_request is not None:
            http.abortRequest(self._list_request)
            self._list_request = None
        for request in list(self._download_requests.values()):
            http.abortRequest(request)
        self._download_requests.clear()

    @pyqtSlot(str)
    def loadFromUrl(self, url: str) -> None:
        """Persist a new source URL/path (restoring default when empty) and reload printers."""
        cleaned = formatDisplaySourceUrl(url) or DEFAULT_MORE_PRINTERS_SOURCE_URL
        if cleaned != self._source_url:
            self._source_url = cleaned
            self._preferences.setValue(MORE_PRINTERS_SOURCE_PREFERENCE, cleaned)
            self.sourceUrlChanged.emit()
        self.refresh()

    @pyqtSlot()
    def refresh(self) -> None:
        """Reload printers from ``sourceUrl``."""
        if self._list_request is not None:
            HttpRequestManager.getInstance().abortRequest(self._list_request)
            self._list_request = None

        self._setError("")
        self._item_errors.clear()

        kind, target = normalizeSourceUrl(self._source_url)
        if kind == "empty":
            self._finishLoad([], "")
            return
        if kind != "http":
            self._finishLoad(*loadLocalSource(kind, target))
            return

        self._setLoading(True)
        self._list_request = HttpRequestManager.getInstance().get(
            target,
            headers_dict = {"Accept": "application/vnd.github+json"},
            callback = self._onRemoteListFinished,
            error_callback = self._onRemoteListError,
        )

    def _finishLoad(self, entries: List[PrinterPackageEntry], error_message: str) -> None:
        self._all_entries = entries
        self._setError(error_message)
        self._setLoading(False)
        self._rebuildVisibleItems()

    def _onRemoteListFinished(self, reply: "QNetworkReply") -> None:
        self._list_request = None
        try:
            payload = json.loads(HttpRequestManager.readText(reply))
        except (ValueError, UnicodeDecodeError) as exc:
            Logger.warning(f"Failed to parse remote printer releases JSON: {exc}")
            self._finishLoad([], catalog.i18nc("@info:error", "We couldn't read the printer list from this link. Check the address or try Marketplace."))
            return
        except RuntimeError:
            return

        # GitHub's single-release JSON truncates embedded assets on large releases (~150 manufacturer packages).
        if (
            isinstance(payload, dict)
            and isinstance(payload.get("assets_url"), str)
            and payload["assets_url"].startswith(("http://", "https://"))
            and isinstance(payload.get("assets"), list)
            and len(payload["assets"]) >= _GITHUB_EMBEDDED_ASSETS_THRESHOLD
        ):
            self._fetchReleaseAssetsPage(payload, payload["assets_url"], 1, [])
            return

        self._parseAndFinishRemote(payload)

    def _fetchReleaseAssetsPage(
        self,
        release: Dict[str, Any],
        assets_url: str,
        page: int,
        accumulated: List[Dict[str, Any]],
    ) -> None:
        sep = "&" if "?" in assets_url else "?"
        page_url = f"{assets_url}{sep}per_page={_GITHUB_ASSETS_PAGE_SIZE}&page={page}"

        def onPageFinished(reply: "QNetworkReply") -> None:
            self._list_request = None
            try:
                items = json.loads(HttpRequestManager.readText(reply))
            except (ValueError, UnicodeDecodeError) as exc:
                Logger.warning(f"Failed to parse release assets page {page}: {exc}")
                self._parseAndFinishRemote({**release, "assets": accumulated or list(release.get("assets", []))})
                return
            except RuntimeError:
                return

            if not isinstance(items, list):
                self._parseAndFinishRemote({**release, "assets": accumulated or list(release.get("assets", []))})
                return

            accumulated.extend(item for item in items if isinstance(item, dict))
            if len(items) >= _GITHUB_ASSETS_PAGE_SIZE and page < _GITHUB_MAX_ASSET_PAGES:
                self._fetchReleaseAssetsPage(release, assets_url, page + 1, accumulated)
            else:
                self._parseAndFinishRemote({**release, "assets": accumulated})

        def onPageError(reply: "QNetworkReply", error: Optional[QNetworkReply.NetworkError]) -> None:
            self._list_request = None
            if error == QNetworkReply.NetworkError.OperationCanceledError:
                self._setLoading(False)
                return
            fallback = accumulated or list(release.get("assets", []))
            if fallback:
                Logger.warning(f"Asset pagination stopped on page {page}; using {len(fallback)} loaded assets.")
                self._parseAndFinishRemote({**release, "assets": fallback})
            else:
                self._onRemoteListError(reply, error)

        self._list_request = HttpRequestManager.getInstance().get(
            page_url,
            headers_dict = {"Accept": "application/vnd.github+json"},
            callback = onPageFinished,
            error_callback = onPageError,
        )

    def _parseAndFinishRemote(self, payload: Any) -> None:
        try:
            self._finishLoad(parseGitHubReleasesJson(payload), "")
        except ValueError as exc:
            Logger.warning(f"Failed to parse printer releases JSON: {exc}")
            self._finishLoad([], catalog.i18nc("@info:error", "We couldn't read the printer list from this link. Check the address or try Marketplace."))

    def _onRemoteListError(self, reply: "QNetworkReply", error: Optional[QNetworkReply.NetworkError]) -> None:
        self._list_request = None
        if error == QNetworkReply.NetworkError.OperationCanceledError:
            self._setLoading(False)
            return
        status_code = HttpRequestManager.safeHttpStatus(reply)
        remaining = bytes(reply.rawHeader(b"X-RateLimit-Remaining")).decode("utf-8", errors = "ignore") if reply else ""
        Logger.warning(f"Failed to fetch printer releases from '{self._source_url}' (HTTP {status_code}, error={error}).")
        self._finishLoad([], _formatRemoteError(status_code, remaining))

    @pyqtSlot(str)
    def installPackage(self, entry_id: str) -> None:
        """Download (if remote), verify SDK compatibility, and stage a printer archive for next restart."""
        entry = self._findEntry(entry_id)
        if entry is None or entry_id in self._download_requests:
            return

        self._item_errors.pop(entry_id, None)
        if entry.is_local:
            if not os.path.isfile(entry.download_url):
                self._item_errors[entry_id] = catalog.i18nc("@info:error", "Printer file not found on disk.")
            else:
                self._stageArchive(entry, entry.download_url, catalog.i18nc("@info:error", "Could not install printer."))
            self._rebuildVisibleItems()
            self.restartRequiredChanged.emit()
            return

        self._download_progress[entry_id] = 0.0

        def onProgress(received: int, total: int) -> None:
            if total > 0:
                self._download_progress[entry_id] = min(1.0, max(0.0, received / total))
                idx = self.find("entry_id", entry_id)
                if idx >= 0:
                    self.setProperty(idx, "download_progress", self._download_progress[entry_id])

        self._download_requests[entry_id] = HttpRequestManager.getInstance().get(
            entry.download_url,
            headers_dict = {"Accept": "application/octet-stream"},
            callback = lambda reply: self._onPackageDownloadFinished(entry_id, reply),
            error_callback = lambda reply, err: self._onPackageDownloadError(entry_id, reply, err),
            download_progress_callback = onProgress,
        )
        self._rebuildVisibleItems()

    def _stageArchive(self, entry: Optional[PrinterPackageEntry], archive_path: str, invalid_error: str) -> None:
        entry_id = entry.entry_id if entry is not None else archive_path
        archive_meta = readPackageArchiveMetadata(archive_path)
        if archive_meta is not None and archive_meta.sdk_versions:
            if entry is not None:
                entry.sdk_versions = list(archive_meta.sdk_versions)
            if not self._isSdkCompatible(archive_meta.sdk_versions):
                self._item_errors[entry_id] = catalog.i18nc(
                    "@info:error",
                    "Not compatible with this version of Cura (requires SDK %1).",
                ).replace("%1", ", ".join(archive_meta.sdk_versions))
                return

        expected_id = entry.package_id if entry is not None else ""
        previous_staged = self._staged_entry_ids.get(expected_id) if expected_id else None
        if expected_id:
            self._staged_entry_ids[expected_id] = entry_id

        installed_id = self._package_manager.installPackage(archive_path)
        if installed_id is None:
            if expected_id:
                if previous_staged is None:
                    self._staged_entry_ids.pop(expected_id, None)
                else:
                    self._staged_entry_ids[expected_id] = previous_staged
            self._item_errors[entry_id] = invalid_error
        else:
            if expected_id and installed_id != expected_id:
                self._staged_entry_ids.pop(expected_id, None)
            self._staged_entry_ids[installed_id] = entry_id

    def _onPackageDownloadFinished(self, entry_id: str, reply: "QNetworkReply") -> None:
        self._download_requests.pop(entry_id, None)
        self._download_progress.pop(entry_id, None)

        temp_path: Optional[str] = None
        try:
            with tempfile.NamedTemporaryFile(mode = "wb+", suffix = ".curapackage", delete = False) as temp_file:
                temp_path = temp_file.name
                while chunk := reply.read(_DISK_WRITE_BUFFER_SIZE):
                    temp_file.write(chunk)
            self._stageArchive(self._findEntry(entry_id), temp_path, catalog.i18nc("@info:error", "Downloaded file is not a valid printer file."))
        except (OSError, RuntimeError) as exc:
            Logger.error(f"Failed while saving downloaded printer '{entry_id}': {exc}")
            self._item_errors[entry_id] = catalog.i18nc("@info:error", "Failed to save downloaded printer file.")
        finally:
            if temp_path and os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass

        self._rebuildVisibleItems()
        self.restartRequiredChanged.emit()

    def _onPackageDownloadError(self, entry_id: str, reply: Optional["QNetworkReply"], error: Optional[QNetworkReply.NetworkError]) -> None:
        self._download_requests.pop(entry_id, None)
        self._download_progress.pop(entry_id, None)
        if error != QNetworkReply.NetworkError.OperationCanceledError:
            Logger.error(f"Failed to download printer '{entry_id}' (HTTP {HttpRequestManager.safeHttpStatus(reply)}, error={error}).")
            self._item_errors[entry_id] = catalog.i18nc("@info:error", "Download failed.")
        self._rebuildVisibleItems()

    @pyqtSlot(str)
    def uninstallPackage(self, package_id: str) -> None:
        """Cancel a pending install or schedule an installed printer for removal."""
        self._staged_entry_ids.pop(package_id, None)
        self._package_manager.removePackage(package_id)
        self._rebuildVisibleItems()
        self.restartRequiredChanged.emit()

    def _onInstalledPackagesChanged(self) -> None:
        pending = set(self._package_manager.getPackagesToInstall().keys())
        self._staged_entry_ids = {pid: eid for pid, eid in self._staged_entry_ids.items() if pid in pending}
        self._rebuildVisibleItems()
        self.restartRequiredChanged.emit()

    def _findEntry(self, entry_id: str) -> Optional[PrinterPackageEntry]:
        return next((entry for entry in self._all_entries if entry.entry_id == entry_id), None)

    def _isSdkCompatible(self, sdk_versions: List[str]) -> bool:
        parsed: List[UMVersion] = []
        for raw in sdk_versions:
            try:
                parsed.append(UMVersion(raw))
            except Exception:
                continue
        return not parsed or any(self._package_manager.isPackageCompatible(v) for v in parsed)

    def _matchesSearch(self, entry: PrinterPackageEntry, needle: str) -> bool:
        if not needle:
            return True
        haystack = f"{entry.display_name} {entry.package_id} {entry.manufacturer} {entry.author} {entry.description} {entry.filename}".lower()
        return needle in haystack

    def _buildRow(self, entry: PrinterPackageEntry, to_install: Dict[str, Any], to_remove: set) -> Dict[str, Any]:
        staged_entry = self._staged_entry_ids.get(entry.package_id)
        is_to_be_installed = entry.package_id in to_install and (staged_entry is None or staged_entry == entry.entry_id)
        installed_info = self._package_manager.getInstalledPackageInfo(entry.package_id)
        is_installed = installed_info is not None and entry.package_id not in to_remove
        installed_ver = str(installed_info.get("package_version") or "") if installed_info is not None else ""
        can_update = is_installed and not is_to_be_installed and bool(installed_ver) and isNewerVersion(entry.version, installed_ver)

        return {
            "entry_id": entry.entry_id,
            "package_id": entry.package_id,
            "display_name": entry.display_name,
            "version": entry.version,
            "manufacturer": entry.manufacturer,
            "author": entry.author,
            "description": entry.description,
            "release_url": entry.release_url,
            "is_installed": is_installed,
            "is_to_be_installed": is_to_be_installed,
            "can_update": can_update,
            "is_compatible": self._isSdkCompatible(entry.sdk_versions),
            "is_downloading": entry.entry_id in self._download_requests,
            "download_progress": self._download_progress.get(entry.entry_id, 0.0),
            "item_error": self._item_errors.get(entry.entry_id, ""),
        }

    def _rebuildVisibleItems(self) -> None:
        needle = self._search_filter.strip().lower()
        to_install = self._package_manager.getPackagesToInstall()
        to_remove = self._package_manager.getToRemovePackageIDs() if hasattr(self._package_manager, "getToRemovePackageIDs") else set()

        incompatible = 0
        rows: List[Dict[str, Any]] = []
        for entry in self._all_entries:
            if not self._isSdkCompatible(entry.sdk_versions):
                incompatible += 1
                if entry.entry_id not in self._item_errors:
                    continue
            if self._matchesSearch(entry, needle):
                rows.append(self._buildRow(entry, to_install, to_remove))

        if incompatible != self._incompatible_count:
            self._incompatible_count = incompatible
            self.incompatibleCountChanged.emit()

        rows.sort(key = lambda row: row["display_name"].lower())
        self.setItems(rows)


__all__ = ["MorePrintersModel"]
