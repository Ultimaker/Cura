// Copyright (c) 2019 Ultimaker B.V.
// Cura is released under the terms of the LGPLv3 or higher.

import QtQuick 2.7
import QtQuick.Controls 2.1

import UM 1.5 as UM
import Cura 1.0 as Cura

Column
{
    id: base
    spacing: UM.Theme.getSize("default_margin").width

    UM.I18nCatalog
    {
        id: catalog
        name: "cura"
    }

    Column
    {
        id: timeSpecification
        width: parent.width
        topPadding: UM.Theme.getSize("default_margin").height
        leftPadding: UM.Theme.getSize("default_margin").width
        rightPadding: UM.Theme.getSize("default_margin").width

        UM.Label
        {
            text: catalog.i18nc("@label", "Time estimation").toUpperCase()
            color: UM.Theme.getColor("primary")
            font: UM.Theme.getFont("default_bold")
        }

        UM.Label
        {
            id: byLineType

            property var printDuration: PrintInformation.currentPrintTime
            property var columnWidthMultipliers: [ 0.45, 0.3, 0.25 ]
            property var columnHorizontalAligns: [ Text.AlignLeft, Text.AlignHCenter, Text.AlignRight ]

            function getMaterialTable()
            {
                var result = []

                // All the time information for the different features is achieved
                var printTime = PrintInformation.getFeaturePrintTimes()
                var totalSeconds = parseInt(printDuration.getDisplayString(UM.DurationFormat.Seconds))

                // A message is created and displayed when the user hover the time label
                for(var feature in printTime)
                {
                    if(!printTime[feature].isTotalDurationZero)
                    {
                        var row = []
                        row.push(feature + ": ")
                        row.push("%1".arg(printTime[feature].getDisplayString(UM.DurationFormat.ISO8601).slice(0,-3)))
                        row.push("%1%".arg(Math.round(100 * parseInt(printTime[feature].getDisplayString(UM.DurationFormat.Seconds)) / totalSeconds)))
                        result.push(row)
                    }
                }

                return result
            }

            Column
            {
                Repeater
                {
                    model: byLineType.getMaterialTable()
                    Row
                    {
                        Repeater
                        {
                            model: modelData
                            UM.Label
                            {
                                width: Math.round(byLineType.width * byLineType.columnWidthMultipliers[index])
                                height: contentHeight
                                horizontalAlignment: byLineType.columnHorizontalAligns[index]
                                wrapMode: Text.WrapAnywhere
                                text: modelData
                            }
                        }
                    }
                }
            }

            width: parent.width - 2 * UM.Theme.getSize("default_margin").width
            height: childrenRect.height
            textFormat: Text.RichText
        }
    }

    Column
    {
        id: materialSpecification
        width: parent.width
        bottomPadding: previousSliceSpecification.hasComparison ? 0 : UM.Theme.getSize("default_margin").height
        leftPadding: UM.Theme.getSize("default_margin").width
        rightPadding: UM.Theme.getSize("default_margin").width

        UM.Label
        {
            text: catalog.i18nc("@label", "Material estimation").toUpperCase()
            color: UM.Theme.getColor("primary")
            font: UM.Theme.getFont("default_bold")
        }
        
        UM.Label
        {
            id: byMaterialType

            property var printMaterialLengths: PrintInformation.materialLengths
            property var printMaterialWeights: PrintInformation.materialWeights
            property var printMaterialCosts: PrintInformation.materialCosts
            property var printMaterialNames: PrintInformation.materialNames
            property var columnWidthMultipliers: [ 0.26, 0.28, 0.18, 0.28 ]
            property var columnHorizontalAligns: [ Text.AlignLeft, Text.AlignHCenter, Text.AlignHCenter, Text.AlignRight ]

            function getMaterialTable()
            {
                var result = []

                var lengths = []
                var weights = []
                var costs = []
                var names = []
                if(printMaterialLengths)
                {
                    for(var index = 0; index < printMaterialLengths.length; index++)
                    {
                        if(printMaterialLengths[index] > 0)
                        {
                            names.push(printMaterialNames[index])
                            lengths.push(printMaterialLengths[index].toFixed(2))
                            weights.push(String(printMaterialWeights[index].toFixed(1)))
                            var cost = printMaterialCosts[index] == undefined ? 0 : printMaterialCosts[index].toFixed(2)
                            costs.push(cost)
                        }
                    }
                }
                if(lengths.length == 0)
                {
                    lengths = ["0.00"]
                    weights = ["0.0"]
                    costs = ["0.00"]
                }

                for(var index = 0; index < lengths.length; index++)
                {
                    var row = []
                    row.push("%1".arg(names[index]))
                    row.push(catalog.i18nc("@label m for meter", "%1m").arg(lengths[index]))
                    row.push(catalog.i18nc("@label g for grams", "%1g").arg(weights[index]))
                    row.push("%1 %2".arg(UM.Preferences.getValue("cura/currency")).arg(costs[index]))
                    result.push(row)
                }

                return result
            }

            Column
            {
                Repeater
                {
                    model: byMaterialType.getMaterialTable()
                    Row
                    {
                        Repeater
                        {
                            model: modelData
                            UM.Label
                            {
                                width: Math.round(byMaterialType.width * byMaterialType.columnWidthMultipliers[index])
                                height: contentHeight
                                horizontalAlignment: byMaterialType.columnHorizontalAligns[index]
                                wrapMode: Text.WrapAnywhere
                                text: modelData
                            }
                        }
                    }
                }
            }

            width: parent.width - 2 * UM.Theme.getSize("default_margin").width
            height: childrenRect.height
            textFormat: Text.RichText
        }
    }

    Column
    {
        id: previousSliceSpecification
        width: parent.width
        bottomPadding: UM.Theme.getSize("default_margin").height
        leftPadding: UM.Theme.getSize("default_margin").width
        rightPadding: UM.Theme.getSize("default_margin").width
        visible: hasComparison

        property var comparison: PrintInformation.sliceComparison
        property bool hasComparison: comparison.time !== undefined
        property var columnWidthMultipliers: [ 0.3, 0.34, 0.36 ]
        property var columnHorizontalAligns: [ Text.AlignLeft, Text.AlignRight, Text.AlignRight ]

        function getComparisonTable()
        {
            if (!hasComparison)
            {
                return []
            }
            var rows = [
                [catalog.i18nc("@label", "Time"), comparison.time],
                [catalog.i18nc("@label", "Weight"), comparison.weight],
                [catalog.i18nc("@label", "Length"), comparison.length]
            ]
            if (comparison.cost !== undefined)
            {
                rows.push([catalog.i18nc("@label", "Cost"), comparison.cost])
            }

            var headerColor = UM.Theme.getColor("text_medium")
            var result = [[
                { text: "", color: headerColor },
                { text: catalog.i18nc("@label Column with the estimates of the previous slice", "Before"), color: headerColor },
                { text: catalog.i18nc("@label Column with the difference since the previous slice", "Change"), color: headerColor }
            ]]
            var textColor = UM.Theme.getColor("text")
            for (var index = 0; index < rows.length; index++)
            {
                var row = rows[index][1]
                var changeColor = row.direction > 0 ? UM.Theme.getColor("error") : (row.direction < 0 ? UM.Theme.getColor("success") : textColor)
                result.push([
                    { text: rows[index][0] + ": ", color: textColor },
                    { text: row.previous, color: textColor },
                    { text: row.change, color: changeColor }
                ])
            }
            return result
        }

        UM.Label
        {
            width: parent.width - 2 * UM.Theme.getSize("default_margin").width
            text: catalog.i18nc("@label", "Previous slice").toUpperCase()
            color: UM.Theme.getColor("primary")
            font: UM.Theme.getFont("default_bold")
        }

        Repeater
        {
            model: previousSliceSpecification.getComparisonTable()
            Row
            {
                Repeater
                {
                    model: modelData
                    UM.Label
                    {
                        width: Math.floor((previousSliceSpecification.width - 2 * UM.Theme.getSize("default_margin").width) * previousSliceSpecification.columnWidthMultipliers[index])
                        height: contentHeight
                        horizontalAlignment: previousSliceSpecification.columnHorizontalAligns[index]
                        wrapMode: Text.WrapAnywhere
                        text: modelData.text
                        color: modelData.color
                    }
                }
            }
        }
    }
}
