"""Check two-layer EasyEDA Pro CAM copper against an independently checked pin netlist."""
import argparse
import io
import json
import math
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import numpy as np
import resvg_py
from PIL import Image
from scipy.ndimage import label
from gerbonara.excellon import ExcellonFile
from gerbonara.utils import MM
from cam import gerber, member
from compare_pins import read


def copper_islands(layer, bounds, width, height):
    svg = ET.fromstring(str(layer.to_svg(force_bounds=bounds, fg="black", bg="white")))
    svg.set("width", str(width))
    svg.set("height", str(height))
    png = resvg_py.svg_to_bytes(svg_string=ET.tostring(svg, encoding="unicode"),
                                width=width, height=height, background="#ffffff")
    with Image.open(io.BytesIO(png)) as im:
        if im.size != (width,height):
            raise ValueError("Unexpected rendered dimensions")
        mask = np.asarray(im.convert("L")) < 128
    # Four neighbours avoids joining two islands that only touch at pixel corners.
    return label(mask)[0]


def check(args):
    expected = read(args.netlist)
    keys = {f"{r}_{p}": (r,p) for r,p in expected}
    if len(keys) != len(expected):
        raise ValueError("Ambiguous reference_pin encoding")
    with zipfile.ZipFile(args.zip) as z:
        outline = gerber(z, args.outline)
        top, bottom = gerber(z,args.top), gerber(z,args.bottom)
        drill = ExcellonFile.from_string(z.read(member(z,args.pth)).decode("utf-8-sig"))
        probes = json.loads(z.read(member(z,args.probe)))["pins"]
    (xmin,ymin),(xmax,ymax) = outline.bounding_box(unit=MM)
    scale = args.pixels_per_mm
    if scale <= 0:
        raise ValueError("Resolution must be positive")
    # Make the bounds an exact integer number of pixels in each dimension.
    x0, y0 = math.floor(xmin)-1, math.floor(ymin)-1
    x1, y1 = math.ceil(xmax)+1, math.ceil(ymax)+1
    width, height = (x1-x0)*scale, (y1-y0)*scale
    if width*height > 45_000_000:
        raise ValueError("Board too large at this resolution; use a vector CAM connectivity tool")
    bounds = ((x0,y0),(x1,y1))
    grids = [copper_islands(g,bounds,width,height) for g in (top,bottom)]
    parents = {}
    def root(node):
        parents.setdefault(node,node)
        while parents[node] != node:
            parents[node] = parents[parents[node]]
            node = parents[node]
        return node
    def at(layer,x,y):
        col, row = math.floor((x-x0)*scale), math.floor((y1-y)*scale)
        if not (0<=col<width and 0<=row<height):
            raise ValueError(f"Point outside outline bounds at {(x,y)}; check coordinate origins")
        island = int(grids[layer][row,col])
        if not island:
            raise ValueError(f"No positive copper at {(x,y)} on layer {layer}; review CAM manually")
        return layer,island
    plated = set()
    for primitive in drill.objects:
        if type(primitive).__name__ != "Flash":
            raise ValueError("Contains slots/routed holes; this checker requires round plated through-holes")
        h = primitive.converted(MM)
        a,b = at(0,h.x,h.y),at(1,h.x,h.y)
        parents[root(a)] = root(b)
        plated.add((round(h.x,3), round(h.y,3)))
    locations = {}
    required = {"PIN_NAME","PIN_X","PIN_Y","PIN_TYPE","LAYER"}
    if not required <= set(probes["fields"]):
        raise ValueError("Unknown flying-probe table schema")
    for row in probes["rows"]:
        p = dict(zip(probes["fields"],row))
        key = keys.get(p["PIN_NAME"])
        if key is None:
            continue  # Exporter also emits synthetic PAD rows; only use expected physical pins.
        x,y = p["PIN_X"]*.0254, p["PIN_Y"]*.0254
        if p["PIN_TYPE"] == "DIP":
            if (round(x,3),round(y,3)) not in plated:
                raise ValueError(f"Through-pin {key} lacks a matching PTH (0.001 mm comparison)")
            face = 0
        elif p["PIN_TYPE"] == "SMD" and p["LAYER"] in ("T","B"):
            face = 0 if p["LAYER"]=="T" else 1
        else:
            raise ValueError(f"Unsupported probe row for {key}")
        site = (face,round(x,4),round(y,4))
        locations.setdefault(key,{})[site] = root(at(face,x,y))
    missing = sorted(set(expected)-set(locations))
    if missing:
        raise ValueError(f"Missing flying-probe sites: {missing[:12]}")
    per_net, per_island = {}, {}
    for key,sites in locations.items():
        # Empty net names designate isolated pins, not a single common network.
        net = ("net",expected[key]) if expected[key] else ("open",*key)
        for island in sites.values():
            per_net.setdefault(net,set()).add(island)
            per_island.setdefault(island,{}).setdefault(net,set()).add(key)
    opens = [{"net":k,"islands":len(v)} for k,v in per_net.items() if len(v)>1]
    shorts = [{"nets":[list(k) for k in v],"pins":[sorted(p) for p in v.values()]}
              for v in per_island.values() if len(v)>1]
    return {"pins":len(expected),"round_pths":len(plated),"pixels_per_mm":scale,
            "split_nets":opens,"shared_copper":shorts}, int(bool(opens or shorts))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("zip",type=Path)
    p.add_argument("netlist",type=Path)
    p.add_argument("--pth",required=True)
    p.add_argument("--top",default="GTL")
    p.add_argument("--bottom",default="GBL")
    p.add_argument("--outline",default="GKO")
    p.add_argument("--probe",default="FlyingProbeTesting.json")
    p.add_argument("--pixels-per-mm",type=int,default=50)
    result,code=check(p.parse_args())
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return code


if __name__=="__main__":
    try:
        sys.exit(main())
    except (ValueError,OSError,KeyError,TypeError,zipfile.BadZipFile) as exc:
        print(f"Physical connectivity: {exc}",file=sys.stderr)
        sys.exit(2)
