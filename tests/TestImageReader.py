# Copyright (c) 2025 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import math
from unittest.mock import MagicMock, patch

import numpy
from PyQt6.QtGui import QImage, qRed, qGreen, qBlue, qAlpha

from cura.Scene.CuraSceneNode import CuraSceneNode
from plugins.ImageReader.ImageReader import ImageReader


def _reference_heights(img: QImage, height_from_base: float, base_height: float, lighter_is_higher: bool, use_transparency_model: bool, transmittance_1mm: float) -> numpy.ndarray:
    width = img.width()
    height = img.height()
    h = numpy.zeros((height, width), dtype=numpy.float32)
    for x in range(width):
        for y in range(height):
            qrgb = img.pixel(x, y)
            if use_transparency_model:
                h[y, x] = (
                    0.299 * math.pow(qRed(qrgb) / 255.0, 2.2)
                    + 0.587 * math.pow(qGreen(qrgb) / 255.0, 2.2)
                    + 0.114 * math.pow(qBlue(qrgb) / 255.0, 2.2)
                )
            else:
                h[y, x] = (0.212655 * qRed(qrgb) + 0.715158 * qGreen(qrgb) + 0.072187 * qBlue(qrgb)) / 255.0
    if lighter_is_higher == use_transparency_model:
        h = 1.0 - h
    if use_transparency_model:
        divisor = 1.0 / math.log(transmittance_1mm / 100.0)
        min_lum = (transmittance_1mm / 100.0) ** height_from_base
        for y, x in numpy.ndindex(h.shape):
            h[y, x] = base_height + divisor * math.log(min_lum + (1.0 - min_lum) * h[y, x])
    else:
        h *= height_from_base
        h += base_height
    if img.hasAlphaChannel():
        for x in range(width):
            for y in range(height):
                h[y, x] *= qAlpha(img.pixel(x, y)) / 255.0
    return h


def test_image_reader_matches_reference_standard_and_transparency(tmp_path):
    # Odd width (7x5) with alpha channel to verify stride handling, alpha scaling, and exact face count
    w, h = 7, 5
    arr = numpy.zeros((h, w, 4), dtype=numpy.uint8)
    for y in range(h):
        for x in range(w):
            arr[y, x] = [(x * 37) % 256, (y * 59) % 256, ((x + y) * 29) % 256, 128 + (x * 15)]
    img = QImage(arr.data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
    img_path = str(tmp_path / "sample.png")
    assert img.save(img_path)

    with patch("plugins.ImageReader.ImageReader.ImageReaderUI", MagicMock()):
        reader = ImageReader()

    for use_trans in (False, True):
        for lighter in (True, False):
            with patch("plugins.ImageReader.ImageReader.SceneNode", lambda: CuraSceneNode(no_setting_override=True)):
                node = reader._generateSceneNode(img_path, 20.0, 2.5, 0.5, 0, 512, lighter, use_trans, 50.0)
            md = node.getMeshData()
            expected_faces = 2 * (h - 1) * (w - 1) + 4 * ((w - 1) + (h - 1)) + 2
            assert md.getFaceCount() == expected_faces
            assert md.getVertexCount() == expected_faces * 3

            # Verify heightmap top quad Y-values match the pixel-by-pixel reference formula
            ref_h = _reference_heights(QImage(img_path), 2.5, 0.5, lighter, use_trans, 50.0)
            quads = md.getVertices()[:2 * (h - 1) * (w - 1) * 3].reshape((h - 1, w - 1, 6, 3))
            numpy.testing.assert_allclose(quads[:, :, 0, 1], ref_h[:-1, :-1], rtol=1e-5, atol=1e-5)
            numpy.testing.assert_allclose(quads[:, :, 1, 1], ref_h[1:, :-1], rtol=1e-5, atol=1e-5)
            numpy.testing.assert_allclose(quads[:, :, 2, 1], ref_h[1:, 1:], rtol=1e-5, atol=1e-5)
            numpy.testing.assert_allclose(quads[:, :, 4, 1], ref_h[:-1, 1:], rtol=1e-5, atol=1e-5)
