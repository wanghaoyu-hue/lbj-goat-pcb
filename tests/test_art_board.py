"""Offline fixtures only. No user artwork, project or Gateway required."""
import argparse
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
try:
    from PIL import Image, ImageDraw
    import resvg_py
    from art_board import build, layout
    from art_project import assemble, encode, parse
except ModuleNotFoundError as exc:
    raise unittest.SkipTest(f"Install optional art-board dependencies: {exc}") from exc


class ArtBoardTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.args = argparse.Namespace(front=self.root/"shape.png", back=self.root/"back.png",
                                       template=self.root/"input.epro2", name="Flower",
                                       out=self.root/"result", scale=.5, origin=[80, 90],
                                       hole=[-33, -35, 3.5], margin=1.1, nfc=False)
        self.im = Image.new("RGBA", (160, 180))
        draw = ImageDraw.Draw(self.im)
        draw.rounded_rectangle((5, 5, 155, 175), 12, fill="blue")
        draw.ellipse((75, 85, 85, 95), fill=(0, 0, 0, 0))
        self.im.save(self.args.front)
        back = Image.new("RGB", self.im.size, "red")
        ImageDraw.Draw(back).rectangle((0, 0, 79, 179), fill="green")
        back.save(self.args.back)

    def template(self, records):
        rows = [({"type": "DOCHEAD", "ticket": 99}, {"docType": "PCB"})]
        rows.extend(({"type": t, "ticket": i+1, "id": str(i)}, data)
                    for i, (t, data) in enumerate(records))
        with zipfile.ZipFile(self.args.template, "w") as z:
            z.writestr("project2.json", '{"title":"Source"}')
            z.writestr("source.epru", "|\n".join(encode(h)+"||"+encode(p) for h,p in rows))

    def test_build_and_read_back(self):
        self.template([])
        original = self.args.template.read_bytes()
        build(self.args)
        self.assertEqual(self.args.template.read_bytes(), original)
        dest = self.args.out
        with zipfile.ZipFile(dest/"board.epro2") as z:
            rows = parse(z.read("Flower.epru").decode())
        types = [h["type"] for h, p in rows]
        self.assertEqual(types.count("POLY"), 1)
        self.assertEqual(types.count("PAD"), 1)
        self.assertFalse(next(p for h, p in rows if h["type"]=="PAD")["plated"])
        self.assertEqual(types.count("BLOB"), 2)
        self.assertFalse({"FILL", "VIA"} & set(types))
        bottom = next(p for h, p in rows if h["type"]=="OBJ" and p["layerId"]==4)
        self.assertFalse(bottom["mirror"])
        with Image.open(dest/"bottom.png") as im:
            self.assertGreater(im.getpixel((im.width//4, im.height//2))[0], 240)
        with Image.open(dest/"back-view.png") as im:
            self.assertEqual(im.getpixel((im.width//4, im.height//2))[:3], (0,128,0))
        with self.assertRaises(FileExistsError):
            build(self.args)

    def test_circuit_guard(self):
        meta, _, _ = layout(self.im, self.args)
        for kind in ("VIA", "LINE", "FILL"):
            self.template([(kind, {})])
            with self.assertRaises(ValueError):
                assemble(self.args.template, "Test", meta, {})
        self.template([])
        with self.assertRaisesRegex(ValueError, "NFC"):
            assemble(self.args.template, "Test", dict(meta, nfc=True), {})

    def test_edge_and_coil_guard(self):
        self.args.nfc = True
        for bad in ([0, 0, 3.5], [-38, -35, 3.5], [0, 80, 3.5]):
            self.args.hole = bad
            with self.assertRaises(ValueError):
                layout(self.im, self.args)

    def test_nfc_artwork_only(self):
        self.args.nfc = True
        self.args.template = None
        build(self.args)
        dest = self.args.out
        self.assertFalse((dest/"board.epro2").exists())
        self.assertEqual(len(list(dest.glob("*.svg"))), 3)
        for svg in dest.glob("*.svg"):
            self.assertTrue(resvg_py.svg_to_bytes(dpi=96, svg_string=svg.read_text(encoding="utf8")))
        with Image.open(dest/"bottom.png") as im:
            self.assertEqual(im.getpixel((im.width//2, im.height//2))[3], 0)
        self.assertTrue(json.loads((dest/"layout.json").read_text())["nfc"])

    def test_replace_removes_previous_image(self):
        self.template([])
        build(self.args)
        src = self.args.out/"board.epro2"
        with zipfile.ZipFile(src) as z:
            old = parse(z.read("Flower.epru").decode())
        keys = {h["id"] for h,p in old if h["type"]=="BLOB"}
        meta, _, _ = layout(self.im, self.args)
        new = assemble(src, "Test", meta, {3:b"new",4:b"back"})
        with zipfile.ZipFile(io.BytesIO(new)) as z:
            data = z.read("Test.epru").decode()
        self.assertFalse(any(k in data for k in keys))
