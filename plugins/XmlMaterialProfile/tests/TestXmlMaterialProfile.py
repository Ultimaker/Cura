from unittest.mock import patch, MagicMock

from UM.Qt.QtApplication import QtApplication  # QtApplication import is required, even though it isn't used.

import pytest
import XmlMaterialProfile

def createXmlMaterialProfile(material_id):
    try:
        return XmlMaterialProfile.XmlMaterialProfile.XmlMaterialProfile(material_id)
    except AttributeError:
        return XmlMaterialProfile.XmlMaterialProfile(material_id)


def test_setName():
    material_1 = createXmlMaterialProfile("herpderp")
    material_2 = createXmlMaterialProfile("OMGZOMG")

    material_1.getMetaData()["base_file"] = "herpderp"
    material_2.getMetaData()["base_file"] = "herpderp"

    container_registry = MagicMock()
    container_registry.isReadOnly = MagicMock(return_value = False)
    container_registry.findInstanceContainers = MagicMock(return_value = [material_1, material_2])

    with patch("UM.Settings.ContainerRegistry.ContainerRegistry.getInstance", MagicMock(return_value = container_registry)):
        material_1.setName("beep!")

    assert material_1.getName() == "beep!"
    assert material_2.getName() == "beep!"


def test_setDirty():
    material_1 = createXmlMaterialProfile("herpderp")
    material_2 = createXmlMaterialProfile("OMGZOMG")

    material_1.getMetaData()["base_file"] = "herpderp"
    material_2.getMetaData()["base_file"] = "herpderp"

    container_registry = MagicMock()
    container_registry.isReadOnly = MagicMock(return_value=False)
    container_registry.findContainers = MagicMock(return_value=[material_1, material_2])

    # Sanity check. Since we did a hacky thing to set the metadata, the container should not be dirty.
    # But this test assumes that it works like that, so we need to validate that.
    assert not material_1.isDirty()
    assert not material_2.isDirty()

    with patch("UM.Settings.ContainerRegistry.ContainerRegistry.getInstance", MagicMock(return_value=container_registry)):
        material_2.setDirty(True)

    assert material_1.isDirty()
    assert material_2.isDirty()

    # Setting the base material dirty does not set it's child as dirty.
    with patch("UM.Settings.ContainerRegistry.ContainerRegistry.getInstance", MagicMock(return_value=container_registry)):
        material_1.setDirty(False)

    assert not material_1.isDirty()
    assert material_2.isDirty()


def test_serializeNonBaseMaterial():
    material_1 = createXmlMaterialProfile("herpderp")
    material_1.getMetaData()["base_file"] = "omgzomg"

    container_registry = MagicMock()
    container_registry.isReadOnly = MagicMock(return_value=False)
    container_registry.findContainers = MagicMock(return_value=[material_1])

    with patch("UM.Settings.ContainerRegistry.ContainerRegistry.getInstance", MagicMock(return_value=container_registry)):
        with pytest.raises(NotImplementedError):
            # This material is not a base material, so it can't be serialized!
            material_1.serialize()


_SAMPLE_MATERIAL_XML = """<?xml version="1.0" encoding="UTF-8"?>
<fdmmaterial xmlns="http://www.ultimaker.com/material" xmlns:cura="http://www.ultimaker.com/cura" version="1.3">
  <metadata>
    <name>
      <brand>Generic</brand>
      <material>PLA</material>
      <color>Blue</color>
    </name>
    <GUID>12345678-1234-1234-1234-1234567890ab</GUID>
    <version>1</version>
    <color_code>#0000ff</color_code>
    <description>Sample PLA</description>
    <adhesion_info>Use glue</adhesion_info>
  </metadata>
  <properties>
    <density>1.24</density>
    <diameter>1.75</diameter>
  </properties>
  <settings>
    <setting key="print temperature">205</setting>
    <setting key="heated bed temperature">60</setting>
    <setting key="hardware compatible">yes</setting>
    <cura:setting key="retraction_enable">yes</cura:setting>
    <machine>
      <machine_identifier manufacturer="Ultimaker B.V." product="Ultimaker S5"/>
      <setting key="print temperature">210</setting>
      <setting key="hardware compatible">yes</setting>
      <hotend id="AA 0.4">
        <setting key="print temperature">215</setting>
        <setting key="hardware compatible">no</setting>
      </hotend>
    </machine>
  </settings>
</fdmmaterial>
"""


@pytest.mark.parametrize("xml, xml_version", [
    (_SAMPLE_MATERIAL_XML, "1.3"),
    (_SAMPLE_MATERIAL_XML.replace(' version="1.3"', ""), "1.2"),  # Missing version attribute defaults to 1.2.
    # Text that looks like the root element, but isn't.
    ('<!-- <fdmmaterial version="1.2"> --><fdmmaterial version="1.3"/>', "1.3"),
    ('<?note <fdmmaterial version="1.2">?><fdmmaterial version="1.3"/>', "1.3"),
    # Less common, but valid ways to write the root element.
    ('<fdmmaterial note="a > b" version="1.3"/>', "1.3"),
    ('<fdmmaterial note=" version=\'1.2\'" version="1.3"/>', "1.3"),
    ('<fdmmaterial version="1&#46;3"/>', "1.3"),
])
def test_getVersionFromSerialized(xml, xml_version):
    cls = createXmlMaterialProfile("ver_test").__class__
    assert cls.getVersionFromSerialized(xml) == cls.Version * 1000000 + cls.xmlVersionToSettingVersion(xml_version)


@pytest.mark.parametrize("xml", [
    _SAMPLE_MATERIAL_XML[:len(_SAMPLE_MATERIAL_XML) // 2],
    _SAMPLE_MATERIAL_XML.replace("</metadata>", "</metadat>"),
    "",
])
def test_deserializeCorruptMaterial(xml):
    # Importing a material must fail if the file is corrupt, rather than resulting in an empty material.
    upgrade_manager = MagicMock()
    upgrade_manager.updateFilesData = MagicMock(return_value = None)  # Nothing to upgrade.
    with patch("UM.VersionUpgradeManager.VersionUpgradeManager.getInstance", MagicMock(return_value = upgrade_manager)):
        with pytest.raises(Exception):
            createXmlMaterialProfile("corrupt").deserialize(xml)


def test_deserialize_and_deserializeMetadata_isolate_derived_metadata():
    profile = createXmlMaterialProfile("generic_pla_175")
    cls = profile.__class__

    added = []
    registry = MagicMock()
    registry.findDefinitionContainersMetadata.side_effect = lambda id=None, **kw: (
        [{"id": "ultimaker_s5", "manufacturer": "Ultimaker B.V."}] if id == "ultimaker_s5" else []
    )
    registry.findInstanceContainersMetadata.return_value = []
    registry.isLoaded.return_value = False
    registry.isReadOnly.return_value = False
    registry.addContainer.side_effect = lambda c: added.append(c) or True

    with patch("UM.Settings.ContainerRegistry.ContainerRegistry.getInstance", return_value=registry), \
         patch("cura.PrinterOutput.FormatMaps.FormatMaps.getProductIdMap", return_value={"Ultimaker S5": ["ultimaker_s5"]}), \
         patch.object(cls, "_updateSerialized", side_effect=lambda s, *a, **kw: s):
        metadata_list = cls.deserializeMetadata(_SAMPLE_MATERIAL_XML, "generic_pla_175")
        assert len(metadata_list) == 3
        assert metadata_list[0]["id"] == "generic_pla_175"
        assert metadata_list[0]["approximate_diameter"] == "2"
        assert metadata_list[1]["id"] == "generic_pla_175_ultimaker_s5"
        assert metadata_list[1]["compatible"] is True
        assert metadata_list[2]["id"] == "generic_pla_175_ultimaker_s5_AA_0.4"
        assert metadata_list[2]["compatible"] is False

        profile.deserialize(_SAMPLE_MATERIAL_XML)
        assert len(added) == 2
        assert profile._cached_values["default_material_print_temperature"] == "205"
        assert profile._cached_values["retraction_enable"] is True
        assert added[0]._cached_values["default_material_print_temperature"] == "210"
        assert added[1]._cached_values["default_material_print_temperature"] == "215"
        # Mutating properties on derived container must not leak to base container
        added[0].getMetaData()["properties"]["density"] = "9.99"
        assert profile.getMetaData()["properties"]["density"] == "1.24"


def test_deserialize_curaSettingTakesPrecedence():
    # If a file has both the standard and the Cura-specific version of a setting, the Cura-specific one must be used even
    # if it's listed first.
    settings = '<cura:setting key="default_material_print_temperature">{cura}</cura:setting><setting key="print temperature">1</setting>'
    xml = (_SAMPLE_MATERIAL_XML.split("<settings>")[0] + "<settings>"
           + settings.format(cura = 201) + '<machine><machine_identifier manufacturer="Ultimaker B.V." product="Ultimaker S5"/>'
           + settings.format(cura = 202) + '<hotend id="AA 0.4">' + settings.format(cura = 203) + '</hotend></machine></settings></fdmmaterial>')
    profile = createXmlMaterialProfile("generic_pla")

    registry = MagicMock()
    registry.findDefinitionContainersMetadata = MagicMock(return_value = [{"id": "ultimaker_s5"}])
    registry.isLoaded = MagicMock(return_value = False)
    with patch("UM.Settings.ContainerRegistry.ContainerRegistry.getInstance", return_value = registry), \
         patch("cura.PrinterOutput.FormatMaps.FormatMaps.getProductIdMap", return_value = {"Ultimaker S5": ["ultimaker_s5"]}), \
         patch.object(profile.__class__, "_updateSerialized", side_effect = lambda s, *args, **kwargs: s):
        profile.deserialize(xml)

    derived = [call.args[0] for call in registry.addContainer.call_args_list]
    assert [container._cached_values["default_material_print_temperature"] for container in [profile] + derived] == ["201", "202", "203"]
