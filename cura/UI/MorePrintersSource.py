# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

"""Pure source URL classification, local .curapackage inspection, and GitHub Releases parsing."""

from dataclasses import dataclass, field
import json
import os
import re
import urllib.parse
import urllib.request
import zipfile
from typing import Any, Dict, Iterable, List, Optional, Tuple

from UM.i18n import i18nCatalog
from UM.Logger import Logger
from UM.SemanticVersion import SemanticVersion
from UM.Version import Version as UMVersion

catalog = i18nCatalog("cura")

MORE_PRINTERS_SOURCE_PREFERENCE = "cura/more_printers_source_url"
MORE_PRINTERS_URL_ENV_VAR = "CURA_MORE_PRINTERS_URL"
DEFAULT_MORE_PRINTERS_SOURCE_URL = "https://github.com/Ultimaker/Cura/releases/tag/printers"

_GITHUB_WEB_RE = re.compile(
    r"^https?://(?:www\.)?github\.com/"
    r"(?P<owner>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+?)(?:\.git)?"
    r"(?:/releases(?:/(?P<latest>latest)|/tag/(?P<tag>[^/?#]+))?)?/?$"
)
_PACKAGE_FILENAME_RE = re.compile(
    r"^(?P<package_id>.+?)[-_]v?(?P<version>\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?)"
    r"(?:[_-](?P<variant>[A-Za-z0-9_.-]+))?\.curapackage$",
    re.IGNORECASE,
)
_SDK_IN_FILENAME_RE = re.compile(r"[-_]sdk[-_]?v?(?P<sdk>\d+\.\d+(?:\.\d+)?)(?=$|[-_.])", re.IGNORECASE)
_SDK_IN_TEXT_RE = re.compile(r"(?:^|[^A-Za-z0-9])sdk(?:[_\s-]*version)?[:\s_-]*v?(?P<sdk>\d+\.\d+(?:\.\d+)?)", re.IGNORECASE)


@dataclass
class PrinterPackageEntry:
    entry_id: str
    package_id: str
    display_name: str
    version: str
    manufacturer: str
    author: str
    description: str
    download_url: str
    release_url: str = ""
    filename: str = ""
    sdk_versions: List[str] = field(default_factory = list)
    is_local: bool = False


def _fileUrlToPath(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    path = urllib.parse.unquote(parsed.path)
    if parsed.netloc and parsed.netloc.lower() != "localhost":
        return urllib.request.url2pathname(f"//{parsed.netloc}{path}")
    return urllib.request.url2pathname(path)


def _dedupe(values: Iterable[Any]) -> List[str]:
    return list(dict.fromkeys(str(v).strip() for v in values if v is not None and str(v).strip()))


def formatDisplaySourceUrl(raw_url: str) -> str:
    """Format a source URL for display, turning file:// URLs into native local paths."""
    cleaned = raw_url.strip().strip('"').strip("'")
    if cleaned.lower().startswith("file://"):
        return os.path.abspath(_fileUrlToPath(cleaned))
    return cleaned


def normalizeSourceUrl(raw_url: str) -> Tuple[str, str]:
    """Classify a source URL/path into ``(kind, target)``."""
    cleaned = raw_url.strip().strip('"').strip("'")
    if not cleaned:
        return "empty", ""

    lower = cleaned.lower()
    if lower.startswith(("http://", "https://")):
        match = _GITHUB_WEB_RE.match(cleaned)
        if not match:
            return "http", cleaned
        base = f"https://api.github.com/repos/{match.group('owner')}/{match.group('repo')}/releases"
        if match.group("latest"):
            return "http", f"{base}/latest"
        if match.group("tag"):
            return "http", f"{base}/tags/{urllib.parse.quote(match.group('tag'), safe = '')}"
        return "http", base

    local_path = os.path.abspath(_fileUrlToPath(cleaned) if lower.startswith("file://") else os.path.expanduser(cleaned))
    if os.path.isdir(local_path):
        return "local_dir", local_path
    if os.path.isfile(local_path):
        return ("local_package" if local_path.lower().endswith(".curapackage") else "local_file"), local_path
    return "local_missing", local_path


def isNewerVersion(candidate: str, current: str) -> bool:
    """Return True if ``candidate`` is strictly newer than ``current`` (SemVer first, UM.Version fallback)."""
    cand_sem, curr_sem = SemanticVersion.tryParse(candidate), SemanticVersion.tryParse(current)
    if cand_sem is not None and curr_sem is not None:
        return cand_sem > curr_sem
    try:
        return UMVersion(candidate) > UMVersion(current)
    except Exception:
        return candidate > current


def _humanizePackageId(package_id: str) -> str:
    spaced = re.sub(r"[_-]+", " ", package_id)
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", spaced)
    return spaced.strip() or package_id


def _extractSdkVersionsFromText(text: str) -> List[str]:
    return _dedupe(m.group("sdk") for m in _SDK_IN_TEXT_RE.finditer(text)) if text else []


def _parsePackageFilename(filename: str, fallback_version: str = "") -> Tuple[str, str, str, str]:
    """Return ``(package_id, version, variant, filename_sdk)`` from a ``.curapackage`` filename."""
    base = os.path.basename(filename)
    has_ext = base.lower().endswith(".curapackage")
    stem = base[:-len(".curapackage")] if has_ext else base

    filename_sdk = ""
    sdk_match = _SDK_IN_FILENAME_RE.search(stem)
    if sdk_match:
        filename_sdk = sdk_match.group("sdk")
        stem = stem[:sdk_match.start()] + stem[sdk_match.end():]

    match = _PACKAGE_FILENAME_RE.match(stem + (".curapackage" if has_ext else ""))
    if match:
        return match.group("package_id"), match.group("version"), match.group("variant") or "", filename_sdk
    return stem, fallback_version, "", filename_sdk


def readPackageArchiveMetadata(package_path: str) -> Optional[PrinterPackageEntry]:
    """Inspect a local ``.curapackage`` zip and return a populated :class:`PrinterPackageEntry`."""
    if not os.path.isfile(package_path):
        return None

    package_json: Dict[str, Any] = {}
    plugin_json: Dict[str, Any] = {}
    manufacturers: List[str] = []

    try:
        with zipfile.ZipFile(package_path, "r") as archive:
            for member in archive.infolist():
                norm = member.filename.replace("\\", "/")
                if not package_json and (norm == "package.json" or norm.endswith("/package.json")):
                    package_json = _readJsonMember(archive, member)
                elif not plugin_json and norm.endswith("/plugin.json"):
                    plugin_json = _readJsonMember(archive, member)
                elif "/definitions/" in norm and norm.endswith(".def.json"):
                    mfr = _readJsonMember(archive, member).get("metadata", {}).get("manufacturer")
                    if isinstance(mfr, str) and mfr:
                        manufacturers.append(mfr)
    except (zipfile.BadZipFile, OSError) as exc:
        Logger.warning(f"Skipping unreadable curapackage '{package_path}': {exc}")
        return None

    abs_path = os.path.abspath(package_path)
    filename = os.path.basename(abs_path)
    parsed_id, parsed_ver, _, filename_sdk = _parsePackageFilename(filename)

    package_id = str(package_json.get("package_id") or parsed_id)
    display_name = str(package_json.get("display_name") or plugin_json.get("name") or _humanizePackageId(package_id))
    version = str(package_json.get("package_version") or plugin_json.get("version") or parsed_ver or "0.0.0")
    description = str(package_json.get("description") or plugin_json.get("description") or "").strip()

    author_raw = package_json.get("author", "")
    author = str(author_raw.get("display_name") or author_raw.get("author_id") or "") if isinstance(author_raw, dict) else str(author_raw or "")
    author = author or str(plugin_json.get("author") or "")
    manufacturer = ", ".join(_dedupe(manufacturers)) if manufacturers else author

    raw_sdks: List[Any] = [package_json.get("sdk_version_semver") or package_json.get("sdk_version")]
    if isinstance(plugin_json.get("supported_sdk_versions"), list):
        raw_sdks.extend(plugin_json["supported_sdk_versions"])
    sdk_versions = _dedupe(raw_sdks) or _dedupe([plugin_json.get("api"), filename_sdk])

    return PrinterPackageEntry(
        entry_id = abs_path,
        package_id = package_id,
        display_name = display_name,
        version = version,
        manufacturer = manufacturer,
        author = author,
        description = description,
        download_url = abs_path,
        release_url = str(package_json.get("website") or ""),
        filename = filename,
        sdk_versions = sdk_versions,
        is_local = True,
    )


def _readJsonMember(archive: zipfile.ZipFile, member: zipfile.ZipInfo) -> Dict[str, Any]:
    try:
        data = json.loads(archive.read(member).decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except (ValueError, UnicodeDecodeError):
        return {}


def loadPackagesFromLocalDirectory(dir_path: str) -> List[PrinterPackageEntry]:
    """Scan a local directory for ``.curapackage`` files and disambiguate duplicate local variants."""
    try:
        names = sorted(os.listdir(dir_path), key = str.lower)
    except OSError as exc:
        Logger.warning(f"Failed to list local printers directory '{dir_path}': {exc}")
        return []

    entries = [
        entry
        for name in names
        if name.lower().endswith(".curapackage")
        if (entry := readPackageArchiveMetadata(os.path.join(dir_path, name))) is not None
    ]

    counts: Dict[Tuple[str, str], int] = {}
    for entry in entries:
        key = (entry.package_id, entry.version)
        counts[key] = counts.get(key, 0) + 1
    for entry in entries:
        if counts[(entry.package_id, entry.version)] > 1:
            entry.display_name = f"{entry.display_name} ({entry.filename})"
    return entries


def loadLocalSource(kind: str, target: str) -> Tuple[List[PrinterPackageEntry], str]:
    """Load entries from a classified local source, returning ``(entries, error_message)``."""
    if kind == "local_missing":
        return [], catalog.i18nc("@info:error", "We couldn't find that file or folder. Check the path and try again.")
    if kind == "local_dir":
        entries = loadPackagesFromLocalDirectory(target)
        return entries, "" if entries else catalog.i18nc("@info:error", "No printers were found in this folder.")
    if kind == "local_package":
        entry = readPackageArchiveMetadata(target)
        return ([entry], "") if entry is not None else ([], catalog.i18nc("@info:error", "This file could not be read as a printer file."))
    if kind == "local_file":
        try:
            with open(target, "r", encoding = "utf-8") as stream:
                return parseGitHubReleasesJson(json.load(stream), base_dir = os.path.dirname(target)), ""
        except (OSError, ValueError) as exc:
            Logger.warning(f"Failed to load local releases JSON '{target}': {exc}")
            return [], catalog.i18nc("@info:error", "We couldn't read the printer list from this file.")
    return [], ""


def _resolveAssetDownloadUrl(raw_url: str, base_dir: Optional[str]) -> Tuple[str, bool]:
    cleaned = raw_url.strip()
    lower = cleaned.lower()
    if lower.startswith(("http://", "https://")):
        return cleaned, False
    if lower.startswith("file://"):
        return os.path.abspath(_fileUrlToPath(cleaned)), True
    if base_dir and not os.path.isabs(cleaned):
        return os.path.abspath(os.path.join(base_dir, cleaned)), True
    return os.path.abspath(os.path.expanduser(cleaned)), True


def _extractReleaseList(payload: Any) -> List[Dict[str, Any]]:
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict) and not r.get("draft", False)]
    if isinstance(payload, dict):
        if isinstance(payload.get("releases"), list):
            return [r for r in payload["releases"] if isinstance(r, dict) and not r.get("draft", False)]
        if "assets" in payload or "tag_name" in payload:
            return [] if payload.get("draft", False) else [payload]
    raise ValueError("Expected a GitHub Releases JSON array or release object.")


def _enrichFromLocalArchive(entry: PrinterPackageEntry, asset: Dict[str, Any], explicit_display: str, variant: str) -> None:
    archive_meta = readPackageArchiveMetadata(entry.download_url)
    if archive_meta is None:
        return
    entry.package_id = str(asset.get("package_id") or archive_meta.package_id)
    if explicit_display:
        entry.display_name = explicit_display
    elif variant:
        entry.display_name = f"{archive_meta.display_name} ({variant})"
    else:
        entry.display_name = archive_meta.display_name
    entry.version = str(asset.get("version") or archive_meta.version)
    entry.manufacturer = str(asset.get("manufacturer") or archive_meta.manufacturer)
    entry.author = str(asset.get("author") or archive_meta.author)
    entry.description = str(asset.get("description") or archive_meta.description or entry.description)
    entry.sdk_versions = _dedupe(([asset.get("sdk_version")] if asset.get("sdk_version") else []) + archive_meta.sdk_versions)


def parseGitHubReleasesJson(payload: Any, base_dir: Optional[str] = None) -> List[PrinterPackageEntry]:
    """Parse a GitHub Releases API JSON payload into deduplicated :class:`PrinterPackageEntry` items."""
    deduped: Dict[Tuple[str, str], PrinterPackageEntry] = {}

    for release in _extractReleaseList(payload):
        tag_name = str(release.get("tag_name") or "").strip()
        fallback_ver = tag_name[1:] if tag_name.startswith(("v", "V")) else tag_name
        release_name = str(release.get("name") or "").strip()
        release_body = str(release.get("body") or "").strip()
        release_url = str(release.get("html_url") or "").strip()
        author_obj = release.get("author")
        release_author = str(author_obj.get("login") or "") if isinstance(author_obj, dict) else str(author_obj or "")
        release_sdks = _extractSdkVersionsFromText(release_body)

        raw_assets = release.get("assets", [])
        if not isinstance(raw_assets, list):
            continue
        pkg_assets = [
            a for a in raw_assets
            if isinstance(a, dict)
            and (str(a.get("name") or "").lower().endswith(".curapackage") or str(a.get("browser_download_url") or "").lower().endswith(".curapackage"))
        ]
        single_asset = len(pkg_assets) == 1

        for asset in pkg_assets:
            download_raw = str(asset.get("browser_download_url") or "").strip()
            if not download_raw:
                continue
            asset_name = str(asset.get("name") or os.path.basename(urllib.parse.urlparse(download_raw).path))
            parsed_id, parsed_ver, variant, filename_sdk = _parsePackageFilename(asset_name, fallback_ver)

            package_id = str(asset.get("package_id") or parsed_id)
            version = str(asset.get("version") or parsed_ver or fallback_ver or "0.0.0")
            explicit_display = str(asset.get("display_name") or asset.get("label") or "").strip()
            if explicit_display:
                display_name = explicit_display
            elif single_asset and release_name and release_name.lower() != tag_name.lower():
                display_name = release_name
            else:
                display_name = f"{_humanizePackageId(package_id)} ({variant})" if variant else _humanizePackageId(package_id)

            resolved_url, is_local = _resolveAssetDownloadUrl(download_raw, base_dir)
            author = str(asset.get("author") or release_author)
            description = next((line.strip() for line in str(asset.get("description") or release_body).splitlines() if line.strip()), "")

            raw_sdks: List[Any] = list(asset["supported_sdk_versions"]) if isinstance(asset.get("supported_sdk_versions"), list) else []
            raw_sdks.extend([asset.get("sdk_version"), filename_sdk])
            sdk_versions = _dedupe(raw_sdks) or _extractSdkVersionsFromText(explicit_display) or list(release_sdks)

            entry = PrinterPackageEntry(
                entry_id = resolved_url,
                package_id = package_id,
                display_name = display_name,
                version = version,
                manufacturer = str(asset.get("manufacturer") or author),
                author = author,
                description = description,
                download_url = resolved_url,
                release_url = release_url,
                filename = asset_name,
                sdk_versions = sdk_versions,
                is_local = is_local,
            )
            if is_local and os.path.isfile(resolved_url):
                _enrichFromLocalArchive(entry, asset, explicit_display, variant)

            key = (entry.package_id, variant)
            if key not in deduped or isNewerVersion(entry.version, deduped[key].version):
                deduped[key] = entry

    return list(deduped.values())
