// Copyright (c) 2022 UltiMaker
// Cura is released under the terms of the LGPLv3 or higher.

import QtQuick 2.10
import QtQuick.Controls 2.3
import QtQuick.Layouts 2.3

import UM 1.5 as UM
import Cura 1.1 as Cura


//
// This component contains the content for the "Add a printer" (network) page of the welcome on-boarding process.
//
Item
{
    UM.I18nCatalog { id: catalog; name: "cura" }

    property var goToUltimakerPrinter

    function collapseOtherDropDowns(activeDropDown)
    {
        if (activeDropDown.contentShown)
        {
            if (activeDropDown !== addNetworkPrinterDropDown)
            {
                addNetworkPrinterDropDown.contentShown = false
            }
            if (activeDropDown !== addLocalPrinterDropDown)
            {
                addLocalPrinterDropDown.contentShown = false
            }
            if (activeDropDown !== morePrintersDropDown)
            {
                morePrintersDropDown.contentShown = false
            }
        }
    }

    ColumnLayout
    {
        anchors.top: parent.top
        anchors.topMargin: UM.Theme.getSize("wide_margin").height
        anchors.bottom: buttonRow.top
        anchors.bottomMargin: UM.Theme.getSize("default_margin").height
        anchors.left: parent.left
        anchors.right: parent.right

        spacing: UM.Theme.getSize("default_margin").height

        DropDownWidget
        {
            id: addNetworkPrinterDropDown

            Layout.fillWidth: true
            Layout.fillHeight: contentShown
            Layout.alignment: Qt.AlignTop

            title: catalog.i18nc("@label", "Add a networked UltiMaker printer")
            contentShown: true  // by default expand the network printer list

            onClicked: collapseOtherDropDowns(addNetworkPrinterDropDown)

            contentComponent: networkPrinterListComponent
            Component
            {
                id: networkPrinterListComponent
                AddNetworkPrinterScrollView
                {
                    id: networkPrinterScrollView

                    onRefreshButtonClicked:
                    {
                        UM.OutputDeviceManager.startDiscovery()
                    }

                    onAddByIpButtonClicked:
                    {
                        base.goToPage("add_printer_by_ip")
                    }

                    onAddCloudPrinterButtonClicked:
                    {
                        base.goToPage("add_cloud_printers")
                        if (!Cura.API.account.isLoggedIn)
                        {
                            Cura.API.account.login()
                        }
                    }
                }
            }
        }

        DropDownWidget
        {
            id: addLocalPrinterDropDown

            Layout.fillWidth: true
            Layout.fillHeight: contentShown
            Layout.alignment: Qt.AlignTop

            title: catalog.i18nc("@label", "Add a non-networked UltiMaker printer")

            onClicked: collapseOtherDropDowns(addLocalPrinterDropDown)

            contentComponent: localPrinterListComponent
            Component
            {
                id: localPrinterListComponent
                AddLocalPrinterScrollView
                {
                    id: localPrinterView

                    onOpenMarketplaceClicked: Cura.Actions.marketplacePrinters.trigger()
                    onMorePrintersClicked: function(query)
                    {
                        morePrintersDropDown.contentShown = true
                        collapseOtherDropDowns(morePrintersDropDown)
                        if (morePrintersDropDown.contentItem)
                        {
                            morePrintersDropDown.contentItem.searchText = query
                        }
                    }
                }
            }
        }

        DropDownWidget
        {
            id: morePrintersDropDown

            Layout.fillWidth: true
            Layout.fillHeight: contentShown
            Layout.alignment: Qt.AlignTop

            title: catalog.i18nc("@label", "More printers")
            infoTooltip: catalog.i18nc("@info:tooltip", "Looking for a printer? Install new UltiMaker printers or third-party printers here. You can also point Cura to a third-party website link or local file.")

            onClicked: collapseOtherDropDowns(morePrintersDropDown)

            contentComponent: morePrintersComponent
            Component
            {
                id: morePrintersComponent
                AddMorePrinter
                {
                    id: morePrintersView
                    onOpenMarketplaceClicked: Cura.Actions.marketplacePrinters.trigger()
                }
            }
        }

        // Keep collapsed dropdown headers grouped tightly at the top instead of spreading vertically.
        Item
        {
            Layout.fillWidth: true
            Layout.fillHeight: !addNetworkPrinterDropDown.contentShown && !addLocalPrinterDropDown.contentShown && !morePrintersDropDown.contentShown
            visible: Layout.fillHeight
        }
    }

    RowLayout
    {
        id: buttonRow
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        spacing: UM.Theme.getSize("default_margin").width

        Cura.SecondaryButton
        {
            id: backButton
            text: catalog.i18nc("@button", "Add UltiMaker printer via Digital Factory")
            onClicked: goToUltimakerPrinter()
        }

        Item
        {
            Layout.fillWidth: true
        }

        Cura.SecondaryButton
        {
            id: openMarketplaceButton
            text: catalog.i18nc("@action:button", "Open Marketplace")
            iconSource: UM.Theme.getIcon("Shop")
            onClicked: Cura.Actions.marketplacePrinters.trigger()
        }

        Cura.PrimaryButton
        {
            id: nextButton
            enabled:
            {
                // If the network printer dropdown is expanded, make sure that there is a selected item
                if (addNetworkPrinterDropDown.contentShown)
                {
                    return addNetworkPrinterDropDown.contentItem != null && addNetworkPrinterDropDown.contentItem.currentItem != null
                }
                else if (addLocalPrinterDropDown.contentShown && addLocalPrinterDropDown.contentItem != null)
                {
                    // Printer name cannot be empty
                    const localPrinterItem = addLocalPrinterDropDown.contentItem.currentItem
                    const isPrinterNameValid = addLocalPrinterDropDown.contentItem.isPrinterNameValid
                    return localPrinterItem != null && isPrinterNameValid
                }
                else
                {
                    return false
                }
            }

            text: base.currentItem.next_page_button_text
            onClicked:
            {
                // Create a network printer or a local printer according to the selection
                if (addNetworkPrinterDropDown.contentShown)
                {
                    // Create a network printer
                    const networkPrinterItem = addNetworkPrinterDropDown.contentItem.currentItem
                    CuraApplication.getDiscoveredPrintersModel().createMachineFromDiscoveredPrinter(networkPrinterItem)

                    // After the networked machine has been created, go to the next page
                    base.showNextPage()
                }
                else if (addLocalPrinterDropDown.contentShown)
                {
                    // Create a local printer
                    const localPrinterItem = addLocalPrinterDropDown.contentItem.currentItem
                    const printerName = addLocalPrinterDropDown.contentItem.printerName
                    if(Cura.MachineManager.addMachine(localPrinterItem.id, printerName))
                    {
                        base.showNextPage()
                    }
                }
            }
        }
    }
}
