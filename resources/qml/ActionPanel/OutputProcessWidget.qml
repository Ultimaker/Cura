// Copyright (c) 2019 Ultimaker B.V.
// Cura is released under the terms of the LGPLv3 or higher.

import QtQuick 2.7
import QtQuick.Controls 2.1
import QtQuick.Layouts 1.3

import UM 1.5 as UM
import Cura 1.0 as Cura


// This element contains all the elements the user needs to visualize the data
// that is gather after the slicing process, such as printing time, material usage, ...
// There are also two buttons: one to previsualize the output layers, and the other to
// select what to do with it (such as print over network, save to file, ...)
Column
{
    id: widget

    spacing: UM.Theme.getSize("thin_margin").height
    property bool preSlicedData: PrintInformation.preSliced
    property bool userTimeAdjusted: PrintInformation.userTimeAdjusted
    property alias hasPreviewButton: previewStageShortcut.visible

    UM.I18nCatalog
    {
        id: catalog
        name: "cura"
    }

    Item
    {
        id: information
        width: parent.width
        height: childrenRect.height
        
        PrintInformationWidget
        {
            id: printInformationPanel
            visible: !preSlicedData
            anchors.right: parent.right
        }

        Column
        {
            id: timeAndCostsInformation
            spacing: UM.Theme.getSize("thin_margin").height

            anchors
            {
                left: parent.left
                right: parent.right
            }

            Cura.IconWithText
            {
                id: estimatedTime
                width: parent.width - printInformationPanel.width
                
                text:
                {
                    if (preSlicedData)
                    {
                        return catalog.i18nc("@label", "No time estimation available")
                    }

                    if (userTimeAdjusted)
                    {
                        return PrintInformation.currentPrintTime.getDisplayString(UM.DurationFormat.Long) + " " + catalog.i18nc("@label", "*User Adjusted")
                    }

                    return PrintInformation.currentPrintTime.getDisplayString(UM.DurationFormat.Long)
                }
                source: UM.Theme.getIcon("Clock")
                font: UM.Theme.getFont("medium_bold")
            }

            Cura.IconWithText
            {
                id: estimatedCosts
                width: parent.width

                property var printMaterialLengths: PrintInformation.materialLengths
                property var printMaterialWeights: PrintInformation.materialWeights
                property var printMaterialCosts: PrintInformation.materialCosts

                text:
                {
                    if (preSlicedData)
                    {
                        return catalog.i18nc("@label", "No cost estimation available")
                    }
                    var totalLengths = 0
                    var totalWeights = 0
                    var totalCosts = 0.0
                    if (printMaterialLengths)
                    {
                        for(var index = 0; index < printMaterialLengths.length; index++)
                        {
                            if(printMaterialLengths[index] > 0)
                            {
                                totalLengths += printMaterialLengths[index]
                                totalWeights += Math.round(printMaterialWeights[index])
                                var cost = printMaterialCosts[index] == undefined ? 0.0 : printMaterialCosts[index]
                                totalCosts += cost
                            }
                        }
                    }
                    if(totalCosts > 0)
                    {
                        var costString = "%1 %2".arg(UM.Preferences.getValue("cura/currency")).arg(totalCosts.toFixed(2))
                        return totalWeights + "g · " + totalLengths.toFixed(2) + "m · " + costString
                    }
                    return totalWeights + "g · " + totalLengths.toFixed(2) + "m"
                }
                source: UM.Theme.getIcon("Spool")
                font: UM.Theme.getFont("default")
            }

            Rectangle
            {
                id: sliceComparison
                width: parent.width
                height: sliceComparisonColumn.implicitHeight + 2 * UM.Theme.getSize("thin_margin").height
                radius: UM.Theme.getSize("default_radius").width
                color: UM.Theme.getColor("detail_background")
                visible: !preSlicedData && hasComparison

                property var comparison: PrintInformation.sliceComparison
                property bool hasComparison: comparison.panelTime !== undefined

                ColumnLayout
                {
                    id: sliceComparisonColumn
                    anchors
                    {
                        left: parent.left
                        right: parent.right
                        verticalCenter: parent.verticalCenter
                        leftMargin: UM.Theme.getSize("default_margin").width
                        rightMargin: UM.Theme.getSize("default_margin").width
                    }
                    spacing: UM.Theme.getSize("narrow_margin").height

                    RowLayout
                    {
                        Layout.fillWidth: true
                        spacing: UM.Theme.getSize("thin_margin").width

                        UM.Label
                        {
                            Layout.fillWidth: true
                            text: catalog.i18nc("@label", "Previous slice").toUpperCase()
                            color: UM.Theme.getColor("primary")
                            font: UM.Theme.getFont("default_bold")
                        }

                        UM.Label
                        {
                            wrapMode: Text.NoWrap
                            text: catalog.i18nc("@label Column with the difference since the previous slice", "Change").toUpperCase()
                            color: UM.Theme.getColor("primary")
                            font: UM.Theme.getFont("default_bold")
                        }
                    }

                    Repeater
                    {
                        model: sliceComparison.hasComparison ? [sliceComparison.comparison.panelTime, sliceComparison.comparison.panelWeight] : []

                        RowLayout
                        {
                            id: comparisonRow
                            Layout.fillWidth: true
                            spacing: UM.Theme.getSize("thin_margin").width

                            property int direction: modelData.direction
                            property color changeColor: direction > 0 ? UM.Theme.getColor("error") : (direction < 0 ? UM.Theme.getColor("success") : UM.Theme.getColor("text_medium"))

                            UM.Label
                            {
                                Layout.fillWidth: true
                                text: modelData.previous
                            }

                            Row
                            {
                                spacing: UM.Theme.getSize("thick_lining").width

                                UM.ColorImage
                                {
                                    width: UM.Theme.getSize("print_setup_icon").width
                                    height: width
                                    anchors.verticalCenter: parent.verticalCenter
                                    visible: comparisonRow.direction !== 0
                                    source: UM.Theme.getIcon("ArrowDown")
                                    rotation: comparisonRow.direction > 0 ? 180 : 0
                                    color: comparisonRow.changeColor
                                }

                                UM.Label
                                {
                                    anchors.verticalCenter: parent.verticalCenter
                                    wrapMode: Text.NoWrap
                                    text: modelData.change
                                    color: comparisonRow.changeColor
                                    font: UM.Theme.getFont("default_bold")
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    Item
    {
        id: buttonRow
        anchors.right: parent.right
        anchors.left: parent.left
        height: UM.Theme.getSize("action_button").height

        Cura.SecondaryButton
        {
            id: previewStageShortcut

            anchors
            {
                left: parent.left
                right: outputDevicesButton.left
                rightMargin: UM.Theme.getSize("default_margin").width
            }

            height: UM.Theme.getSize("action_button").height
            text: catalog.i18nc("@button", "Preview")
            tooltip: text
            fixedWidthMode: true

            toolTipContentAlignment: UM.Enums.ContentAlignment.AlignLeft

            onClicked: UM.Controller.setActiveStage("PreviewStage")
        }

        Cura.OutputDevicesActionButton
        {
            id: outputDevicesButton

            anchors.right: parent.right
            width: previewStageShortcut.visible ? UM.Theme.getSize("action_button").width : parent.width
            height: UM.Theme.getSize("action_button").height
        }
    }
}
