"""Run with python -m unittest discover -s tests."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from route_audit import analyze
from route_simplify import simplify


def edge(a, b, layer=1, width=10):
    return dict(startX=a[0], startY=a[1], endX=b[0], endY=b[1],
                netName="signal", layerId=layer, width=width)


def route(points):
    return {k: edge(a, b) for k,(a,b) in enumerate(zip(points,points[1:]))}


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.path = [(0,0), (0,25), (25,25), (25,50), (50,50)]

    def test_staircase(self):
        self.assertEqual(analyze(route(self.path))["right"], 3)
        result = simplify(self.path, lambda new, old: True)
        self.assertEqual(result, [(0,0),(50,50)])
        self.assertEqual(analyze(route(result))["right"], 0)

    def test_tee(self):
        edges = route(self.path[:3])
        edges[2] = edge((0,25),(-20,25))
        self.assertEqual(analyze(edges)["right"], 0)

    def test_breaks(self):
        edges = route(self.path[:3])
        self.assertEqual(analyze(edges, {("signal",1,(0,25))})["right"], 0)
        for key, val in [("width",15),("layerId",2),("locked",True),("netName","b")]:
            sample = {**edges, 1: {**edges[1], key:val}}
            self.assertEqual(analyze(sample)["right"], 0)

    def test_obstacle(self):
        self.assertEqual(simplify(self.path,lambda new, old: False),self.path)

    def test_required_contact(self):
        result = simplify(self.path,lambda new, old: True, required=[((0,25),3)])
        self.assertEqual(result,self.path)

    def test_reversal_and_loop(self):
        self.assertEqual(analyze(route([(0,0),(10,0),(3,0)]))["sharper"],1)
        loop = [(0,0),(1,0),(1,1),(0,1),(0,0)]
        self.assertEqual(analyze(route(loop))["right"],4)
        self.assertEqual(simplify(loop,lambda new, old: True),loop)

    def test_whole_path_check(self):
        result = simplify(self.path,lambda new, old: old != self.path)
        self.assertEqual(result,self.path)

    def test_local_bevel(self):
        def allowed(new,old):
            return all(x <= 5 or y >= 20 for x,y in new) and len(new)>2
        points = self.path[:3]
        result = simplify(points,allowed,max_setback=4)
        self.assertEqual(result[0],points[0])
        self.assertEqual(result[-1],points[-1])
        self.assertEqual(analyze(route(result))["right"],0)
