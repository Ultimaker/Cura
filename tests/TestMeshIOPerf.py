# Copyright (c) 2025 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import importlib
import json
import re
from unittest.mock import MagicMock, patch

import numpy
import trimesh

from UM.Mesh.MeshData import calculateNormalsFromIndexedVertices
from plugins.TrimeshReader.TrimeshReader import TrimeshReader
from plugins.AMFReader.AMFReader import AMFReader
from plugins.GCodeWriter.GCodeWriter import GCodeWriter


def test_trimesh_and_amf_toMeshData_match_reference():
    mesh = trimesh.creation.box(extents=(10.0, 20.0, 30.0))

    # Reference implementation
    expected_vertices = numpy.asarray([mesh.vertices[i] for f in mesh.faces for i in f], dtype=numpy.float32)
    expected_indices = numpy.arange(len(mesh.faces) * 3, dtype=numpy.int32).reshape((-1, 3))
    expected_normals = calculateNormalsFromIndexedVertices(expected_vertices, expected_indices, len(mesh.faces))

    for reader in (TrimeshReader(), AMFReader()):
        md = reader._toMeshData(mesh, "box.ply")
        numpy.testing.assert_array_equal(md.getVertices(), expected_vertices)
        numpy.testing.assert_array_equal(md.getIndices(), expected_indices)
        numpy.testing.assert_allclose(md.getNormals(), expected_normals, rtol=0, atol=1e-6)
        assert md.getFileName() == "box.ply"

    # Empty mesh edge case
    empty_mesh = trimesh.Trimesh(vertices=numpy.empty((0, 3)), faces=numpy.empty((0, 3), dtype=numpy.int32))
    for reader in (TrimeshReader(), AMFReader()):
        md = reader._toMeshData(empty_mesh, "empty.ply")
        assert md.getVertices().shape == (0, 3)
        assert md.getIndices().shape == (0, 3)
        assert md.getNormals().shape == (0, 3)


def test_trimesh_and_amf_toMeshData_zero_area_faces_get_zero_normals():
    # A zero-area face has no direction. Its normal must be zero, like in the STL, OBJ and 3MF readers, and never NaN.
    mesh = trimesh.Trimesh(
        vertices = [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [2.0, 0.0, 0.0]],
        faces = [[0, 1, 2], [0, 1, 3], [0, 1, 1]],  # Regular, collinear corners, repeated corner.
        process = False)
    expected_normals = [[0.0, 0.0, 1.0]] * 3 + [[0.0, 0.0, 0.0]] * 6

    for reader in (TrimeshReader(), AMFReader()):
        md = reader._toMeshData(mesh, "degenerate.ply")
        assert md.getFaceCount() == 3  # The faces themselves are kept.
        numpy.testing.assert_array_equal(md.getNormals(), expected_normals)


def test_three_mf_reader_vertex_and_uv_buffer_parsing():
    ThreeMFReaderMod = importlib.import_module("plugins.3MFReader.ThreeMFReader")
    ThreeMFReader = ThreeMFReaderMod.ThreeMFReader

    src_verts = numpy.array([[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [0.0, 10.0, 0.0]], dtype=numpy.float32)
    src_uvs = numpy.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]], dtype=numpy.float32)

    class _FakeSavitarMesh:
        def getFlatVerticesAsBytes(self):
            return src_verts.tobytes()

        def getUVCoordinatesPerVertexAsBytes(self, scene):
            return src_uvs.tobytes()

        def getTexturePath(self, scene):
            return ""

    class _FakeSavitarNode:
        def getName(self): return "tri"
        def getId(self): return 1
        def getComponentPath(self): return ""
        def getTransformation(self): return ""
        def getMeshData(self): return _FakeSavitarMesh()
        def getChildren(self): return []
        def getSettings(self): return {}

    app_mock = MagicMock()
    app_mock.getMultiBuildPlateModel().activeBuildPlate = 0
    app_mock.getGlobalContainerStack.return_value = None

    from cura.Scene.CuraSceneNode import CuraSceneNode
    with patch.object(ThreeMFReaderMod.CuraApplication, "getInstance", return_value=app_mock), \
         patch.object(ThreeMFReaderMod, "CuraSceneNode", lambda *a, **kw: CuraSceneNode(no_setting_override=True)), \
         patch.object(ThreeMFReaderMod, "ConvexHullDecorator", side_effect=Exception("skip")):
        node = ThreeMFReader._convertSavitarNodeToUMNode(_FakeSavitarNode(), "tri.3mf")

    assert node is not None
    md = node.getMeshData()
    numpy.testing.assert_array_equal(md.getVertices(), src_verts)
    assert md.getVertices().dtype == numpy.float32
    assert md.getVertices().shape == (3, 3)
    numpy.testing.assert_array_equal(md.getUVCoordinates(), src_uvs)
    assert md.getUVCoordinates().dtype == numpy.float32
    assert md.getUVCoordinates().shape == (3, 2)


def test_three_mf_writer_getPluginPackageMetadata_handles_strings_and_objects():
    ThreeMFWriterMod = importlib.import_module("plugins.3MFWriter.ThreeMFWriter")
    ThreeMFWriter = ThreeMFWriterMod.ThreeMFWriter

    class _CustomObj:
        def __str__(self):
            return "PLUGIN::ObjPlugin@2.3.4::custom_val"

    values = {
        "int_setting": 42,
        "float_setting": 0.2,
        "bool_setting": True,
        "none_setting": None,
        "plain_str": "gyroid",
        "plugin_str": "PLUGIN::StrPlugin@1.0.0::val",
        "plugin_obj": _CustomObj(),
    }

    container = MagicMock()
    container.getAllKeys.return_value = list(values.keys())
    container.getProperty.side_effect = lambda k, p, *a, **kw: values[k]

    global_stack = MagicMock()
    global_stack.getAllKeys.return_value = list(values.keys())
    global_stack.getProperty.side_effect = lambda k, p, *a, **kw: values[k]
    global_stack.getContainers.return_value = [container]
    global_stack.extruderList = []

    app_mock = MagicMock()
    app_mock.getMachineManager().activeMachine = global_stack
    app_mock.getPackageManager().getInstalledPackageInfo.side_effect = lambda pid: {
        "display_name": pid,
        "package_version": "1.0.0",
        "sdk_version_semver": "8.0.0",
    }

    with patch.object(ThreeMFWriterMod.CuraApplication, "getInstance", return_value=app_mock):
        result = ThreeMFWriter._getPluginPackageMetadata()

    ids = {entry["id"] for entry in result}
    assert ids == {"StrPlugin", "ObjPlugin"}


def test_gcode_writer_serialiseSettings_matches_reference():
    profile_text = "key1 = a\\b\\c\nkey2 = line1\r\nline2\n"
    writer = GCodeWriter()
    writer._application = MagicMock()

    stack = MagicMock()
    stack.definition.getId.return_value = "fdmprinter"
    stack.quality.getMetaDataEntry.return_value = "normal"
    stack.qualityChanges.getId.return_value = "qc_1"
    stack.extruderList = []

    merged = MagicMock()
    merged.getMetaDataEntry.return_value = "quality_changes"
    merged.serialize.return_value = profile_text
    merged.getAllKeys.return_value = {"layer_height"}

    ct_mock = MagicMock()
    ct_mock.machines = {"fdmprinter": MagicMock(quality_definition="fdmprinter")}

    with patch("plugins.GCodeWriter.GCodeWriter.ContainerTree.getInstance", return_value=ct_mock), \
         patch("plugins.GCodeWriter.GCodeWriter.InstanceContainer.createMergedInstanceContainer", return_value=merged):
        output = writer._serialiseSettings(stack)

    # Verify exact match with original regex + 80-char chunking behavior
    prefix = f";SETTING_{GCodeWriter.version} "
    raw_json = json.dumps({"global_quality": profile_text})
    pattern = re.compile("|".join(GCodeWriter.escape_characters.keys()))
    expected_escaped = pattern.sub(lambda m: GCodeWriter.escape_characters[re.escape(m.group(0))], raw_json)
    expected_output = ""
    for pos in range(0, len(expected_escaped), 80 - len(prefix)):
        expected_output += prefix + expected_escaped[pos: pos + 80 - len(prefix)] + "\n"

    assert output == expected_output
