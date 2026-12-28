"""Replay the reviewed R1 design into an already-open *empty* JLCEDA Pro project."""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp

EDA = Path(__file__).resolve().parent
ROOT = EDA.parent
sys.path[:0] = [str(EDA), str(ROOT)]
from agent.check import EXIT, evaluate, load_json, require, show
from layout import design
from power import plan


# Never switch projects by name. Check the identity again on each CLI invocation.
GUARD = """
const __project=await eda.dmt_Project.getCurrentProjectInfo();
if(!__project || __project.uuid!==__expected || !__project.friendlyName?.startsWith('DRV8701E-Dual-'))
  throw Error('Expected the selected DRV8701E-Dual- project');
const __sch=await eda.dmt_Schematic.getAllSchematicsInfo(),__pcb=await eda.dmt_Pcb.getAllPcbsInfo();
if(__sch.length!==1||__sch[0].page.length!==1||__pcb.length!==1)
  throw Error('Expected one page and one PCB');
"""
EMPTY = """
const E=eda.dmt_EditorControl;
async function focus(uuid){
  const tab=await E.openDocument(uuid);
  if(!tab||!await E.activateDocument(tab)||!await E.waitForDocumentReady(tab))
    throw Error('Document is not ready');
}
await focus(__pcb[0].uuid);
for (const k of ['Component','Pad','Line','Polyline','String','Via','Fill','Pour']){
  if((await eda['pcb_Primitive'+k].getAll()).length)throw Error('PCB already contains '+k);
}
await focus(__sch[0].page[0].uuid);
if(!(await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:120000})).ok)
  throw Error('Schematic is not ready');
const netlist=JSON.parse(await eda.sch_Netlist.getNetlist());
if(Object.keys(netlist.components).length)throw Error('Schematic already contains components');
for (const k of ['Wire','Rectangle','Text']){
  if((await eda['sch_Primitive'+k].getAll()).length)throw Error('Schematic already contains '+k);
}
return {blank:true};
"""
LAYERS = """
const E=eda.dmt_EditorControl,tab=await E.openDocument(__pcb[0].uuid);
if(!tab||!await E.activateDocument(tab)||!await E.waitForDocumentReady(tab))
  throw Error('PCB is not ready');
const layers=await eda.pcb_Layer.getAllLayers(),stack=await eda.pcb_Layer.getStackup();
return {active:layers.filter(l=>l.type==='SIGNAL' && l.layerStatus===1).map(l=>l.id),
        stack:stack?.layers?.filter(l=>l.kind==='copper').map(l=>l.layerId)??[]};
"""


def invoke(args, script):
    code = "const __expected=" + json.dumps(args.project_id) + ";\n" + GUARD + script
    with TemporaryDirectory(prefix="dual-drive-") as tmp:
        js = Path(tmp) / "invoke.js"
        js.write_text(code, encoding="utf-8")
        run = subprocess.run([args.cli, "invoke", "--session", args.session,
                              "--code-file", js.as_posix(), "--timeout", "900000"],
                             capture_output=True, timeout=940)
    try:
        data = json.loads(run.stdout)
    except ValueError as exc:
        raise ValueError(f"CLI 无有效 JSON 响应，退出码 {run.returncode}，请检查 doctor 与客户端版本") from exc
    if run.returncode or data.get("ok") is not True:
        raise ValueError(f"CLI 未完成，停止后续操作。{data.get('error', run.returncode)}")
    return data.get("value")


def check_sch(result, parts):
    count = len(parts)
    pin_count = sum(len(p["nets"]) for p in parts)
    nets = {net for p in parts for net in p["nets"].values()}
    require(result["count"] == count and result["pins"] == result["matched"] == pin_count
            and result["nets"] == len(nets) and result["errors"] == [],
            "原理图器件、料号或引脚网表与设计不符")
    overlap = result["overlap"]
    require(overlap["checkedCount"] == count and overlap["overlaps"] == []
            and overlap["uncheckedComponents"] == [], "原理图器件重叠或检查不完整")
    known = {"J1", "J11"} | {f"C{i + offset}" for offset in (0, 20)
                             for i in (1, 3, 7, 9, 10, 11, 12)}
    for issue in result["drc"]:
        refs = {p["name"].split("(")[0] for p in issue["primitives"]}
        require(issue["type"] == "warn" and issue["rule"] == "ATTRMATCHCODE"
                and bool(refs) and refs <= known, f"原理图出现未预期 DRC 项 {issue}")
        print(f"[WARN] ATTRMATCHCODE 涉及 {len(refs)} 件，装配前复核库属性和供货编码。")


def same_pad(a, b):
    # Positions in mm, orientation in degrees, shape dimensions in native mil.
    return (a[:2] == b[:2] and a[4] == b[4] and a[6] == b[6]
            and all(math.isclose(a[i], b[i], rel_tol=0, abs_tol=0.002) for i in (2, 3))
            and abs((a[5] - b[5] + 180) % 360 - 180) <= 0.001)


def check_pads(result, parts, baseline=None):
    require(result["mismatch"] == [], f"PCB 引脚网表不符 {result['mismatch'][:4]}")
    placed = result["out"]
    require(set(placed) == {p["ref"] for p in parts}, "PCB 位号集合不符")
    for p in parts:
        ref = p["ref"]
        rows = placed[ref]
        require(all(len(row) == 7 and p["nets"].get(row[0]) == row[1] for row in rows)
                and {row[0] for row in rows} == set(p["nets"]), f"{ref} 焊盘与设计网表不符")
        if baseline is None:
            continue
        # Each CSD18540Q5B has two physical pad entries numbered 8.
        unmatched = list(baseline[ref])
        for row in rows:
            hit = next((i for i, item in enumerate(unmatched) if same_pad(row, item)), None)
            require(hit is not None, f"{ref}.{row[0]} 焊盘位置、层、方向或形状已变化，停止布线")
            unmatched.pop(hit)
        require(not unmatched, f"{ref} 焊盘数量减少，停止布线")


def check_board(result):
    d, rats = result["d"], result["rats"]
    print(f"DRC {d['state']}，违规 {d['totalCount']}，未能检查 {d['failedItems']}，"
          f"飞线 {rats.get('total', len(rats['items']))}，焊盘网络差异 {len(result['nets'])}")
    require(d["state"] == "passed" and d["totalCount"] == d["failedItems"] == 0
            and d["violations"] == [] and rats["items"] == [] and rats["hasMore"] is False
            and rats.get("total", 0) == 0 and result["nets"] == [],
            "板级复核未通过或检查不完整，查看本次 pcb-check.json")


def prepare(parts):
    layout, copper = design(), plan()
    pads, signals = load_json(EDA / "pads.json"), load_json(EDA / "signals.json")
    check_pads(pads, parts)
    count = sum(map(len, pads["out"].values()))
    require(count == 390 and set(layout["pos"]) == set(pads["out"]), "焊盘基线与布局版本不符")
    nets = {name for p in parts for name in p["nets"].values()}
    for name in ("fills", "vias", "power", "planes", "signals", "svias"):
        rows = (signals if name in ("signals", "svias") else copper)[name]
        require(rows and all(row[0] in nets for row in rows), f"{name} 为空或含设计外网络")
    art = load_json(EDA / "art.json") if (EDA / "art.json").exists() else None
    extras = {"power": copper, "route": signals, "planes": copper}
    if art is not None:
        extras["art"] = art
    for data in extras.values():
        require(not {"parts", "layout", "task"}.intersection(data), "附加数据不能替换控制字段")
    print(f"本地数据含 {count} 个焊盘、{len(copper['fills'])} 块铜皮、"
          f"{len(signals['signals'])} 段信号线。附加丝印{'已载入' if art is not None else '缺省'}。")
    return layout, pads["out"], extras


def replay(args, parts, folder):
    layout, pads, extras = prepare(parts)
    sources = {key: (EDA / f"{key}.js").read_text(encoding="utf-8-sig") for key in ("sch", "pcb")}
    stages = ["import", "layout", *extras, "check"]
    for task in stages:
        require(re.search(rf"task\s*===?\s*['\"]{task}['\"]", sources["pcb"]),
                f"pcb.js 缺少 {task} 阶段")
    if args.dry_run:
        print("本地检查完成。未启动 CLI，未访问或更改工程。")
        return

    def stage(name, js, **cfg):
        print(f"[{datetime.now():%H:%M:%S}] {name}", flush=True)
        raw = json.dumps(cfg, allow_nan=False, ensure_ascii=False)
        response = invoke(args, "const cfg=" + raw + ";\n" + js)
        (folder / f"{name}.json").write_text(json.dumps(response, ensure_ascii=False, indent=2)
                                             + "\n", encoding="utf-8")
        return response

    require(stage("preflight", EMPTY) == {"blank": True}, "无法确认空白工程")
    for task in ("frame", "place", "wire", "polish", "check"):
        result = stage("sch-" + task, sources["sch"], parts=parts, task=task)
    check_sch(result, parts)
    for task in stages:
        result = stage("pcb-" + task, sources["pcb"], parts=parts, task=task,
                       layout=layout, **extras.get(task, {}))
        if task in ("import", "layout"):
            check_pads(result, parts, pads if task == "layout" else None)
        if task == "layout":
            layers = stage("pcb-layers", LAYERS)
            require(sorted(layers["active"]) == [1, 2, 15, 16], f"四个信号层未全部启用 {layers}")
            if sorted(layers["stack"]) != [1, 2, 15, 16]:
                print(f"[WARN] 物理叠层与活动信号层回读不同 {layers}，需复查叠层和制造数据。")
        if task == "planes":
            require(result["rebuilt"] == result["pours"] == 4, f"四个内层铺铜未完全重建 {result}")
        if task == "check":
            check_board(result)
    print("绘制与板级检查完成。请复核所有警告、层叠和物料。载流能力未实测。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path, default=ROOT / "agent/records/nominal.json")
    parser.add_argument("--session", help="CLI session ID of a dedicated visible project window")
    parser.add_argument("--project-id", help="UUID of the empty project in that session")
    parser.add_argument("--cli", default="lceda-pro", help="CLI executable name or absolute path")
    parser.add_argument("--dry-run", action="store_true", help="Offline checks only")
    args = parser.parse_args()
    if not args.dry_run and not (args.session and args.project_id):
        parser.error("实际绘制须指定 --session 和 --project-id")
    try:
        req = load_json(args.request)
        spec = load_json(ROOT / "design.json")
        result = evaluate(req, spec)
        show(req, result)
        if result["state"] != "READY":
            return EXIT[result["state"]]
        folder = None
        if not args.dry_run:
            dest = ROOT / ".local"
            dest.mkdir(exist_ok=True)
            folder = Path(mkdtemp(prefix=f"replay-{datetime.now():%Y%m%d-%H%M%S}-", dir=dest))
            print(f"本次报告保存在 {folder}")
        replay(args, spec["parts"], folder)
        return 0
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, IndexError, AttributeError,
            RecursionError, AssertionError, subprocess.TimeoutExpired) as exc:
        print(f"[STOP] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
