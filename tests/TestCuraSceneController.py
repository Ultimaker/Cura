from threading import current_thread
from unittest.mock import MagicMock, patch

import pytest

from UM.Scene.SceneNode import SceneNode
from UM.Scene.SceneNodeDecorator import SceneNodeDecorator
from UM.Settings.ContainerStack import ContainerStack
from UM.Settings.DefinitionContainer import DefinitionContainer
from UM.Settings.InstanceContainer import InstanceContainer
from UM.Settings.SettingDefinition import SettingDefinition
from UM.Settings.SettingInstance import SettingInstance
from UM.Signal import Signal
from cura.Machines.Models.MultiBuildPlateModel import MultiBuildPlateModel
from cura.Scene.BuildPlateDecorator import BuildPlateDecorator
from cura.Scene.CuraSceneController import CuraSceneController
from cura.Scene.CuraSceneNode import CuraSceneNode
from cura.Scene.SliceableObjectDecorator import SliceableObjectDecorator
from cura.Settings.SettingOverrideDecorator import SettingOverrideDecorator
from cura.UI.ObjectsModel import ObjectsModel


@pytest.fixture
def objects_model() -> ObjectsModel:
    return MagicMock(spec=ObjectsModel)

@pytest.fixture
def multi_build_plate_model() -> MultiBuildPlateModel:
    return MagicMock(spec=MultiBuildPlateModel)

@pytest.fixture
def mocked_application():
    mocked_application = MagicMock()
    mocked_controller = MagicMock()
    mocked_scene = MagicMock()
    mocked_application.getController = MagicMock(return_value=mocked_controller)
    mocked_controller.getScene = MagicMock(return_value=mocked_scene)
    return mocked_application


def test_setActiveBuildPlate(objects_model, multi_build_plate_model):
    with patch("UM.Application.Application.getInstance"):
        controller = CuraSceneController(objects_model, multi_build_plate_model)
    controller.setActiveBuildPlate(12)
    multi_build_plate_model.setActiveBuildPlate.assert_called_once_with(12)
    objects_model.setActiveBuildPlate.assert_called_once_with(12)

    # Doing it again shouldn't cause another change to be passed along
    controller.setActiveBuildPlate(12)
    multi_build_plate_model.setActiveBuildPlate.assert_called_once_with(12)
    objects_model.setActiveBuildPlate.assert_called_once_with(12)


def test_calcMaxBuildPlateEmptyScene(objects_model, multi_build_plate_model, mocked_application):
    mocked_root = MagicMock()
    mocked_root.callDecoration = MagicMock(return_value=0)
    mocked_application.getController().getScene().getRoot = MagicMock(return_value=mocked_root)
    with patch("UM.Application.Application.getInstance", MagicMock(return_value=mocked_application)):
        controller = CuraSceneController(objects_model, multi_build_plate_model)
        assert controller._calcMaxBuildPlate() == 0


def test_calcMaxBuildPlateFilledScene(objects_model, multi_build_plate_model, mocked_application):
    mocked_root = MagicMock()
    mocked_root.callDecoration = MagicMock(return_value = 0)
    mocked_child = MagicMock()
    mocked_child.callDecoration = MagicMock(return_value = 2)
    mocked_root.getAllChildren = MagicMock(return_value = [mocked_child])
    mocked_application.getController().getScene().getRoot = MagicMock(return_value=mocked_root)
    with patch("UM.Application.Application.getInstance", MagicMock(return_value=mocked_application)):
        controller = CuraSceneController(objects_model, multi_build_plate_model)
        assert controller._calcMaxBuildPlate() == 2


def test_updateMaxBuildPlate(objects_model, multi_build_plate_model):
    with patch("UM.Application.Application.getInstance"):
        controller = CuraSceneController(objects_model, multi_build_plate_model)
        controller._calcMaxBuildPlate = MagicMock(return_value = 12)
        controller.updateMaxBuildPlate(SceneNode())

        # Check if that went well.
        multi_build_plate_model.setMaxBuildPlate.assert_called_once_with(12)

        # Move to a different active build plate
        controller.setActiveBuildPlate(5)

        # And check what happens if we move down again!
        controller._calcMaxBuildPlate = MagicMock(return_value=2)
        controller.updateMaxBuildPlate(SceneNode())
        assert controller._active_build_plate == 0  # We don't have any items anywhere, so default to 0


@pytest.mark.parametrize("real_tree", [True, False])
@pytest.mark.parametrize("support_present", [True, False])
def test_updateSupportMeshesBeforeDecoratorSignal(objects_model, multi_build_plate_model, mocked_application,
                                                 real_tree, support_present):
    node = CuraSceneNode(no_setting_override = True)
    decorator = MagicMock(spec = SettingOverrideDecorator)
    decorator.isSupportMesh.return_value = not support_present
    decorator.getStack().getProperty.return_value = support_present
    node.addDecorator(decorator)
    if real_tree:
        root = SceneNode()
        node.setParent(SceneNode(parent = root))
    else:
        root = MagicMock()
        root.callDecoration.return_value = None
        root.getAllChildren.return_value = [node]

    mocked_application.getController().getScene().getRoot.return_value = root
    global_stack = mocked_application.getGlobalContainerStack()
    global_stack.getProperty.return_value = not support_present
    definition = MagicMock()
    definition.serialize_to_dict.return_value = {}
    global_stack.definition.findDefinitions.return_value = [definition]
    with patch("UM.Application.Application.getInstance", return_value = mocked_application):
        controller = CuraSceneController(objects_model, multi_build_plate_model)
        controller.updateMaxBuildPlate()

    global_stack.definition.findDefinitions.assert_called_once_with(key = "support_meshes_present")
    assert definition.deserialize.call_args.args[0]["default_value"] is support_present


def test_sceneHasSupportMeshesFallsBackToStackWhenNoIsSupportMeshDecorator(objects_model, multi_build_plate_model, mocked_application):
    class _StackOnlyDecorator(SceneNodeDecorator):
        def __init__(self, stack):
            super().__init__()
            self._stack = stack

        def getStack(self):
            return self._stack

    root = SceneNode()
    stack = MagicMock()
    stack.getProperty = MagicMock(return_value = True)
    node = CuraSceneNode(no_setting_override = True)
    node.addDecorator(_StackOnlyDecorator(stack))
    node.setParent(root)

    mocked_application.getController().getScene().getRoot = MagicMock(return_value = root)
    with patch("UM.Application.Application.getInstance", MagicMock(return_value = mocked_application)):
        controller = CuraSceneController(objects_model, multi_build_plate_model)
        assert controller._sceneHasSupportMeshes() is True
        stack.getProperty.assert_called_once_with("support_mesh", "value")


def _addSetting(container, key, value):
    definition = SettingDefinition(key)
    definition.deserialize({"type": "bool", "label": key, "description": key, "default_value": False})
    instance = SettingInstance(definition, container)
    instance.setProperty("value", value)
    container.addInstance(instance)


@pytest.fixture
def shared_support_scene(objects_model, multi_build_plate_model, mocked_application):
    root = SceneNode()
    mocked_application.getController().getScene().getRoot.return_value = root
    with patch("UM.Application.Application.getInstance", return_value = mocked_application), \
            patch("cura.Settings.ExtruderManager.ExtruderManager.getInstance"):
        controller = CuraSceneController(objects_model, multi_build_plate_model)
        shared = ContainerStack("shared")
        defaults = InstanceContainer("defaults")
        _addSetting(defaults, "support_mesh", False)
        shared.addContainer(defaults)
        for _ in range(2):
            node = CuraSceneNode(parent = root, no_setting_override = True)
            decorator = SettingOverrideDecorator(force_update = False)
            decorator.getStack().setNextStack(shared)
            node.addDecorator(decorator)

        # The first child is visited after the other mesh has already read the shared default.
        yield controller, shared, root.getChildren()[0].callDecoration("getStack")


@pytest.mark.parametrize("unrelated_override", [False, True])
def test_sharedSupportDefaultIsReadOncePerScan(shared_support_scene, unrelated_override):
    controller, shared, first = shared_support_scene
    if unrelated_override:
        _addSetting(first.getTop(), "support_enable", True)
    with patch.object(shared, "getRawProperty", wraps = shared.getRawProperty) as lookup:
        assert controller._sceneHasSupportMeshes() is False
        assert sum(call.args == ("support_mesh", "value") for call in lookup.call_args_list) == 1
    shared.getTop().setProperty("support_mesh", "value", True)
    assert controller._sceneHasSupportMeshes() is True


def test_lazySupportOverrideAfterEmptyScan(shared_support_scene):
    controller, _, first = shared_support_scene
    user = first.getTop()
    assert controller._sceneHasSupportMeshes() is False

    setting = SettingDefinition("support_mesh")
    setting.deserialize({"type": "bool", "label": "Support", "description": "Support", "default_value": False})
    definition = DefinitionContainer("printer")
    user.setCachedValues({"support_mesh": "True"})
    assert user.getNumInstances() == 0
    with patch.object(user, "getDefinition", return_value = definition), \
            patch.object(definition, "findDefinitions", return_value = [setting]):
        assert controller._sceneHasSupportMeshes() is True


def test_localSupportOverrideTracksInstanceChanges(shared_support_scene):
    controller, _, first = shared_support_scene
    user = first.getTop()
    _addSetting(user, "support_mesh", False)
    _addSetting(user, "support_enable", False)
    support = user.getInstance("support_mesh")
    assert controller._sceneHasSupportMeshes() is False
    support.setProperty("value", True)
    assert controller._sceneHasSupportMeshes() is True
    support.setProperty("value", "=support_enable")
    assert controller._sceneHasSupportMeshes() is False
    user.setProperty("support_enable", "value", True)
    assert controller._sceneHasSupportMeshes() is True


def test_supportOverrideDuringNotification(shared_support_scene, mocked_application):
    controller, _, first = shared_support_scene
    scans = []

    # addInstance signals before inserting the new setting. A scan here must not cache a miss.
    def scanDuringAdd(*args):
        scans.append(controller._sceneHasSupportMeshes())

    first.getTop().propertyChanged.connect(scanDuringAdd)
    mocked_application.getMainThread.return_value = current_thread()
    with patch.object(Signal, "_app", mocked_application):
        _addSetting(first.getTop(), "support_mesh", True)
    first.getTop().propertyChanged.disconnect(scanDuringAdd)
    assert scans == [False]
    assert controller._sceneHasSupportMeshes() is True
    first.getTop().removeInstance("support_mesh", postpone_emit = True)
    assert controller._sceneHasSupportMeshes() is False


def test_inheritedSupportExpression(shared_support_scene):
    controller, shared, first = shared_support_scene
    _addSetting(shared.getTop(), "support_enable", False)
    _addSetting(first.getTop(), "support_enable", True)
    shared.getTop().setProperty("support_mesh", "value", "=support_enable")
    assert controller._sceneHasSupportMeshes() is True


def test_supportRestrictedToExtruder(shared_support_scene, mocked_application):
    controller, shared, first = shared_support_scene
    definition = DefinitionContainer("printer")
    setting = MagicMock(value = False, limit_to_extruder = "0", settable_per_extruder = True)
    shared.replaceContainer(0, definition, postpone_emit = True)
    extruder = MagicMock()
    extruder.getProperty.return_value = True
    mocked_application.getGlobalContainerStack().extruderList = [extruder]
    with patch.object(definition, "findDefinitions", return_value = [setting]):
        assert controller._sceneHasSupportMeshes() is True
        extruder.getProperty.return_value = False
        _addSetting(first.getTop(), "support_mesh", True)
        first.getTop().getInstance("support_mesh").resetState()
        assert controller._sceneHasSupportMeshes() is False


def test_inheritedSupportProviderUsesObjectContext(shared_support_scene):
    controller, shared, first = shared_support_scene

    class ContextContainer(InstanceContainer):
        def getProperty(self, key, property_name, context = None):
            if key == "support_mesh" and property_name == "value":
                return context.rootStack() is first
            return super().getProperty(key, property_name, context)

    inherited = ContainerStack("inherited")
    inherited.addContainer(ContextContainer("per_object"))
    shared.setNextStack(inherited)
    shared.replaceContainer(0, InstanceContainer("empty"))
    assert controller._sceneHasSupportMeshes() is True


def test_calcMaxBuildPlateRealSceneTree(objects_model, multi_build_plate_model, mocked_application):
    root = SceneNode()
    for bp in (0, 3, 1):
        child = SceneNode()
        child.addDecorator(SliceableObjectDecorator())
        child.addDecorator(BuildPlateDecorator(bp))
        child.setParent(root)

    mocked_application.getController().getScene().getRoot = MagicMock(return_value = root)
    with patch("UM.Application.Application.getInstance", MagicMock(return_value = mocked_application)):
        controller = CuraSceneController(objects_model, multi_build_plate_model)
        assert controller._calcMaxBuildPlate() == 3
