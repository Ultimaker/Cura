// Copyright (c) 2019 Ultimaker B.V.
// Cura is released under the terms of the LGPLv3 or higher.

import QtQuick 2.10
import QtQuick.Controls 2.3

import UM 1.5 as UM
import Cura 1.1 as Cura


//
// This item is a wizard panel that contains a progress bar at the top and a content area that's beneath the progress
// bar.
//
Item
{
    id: base

    implicitWidth: contentLoader.implicitWidth + 2 * UM.Theme.getSize("wide_margin").width
    implicitHeight: contentLoader.implicitHeight + 2 * UM.Theme.getSize("wide_margin").height + progressBar.height
    clip: true

    property var currentItem: (model == null) ? null : model.getItem(model.currentPageIndex)
    property var model: null

    // Convenience properties
    property var progressValue: model == null ? 0 : model.currentProgress
    property string pageUrl: currentItem == null ? "" : currentItem.page_url

    property alias progressBarVisible: progressBar.visible
    property alias backgroundColor: panelBackground.color

    signal showNextPage()
    signal showPreviousPage()
    signal goToPage(string page_id)  // Go to a specific page by the given page_id.
    signal endWizard()

    // Call the corresponding functions in the model
    onShowNextPage: model.goToNextPage()
    onShowPreviousPage: model.goToPreviousPage()
    onGoToPage: (page_id) => model.goToPage(page_id)
    onEndWizard: model.atEnd()

    function resetScrollPosition()
    {
        viewport.contentY = 0
    }

    Rectangle  // Panel background
    {
        id: panelBackground
        anchors.fill: parent
        radius: UM.Theme.getSize("default_radius").width
        color: UM.Theme.getColor("main_background")

        UM.ProgressBar
        {
            id: progressBar
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right

            height: visible ? UM.Theme.getSize("progressbar").height : 0

            value: base.progressValue
        }

        Flickable
        {
            id: viewport
            anchors
            {
                top: progressBar.bottom
                topMargin: UM.Theme.getSize("wide_margin").height
                bottom: parent.bottom
                bottomMargin: UM.Theme.getSize("wide_margin").height
                left: parent.left
                right: parent.right
            }
            clip: true
            contentWidth: width
            contentHeight: Math.max(height, contentLoader.implicitHeight)
            boundsBehavior: Flickable.StopAtBounds
            interactive: contentHeight > height
            ScrollBar.vertical: UM.ScrollBar {}

            Loader
            {
                id: contentLoader
                // Keep the scrollbar in the margin so it never changes the page's wrapping.
                x: UM.Theme.getSize("wide_margin").width
                width: viewport.width - 2 * x
                height: viewport.contentHeight
                source: base.pageUrl
                active: base.visible
                onLoaded: base.resetScrollPosition()
            }
        }
    }
}
