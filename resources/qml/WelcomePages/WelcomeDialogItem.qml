// Copyright (c) 2019 Ultimaker B.V.
// Cura is released under the terms of the LGPLv3 or higher.

import QtQuick 2.10
import QtQuick.Controls 2.3
import QtQuick.Window 2.2

import UM 1.3 as UM
import Cura 1.1 as Cura


//
// This is an Item that tries to mimic a dialog for showing the welcome process.
//
Item
{
    property alias model: wizardPanel.model
    property alias progressBarVisible: wizardPanel.progressBarVisible

    id: base

    anchors.fill: parent
    z: 100

    MouseArea
    {
        // Prevent all mouse events from passing through.
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.AllButtons
    }

    Rectangle
    {
        color: UM.Theme.getColor("window_disabled_background")
        opacity: 0.7
        anchors.fill: parent
    }

    WizardPanel
    {
        id: wizardPanel
        UM.I18nCatalog { id: catalog; name: "cura" }

        // The main window can extend beyond the desktop, even when maximized.
        readonly property rect workArea: Window.window.workArea
        readonly property real leftEdge: Math.max(0, workArea.x - Window.window.x)
        readonly property real topEdge: Math.max(0, workArea.y - Window.window.y)
        readonly property real rightEdge: Math.min(parent.width, workArea.x + workArea.width - Window.window.x)
        readonly property real bottomEdge: Math.min(parent.height, workArea.y + workArea.height - Window.window.y)

        x: Math.round((leftEdge + rightEdge - width) / 2)
        y: Math.round((topEdge + bottomEdge - height) / 2)
        readonly property size preferredSize: UM.Theme.getSize("welcome_wizard_window")
        width: Math.min(Math.max(preferredSize.width, implicitWidth), Math.max(0, rightEdge - leftEdge))
        height: Math.min(Math.max(preferredSize.height, implicitHeight), Math.max(0, bottomEdge - topEdge))
    }

    // Close this dialog when there's no more page to show
    Connections
    {
        target: model
        function onAllFinished() { base.destroy() }
    }
}
