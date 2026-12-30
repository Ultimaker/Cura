# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import patch

import pytest
from PyQt6.QtWidgets import QMessageBox

from UM.Application import Application
from UM.FileHandler.FileWriter import FileWriter
from UM.FileHandler.WriteFileJob import WriteFileJob
from UM.OutputDevice import OutputDeviceError
from plugins.RemovableDriveOutputDevice.RemovableDriveOutputDevice import RemovableDriveOutputDevice


@pytest.mark.parametrize("mode, extension, content", [
    (FileWriter.OutputMode.TextMode, "gcode", "G28"),
    (FileWriter.OutputMode.BinaryMode, "ufp", b"\x00\xff"),
])
def test_confirmOverwrite(tmp_path, application, mode, extension, content):
    device = RemovableDriveOutputDevice(str(tmp_path), "USB")
    target = tmp_path / ("model." + extension)
    application.getGlobalContainerStack().findContainer().getMetaDataEntry.return_value = "test/print"
    handler = application.getMeshFileHandler()
    handler.getSupportedFileTypesWrite.return_value = [{"mime_type": "test/print", "extension": extension, "mode": mode}]
    writer = handler.getWriterByMimeType()
    writer.write.side_effect = lambda stream, nodes, mode, **kwargs: stream.write(content)

    def runJob(job):
        job.run()
        device._onFinished(job)

    with patch.object(Application, "getInstance", return_value = application), \
            patch.object(WriteFileJob, "start", runJob), patch.object(QMessageBox, "question") as question:
        device.requestWrite([], "model")
        question.assert_not_called()
        expected = content.encode("utf-8") if isinstance(content, str) else content
        assert target.read_bytes() == expected

        target.write_bytes(b"original")
        question.return_value = QMessageBox.StandardButton.No
        with pytest.raises(OutputDeviceError.UserCanceledError):
            device.requestWrite([], "model")
        assert target.read_bytes() == b"original"

        question.return_value = QMessageBox.StandardButton.Yes
        device.requestWrite([], "model")
        assert target.read_bytes() == expected
        assert question.call_count == 2
