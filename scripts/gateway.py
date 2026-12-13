"""Read EasyEDA Pro through the official loopback bridge, or import into a NEW project."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import json
import sys
import zipfile
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, HTTPRedirectHandler, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


http = build_opener(ProxyHandler({}), NoRedirect())


def call(port, path, data=None, timeout=3):
    payload = None if data is None else json.dumps(data).encode()
    req = Request(f"http://127.0.0.1:{port}/{path}", data=payload,
                  headers={"Content-Type": "application/json"})
    with http.open(req, timeout=timeout) as response:
        return json.load(response)


def discover(port=None):
    def probe(p):
        try:
            health = call(p, "health", timeout=0.8)
            if isinstance(health, dict) and health.get("service") == "easyeda-bridge":
                return {"port": p, **call(p, "eda-windows")}
        except (URLError, OSError, ValueError):
            pass
        return None

    ports = [port] if port is not None else range(49620, 49630)
    with ThreadPoolExecutor(max_workers=len(ports)) as pool:
        return [answer for answer in pool.map(probe, ports) if answer is not None]


def select(found, window):
    choices = [(item["port"], w["windowId"]) for item in found
               for w in item.get("windows", []) if w.get("connected")]
    if window:
        choices = [pair for pair in choices if pair[1] == window]
    if len(choices) != 1:
        raise ValueError("Use status to check connections; specify --port and --window to choose one.")
    return choices[0]


def execute(target, code):
    port, window = target
    answer = call(port, "execute", {"windowId": window, "code": code}, timeout=65)
    if answer.get("success") is not True:
        raise ValueError(str(answer.get("error", "Gateway did not confirm execution")))
    return answer.get("result")


def document_guard(project, document, kind):
    values = json.dumps([project, document, kind])
    return f"const [PROJECT,DOC,KIND]={values};" + """
const p = await eda.dmt_Project.getCurrentProjectInfo();
if (p?.uuid !== PROJECT) throw Error('Wrong project');
const b = await eda.dmt_Board.getAllBoardsInfo();
const ok = b.some(v => KIND === 'pcb' ? v.pcb?.uuid === DOC
  : v.schematic?.page?.some(page => page.uuid === DOC));
if (!ok) throw Error('Document is not on a board in this project');
const editor = eda.dmt_EditorControl;
const tab = await editor.openDocument(DOC);
await editor.activateDocument(tab);
const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
if (doc?.uuid !== DOC || (await eda.dmt_Project.getCurrentProjectInfo())?.uuid !== PROJECT)
  throw Error('Wrong active context');
"""


def import_new(args, target):
    path = args.file
    with zipfile.ZipFile(path) as archive:
        names = [n.lower() for n in archive.namelist()]
        if path.suffix.lower() == ".zip" and any(n.endswith(".kicad_pcb") for n in names):
            file_type = "KiCad"
        elif path.suffix.lower() in (".epro", ".epro2"):
            file_type = "JLCEDA Pro"
        else:
            raise ValueError("Expected KiCad source ZIP or EasyEDA Pro project archive; Gerber is CAM data.")
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    values = json.dumps([args.team, args.name, path.name, file_type, data])
    js = f"const [team,name,fileName,type,data] = {values};" + """
const teams = await eda.dmt_Team.getAllTeamsInfo();
if (!teams.some(t => t.uuid === team)) throw Error('Unknown team');
const file = new File([Uint8Array.from(atob(data), c => c.charCodeAt(0))], fileName);
const result = await eda.sys_FileManager.importProjectByProjectFile(file,type,
  {importOption:'ImportDocument'},
  {operation:'New Project',newProjectOwnerTeamUuid:team,newProjectName:name,newProjectFriendlyName:name});
if (!result?.uuid) throw Error('Creation unconfirmed; inspect project list before retrying');
return {uuid:result.uuid};
"""
    return execute(target, js)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int)
    parser.add_argument("--window")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("status")
    sub.add_parser("context")
    for cmd in ("drc", "netlist", "source"):
        p = sub.add_parser(cmd)
        p.add_argument("--project", required=True)
        p.add_argument("--doc", required=True)
        if cmd == "netlist":
            p.add_argument("--kind", choices=("pcb", "sch"), required=True)
        p.add_argument("--out", type=Path, required=True)
    p = sub.add_parser("import-new")
    p.add_argument("--team", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("file", type=Path)
    args = parser.parse_args()
    found = discover(args.port)
    if args.action == "status":
        print(json.dumps(found, indent=2))
        return 0 if any(w.get("connected") for s in found for w in s.get("windows", [])) else 2
    target = select(found, args.window)
    if args.action == "context":
        result = execute(target, """const p=await eda.dmt_Project.getCurrentProjectInfo();
return {project:p?.uuid ?? null, boards:p ? await eda.dmt_Board.getAllBoardsInfo() : [],
teams:(await eda.dmt_Team.getAllTeamsInfo()).map(t => ({name:t.name,uuid:t.uuid}))};""")
    elif args.action == "import-new":
        result = import_new(args, target)
    else:
        if args.out.exists():
            raise ValueError("Output already exists; choose a new evidence filename")
        kind = getattr(args, "kind", "pcb")
        guard = document_guard(args.project, args.doc, kind)
        if args.action == "drc":
            js = """const d=await eda.pcb_Drc.check(true,false,true);
if (!Array.isArray(d)) throw Error('Unsupported DRC response');
return d;"""
        elif args.action == "source":
            js = "return await eda.sys_FileManager.getDocumentSource();"
        elif kind == "sch":
            js = """const f=await eda.sch_ManufactureData.getNetlistFile('audit','JLCEDA');
return JSON.parse(await f.text());"""
        else:
            js = "return JSON.parse(await eda.pcb_Net.getNetlist('JLCEDA'));"
        result = execute(target, guard + js)
        if args.action == "source":
            if not isinstance(result, str) or not result.strip():
                raise ValueError("Empty PCB source")
            header, body = result.split("\n", 1)[0].rstrip("\r|").split("||", 1)
            doc = json.loads(body)
            if json.loads(header).get("type") != "DOCHEAD" or doc.get("docType") != "PCB" or doc.get("uuid") != args.doc:
                raise ValueError("Unexpected document source")
            with args.out.open("x", encoding="utf-8", newline="") as output:
                output.write(result)
            print(args.out)
            return 0
        if args.action == "netlist" and not (isinstance(result, dict) and result.get("components")):
            raise ValueError("Empty or unsupported netlist")
        with args.out.open("x", encoding="utf-8") as output:
            json.dump(result, output, ensure_ascii=False, indent=2)
        print(args.out)
        return 1 if args.action == "drc" and result else 0
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, URLError, zipfile.BadZipFile) as exc:
        print(f"Gateway: {exc}", file=sys.stderr)
        sys.exit(2)
