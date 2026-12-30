from functools import partial
from unittest.mock import patch

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QOpenGLContext
from PyQt6.QtWidgets import QApplication

from UM.Application import Application
from UM.Event import Event, ViewEvent
from UM.Platform import Platform
from UM.Preferences import Preferences
from UM.Resources import Resources
from UM.View.GL.OpenGLContext import OpenGLContext
from plugins.SimulationView.SimulationView import SimulationView


def test_cancelDeferredLayerViewActivation(application):
    preferences = Preferences()
    application.getPreferences.return_value = preferences
    application.getController().getScene().getRoot().callDecoration.return_value = None
    pending = []
    application.callLater = partial(Application.callLater, application)
    application.functionEvent.side_effect = pending.append

    with patch.object(Application, "getInstance", return_value = application), \
            patch.object(Resources, "getPath", return_value = ""), \
            patch.object(QApplication, "keyboardModifiers", return_value = Qt.KeyboardModifier.NoModifier), \
            patch.object(OpenGLContext, "isLegacyOpenGL", return_value = False), \
            patch.object(Platform, "isOSX", return_value = True), \
            patch.object(QOpenGLContext, "currentContext", return_value = None) as context:
        view = SimulationView()
        listeners = preferences.preferenceChanged.numListeners()
        view.event(ViewEvent(Event.ViewActivateEvent))
        pending.pop().call()  # Still waiting for OpenGL.
        view.event(ViewEvent(Event.ViewDeactivateEvent))

        context.return_value = object()
        with patch.object(view, "getSimulationPass", return_value = None) as get_pass:
            pending.pop().call()
            get_pass.assert_not_called()
        assert preferences.preferenceChanged.numListeners() == listeners
