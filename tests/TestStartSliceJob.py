# Copyright (c) 2025 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

from unittest.mock import MagicMock, patch
import numpy

from UM.Math.Matrix import Matrix
from UM.Math.Vector import Vector
from UM.Mesh.MeshData import MeshData
from UM.Scene.SceneNode import SceneNode
from UM.Settings.SettingRelation import RelationType

from plugins.CuraEngineBackend.StartSliceJob import StartSliceJob, StartJobResult
from cura.Scene.CuraSceneNode import CuraSceneNode


class _FakeMessage:
    def __init__(self):
        self._sub = {}
        self._rep = {}

    def getMessage(self, name):
        if name not in self._sub:
            self._sub[name] = _FakeMessage()
        return self._sub[name]

    def addRepeatedMessage(self, name):
        msg = _FakeMessage()
        self._rep.setdefault(name, []).append(msg)
        return msg


class _FakeNodeDef:
    def __init__(self, key):
        self.key = key
        self.relations = []


class _FakeRelation:
    def __init__(self, target, role="value", rel_type=RelationType.RequiredByTarget):
        self.target = target
        self.role = role
        self.type = rel_type


def test_add_relations_handles_diamonds_and_cycles():
    """_addRelations must avoid exponential diamond traversal and terminate on cycles."""
    # Build a 20-level diamond DAG (would do 2^20 = 1M visits without a visited check) + a back-edge cycle.
    levels = [(_FakeNodeDef(f"a_{i}"), _FakeNodeDef(f"b_{i}")) for i in range(20)]
    root = _FakeNodeDef("root")
    root.relations = [_FakeRelation(levels[0][0]), _FakeRelation(levels[0][1])]
    for i in range(19):
        a, b = levels[i]
        na, nb = levels[i + 1]
        a.relations = [_FakeRelation(na), _FakeRelation(nb)]
        b.relations = [_FakeRelation(na), _FakeRelation(nb)]
    # Add cycle back to root and an unrelated role/type that must be ignored.
    ignored_role = _FakeNodeDef("ignored_role")
    ignored_type = _FakeNodeDef("ignored_type")
    limit_target = _FakeNodeDef("limit_target")
    levels[-1][0].relations = [
        _FakeRelation(root),
        _FakeRelation(ignored_role, role="enabled"),
        _FakeRelation(ignored_type, role="value", rel_type=RelationType.RequiresTarget),
        _FakeRelation(limit_target, role="limit_to_extruder"),
    ]

    with patch("plugins.CuraEngineBackend.StartSliceJob.CuraApplication.getInstance", return_value=MagicMock()):
        job = StartSliceJob(_FakeMessage())

    found = {"root"}
    job._addRelations(found, root.relations)

    assert len(found) == 1 + 40 + 1  # root + 20*2 diamond nodes + limit_target
    assert "limit_target" in found
    assert "ignored_role" not in found
    assert "ignored_type" not in found


def test_mesh_transform_matches_reference_y_up_to_z_up():
    """Fused Y-up->Z-up transform must produce exact vertices for flat and indexed meshes without mutating source."""
    src_verts = numpy.array([
        [1.0, 2.0, 3.0],
        [-4.5, 0.25, 7.5],
        [10.0, -3.0, 2.25],
    ], dtype=numpy.float32)
    src_verts_backup = src_verts.copy()
    indices = numpy.array([[0, 2, 1]], dtype=numpy.int32)
    uvs = numpy.array([[0.1, 0.2], [0.3, 0.4], [0.5, 0.6]], dtype=numpy.float32)

    mat = Matrix()
    mat.setByRotationAxis(0.65, Vector(0.0, 1.0, 0.0))
    mat.translate(Vector(12.5, -4.0, 8.25))

    # Compute reference result using the original 2-step formula
    rot_scale_ref = mat.getTransposed().getData()[0:3, 0:3]
    translate_ref = mat.getData()[:3, 3]
    expected = src_verts.dot(rot_scale_ref) + translate_ref
    expected[:, [1, 2]] = expected[:, [2, 1]]
    expected[:, 1] *= -1

    def make_node(md, name):
        node = CuraSceneNode(no_setting_override=True, name=name)
        node.setMeshData(md)
        node.setTransformation(mat)
        node.callDecoration = lambda fn, *a, **kw: (
            True if fn == "isSliceable" else
            0 if fn == "getBuildPlateNumber" else
            False if fn in ("isNonPrintingMesh", "isAntiOverhangMesh", "isGroup") else
            "0" if fn == "getActiveExtruderPosition" else
            None
        )
        return node

    root = SceneNode()
    make_node(MeshData(vertices=src_verts), "flat").setParent(root)
    make_node(MeshData(vertices=src_verts, indices=indices, uvs=uvs), "indexed").setParent(root)

    settings_values = {
        "print_sequence": "all_at_once",
        "machine_start_gcode": "; {material_bed_temperature}\nM109 S{material_print_temperature_layer_0}\n",
        "material_bed_temp_prepend": True,
        "material_print_temp_prepend": True,
        "material_bed_temperature": 60,
        "material_print_temperature": 200,
        "speed_travel": 150,
        "extruder_nr": 0,
    }
    mock_stack = MagicMock()
    mock_stack.getAllKeys.return_value = list(settings_values.keys())
    mock_stack.getProperty.side_effect = lambda k, p, *a, **kw: (
        settings_values.get(k, 0) if p == "value" else
        "-1" if p == "limit_to_extruder" else
        True
    )
    mock_stack.getBottom.return_value = mock_stack
    mock_stack.getNextStack.return_value = mock_stack
    mock_stack.getMetaDataEntry.side_effect = lambda k, default=None: 0 if k == "position" else default
    mock_stack.isEnabled = True
    mock_stack.findContainer.return_value = None
    mock_stack.extruderList = [mock_stack]
    mock_stack.quality.getMetaDataEntry.return_value = "Standard"
    mock_stack.qualityChanges.getMetaDataEntry.return_value = "Custom"
    mock_stack.material.getMetaDataEntry.return_value = "PLA"

    app_mock = MagicMock()
    app_mock.getController().getScene().getRoot.return_value = root
    app_mock.getGlobalContainerStack.return_value = mock_stack
    app_mock.getBuildVolume().hasErrors.return_value = False
    app_mock.getMachineErrorChecker().needToWaitForResult = False
    app_mock.getMachineErrorChecker().hasError = False
    app_mock.getMachineManager().variantBuildplateCompatible = True
    app_mock.getMachineManager().variantBuildplateUsable = True
    app_mock.getCuraAPI().account = None
    app_mock.getBackendPlugins.return_value = []
    app_mock.getPreferences().getValue.return_value = "{}"
    app_mock.getPrintInformation().jobName = "test_job"

    ext_mgr = MagicMock()
    ext_mgr.getActiveExtruderStacks.return_value = [mock_stack]

    slice_msg = _FakeMessage()
    with patch("plugins.CuraEngineBackend.StartSliceJob.CuraApplication.getInstance", return_value=app_mock), \
         patch("plugins.CuraEngineBackend.StartSliceJob.ExtruderManager.getInstance", return_value=ext_mgr), \
         patch("plugins.CuraEngineBackend.StartSliceJob.QCoreApplication.processEvents"):
        job = StartSliceJob(slice_msg)
        job.setBuildPlate(0)
        job.run()

    assert job.getResult() == StartJobResult.Finished
    objs = slice_msg._rep["object_lists"][0]._rep["objects"]
    assert len(objs) == 2

    # Flat mesh vertices match reference exactly and do not alias/mutate source buffer
    numpy.testing.assert_allclose(objs[0].vertices, expected, rtol=0, atol=1e-6)
    assert objs[0].vertices.dtype == numpy.float32
    numpy.testing.assert_array_equal(src_verts, src_verts_backup)

    # Indexed mesh vertices and UV coordinates match reference
    numpy.testing.assert_allclose(objs[1].vertices, expected[indices.ravel()], rtol=0, atol=1e-6)
    numpy.testing.assert_array_equal(objs[1].uv_coordinates, uvs.ravel())

    # Global settings start-gcode comment stripping & temp prepend detection
    global_settings = {s.name: s.value for s in slice_msg._sub["global_settings"]._rep["settings"]}
    assert global_settings["material_bed_temp_prepend"] == b"True"   # only appeared in comment
    assert global_settings["material_print_temp_prepend"] == b"False"  # appeared outside comment
