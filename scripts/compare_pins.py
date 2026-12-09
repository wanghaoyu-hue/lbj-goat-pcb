"""Compare named pins in a JLCEDA netlist, a KiCad PCB (optional sexpdata), or CSV."""
import argparse
import csv
from collections import Counter
import json
import sys
from pathlib import Path


def add(pins, ref, pin, net):
    if not isinstance(ref, str) or not ref.strip() or not isinstance(pin, str) or not pin.strip():
        raise ValueError("A component or numbered electrical pin has no identifier")
    if not isinstance(net, str):
        raise ValueError(f"Missing net field at {ref}.{pin}")
    key = (ref, pin)
    if key in pins and pins[key] != net:
        raise ValueError(f"Conflicting nets at {ref}.{pin}")
    pins[key] = net


def from_kicad(path, pins):
    try:
        import sexpdata
    except ImportError as exc:
        raise ValueError("Install sexpdata to read .kicad_pcb, or supply CSV/JLCEDA JSON.") from exc
    board = sexpdata.loads(path.read_text(encoding="utf-8-sig"), nil=None, true=None, false=None)
    if str(board[0]) != "kicad_pcb":
        raise ValueError("Expected a KiCad board")
    def children(node, tag):
        return [v for v in node if isinstance(v, list) and v and str(v[0]) == tag]
    net_names = {int(i): name for _, i, name in children(board, "net")}
    net_names.setdefault(0, "")
    seen_refs = set()
    for part in children(board, "footprint") + children(board, "module"):
        refs = [v[2] for v in children(part, "property") if str(v[1]) == "Reference"]
        if not refs:
            refs = [v[2] for v in children(part, "fp_text") if str(v[1]) == "reference"]
        if len(refs) != 1:
            raise ValueError("Missing or ambiguous footprint reference")
        if refs[0] in seen_refs:
            raise ValueError(f"Duplicate component designator {refs[0]}")
        seen_refs.add(refs[0])
        for pad in children(part, "pad"):
            if not str(pad[1]):
                if children(pad, "net"):
                    raise ValueError(f"{refs[0]} has an unnumbered pad with a net; review manually")
                continue
            fields = children(pad, "net")
            if not fields:
                net = ""
            elif len(fields) == 1 and len(fields[0]) == 3:
                net = fields[0][2]
            elif len(fields) == 1 and len(fields[0]) == 2:
                val = fields[0][1]
                net = net_names[val] if isinstance(val, int) else val
            else:
                raise ValueError(f"Unsupported pad net at {refs[0]}.{pad[1]}")
            add(pins, refs[0], str(pad[1]), net)


def read(path):
    pins = {}
    if path.suffix.lower() == ".kicad_pcb":
        from_kicad(path, pins)
    elif path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                add(pins, row["reference"], row["pin"], row["net"])
    else:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        refs = set()
        for part in data["components"].values():
            ref = part["props"]["Designator"]
            if ref in refs:
                raise ValueError(f"Duplicate component designator {ref}")
            refs.add(ref)
            for pin, info in part["pinInfoMap"].items():
                add(pins, ref, pin, info["net"])
    if not pins:
        raise ValueError(f"No comparable electrical pins in {path.name}")
    return pins


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--aliases", type=Path, help="Explicit baseline-net to candidate-net JSON mapping")
    args = parser.parse_args()
    left, right = read(args.baseline), read(args.candidate)
    aliases = json.loads(args.aliases.read_text(encoding="utf-8-sig")) if args.aliases else {}
    if not isinstance(aliases, dict) or any(not isinstance(v, str) for v in aliases.values()):
        raise ValueError("Aliases must be a JSON object of strings")
    frequency = Counter(left.values())
    names = set(frequency)
    if set(aliases) - names:
        raise ValueError("Alias file contains an unknown baseline net")
    if aliases.get("", ""):
        raise ValueError("An unconnected baseline pin cannot be mapped to a connected net")
    seen = {}
    for name in sorted(names):
        new = aliases.get(name, name)
        if new and new in seen and seen[new] != name:
            raise ValueError(f"Alias would merge {name!r} with {seen[new]!r}")
        if name and not new and frequency[name] != 1:
            raise ValueError(f"Only individually verified single-pin NC names may map to blank: {name}")
        seen[new] = name
    diff = []
    for key in sorted(set(left) | set(right)):
        before, after = left.get(key), right.get(key)
        if key not in left or key not in right or aliases.get(before, before) != after:
            diff.append({"reference": key[0], "pin": key[1], "baseline": before, "candidate": after})
    print(json.dumps({"baseline_pins": len(left), "candidate_pins": len(right),
                      "equal": not diff, "differences": diff}, ensure_ascii=False, indent=2))
    return int(bool(diff))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(f"Pin comparison: {exc}", file=sys.stderr)
        sys.exit(2)
