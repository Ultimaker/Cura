import xml.etree.ElementTree as ET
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
    read_only = createXmlMaterialProfile("locked")

    material_1.getMetaData()["base_file"] = "herpderp"
    material_2.getMetaData()["base_file"] = "herpderp"
    read_only.getMetaData()["base_file"] = "herpderp"

    container_registry = MagicMock()
    container_registry.isReadOnly.side_effect = lambda container_id: container_id == read_only.getId()
    container_registry.findInstanceContainers.return_value = [material_1, material_2, read_only]

    with patch("UM.Settings.ContainerRegistry.ContainerRegistry.getInstance", MagicMock(return_value = container_registry)):
        material_1.setName("beep!")

    assert material_1.getName() == "beep!"
    assert material_2.getName() == "beep!"
    assert read_only.getName() != "beep!"
    container_registry.findInstanceContainers.assert_called_once_with(base_file = "herpderp")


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


def test_serializeCachedVariants():
    base = createXmlMaterialProfile("petg")
    machine = createXmlMaterialProfile("petg_printer")
    nozzle = createXmlMaterialProfile("petg_printer_nozzle")
    for profile in (base, machine, nozzle):
        profile.getMetaData().update({"base_file": "petg", "definition": "printer", "reserialize_settings": {}})
    base.getMetaData()["definition"] = "fdmprinter"
    nozzle.getMetaData()["variant_name"] = "AA 0.4"

    temperature = MagicMock(value = 240)
    temperature.definition.key = "default_material_print_temperature"
    machine.setCachedValues({"default_material_print_temperature": "240.0", "retraction_amount": "6"})
    nozzle.setCachedValues({"default_material_print_temperature": "245", "retraction_amount": "6"})

    with patch("UM.Settings.ContainerRegistry.ContainerRegistry.getInstance") as registry, \
            patch("cura.PrinterOutput.FormatMaps.FormatMaps.getProductIdMap", return_value = {}), \
            patch.object(base, "findInstances", return_value = [temperature]), \
            patch.object(base, "getDefinition") as definition:
        definition.return_value.findDefinitions.return_value = [MagicMock(type = "float")]
        registry.return_value.findInstanceContainers.return_value = [base, machine, nozzle]
        registry.return_value.findDefinitionContainersMetadata.return_value = [{}]
        root = ET.fromstring(base.serialize())

    ns = {"": "http://www.ultimaker.com/material"}
    assert root.findtext("settings/setting[@key='print temperature']", namespaces = ns) == "240"
    assert [(s.get("key"), s.text) for s in root.findall("settings/machine/setting", ns)] == [("retraction amount", "6")]
    assert [(s.get("key"), s.text) for s in root.findall("settings/machine/hotend/setting", ns)] == [("print temperature", "245")]
