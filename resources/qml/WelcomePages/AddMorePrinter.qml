// Copyright (c) 2026 UltiMaker
// Cura is released under the terms of the LGPLv3 or higher.

import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Dialogs
import QtQuick.Layouts 1.15

import UM 1.5 as UM
import Cura 1.1 as Cura


//
// Scrollable view for discovering and staging additional printer .curapackage plugins
// from a pre-configured releases URL or a custom URL / local package source.
//
Item
{
    id: base

    UM.I18nCatalog { id: catalog; name: "cura" }

    property alias searchText: searchField.text
    property alias model: morePrintersModel
    readonly property real inputFieldHeight: Math.round((UM.Theme.getSize("setting_control").height + UM.Theme.getSize("small_button_icon").height * 2) / 2)

    signal openMarketplaceClicked()

    Cura.MorePrintersModel
    {
        id: morePrintersModel
    }

    Component.onDestruction: morePrintersModel.cleanUpRequests()

    FileDialog
    {
        id: localFileDialog
        title: catalog.i18nc("@title:window", "Select Printer File")
        fileMode: FileDialog.OpenFile
        nameFilters: [
            catalog.i18nc("@item:inlistbox", "Printer files (*.json *.curapackage)"),
            catalog.i18nc("@item:inlistbox", "All files (*)")
        ]
        onAccepted:
        {
            morePrintersModel.loadFromUrl(selectedFile.toString())
            sourceUrlField.text = morePrintersModel.sourceUrl
        }
    }

    ColumnLayout
    {
        anchors.fill: parent
        anchors.margins: UM.Theme.getSize("narrow_margin").width
        spacing: UM.Theme.getSize("narrow_margin").height

        // Helper text above path/URL input
        UM.Label
        {
            id: sourceHelperLabel
            Layout.fillWidth: true
            font: UM.Theme.getFont("small")
            color: UM.Theme.getColor("small_button_text")
            wrapMode: Text.WordWrap
            text: catalog.i18nc("@label", "You can replace the link below with a third-party printer website, or click Browse for a local file.")
        }

        // Source URL / local path controls (auto-loads on Enter or focus change)
        RowLayout
        {
            Layout.fillWidth: true
            spacing: UM.Theme.getSize("narrow_margin").width

            Item
            {
                Layout.fillWidth: true
                Layout.preferredHeight: base.inputFieldHeight
                implicitHeight: base.inputFieldHeight

                Cura.TextField
                {
                    id: sourceUrlField
                    anchors.fill: parent
                    text: morePrintersModel.sourceUrl
                    placeholderText: catalog.i18nc("@label:textbox", "Printer source URL or local path")
                    placeholderTextColor: UM.Theme.getColor("primary_button")
                    font: text.length > 0 ? UM.Theme.getFont("default") : UM.Theme.getFont("default_italic")
                    leftPadding: UM.Theme.getSize("default_margin").width
                    rightPadding: clearSourceButton.visible
                        ? (clearSourceButton.width + UM.Theme.getSize("default_margin").width * 2)
                        : UM.Theme.getSize("default_margin").width
                    background: Rectangle
                    {
                        color: UM.Theme.getColor("main_background")
                        radius: UM.Theme.getSize("default_radius").width
                        border.color: UM.Theme.getColor("primary_button")
                    }

                    function commitIfChanged()
                    {
                        const trimmed = text.trim()
                        if (trimmed === "")
                        {
                            if (morePrintersModel.sourceUrl !== morePrintersModel.defaultSourceUrl)
                            {
                                morePrintersModel.loadFromUrl("")
                            }
                            text = morePrintersModel.sourceUrl
                        }
                        else if (trimmed !== morePrintersModel.sourceUrl)
                        {
                            morePrintersModel.loadFromUrl(trimmed)
                            text = morePrintersModel.sourceUrl
                        }
                    }

                    function submitSourceUrl()
                    {
                        morePrintersModel.loadFromUrl(text)
                        text = morePrintersModel.sourceUrl
                    }

                    Keys.onReturnPressed: (event) => {
                        event.accepted = true
                        submitSourceUrl()
                    }

                    Keys.onEnterPressed: (event) => {
                        event.accepted = true
                        submitSourceUrl()
                    }

                    onActiveFocusChanged:
                    {
                        if (!activeFocus)
                        {
                            commitIfChanged()
                        }
                    }
                }

                UM.SimpleButton
                {
                    id: clearSourceButton
                    iconSource: UM.Theme.getIcon("Cancel")
                    visible: sourceUrlField.text.length > 0

                    height: Math.round(sourceUrlField.height * 0.5)
                    width: visible ? height : 0

                    anchors.verticalCenter: sourceUrlField.verticalCenter
                    anchors.right: sourceUrlField.right
                    anchors.rightMargin: UM.Theme.getSize("default_margin").width

                    color: UM.Theme.getColor("setting_control_button")
                    hoverColor: UM.Theme.getColor("setting_control_button_hover")

                    onClicked:
                    {
                        sourceUrlField.forceActiveFocus()
                        sourceUrlField.text = ""
                    }
                }
            }

            Cura.SecondaryButton
            {
                id: browseButton
                text: catalog.i18nc("@action:button", "Browse")
                Layout.preferredHeight: base.inputFieldHeight
                onClicked: localFileDialog.open()
            }
        }

        // Horizontal line separator between source path/URL and printer search/results
        Rectangle
        {
            Layout.fillWidth: true
            implicitHeight: UM.Theme.getSize("default_lining").height
            color: UM.Theme.getColor("lining")
        }

        // Search bar matching the height and style of sourceUrlField & AddLocalPrinterScrollView
        Item
        {
            Layout.fillWidth: true
            Layout.preferredHeight: base.inputFieldHeight
            implicitHeight: base.inputFieldHeight
            visible: morePrintersModel.count > 0 || searchField.text.length > 0

            Cura.TextField
            {
                id: searchField
                anchors.fill: parent
                background: Rectangle
                {
                    color: UM.Theme.getColor("main_background")
                    radius: UM.Theme.getSize("default_radius").width
                    border.color: UM.Theme.getColor("primary_button")
                }
                placeholderText: catalog.i18nc("@label:textbox", "Search Printer")
                placeholderTextColor: UM.Theme.getColor("primary_button")
                font: text.length > 0 ? UM.Theme.getFont("default") : UM.Theme.getFont("default_italic")
                leftPadding: filterSearchIcon.width + UM.Theme.getSize("default_margin").width * 2
                rightPadding: clearFilterButton.visible
                    ? (clearFilterButton.width + UM.Theme.getSize("default_margin").width * 2)
                    : UM.Theme.getSize("default_margin").width
                onTextChanged: morePrintersModel.searchFilter = text
                Keys.onEscapePressed: text = ""
                Keys.onReturnPressed: (event) => { event.accepted = true }
                Keys.onEnterPressed: (event) => { event.accepted = true }

                UM.ColorImage
                {
                    id: filterSearchIcon
                    source: UM.Theme.getIcon("Magnifier")
                    anchors
                    {
                        verticalCenter: parent.verticalCenter
                        left: parent.left
                        leftMargin: UM.Theme.getSize("default_margin").width
                    }
                    height: UM.Theme.getSize("small_button_icon").height
                    width: height
                    color: UM.Theme.getColor("text")
                }
            }

            UM.SimpleButton
            {
                id: clearFilterButton
                iconSource: UM.Theme.getIcon("Cancel")
                visible: searchField.text.length > 0

                height: Math.round(searchField.height * 0.5)
                width: visible ? height : 0

                anchors.verticalCenter: searchField.verticalCenter
                anchors.right: searchField.right
                anchors.rightMargin: UM.Theme.getSize("default_margin").width

                color: UM.Theme.getColor("setting_control_button")
                hoverColor: UM.Theme.getColor("setting_control_button_hover")

                onClicked:
                {
                    searchField.text = ""
                    searchField.forceActiveFocus()
                }
            }
        }

        // Main list / state area styled like Marketplace's detail_background container
        Rectangle
        {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: UM.Theme.getColor("detail_background")
            radius: UM.Theme.getSize("default_radius").width

            // Loading state
            ColumnLayout
            {
                anchors.centerIn: parent
                spacing: UM.Theme.getSize("default_margin").height
                visible: morePrintersModel.isLoading

                BusyIndicator
                {
                    Layout.alignment: Qt.AlignHCenter
                    running: morePrintersModel.isLoading
                }

                UM.Label
                {
                    Layout.alignment: Qt.AlignHCenter
                    text: catalog.i18nc("@label", "Loading printers...")
                }
            }

            // Error state
            ColumnLayout
            {
                anchors.centerIn: parent
                width: Math.min(parent.width - 2 * UM.Theme.getSize("default_margin").width, 420 * screenScaleFactor)
                spacing: UM.Theme.getSize("default_margin").height
                visible: !morePrintersModel.isLoading && morePrintersModel.errorMessage !== ""

                UM.Label
                {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: morePrintersModel.errorMessage
                }

                RowLayout
                {
                    Layout.alignment: Qt.AlignHCenter
                    spacing: UM.Theme.getSize("default_margin").width

                    Cura.SecondaryButton
                    {
                        text: catalog.i18nc("@action:button", "Retry")
                        onClicked: morePrintersModel.refresh()
                    }

                    Cura.SecondaryButton
                    {
                        text: catalog.i18nc("@action:button", "Open Marketplace")
                        iconSource: UM.Theme.getIcon("Shop")
                        onClicked: base.openMarketplaceClicked()
                    }
                }
            }

            // Empty / unconfigured state
            ColumnLayout
            {
                anchors.centerIn: parent
                width: Math.min(parent.width - 2 * UM.Theme.getSize("default_margin").width, 420 * screenScaleFactor)
                spacing: UM.Theme.getSize("default_margin").height
                visible: !morePrintersModel.isLoading && morePrintersModel.errorMessage === "" && packageListView.count === 0

                UM.Label
                {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text:
                    {
                        if (morePrintersModel.sourceUrl === "")
                        {
                            return catalog.i18nc("@label", "Enter a printer website link or browse for a local printer file above.")
                        }
                        if (searchField.text.length > 0)
                        {
                            return catalog.i18nc("@label", "No printers match your search.")
                        }
                        if (morePrintersModel.incompatibleCount > 0)
                        {
                            return catalog.i18nc("@label", "No printers compatible with this version of Cura were found at this location.")
                        }
                        return catalog.i18nc("@label", "No printers were found at this location.")
                    }
                }

                RowLayout
                {
                    Layout.alignment: Qt.AlignHCenter
                    spacing: UM.Theme.getSize("default_margin").width

                    Cura.SecondaryButton
                    {
                        visible: searchField.text.length > 0
                        text: catalog.i18nc("@action:button", "Clear filter")
                        onClicked: searchField.text = ""
                    }

                    Cura.SecondaryButton
                    {
                        text: catalog.i18nc("@action:button", "Open Marketplace")
                        iconSource: UM.Theme.getIcon("Shop")
                        onClicked: base.openMarketplaceClicked()
                    }
                }
            }

            // Compact Marketplace-styled packages list
            ListView
            {
                id: packageListView
                anchors.fill: parent
                anchors.margins: UM.Theme.getSize("narrow_margin").width
                clip: true
                spacing: UM.Theme.getSize("narrow_margin").height
                visible: !morePrintersModel.isLoading && morePrintersModel.errorMessage === "" && count > 0
                model: morePrintersModel

                ScrollBar.vertical: UM.ScrollBar { id: listScrollBar }

                // Reserve bottom scroll clearance when the floating restart banner is visible
                footer: Item
                {
                    width: packageListView.width
                    height: restartBanner.visible ? (restartBanner.height + UM.Theme.getSize("narrow_margin").height) : 0
                }

                delegate: Rectangle
                {
                    id: packageCard
                    width: packageListView.width - (listScrollBar.visible ? listScrollBar.width + UM.Theme.getSize("narrow_margin").width : 0)
                    height: cardContent.implicitHeight + 2 * UM.Theme.getSize("narrow_margin").height
                    color: UM.Theme.getColor("main_background")
                    radius: UM.Theme.getSize("default_radius").width
                    border.color: !model.is_compatible ? UM.Theme.getColor("warning") : (model.item_error !== "" ? UM.Theme.getColor("error") : "transparent")
                    border.width: (!model.is_compatible || model.item_error !== "") ? UM.Theme.getSize("default_lining").width : 0

                    RowLayout
                    {
                        id: cardContent
                        anchors.fill: parent
                        anchors.leftMargin: UM.Theme.getSize("default_margin").width
                        anchors.rightMargin: UM.Theme.getSize("default_margin").width
                        anchors.topMargin: UM.Theme.getSize("narrow_margin").height
                        anchors.bottomMargin: UM.Theme.getSize("narrow_margin").height
                        spacing: UM.Theme.getSize("default_margin").width

                        // Compact printer icon on the left
                        Item
                        {
                            id: cardIconItem
                            Layout.alignment: Qt.AlignVCenter
                            implicitWidth: Math.round(UM.Theme.getSize("card_icon").width * 0.45)
                            implicitHeight: implicitWidth

                            UM.ColorImage
                            {
                                anchors.fill: parent
                                source: UM.Theme.getIcon("Printer")
                                color: UM.Theme.getColor("text")
                            }
                        }

                        // Tightly spaced text lines (kept separate from action button heights)
                        ColumnLayout
                        {
                            id: cardTextColumn
                            Layout.fillWidth: true
                            Layout.alignment: Qt.AlignVCenter
                            spacing: 2

                            // Title + inline version on the left
                            RowLayout
                            {
                                id: titleBar
                                Layout.fillWidth: true
                                spacing: UM.Theme.getSize("narrow_margin").width

                                UM.Label
                                {
                                    id: packageTitleLabel
                                    text: model.display_name
                                    font: UM.Theme.getFont("medium_bold")
                                    elide: Text.ElideRight
                                    Layout.maximumWidth: Math.max(
                                        0,
                                        packageCard.width
                                            - 2 * UM.Theme.getSize("default_margin").width
                                            - cardIconItem.implicitWidth
                                            - cardActionsColumn.implicitWidth
                                            - 2 * cardContent.spacing
                                            - packageVersionLabel.implicitWidth
                                            - titleBar.spacing
                                    )
                                }

                                UM.Label
                                {
                                    id: packageVersionLabel
                                    text: model.version
                                    font: UM.Theme.getFont("default")
                                    color: UM.Theme.getColor("text")
                                    visible: text !== ""
                                    Layout.fillWidth: true
                                }
                            }

                            // Compact 1-line description
                            UM.Label
                            {
                                Layout.fillWidth: true
                                font: UM.Theme.getFont("default")
                                elide: Text.ElideRight
                                maximumLineCount: 1
                                text: model.description
                                visible: text !== ""
                            }

                            // Author / Manufacturer line
                            RowLayout
                            {
                                Layout.fillWidth: true
                                spacing: UM.Theme.getSize("thin_margin").width
                                visible: authorNameLabel.text !== ""

                                UM.Label
                                {
                                    text: catalog.i18nc("@label Is followed by the name of an author", "By")
                                    font: UM.Theme.getFont("default")
                                    color: UM.Theme.getColor("text")
                                }

                                UM.Label
                                {
                                    id: authorNameLabel
                                    Layout.fillWidth: true
                                    text: model.manufacturer !== "" ? model.manufacturer : model.author
                                    font: UM.Theme.getFont("default_bold")
                                    color: UM.Theme.getColor("text")
                                    elide: Text.ElideRight
                                }
                            }

                            UM.Label
                            {
                                Layout.fillWidth: true
                                font: UM.Theme.getFont("small")
                                color: UM.Theme.getColor("warning")
                                text: catalog.i18nc("@info:status", "Incompatible with this version of Cura.")
                                visible: !model.is_compatible
                            }

                            UM.Label
                            {
                                Layout.fillWidth: true
                                font: UM.Theme.getFont("small")
                                color: UM.Theme.getColor("error")
                                wrapMode: Text.WordWrap
                                text: model.item_error
                                visible: text !== ""
                            }
                        }

                        // Right-hand controls column: external link at top-right, action button(s) at bottom-right
                        ColumnLayout
                        {
                            id: cardActionsColumn
                            Layout.fillHeight: true
                            spacing: 2

                            Button
                            {
                                id: releaseLinkButton
                                Layout.alignment: Qt.AlignRight | Qt.AlignTop
                                visible: model.release_url !== ""
                                leftPadding: UM.Theme.getSize("thin_margin").width
                                rightPadding: UM.Theme.getSize("thin_margin").width
                                topPadding: UM.Theme.getSize("thin_margin").width
                                bottomPadding: UM.Theme.getSize("thin_margin").width
                                implicitWidth: UM.Theme.getSize("card_tiny_icon").width + leftPadding + rightPadding
                                implicitHeight: UM.Theme.getSize("card_tiny_icon").height + topPadding + bottomPadding

                                contentItem: UM.ColorImage
                                {
                                    source: UM.Theme.getIcon("LinkExternal")
                                    color: UM.Theme.getColor("icon")
                                    implicitWidth: UM.Theme.getSize("card_tiny_icon").width
                                    implicitHeight: UM.Theme.getSize("card_tiny_icon").height
                                }

                                background: Rectangle
                                {
                                    color: releaseLinkButton.hovered ? UM.Theme.getColor("action_button_hovered") : "transparent"
                                    radius: releaseLinkButton.width / 2
                                }

                                onClicked: Qt.openUrlExternally(model.release_url)
                            }

                            Item
                            {
                                Layout.fillHeight: true
                            }

                            RowLayout
                            {
                                Layout.alignment: Qt.AlignRight | Qt.AlignBottom
                                spacing: UM.Theme.getSize("narrow_margin").width

                                Cura.PrimaryButton
                                {
                                    visible: model.is_downloading
                                    enabled: false
                                    busy: true
                                    Layout.preferredHeight: UM.Theme.getSize("message_action_button").height
                                    text: model.download_progress > 0
                                        ? catalog.i18nc("@info:status", "Downloading %1%").arg(Math.round(model.download_progress * 100))
                                        : catalog.i18nc("@button", "Installing...")
                                }

                                Cura.SecondaryButton
                                {
                                    visible: !model.is_downloading && (model.is_installed || model.is_to_be_installed)
                                    Layout.preferredHeight: UM.Theme.getSize("message_action_button").height
                                    text: catalog.i18nc("@button", "Uninstall")
                                    onClicked: morePrintersModel.uninstallPackage(model.package_id)
                                }

                                Cura.PrimaryButton
                                {
                                    visible: !model.is_downloading && (!model.is_installed && !model.is_to_be_installed || model.can_update)
                                    Layout.preferredHeight: UM.Theme.getSize("message_action_button").height
                                    text: model.can_update
                                        ? catalog.i18nc("@button", "Update")
                                        : catalog.i18nc("@button", "Install")
                                    enabled: model.is_compatible
                                    onClicked: morePrintersModel.installPackage(model.entry_id)
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // Floating restart banner with curved bottom corners matching DropDownWidget's container
    Cura.RoundedRectangle
    {
        id: restartBanner
        z: 10
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: visible ? (UM.Theme.getSize("message_action_button").height + 2 * UM.Theme.getSize("narrow_margin").height) : 0
        radius: Math.max(0, UM.Theme.getSize("default_radius").width - UM.Theme.getSize("default_lining").width)
        cornerSide: Cura.RoundedRectangle.Direction.Down
        border.width: 0
        color: UM.Theme.getColor("primary")
        visible: CuraApplication.getPackageManager().hasPackagesToRemoveOrInstall

        RowLayout
        {
            anchors.fill: parent
            anchors.leftMargin: UM.Theme.getSize("default_margin").width
            anchors.rightMargin: UM.Theme.getSize("default_margin").width
            anchors.topMargin: UM.Theme.getSize("narrow_margin").height
            anchors.bottomMargin: UM.Theme.getSize("narrow_margin").height
            spacing: UM.Theme.getSize("default_margin").width

            UM.ColorImage
            {
                source: UM.Theme.getIcon("Printer")
                color: UM.Theme.getColor("primary_button_text")
                implicitWidth: UM.Theme.getSize("small_button_icon").width
                implicitHeight: UM.Theme.getSize("small_button_icon").height
            }

            UM.Label
            {
                Layout.fillWidth: true
                color: UM.Theme.getColor("primary_button_text")
                wrapMode: Text.WordWrap
                text: catalog.i18nc("@info:status", "Restart Cura to use your newly installed printers.")
            }

            Cura.SecondaryButton
            {
                id: restartQuitButton
                Layout.preferredHeight: UM.Theme.getSize("message_action_button").height
                text: catalog.i18nc("@info:button, %1 is the application name", "Quit %1").arg(CuraApplication.applicationDisplayName)
                onClicked: CuraApplication.checkAndExitApplication()
            }
        }
    }
}
