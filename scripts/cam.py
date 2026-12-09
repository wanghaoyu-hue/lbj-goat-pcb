"""Inspect common Gerber/Excellon ZIP exports. Requires gerbonara (tested with 1.6.3)."""
import argparse
import json
import math
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from gerbonara.excellon import ExcellonFile
from gerbonara.rs274x import GerberFile
from gerbonara.utils import MM


def member(z, selector):
    names = [n for n in z.namelist() if not n.endswith("/")]
    if selector in names:
        return selector
    hits = [n for n in names if n.lower().endswith("." + selector.lower())]
    if len(hits) != 1:
        raise ValueError(f"{selector!r}: supply an exact ZIP member (found {len(hits)} suffix matches)")
    return hits[0]


def gerber(z, selector):
    return GerberFile.from_string(z.read(member(z, selector)).decode("utf-8-sig"))


def mm(value, unit):
    return unit.convert_to(MM, value)


def width(obj):
    ap = obj.aperture
    shape = type(ap).__name__
    if getattr(ap, "hole_dia", None):
        return None
    if shape in ("CircleAperture", "ExcellonTool"):
        return mm(ap.diameter, ap.unit)
    if shape in ("RectangleAperture", "ObroundAperture"):
        return mm(min(ap.w, ap.h), ap.unit)
    return None


def holes(args):
    with zipfile.ZipFile(args.zip) as z:
        name = member(z, args.pth)
        drill = ExcellonFile.from_string(z.read(name).decode("utf-8-sig"))
        art = [gerber(z, n) for n in (args.top, args.bottom, args.top_mask, args.bottom_mask)]
    # Match the circular hole centre to positive, standard flashes only.
    layers = []
    for layer in art:
        index = defaultdict(list)
        for p in layer.objects:
            if type(p).__name__ == "Flash" and p.polarity_dark:
                flash = p.converted(MM)
                index[math.floor(flash.x), math.floor(flash.y)].append(flash)
        layers.append(index)
    out = []
    skipped = Counter()
    for primitive in drill.objects:
        if type(primitive).__name__ != "Flash":
            skipped[type(primitive).__name__] += 1
            continue
        hole = primitive.converted(MM)
        if args.at and math.dist(args.at, (hole.x, hole.y)) > .005:
            continue
        diameter = width(hole)
        if diameter is None:
            raise ValueError("Unknown drill tool")
        dims = []
        for index in layers:
            matches = []
            for i in range(math.floor(hole.x-.003), math.floor(hole.x+.003)+1):
                for j in range(math.floor(hole.y-.003), math.floor(hole.y+.003)+1):
                    for p in index.get((i,j), ()):
                        if math.hypot(p.x-hole.x, p.y-hole.y) <= .003:
                            matches.append(width(p))
            dims.append(matches[0] if len(matches) == 1 else None)
        ring = [round((x-diameter)/2, 4) if x is not None else None for x in dims[:2]]
        record = {"xy_mm": [round(hole.x, 4), round(hole.y, 4)], "hole_mm": round(diameter, 4),
                  "pad_width_top_bottom_mm": dims[:2], "mask_width_top_bottom_mm": dims[2:],
                  "nominal_ring_top_bottom_mm": ring}
        if args.tail:
            record["diametral_fit_margin_mm"] = round(diameter - args.minus_tol - math.hypot(*args.tail), 4)
        out.append(record)
    if not out:
        raise ValueError("No matched round holes; check the PTH member, units, origin and coordinates")
    return {"round_holes_examined": len(out), "skipped_nonround_primitives": dict(skipped),
            "measurement": "nominal flash geometry; inspect final masks, plane thermals and plated slots separately",
            "holes": out}, 0


def strokes(layer, decimals):
    result = Counter()
    other = Counter()
    for item in layer.objects:
        kind = type(item).__name__
        if kind not in ("Line", "Arc"):
            other[kind] += 1
            continue
        p = item.converted(MM)
        if type(p.aperture).__name__ != "CircleAperture" or width(p) is None:
            raise ValueError("Noncircular stroke aperture; compare this layer with a CAM geometry tool")
        rnd = lambda x: round(x, decimals)
        a, b = (rnd(p.x1), rnd(p.y1)), (rnd(p.x2), rnd(p.y2))
        arc = ()
        if kind == "Arc":
            centre = (rnd(p.x1 + p.cx), rnd(p.y1 + p.cy))
            arc = (centre, p.clockwise if a <= b else not p.clockwise)
        key = (kind, bool(p.polarity_dark), rnd(width(p)), *sorted((a,b)), arc)
        result[key] += 1
    return result, other


def tracks(args):
    results = []
    with zipfile.ZipFile(args.before) as za, zipfile.ZipFile(args.after) as zb:
        for left, right in args.pair:
            a, extra_a = strokes(gerber(za, left), args.decimals)
            b, extra_b = strokes(gerber(zb, right), args.decimals)
            if not (a or b):
                raise ValueError(f"No line/arc strokes in {left} / {right}; use a filled-geometry comparison")
            minus, plus = a-b, b-a
            results.append({"members": [left,right], "baseline_strokes": a.total(), "candidate_strokes": b.total(),
                            "removed": minus.total(), "added": plus.total(), "removed_examples": list(minus)[:4],
                            "added_examples": list(plus)[:4], "other_objects_not_compared": [extra_a,extra_b]})
    return results, int(any(r["removed"] or r["added"] for r in results))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("holes")
    h.add_argument("zip", type=Path)
    h.add_argument("--pth", required=True, help="Exact plated through-drill ZIP member")
    for name, default in (("top","GTL"),("bottom","GBL"),("top-mask","GTS"),("bottom-mask","GBS")):
        h.add_argument("--"+name, default=default)
    h.add_argument("--at", type=float, nargs=2, metavar=("X_MM","Y_MM"))
    h.add_argument("--tail", type=float, nargs=2, metavar=("WIDTH_MM","DEPTH_MM"))
    h.add_argument("--minus-tol", type=float, default=0, help="Absolute lower hole tolerance, mm")
    t = sub.add_parser("strokes")
    t.add_argument("before", type=Path)
    t.add_argument("after", type=Path)
    t.add_argument("--pair", action="append", nargs=2, required=True, metavar=("OLD_LAYER","NEW_LAYER"))
    t.add_argument("--decimals", type=int, choices=range(0,7), default=3)
    args = p.parse_args()
    if args.cmd == "holes" and (not math.isfinite(args.minus_tol) or args.minus_tol < 0
                                or (args.tail and any(not math.isfinite(v) or v <= 0 for v in args.tail))):
        p.error("Tail dimensions must be positive and hole tolerance nonnegative")
    result, code = holes(args) if args.cmd == "holes" else tracks(args)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, zipfile.BadZipFile) as exc:
        print(f"CAM inspection: {exc}", file=sys.stderr)
        sys.exit(2)
