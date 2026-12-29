# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import patch, sentinel

import pytest
from PyQt6.QtCore import QUrl

from cura.CuraApplication import CuraApplication


def test_droppedFilesKeepLocalUrlsInOrder(application, tmp_path):
    files = [QUrl.fromLocalFile(str(tmp_path / name)) for name in ("part.stl", "project.3mf", "plugin.curapackage")]
    urls = [files[0], QUrl("thumbnail"), *files[1:]]
    assert CuraApplication.getDroppedFileUrls(application, urls, "file:///other.stl") == files


@pytest.mark.parametrize("encoded", [True, False])
def test_recoverDroppedModelFromText(application, tmp_path, encoded):
    model = tmp_path / "test part.stl"
    model.touch()
    url = QUrl.fromLocalFile(str(model))
    text = url.toString(QUrl.ComponentFormattingOption.FullyEncoded) if encoded else str(model)
    get_reader = application.getMeshFileHandler.return_value.getReaderForFile
    get_reader.return_value = sentinel.reader
    assert CuraApplication.getDroppedFileUrls(application, [QUrl("\ufffdPNG"), QUrl("%1A")], text) == [url]
    get_reader.assert_called_once_with(url.toLocalFile())


@pytest.mark.parametrize("name, reader", [
    ("", sentinel.reader),
    ("plugin.curapackage", sentinel.reader),
    ("part.stl?other.stl", sentinel.reader),
    ("part.stl#other.stl", sentinel.reader),
    pytest.param("part.stl", None, id="no-mesh-reader"),
])
def test_invalidDropReportsOneError(application, tmp_path, name, reader):
    (tmp_path / "part.stl").touch()
    (tmp_path / "plugin.curapackage").touch()
    application.getMeshFileHandler.return_value.getReaderForFile.return_value = reader
    text = tmp_path.as_uri() + "/" + name if name else ""
    urls = [QUrl("\ufffdPNG"), QUrl("%1A"), QUrl(), QUrl("file:///bad%00.stl")]
    with patch("cura.CuraApplication.Message") as message:
        assert CuraApplication.getDroppedFileUrls(application, urls, text) == []
        message.return_value.show.assert_called_once()
