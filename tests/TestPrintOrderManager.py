import threading
from unittest.mock import patch, MagicMock

import pytest

from UM.Operations.OperationStack import OperationStack
from UM.Scene.SceneNodeDecorator import SceneNodeDecorator
from UM.Scene.Selection import Selection
from cura.CuraApplication import CuraApplication
from cura.PrintOrderManager import PrintOrderManager
from cura.Scene.BuildPlateDecorator import BuildPlateDecorator
from cura.Scene.CuraSceneNode import CuraSceneNode
from cura.Scene.SliceableObjectDecorator import SliceableObjectDecorator
from cura.UI.ObjectsModel import ObjectsModel


def test_getNodeName():
    node1 = CuraSceneNode(name="cat", no_setting_override=True)
    node2 = CuraSceneNode(name="dog", no_setting_override=True)
    assert PrintOrderManager._getNodeName(node1) == "cat"
    assert PrintOrderManager._getNodeName(node2) == "dog"
    assert PrintOrderManager._getNodeName(None) == ""


def test_getNodeName_truncatesLongName():
    node = CuraSceneNode(name="some_name_longer_than_30_characters", no_setting_override=True)
    assert PrintOrderManager._getNodeName(node) == "some_name_longer_than_30_chara"
    assert PrintOrderManager._getNodeName(node, max_length=10) == "some_name_"


def test_getSingleSelectedNode():
    node1 = CuraSceneNode(no_setting_override=True)
    with patch("UM.Scene.Selection.Selection.getAllSelectedObjects", MagicMock(return_value=[node1])):
        with patch("UM.Scene.Selection.Selection.getSelectedObject", MagicMock(return_value=node1)):
            assert PrintOrderManager._getSingleSelectedNode() == node1


def test_getSingleSelectedNode_returnsNoneIfNothingSelected():
    with patch("UM.Scene.Selection.Selection.getAllSelectedObjects", MagicMock(return_value=[])):
        assert PrintOrderManager._getSingleSelectedNode() is None


def test_getSingleSelectedNode_returnsNoneIfMultipleObjectsSelected():
    node1 = CuraSceneNode(no_setting_override=True)
    node2 = CuraSceneNode(no_setting_override=True)
    with patch("UM.Scene.Selection.Selection.getAllSelectedObjects", MagicMock(return_value=[node1, node2])):
        assert PrintOrderManager._getSingleSelectedNode() is None


def test_neighborNodeNamesCorrect_WhenSomeNodeSelected():
    node1 = CuraSceneNode(no_setting_override=True, name="node1")
    node2 = CuraSceneNode(no_setting_override=True, name="node2")
    node3 = CuraSceneNode(no_setting_override=True, name="node3")
    node1.printOrder = 1
    node2.printOrder = 2
    node3.printOrder = 3
    with patch.object(PrintOrderManager, "_configureEvents", return_value=None):
        with patch.object(PrintOrderManager, "_getSingleSelectedNode", return_value=node1):
            print_order_manager = PrintOrderManager(get_nodes=lambda: [node1, node2, node3])

            assert print_order_manager.previousNodeName == ""
            assert print_order_manager.nextNodeName == "node2"
            assert not print_order_manager.shouldEnablePrintBeforeAction
            assert print_order_manager.shouldEnablePrintAfterAction

            print_order_manager.swapSelectedAndNextNodes()  # swaps node1 with node2, result: [node2, node1, node3]
            assert print_order_manager.previousNodeName == "node2"
            assert print_order_manager.nextNodeName == "node3"
            assert print_order_manager.shouldEnablePrintBeforeAction
            assert print_order_manager.shouldEnablePrintAfterAction

            print_order_manager.swapSelectedAndNextNodes()  # swaps node1 with node3, result: [node2, node3, node1]
            assert print_order_manager.previousNodeName == "node3"
            assert print_order_manager.nextNodeName == ""
            assert print_order_manager.shouldEnablePrintBeforeAction
            assert not print_order_manager.shouldEnablePrintAfterAction

            print_order_manager.swapSelectedAndPreviousNodes()  # swaps node1 with node3, result: [node2, node1, node3]
            assert print_order_manager.previousNodeName == "node2"
            assert print_order_manager.nextNodeName == "node3"
            assert print_order_manager.shouldEnablePrintBeforeAction
            assert print_order_manager.shouldEnablePrintAfterAction

            print_order_manager.swapSelectedAndPreviousNodes()  # swaps node1 with node2, result: [node1, node2, node3]
            assert print_order_manager.previousNodeName == ""
            assert print_order_manager.nextNodeName == "node2"
            assert not print_order_manager.shouldEnablePrintBeforeAction
            assert print_order_manager.shouldEnablePrintAfterAction


def test_neighborNodeNamesEmpty_WhenNothingSelected():
    node1 = CuraSceneNode(no_setting_override=True, name="node1")
    node2 = CuraSceneNode(no_setting_override=True, name="node2")
    node3 = CuraSceneNode(no_setting_override=True, name="node3")
    node1.printOrder = 1
    node2.printOrder = 2
    node3.printOrder = 3
    with patch.object(PrintOrderManager, "_configureEvents", return_value=None):
        with patch.object(PrintOrderManager, "_getSingleSelectedNode", return_value=None):
            print_order_manager = PrintOrderManager(get_nodes=lambda: [node1, node2, node3])
            assert print_order_manager.previousNodeName == ""
            assert print_order_manager.nextNodeName == ""
            assert not print_order_manager.shouldEnablePrintBeforeAction
            assert not print_order_manager.shouldEnablePrintAfterAction


def test_initializePrintOrders():
    node1 = CuraSceneNode(no_setting_override=True)
    node2 = CuraSceneNode(no_setting_override=True)

    # assume print orders are 0
    assert node1.printOrder == 0
    assert node2.printOrder == 0

    PrintOrderManager.initializePrintOrders([node1, node2])

    # assert print orders initialized
    assert node1.printOrder == 1
    assert node2.printOrder == 2

    node3 = CuraSceneNode(no_setting_override=True)
    node4 = CuraSceneNode(no_setting_override=True)
    # assume print orders are 0
    assert node3.printOrder == 0
    assert node4.printOrder == 0

    PrintOrderManager.initializePrintOrders([node2, node1, node3, node4])

    # assert print orders not changed for node1 and node2 and initialized for node3 and node4
    assert node1.printOrder == 1
    assert node2.printOrder == 2
    assert node3.printOrder == 3
    assert node4.printOrder == 4


def test_updatePrintOrdersAfterGroupOperation():
    node1 = CuraSceneNode(no_setting_override=True)
    node2 = CuraSceneNode(no_setting_override=True)
    node3 = CuraSceneNode(no_setting_override=True)
    node4 = CuraSceneNode(no_setting_override=True)
    node5 = CuraSceneNode(no_setting_override=True)
    node1.printOrder = 1
    node2.printOrder = 2
    node3.printOrder = 3
    node4.printOrder = 4
    node5.printOrder = 5

    all_nodes = [node1, node2, node3, node4, node5]
    grouped_nodes = [node2, node4]
    group_node = CuraSceneNode(no_setting_override=True)

    PrintOrderManager.updatePrintOrdersAfterGroupOperation(all_nodes, group_node, grouped_nodes)

    assert node1.printOrder == 1
    assert group_node.printOrder == 2
    assert node3.printOrder == 3
    assert node5.printOrder == 4


def test_updatePrintOrdersAfterUngroupOperation():
    node1 = CuraSceneNode(no_setting_override=True)
    node2 = CuraSceneNode(no_setting_override=True)
    node3 = CuraSceneNode(no_setting_override=True)
    node1.printOrder = 1
    node2.printOrder = 2
    node3.printOrder = 3

    all_nodes = [node1, node2, node3]
    node4 = CuraSceneNode(no_setting_override=True)
    node5 = CuraSceneNode(no_setting_override=True)

    group_node = node2
    ungrouped_nodes = [node4, node5]
    PrintOrderManager.updatePrintOrdersAfterUngroupOperation(all_nodes, group_node, ungrouped_nodes)

    assert node1.printOrder == 1
    assert node4.printOrder == 2
    assert node5.printOrder == 3
    assert node3.printOrder == 4

    assert node1 in all_nodes
    assert node2 not in all_nodes
    assert node3 in all_nodes
    assert node4 in all_nodes
    assert node5 in all_nodes


@pytest.fixture()
def application_with_models(application):
    """An application with three selected models in the scene, with print orders 1, 2 and 3."""
    application.getMainThread.return_value = threading.current_thread()  # Deliver signals directly.
    application.getOperationStack.return_value = OperationStack(application.getController())
    application.getMultiBuildPlateModel().activeBuildPlate = 0
    application.getGlobalContainerStack.return_value = None
    application.getPreferences().getValue.return_value = False
    with patch("UM.Application.Application.getInstance", MagicMock(return_value=application)):
        with patch("UM.Signal.Signal._app", application):
            with patch("cura.Scene.CuraSceneNode.SettingOverrideDecorator", SceneNodeDecorator):  # No settings per model.
                root = CuraSceneNode()
                application.getController().getScene().getRoot.return_value = root
                application.getObjectsModel.return_value = ObjectsModel()
                for index in range(3):
                    node = CuraSceneNode(root, name="node{0}".format(index))
                    node.addDecorator(SliceableObjectDecorator())
                    node.addDecorator(BuildPlateDecorator(0))
                    node.printOrder = index + 1
                    Selection.add(node)
                application.getObjectsModel()._update()
                yield application
                Selection.clear()


def test_ungroupDirectlyAfterGroup(application_with_models):
    # Between the calls there is no time for the delayed update of the object list.
    root = application_with_models.getController().getScene().getRoot()
    nodes = root.getChildren().copy()

    CuraApplication.groupSelected(application_with_models)
    group_node, = root.getChildren()
    assert group_node.getChildren() == nodes

    CuraApplication.ungroupSelected(application_with_models)
    assert root.getChildren() == nodes
    assert [node.printOrder for node in nodes] == [1, 2, 3]


def test_groupDirectlyAfterUngroup(application_with_models):
    # Between the last two calls there is no time for the delayed update of the object list.
    root = application_with_models.getController().getScene().getRoot()
    nodes = root.getChildren().copy()
    Selection.remove(nodes[2])

    CuraApplication.groupSelected(application_with_models)
    application_with_models.getObjectsModel()._update()
    CuraApplication.ungroupSelected(application_with_models)
    CuraApplication.groupSelected(application_with_models)

    other_node, group_node = root.getChildren()
    assert other_node == nodes[2]
    assert group_node.getChildren() == nodes[:2]
    assert group_node.printOrder == 1
    assert other_node.printOrder == 2
