"""Build color PCB artwork locally. Optionally fit it to a single-board EPro2 copy."""
import argparse
import base64
import json
import math
from pathlib import Path
import sys
import zipfile

import cv2
import numpy as np
from PIL import Image
import resvg_py
from shapely.geometry import Point, Polygon


def outline(image, scale, origin, margin):
    # Use only the exterior silhouette. Hair strands and transparent islands
    # should not become slots or drills.
    alpha = np.asarray(image.getchannel("A"))
    visible = (alpha >= 128).astype("uint8")
    if not visible.any():
        raise ValueError("Empty front silhouette")
    contours, _ = cv2.findContours(visible, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)
    if len(contours) > 1 and cv2.contourArea(contours[1]) > .02 * cv2.contourArea(contours[0]):
        raise ValueError("Multiple disconnected silhouettes. Provide one connected front.")
    pts = contours[0].reshape(-1, 2)
    if len(pts) < 3:
        raise ValueError("Degenerate silhouette")
    poly = Polygon((pts + .5 - origin) * [scale, -scale]).buffer(0)
    # Close thin gaps, round sharp details, then add the printing border.
    poly = poly.buffer(1.2).buffer(-2.0).buffer(.8 + margin).simplify(.045)
    if not isinstance(poly, Polygon) or poly.is_empty or not poly.is_valid:
        raise ValueError("Invalid or disconnected board outline")
    return Polygon(poly.exterior)


def layout(image, args):
    w, h = image.size
    s = args.scale
    origin = args.origin or [w / 2, h / 2]
    if not (.001 <= s <= 5 and .4 <= args.margin <= 10 and all(map(math.isfinite, origin))):
        raise ValueError("Check scale, origin and border in mm")
    board = outline(image, s, origin, args.margin)
    l, b, r, t = board.bounds
    l, b, r, t = math.floor(l), math.floor(b), math.ceil(r), math.ceil(t)
    if max(r-l, t-b) > 250 or min(r-l, t-b) < 5:
        raise ValueError("Use a 5–250 mm art board or adjust --scale")
    # The reverse artwork is supplied in reading orientation.
    front = board.buffer(-.23)
    if args.hole:
        x, y, d = args.hole
        if not all(map(math.isfinite, args.hole)) or not 1 <= d <= 10:
            raise ValueError("Invalid NPTH diameter or coordinates")
        center = Point(x, y)
        if not board.contains(center) or board.boundary.distance(center) < d / 2 + 2:
            raise ValueError("Keep at least 2 mm of material outside the keyring hole")
        if args.nfc and center.distance(Point(0, 0)) < 21 + d / 2:
            raise ValueError("Hole conflicts with NFC area")
        front = front - center.buffer(d / 2 + .17)
    back = front
    if args.nfc:
        if not board.contains(Point(0, 0).buffer(20.5, quad_segs=96)):
            raise ValueError("Move --origin to leave room for the NFC cover")
        # Clear the entire disk beneath the separate insulating cover.
        back = back - Point(0, 0).buffer(18.8, quad_segs=96)
    if any(not isinstance(g, Polygon) or g.is_empty for g in (front, back)):
        raise ValueError("Disconnected ink area. Smooth the silhouette.")
    meta = dict(bounds_mm=[l, b, r, t], outline_mm=list(board.exterior.coords),
                origin_px=origin, mm_per_px=s, hole_mm=args.hole, nfc=args.nfc,
                image_mm=[-origin[0]*s, -origin[1]*s, w*s, h*s])
    return meta, front, back


def raster(path, meta, clip, reverse):
    l, b, r, t = meta["bounds_mm"]
    x, y, w, h = meta["image_mm"]
    rings = [clip.exterior, *clip.interiors]
    d = " ".join("M" + " ".join(f"{i:.4f},{-j:.4f}" for i, j in ring.coords) + "Z"
                 for ring in rings)
    obj = ""
    if path:
        with Image.open(path) as im:
            if im.format != "PNG" or im.size != (round(w/meta["mm_per_px"]), round(h/meta["mm_per_px"])):
                raise ValueError("Both sides must be PNGs with the same canvas dimensions")
        data = base64.b64encode(path.read_bytes()).decode()
        flip = f'translate({2*x+w} 0) scale(-1 1)' if reverse else "scale(1)"
        obj = (f'<image x="{x}" y="{y}" width="{w}" height="{h}" transform="{flip}" '
               f'xlink:href="data:image/png;base64,{data}"/>')
    color = "#234859" if reverse else "#fff5e9"
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
      viewBox="{l} {-t} {r-l} {t-b}">
      <defs><clipPath id="edge"><path clip-rule="evenodd" d="{d}"/></clipPath></defs>
      <g clip-path="url(#edge)"><rect x="{l}" y="{-t}" width="{r-l}" height="{t-b}" fill="{color}"/>
      {obj}</g></svg>"""
    for n in (18, 16, 14, 12, 10, 8):
        png = resvg_py.svg_to_bytes(svg_string=svg, width=(r-l)*n, height=(t-b)*n)
        if len(png) < 1_950_000:
            return png
    raise ValueError("Artwork exceeds 1.95 MB. Simplify the artwork.")


def cover(folder):
    petals = "".join(f'<ellipse transform="rotate({angle})" cy="-6" rx="3.65" ry="5.7"/>'
                     for angle in range(0, 360, 60))
    art = ('<svg xmlns="http://www.w3.org/2000/svg" width="40mm" height="40mm" viewBox="-20 -20 40 40">'
           '<rect x="-20" y="-20" width="40" height="40" fill="#173c46"/>'
           '<circle r="17.5" fill="none" stroke="#ffd9ab" stroke-width=".25"/>'
           '<g transform="translate(0,-1.6)" fill="#ffbbb1">' + petals +
           '<circle r="3.2" fill="#ffcb69"/></g>'
           '<g stroke="#fff7e0" stroke-width=".52" stroke-linecap="round" fill="none">'
           '<path d="M-5 12h2.2m-1.1 0v2.4M-2 14.4l1-2.4 1 2.4m-1.6-.8h1.2'
           'M1 14.4V12h.9a.7.7 0 0 1 0 1.4H1M4 12.6q.6.6 0 1.2M5 12q1.2 1.2 0 2.4"/>'
           '</g></svg>')
    (folder / "cap-print.svg").write_text(art, encoding="utf8")
    # Dimensions for the bottom-assembly preset. Review component heights separately.
    for name, extra in [("cap", ""), ("spacer", '<rect x="-17.25" y="-3" width="18.25" height="6.3" rx=".8"/>')]:
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="40mm" height="40mm" viewBox="-20 -20 40 40">'
               '<g fill="none" stroke="#f06" stroke-width=".05"><circle r="19"/>'
               + extra + '</g></svg>')
        (folder / (name + "-cut.svg")).write_text(svg, encoding="utf8")


def build(args):
    with Image.open(args.front) as im:
        if im.format != "PNG":
            raise ValueError("Use a PNG front with an alpha channel for shaped boards")
        meta, face, back = layout(im.convert("RGBA"), args)
    inks = {3: raster(args.front, meta, face, False), 4: raster(args.back, meta, back, True)}
    if args.template:
        from art_project import assemble
        project = assemble(args.template, args.name, meta, inks)
    args.out.mkdir(parents=True, exist_ok=False)
    for side, label in [(3, "front"), (4, "bottom")]:
        (args.out / (label + ".png")).write_bytes(inks[side])
    # Preview the design as seen from each side, without pretending to render CAM.
    with Image.open(args.out / "bottom.png") as bottom:
        bottom.transpose(Image.Transpose.FLIP_LEFT_RIGHT).save(args.out / "back-view.png")
    if args.nfc:
        cover(args.out)
    if args.template:
        (args.out / "board.epro2").write_bytes(project)
    (args.out / "layout.json").write_text(json.dumps(meta, indent=2), encoding="utf8")
    print(args.out, "EPro2 draft" if args.template else "artwork only", meta["bounds_mm"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("front", type=Path)
    p.add_argument("--back", type=Path, help="Back-facing, readable PNG on the mirrored front canvas")
    p.add_argument("--out", type=Path, required=True, help="New directory")
    p.add_argument("--scale", type=float, required=True, help="mm per input pixel")
    p.add_argument("--origin", type=float, nargs=2, metavar=("PX", "PY"), help="Board zero on front image")
    p.add_argument("--margin", type=float, default=1.1)
    p.add_argument("--hole", type=float, nargs=3, metavar=("X", "Y", "DIAMETER"), help="Board mm, Y up")
    p.add_argument("--template", type=Path, help="Single-PCB EPro2 prepared for art replacement")
    p.add_argument("--name", default="Art PCB")
    p.add_argument("--nfc", action="store_true", help="Reserve cover space for an existing NFC circuit")
    build(p.parse_args())


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        sys.exit(f"Art board: {exc}")
