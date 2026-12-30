from unittest.mock import patch

from PyQt6.QtGui import QOpenGLContext

from UM.Application import Application
from UM.Event import Event, ViewEvent
from UM.Platform import Platform
from UM.Resources import Resources
from UM.View.Renderer import Renderer
from plugins.XRayView.XRayView import XRayView


def test_cancelDeferredXRayActivation(application):
    with patch.object(Application, "getInstance", return_value = application), \
            patch.object(Resources, "getPath", return_value = ""), \
            patch.object(Platform, "isOSX", return_value = True), \
            patch.object(QOpenGLContext, "currentContext", return_value = None):
        view = XRayView()
        view.setRenderer(Renderer())
        view.event(ViewEvent(Event.ViewActivateEvent))
        application.callLater.assert_called_once()
        retry, *args = application.callLater.call_args.args

        view.event(ViewEvent(Event.ViewDeactivateEvent))
        application.callLater.reset_mock()
        retry(*args)
        application.callLater.assert_not_called()
