"""Narrow, offline EPro2 adapter for art_board. Never modify the template."""
import base64
import hashlib
import io
import json
import re
import uuid
import zipfile

from shapely.geometry import LineString, Point, Polygon


def mil(mm):
    return round(mm / .0254, 4)


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def check_circuit(pcb, nfc):
    # Reject unknown geometry rather than removing copper, mechanical holes or artwork.
    allowed = set(("DOCHEAD META ELE_PLACEHOLDER LAYER PRIMITIVE RULE LAYER_PHYS ATTR PAD_NET NET "
                   "RULE_SELECTOR SILK_OPTS CANVAS ACTIVE_LAYER RULE_TEMPLATE D3_ATTRIBUTE "
                   "PREFERENCE PANELIZE POLY PAD OBJ COMPONENT LINE").split())
    unexpected = {h["type"] for h, p in pcb} - allowed
    if unexpected:
        raise ValueError(f"Use a clean template. Unsupported PCB records: {sorted(unexpected)}")
    parts = [p for h, p in pcb if h["type"] == "COMPONENT"]
    wires = [p for h, p in pcb if h["type"] == "LINE"]
    if not nfc:
        if parts or wires:
            raise ValueError("Use a blank art board or select the matching NFC preset")
        return
    refs = {p["value"] for h, p in pcb if h["type"] == "ATTR" and p["key"] == "Designator"}
    centers = sorted((round(p["x"]*.0254, 2), round(p["y"]*.0254, 2)) for p in parts)
    if (refs != {"R1", "C1", "U1"} or len(wires) != 69 or
            centers != [(1.7, 0), (5.7, -1), (12.66, 0)] or
            any(p["layerId"] != 2 for p in parts + wires)):
        raise ValueError("NFC preset requires the centered, bottom-only R1/C1/U1 board")
    safe = Point(0, 0).buffer(18.5)
    for p in wires:
        segment = LineString([(p[end+"X"]*.0254, p[end+"Y"]*.0254) for end in ("start", "end")])
        if not safe.contains(segment.buffer(p["width"]*.0254/2)):
            raise ValueError("Route extends beyond the reserved NFC disk")


def parse(source):
    rows = []
    for raw in source.split("\n"):
        if raw.strip():
            a, b = raw.rstrip("\r").split("||", 1)
            b = b.removesuffix("|")
            rows.append((json.loads(a), json.loads(b) if b else None))
    return rows


def assemble(template, name, meta, inks):
    if not name.strip() or re.search(r'[<>:"/\\|?*\x00-\x1f]', name) or name.endswith((".", " ")):
        raise ValueError("Choose a valid project name")
    with zipfile.ZipFile(template) as z:
        files = [n for n in z.namelist() if not n.startswith("IMAGE/")]
        if len(files) != 2 or "project2.json" not in files:
            raise ValueError("Expected project2.json and one EPRU in a Pro archive")
        project = json.loads(z.read("project2.json"))
        project["title"] = name
        source = next((n for n in files if n.endswith(".epru")), None)
        if not source:
            raise ValueError("Missing EPRU source")
        rows = parse(z.read(source).decode("utf-8-sig"))
    for h, p in rows:
        if h["type"] == "ATTR" and p and p.get("key") == "@Project Name":
            p["value"] = name
    docs = [(i, p["docType"]) for i, (h, p) in enumerate(rows) if h["type"] == "DOCHEAD"]
    def section(kind):
        found = [i for i, t in docs if t == kind]
        if len(found) != 1:
            raise ValueError(f"Expected one {kind} section")
        start = found[0]
        return start, next((i for i, t in docs if i > start), len(rows))

    start, end = section("PCB")
    if not any(kind == "BLOB" for _, kind in docs):
        docs.append((len(rows), "BLOB"))
        doc = dict(rows[start][1], docType="BLOB", uuid="BLOB")
        rows.append((dict(type="DOCHEAD", ticket=0), doc))
    blob_start, blob_end = section("BLOB")
    if blob_end != len(rows):
        raise ValueError("Expected final BLOB section")
    pcb = rows[start:end]
    check_circuit(pcb, meta["nfc"])
    clean, old_keys = [], set()
    outlines = pads = 0
    for h, p in pcb:
        kind = h["type"]
        if kind == "POLY":
            if p["layerId"] != 11:
                raise ValueError("Unexpected non-outline polyline")
            outlines += 1
            continue
        if kind == "PAD":
            pads += 1
            if (p["layerId"] != 12 or p["plated"] is not False or p.get("netName")
                    or (p.get("hole") or {}).get("holeType") != "ROUND"):
                raise ValueError("Only a single existing round keyring NPTH can be replaced")
            continue
        if kind == "OBJ":
            if p.get("layerId") not in (3, 4) or not p["path"].startswith("blob:"):
                raise ValueError("Only embedded full-color silk artwork can be replaced")
            old_keys.add(p["path"][5:])
            continue
        if kind == "D3_ATTRIBUTE":
            p.update(silkTechnology="colorfulSilk", boardColor="white", sprayColor="gold")
        clean.append((h, p))
    if outlines > 1 or pads > 1:
        raise ValueError("Multiple outlines or mechanical holes need manual review")
    header = pcb[0][0]
    blobs = rows[blob_start:]
    common = dict(partitionId="", groupId=0, locked=False, zIndex=-1)

    def append(target, kind, props, key=None):
        head = target[0][0]
        head["ticket"] += 1
        target.append((dict(type=kind, ticket=head["ticket"], id=key or uuid.uuid4().hex[:16]), props))

    header["ticket"] = max(h["ticket"] for h, p in pcb)
    if not any(h["type"] == "D3_ATTRIBUTE" for h, p in clean):
        clean.append((dict(type="D3_ATTRIBUTE", id="D3_ATTRIBUTE", ticket=header["ticket"]+1),
                      dict(silkTechnology="colorfulSilk", boardColor="white", sprayColor="gold")))
        header["ticket"] += 1
    xy = [mil(val) for point in meta["outline_mm"] for val in point]
    if not Polygon(meta["outline_mm"]).is_valid:
        raise ValueError("Invalid outline")
    append(clean, "POLY", dict(common, netName="", layerId=11, width=4, polyType="NORMAL",
                               path=xy[:2]+["L"]+xy[2:]))
    if meta["hole_mm"]:
        x, y, d = map(mil, meta["hole_mm"])
        append(clean, "PAD", dict(common, netName="", layerId=12, num="", centerX=x, centerY=y,
                                  padAngle=0, plated=False, padType="NORMAL", specialPad=[],
                                  hole=dict(holeType="ROUND", width=d, height=d, cornerRadius=0),
                                  defaultPad=dict(padType="ELLIPSE", width=d, height=d),
                                  padOffsetX=0, padOffsetY=0, relativeAngle=0, attrsMap={}))
    l, b, r, t = meta["bounds_mm"]
    for side, data in inks.items():
        content = "data:image/png;base64," + base64.b64encode(data).decode()
        key = hashlib.sha256(content.encode()).hexdigest()
        if not any(h.get("id") == key for h, p in blobs):
            append(blobs, "BLOB", dict(filename="", content=content), key)
        append(clean, "OBJ", dict(common, layerId=side, fileName=f"art-{side}.png",
                                  startX=mil(l), startY=mil(t), width=mil(r-l), height=mil(t-b),
                                  angle=0, mirror=False, path="blob:"+key, locked=True, zIndex=5))
    rest = rows[:start] + clean + rows[end:blob_start]
    used = {p["path"][5:] for h, p in clean if h["type"] == "OBJ"}
    for key in old_keys - used:
        if any(key in encode(p) for h, p in rest):
            raise ValueError("Old artwork is shared with another document")
    rows = rest + [(h, p) for h, p in blobs if h.get("id") not in old_keys - used]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("project2.json", encode(project))
        z.writestr(name+".epru", "|\n".join(encode(h)+"||"+(encode(p) if p is not None else "")
                                             for h, p in rows))
    return out.getvalue()
