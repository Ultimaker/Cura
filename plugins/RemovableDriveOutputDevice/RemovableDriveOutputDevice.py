# Copyright (c) 2018 Ultimaker B.V.
# Cura is released under the terms of the LGPLv3 or higher.

import os
import os.path

from PyQt6.QtWidgets import QMessageBox

from UM.Application import Application
from UM.Logger import Logger
from UM.Message import Message
from UM.FileHandler.WriteFileJob import WriteFileJob
from UM.FileHandler.FileWriter import FileWriter # To check against the write modes (text vs. binary).
from UM.Scene.Iterator.BreadthFirstIterator import BreadthFirstIterator
from UM.OutputDevice.OutputDevice import OutputDevice
from UM.OutputDevice import OutputDeviceError

from UM.i18n import i18nCatalog
catalog = i18nCatalog("cura")

class RemovableDriveOutputDevice(OutputDevice):
    def __init__(self, device_id, device_name):
        super().__init__(device_id)

        self.setName(device_name)
        self.setShortDescription(catalog.i18nc("@action:button Preceded by 'Ready to'.", "Save to Removable Drive"))
        self.setDescription(catalog.i18nc("@item:inlistbox", "Save to Removable Drive {0}").format(device_name))
        self.setIconName("save_sd")
        self.setPriority(1)

        self._writing = False
        self._stream = None

    def requestWrite(self, nodes, file_name = None, filter_by_machine = False, file_handler = None, **kwargs):
        """Request the specified nodes to be written to the removable drive.

        :param nodes: A collection of scene nodes that should be written to the
            removable drive.
        :param file_name: :type{string} A suggestion for the file name to write to.
            If none is provided, a file name will be made from the names of the
        meshes.
        :param limit_mimetypes: Should we limit the available MIME types to the
        MIME types available to the currently active machine?

        """

        filter_by_machine = True # This plugin is intended to be used by machine (regardless of what it was told to do)
        if self._writing:
            raise OutputDeviceError.DeviceBusyError()

        # Formats supported by this application (File types that we can actually write)
        if file_handler:
            file_formats = file_handler.getSupportedFileTypesWrite()
        else:
            file_formats = Application.getInstance().getMeshFileHandler().getSupportedFileTypesWrite()

        if filter_by_machine:
            container = Application.getInstance().getGlobalContainerStack().findContainer({"file_formats": "*"})

            # Create a list from supported file formats string
            machine_file_formats = [file_type.strip() for file_type in container.getMetaDataEntry("file_formats").split(";")]

            # Take the intersection between file_formats and machine_file_formats.
            format_by_mimetype = {format["mime_type"]: format for format in file_formats}
            file_formats = [format_by_mimetype[mimetype] for mimetype in machine_file_formats if mimetype in format_by_mimetype]  # Keep them ordered according to the preference in machine_file_formats.

        if len(file_formats) == 0:
            Logger.log("e", "There are no file formats available to write with!")
            raise OutputDeviceError.WriteRequestFailedError(catalog.i18nc("@info:status", "There are no file formats available to write with!"))
        preferred_format = file_formats[0]

        # Just take the first file format available.
        if file_handler is not None:
            writer = file_handler.getWriterByMimeType(preferred_format["mime_type"])
        else:
            writer = Application.getInstance().getMeshFileHandler().getWriterByMimeType(preferred_format["mime_type"])

        extension = preferred_format["extension"]

        if file_name is None:
            file_name = self._automaticFileName(nodes)

        if extension:  # Not empty string.
            extension = "." + extension
        file_name = os.path.join(self.getId(), file_name + extension)
        self._performWrite(file_name, preferred_format, writer, nodes)

    def _performWrite(self, file_name, preferred_format, writer, nodes):
        """Writes the specified nodes to the removable drive. This is split from
        requestWrite to allow interception in other plugins. See Ultimaker/Cura#10917.

        :param file_name: File path to write to.
        :param preferred_format: Preferred file format to write to.
        :param writer: Writer for writing to the file.
        :param nodes: A collection of scene nodes that should be written to the
        file.
        """

        try:
            Logger.log("d", "Writing to %s", file_name)
            text_mode = preferred_format["mode"] == FileWriter.OutputMode.TextMode
            mode = "t" if text_mode else "b"
            encoding = "utf-8" if text_mode else None
            buffering = 1 if text_mode else -1
            try:
                # Create exclusively so a file cannot appear between a check and opening it.
                self._stream = open(file_name, "x" + mode, buffering = buffering, encoding = encoding)
            except FileExistsError:
                if not os.path.isfile(file_name):
                    raise
                result = QMessageBox.question(None, catalog.i18nc("@title:window", "File Already Exists"),
                                              catalog.i18nc("@label Don't translate the XML tag <filename>!", "The file <filename>{0}</filename> already exists. Are you sure you want to overwrite it?").format(file_name),
                                              QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
                if result != QMessageBox.StandardButton.Yes:
                    raise OutputDeviceError.UserCanceledError()
                self._stream = open(file_name, "w" + mode, buffering = buffering, encoding = encoding)

            writer_args = {"mime_type": preferred_format["mime_type"]}
            job = WriteFileJob(writer, self._stream, nodes, preferred_format["mode"], writer_args)
            job.setFileName(file_name)
            job.progress.connect(self._onProgress)
            job.finished.connect(self._onFinished)

            message = Message(catalog.i18nc("@info:progress Don't translate the XML tags <filename>!",
                                            "Saving to Removable Drive <filename>{0}</filename>").format(self.getName()),
                              0, False, -1, catalog.i18nc("@info:title", "Saving"))
            message.show()

            self.writeStarted.emit(self)

            job.setMessage(message)
            self._writing = True
            job.start()
        except PermissionError as e:
            Logger.log("e", "Permission denied when trying to write to %s: %s", file_name, str(e))
            raise OutputDeviceError.PermissionDeniedError(catalog.i18nc("@info:status Don't translate the XML tags <filename> or <message>!", "Could not save to <filename>{0}</filename>: <message>{1}</message>").format(file_name, str(e))) from e
        except OSError as e:
            Logger.log("e", "Operating system would not let us write to %s: %s", file_name, str(e))
            raise OutputDeviceError.WriteRequestFailedError(catalog.i18nc("@info:status Don't translate the XML tags <filename> or <message>!", "Could not save to <filename>{0}</filename>: <message>{1}</message>").format(file_name, str(e))) from e

    def _automaticFileName(self, nodes):
        """Generate a file name automatically for the specified nodes to be saved in.

        The name generated will be the name of one of the nodes. Which node that
        is can not be guaranteed.

        :param nodes: A collection of nodes for which to generate a file name.
        """
        for root in nodes:
            for child in BreadthFirstIterator(root):
                if child.getMeshData():
                    name = child.getName()
                    if name:
                        return name
        raise OutputDeviceError.WriteRequestFailedError(catalog.i18nc("@info:status Don't translate the tag {device}!", "Could not find a file name when trying to write to {device}.").format(device = self.getName()))

    def _onProgress(self, job, progress):
        self.writeProgress.emit(self, progress)

    def _onFinished(self, job):
        if self._stream:
            error = job.getError()
            try:
                # Explicitly closing the stream flushes the write-buffer
                self._stream.close()
            except Exception as e:
                if not error:
                    # Only log new error if there was no previous one
                    error = e

            self._stream = None
            self._writing = False
            self.writeFinished.emit(self)

            if not error:
                message = Message(
                    catalog.i18nc("@info:status", "Saved to Removable Drive {0} as {1}").format(self.getName(),
                                                                                                os.path.basename(
                                                                                                    job.getFileName())),
                    title=catalog.i18nc("@info:title", "File Saved"),
                    message_type=Message.MessageType.POSITIVE)
                message.addAction("eject", catalog.i18nc("@action:button", "Eject"), "eject",
                                  catalog.i18nc("@action", "Eject removable device {0}").format(self.getName()))
                message.actionTriggered.connect(self._onActionTriggered)
                message.show()
                self.writeSuccess.emit(self)
            else:
                try:
                    os.remove(job.getFileName())
                except Exception as e:
                    Logger.logException("e", "Exception when trying to remove incomplete exported file %s",
                                        str(job.getFileName()))
                message = Message(catalog.i18nc("@info:status",
                                                "Could not save to removable drive {0}: {1}").format(self.getName(),
                                                                                                     str(job.getError())),
                                  title=catalog.i18nc("@info:title", "Error"),
                                  message_type=Message.MessageType.ERROR)
                message.show()
                self.writeError.emit(self)

    def _onActionTriggered(self, message, action):
        if action == "eject":
            if Application.getInstance().getOutputDeviceManager().getOutputDevicePlugin("RemovableDriveOutputDevice").ejectDevice(self):
                message.hide()
                eject_message = Message(catalog.i18nc("@info:status",
                                                      "Ejected {0}. You can now safely remove the drive.").format(self.getName()),
                                        title = catalog.i18nc("@info:title", "Safely Remove Hardware"))
            else:
                eject_message = Message(catalog.i18nc("@info:status",
                                                      "Failed to eject {0}. Another program may be using the drive.").format(self.getName()),
                                        title = catalog.i18nc("@info:title", "Warning"),
                                        message_type = Message.MessageType.ERROR)
            eject_message.show()
