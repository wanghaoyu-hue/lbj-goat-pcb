"""Audit EasyEDA Pro PCB LINE chains. Coordinates, widths and length are in mil.

A corner is measured between consecutive directions of travel, not between
unrelated edges meeting in a plane, tee, pad or layer transition.
"""
from collections import defaultdict, Counter
from math import atan2, degrees, dist
from pathlib import Path
import argparse
import json


def read_source(path):
    for row in Path(path).read_text(encoding="utf-8-sig").split("\n"):
        if not row.strip():
            continue
        head, body = row.rstrip("\r").split("||", 1)
        if body not in ("", "|"):
            yield json.loads(head), json.loads(body.removesuffix("|"))


def ends(v):
    return (v["startX"], v["startY"]), (v["endX"], v["endY"])


def turn(a, b, c):
    x, y = b[0]-a[0], b[1]-a[1]
    u, v = c[0]-b[0], c[1]-b[1]
    return degrees(atan2(abs(x*v-y*u), x*u+y*v))


def chains(lines, anchors=()):
    """Maximal paths with constant net/layer/width, split at topology changes."""
    links = defaultdict(list)
    fixed = set(anchors)
    groups = {}
    for key, v in lines.items():
        a, b = ends(v)
        if a == b:
            raise ValueError(f"zero length LINE {key}")
        net, layer = v["netName"], v["layerId"]
        groups[key] = net, layer, v["width"]
        for p, q in ((a, b), (b, a)):
            k = net, layer, p
            links[k].append((key, q))
            if v.get("locked") or v.get("groupId") or not net:
                fixed.add(k)
    for k, adj in links.items():
        if len(adj) != 2 or groups[adj[0][0]] != groups[adj[1][0]]:
            fixed.add(k)
    seen = set()
    for k in sorted(links, key=lambda k: k not in fixed):
        net, layer, start = k
        for first, other in links[k]:
            if first in seen:
                continue
            ids, pts = [], [start]
            key, p = first, other
            while key not in seen:
                seen.add(key)
                ids.append(key)
                pts.append(p)
                end = net, layer, p
                if end in fixed:
                    break
                x, y = links[end]
                key, p = x if x[0] != key else y
            yield groups[first], ids, pts
    assert len(seen) == len(lines)


def analyze(lines, anchors=()):
    counts = Counter()
    coords = []
    total = 0
    for (net, layer, width), ids, pts in chains(lines, anchors):
        total += sum(map(dist, pts, pts[1:]))
        path = pts + pts[1:2] if pts[0] == pts[-1] else pts
        for a, b, c in zip(path, path[1:], path[2:]):
            angle = turn(a, b, c)
            if abs(angle-90) <= 0.01:
                counts["right"] += 1
                coords.append(dict(net=net, layer=layer, width=width, point=b))
            elif angle > 90:
                counts["sharp"] += 1
            elif abs(angle-45) <= 0.01:
                counts["45"] += 1
            elif angle > 0.01:
                counts["other"] += 1
    return {"segments": len(lines), "length_mm": round(total*0.0254, 3),
            "right": counts["right"], "sharper": counts["sharp"],
            "turn45": counts["45"], "other": counts["other"], "locations": coords}


def load(path):
    rows = list(read_source(path))
    if sum(h["type"] == "DOCHEAD" for h, _ in rows) != 1 or not any(
            h["type"] == "DOCHEAD" and b["docType"] == "PCB" for h, b in rows):
        raise ValueError("Pass one PCB document from getDocumentSource()")
    lines = {h["id"]: v for h, v in rows if h["type"] == "LINE" and v.get("netName")}
    if any(v.get("netName") and h.get("id") in lines and
           v != lines[h["id"]] for h, v in rows if h["type"] == "LINE"):
        raise ValueError("Repeated LINE ids. Use a current document snapshot.")
    if not lines:
        raise ValueError("No net-assigned LINE segments")
    layers = {v["layerId"] for v in lines.values()}
    anchors = {(v["netName"], layer, (v["centerX"], v["centerY"]))
               for h, v in rows if h["type"] == "VIA" for layer in layers}
    return rows, lines, anchors


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--max-right", type=int)
    ap.add_argument("--max-sharp", type=int)
    args = ap.parse_args()
    _, edges, fixed = load(args.source)
    result = analyze(edges, fixed)
    if args.out:
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
    print(json.dumps({k:v for k, v in result.items() if k != "locations"}))
    if ((args.max_right is not None and result["right"] > args.max_right) or
            (args.max_sharp is not None and result["sharper"] > args.max_sharp)):
        raise SystemExit(1)
