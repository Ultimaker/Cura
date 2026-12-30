from unittest.mock import patch

from UM.Math.Polygon import Polygon
from cura.HitChecker import HitChecker
from cura.OneAtATimeIterator import OneAtATimeIterator
from cura.Scene.CuraSceneNode import CuraSceneNode


def test_anyTwoNodesBlockEachOther_True():
    node1 = CuraSceneNode(no_setting_override=True)
    node2 = CuraSceneNode(no_setting_override=True)
    # node1 and node2 block each other
    hit_map = {
        node1: {node1: 0, node2: 1},
        node2: {node1: 1, node2: 0}
    }

    with patch.object(HitChecker, "_buildHitMap", return_value=hit_map):
        hit_checker = HitChecker([node1, node2])
        assert hit_checker.anyTwoNodesBlockEachOther([node1, node2])
        assert hit_checker.anyTwoNodesBlockEachOther([node2, node1])


def test_anyTwoNodesBlockEachOther_False():
    node1 = CuraSceneNode(no_setting_override=True)
    node2 = CuraSceneNode(no_setting_override=True)
    # node1 blocks node2, but node2 doesn't block node1
    hit_map = {
        node1: {node1: 0, node2: 1},
        node2: {node1: 0, node2: 0}
    }

    with patch.object(HitChecker, "_buildHitMap", return_value=hit_map):
        hit_checker = HitChecker([node1, node2])
        assert not hit_checker.anyTwoNodesBlockEachOther([node1, node2])
        assert not hit_checker.anyTwoNodesBlockEachOther([node2, node1])


def test_canPrintBefore():
    node1 = CuraSceneNode(no_setting_override=True)
    node2 = CuraSceneNode(no_setting_override=True)
    node3 = CuraSceneNode(no_setting_override=True)
    # nodes can be printed only in order node1 -> node2 -> node3
    hit_map = {
        node1: {node1: 0, node2: 0, node3: 0},
        node2: {node1: 1, node2: 0, node3: 0},
        node3: {node1: 1, node2: 1, node3: 0},
    }

    with patch.object(HitChecker, "_buildHitMap", return_value=hit_map):
        hit_checker = HitChecker([node1, node2, node3])

        assert hit_checker.canPrintBefore(node1, [node2])
        assert hit_checker.canPrintBefore(node1, [node3])
        assert hit_checker.canPrintBefore(node1, [node2, node3])
        assert hit_checker.canPrintBefore(node1, [node3, node2])

        assert hit_checker.canPrintBefore(node2, [node3])
        assert not hit_checker.canPrintBefore(node2, [node1])
        assert not hit_checker.canPrintBefore(node2, [node1, node3])
        assert not hit_checker.canPrintBefore(node2, [node3, node1])

        assert not hit_checker.canPrintBefore(node3, [node1])
        assert not hit_checker.canPrintBefore(node3, [node2])
        assert not hit_checker.canPrintBefore(node3, [node1, node2])
        assert not hit_checker.canPrintBefore(node3, [node2, node1])


def test_canPrintAfter():
    node1 = CuraSceneNode(no_setting_override=True)
    node2 = CuraSceneNode(no_setting_override=True)
    node3 = CuraSceneNode(no_setting_override=True)
    
    # nodes can be printed only in order node1 -> node2 -> node3
    hit_map = {
        node1: {node1: 0, node2: 0, node3: 0},
        node2: {node1: 1, node2: 0, node3: 0},
        node3: {node1: 1, node2: 1, node3: 0},
    }

    with patch.object(HitChecker, "_buildHitMap", return_value=hit_map):
        hit_checker = HitChecker([node1, node2, node3])

        assert not hit_checker.canPrintAfter(node1, [node2])
        assert not hit_checker.canPrintAfter(node1, [node3])
        assert not hit_checker.canPrintAfter(node1, [node2, node3])
        assert not hit_checker.canPrintAfter(node1, [node3, node2])

        assert hit_checker.canPrintAfter(node2, [node1])
        assert not hit_checker.canPrintAfter(node2, [node3])
        assert not hit_checker.canPrintAfter(node2, [node1, node3])
        assert not hit_checker.canPrintAfter(node2, [node3, node1])

        assert hit_checker.canPrintAfter(node3, [node1])
        assert hit_checker.canPrintAfter(node3, [node2])
        assert hit_checker.canPrintAfter(node3, [node1, node2])
        assert hit_checker.canPrintAfter(node3, [node2, node1])


def test_calculateScore():
    node1 = CuraSceneNode(no_setting_override=True)
    node2 = CuraSceneNode(no_setting_override=True)
    node3 = CuraSceneNode(no_setting_override=True)

    hit_map = {
        node1: {node1: 0, node2: 0, node3: 0},  # sum is 0
        node2: {node1: 1, node2: 0, node3: 0},  # sum is 1
        node3: {node1: 1, node2: 1, node3: 0},  # sum is 2
    }

    with patch.object(HitChecker, "_buildHitMap", return_value=hit_map):
        hit_checker = HitChecker([node1, node2, node3])

        # score is a diff between sums
        assert hit_checker.calculateScore(node1, node2) == -1
        assert hit_checker.calculateScore(node2, node1) == 1
        assert hit_checker.calculateScore(node1, node3) == -2
        assert hit_checker.calculateScore(node3, node1) == 2
        assert hit_checker.calculateScore(node2, node3) == -1
        assert hit_checker.calculateScore(node3, node2) == 1


def test_canPrintNodesInProvidedOrder():
    node1 = CuraSceneNode(no_setting_override=True)
    node2 = CuraSceneNode(no_setting_override=True)
    node3 = CuraSceneNode(no_setting_override=True)

    # nodes can be printed only in order node1 -> node2 -> node3
    hit_map = {
        node1: {node1: 0, node2: 0, node3: 0}, # 0
        node2: {node1: 1, node2: 0, node3: 0}, # 1
        node3: {node1: 1, node2: 1, node3: 0}, # 2
    }

    with patch.object(HitChecker, "_buildHitMap", return_value=hit_map):
        hit_checker = HitChecker([node1, node2, node3])
        assert hit_checker.canPrintNodesInProvidedOrder([node1, node2, node3])
        assert not hit_checker.canPrintNodesInProvidedOrder([node1, node3, node2])
        assert not hit_checker.canPrintNodesInProvidedOrder([node2, node1, node3])
        assert not hit_checker.canPrintNodesInProvidedOrder([node2, node3, node1])
        assert not hit_checker.canPrintNodesInProvidedOrder([node3, node1, node2])
        assert not hit_checker.canPrintNodesInProvidedOrder([node3, node2, node1])


def test_buildHitMapMatchesCheckHitAndFetchesDecorationsOncePerNode():
    # Node 0 & 1: asymmetric boundary/head overlap (head shifted +X so node 0's boundary hits node 1's head or vice versa)
    # Node 2: far away (disjoint AABB)
    # Node 3 & 4: adhesion overlap only
    specs = [
        (Polygon.approximatedCircle(5.0, 8).translate(0.0, 0.0),
         Polygon.approximatedCircle(9.0, 8).translate(6.0, 0.0),
         Polygon.approximatedCircle(5.5, 8).translate(0.0, 0.0)),
        (Polygon.approximatedCircle(5.0, 8).translate(12.0, 0.0),
         Polygon.approximatedCircle(9.0, 8).translate(18.0, 0.0),
         Polygon.approximatedCircle(5.5, 8).translate(12.0, 0.0)),
        (Polygon.approximatedCircle(5.0, 8).translate(100.0, 100.0),
         Polygon.approximatedCircle(9.0, 8).translate(106.0, 100.0),
         Polygon.approximatedCircle(5.5, 8).translate(100.0, 100.0)),
        (Polygon.approximatedCircle(4.0, 8).translate(0.0, 60.0),
         Polygon.approximatedCircle(4.5, 8).translate(0.0, 60.0),
         Polygon.approximatedCircle(10.0, 8).translate(0.0, 60.0)),
        (Polygon.approximatedCircle(4.0, 8).translate(12.0, 60.0),
         Polygon.approximatedCircle(4.5, 8).translate(12.0, 60.0),
         Polygon.approximatedCircle(10.0, 8).translate(12.0, 60.0)),
        (Polygon(), Polygon(), Polygon()),  # Empty/invalid polygon
    ]

    nodes = []
    call_counts = []
    for idx, (boundary, head, adhesion) in enumerate(specs):
        node = CuraSceneNode(no_setting_override=True, name=f"node_{idx}")
        counts = {"getConvexHullBoundary": 0, "getConvexHullHeadFull": 0, "getAdhesionArea": 0}
        polys = {"getConvexHullBoundary": boundary, "getConvexHullHeadFull": head, "getAdhesionArea": adhesion}

        def _call_dec(fn, _counts=counts, _polys=polys):
            _counts[fn] += 1
            return _polys[fn]

        node.callDecoration = _call_dec
        nodes.append(node)
        call_counts.append(counts)

    hit_checker = HitChecker(nodes)
    for counts in call_counts:
        assert counts == {"getConvexHullBoundary": 1, "getConvexHullHeadFull": 1, "getAdhesionArea": 1}

    for a in nodes:
        for b in nodes:
            assert hit_checker._hit_map[a][b] == HitChecker._checkHit(a, b)


def test_oneAtATimeIteratorAutomaticOrder():
    node1 = CuraSceneNode(no_setting_override=True, name="n1")
    node2 = CuraSceneNode(no_setting_override=True, name="n2")
    node3 = CuraSceneNode(no_setting_override=True, name="n3")

    # Only node1 -> node2 -> node3 is valid
    hit_map = {
        node1: {node1: False, node2: False, node3: False},
        node2: {node1: True, node2: False, node3: False},
        node3: {node1: True, node2: True, node3: False},
    }
    with patch.object(HitChecker, "_buildHitMap", return_value=hit_map):
        hc = HitChecker([node3, node1, node2])
        assert hc.getNodeScore(node1) == 0
        assert hc.getNodeScore(node2) == 1
        assert hc.getNodeScore(node3) == 2
        order = OneAtATimeIterator._getNodesOrderedAutomatically(hc, [node3, node1, node2])
        assert order == [node1, node2, node3]
