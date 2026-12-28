"""Compare a host model's structured brief with this board revision. No EDA writes."""
import argparse
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DESIGN = HERE.parent / "design.json"
CASES = {"nominal": "READY", "pulse": "REVIEW", "pin": "BLOCK"}
EXIT = {"READY": 0, "REVIEW": 3, "BLOCK": 2}
FIXED = dict(driver="DRV8701E", motor="brushed_dc", channels=2, supply_v=12,
             logic_v=3.3, interface="PH+PWM", simultaneous=True, copper_only=True)
OPERATING = dict(continuous_a_each=30, peak_a_each=60, peak_a_total=120,
                 pulse_s=1, period_s=60)
PINS = dict(pwm_pin=14, ph_pin=15, sleep_pin=13)
BASE = {**FIXED, **OPERATING, **PINS}


def load_json(path):
    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise ValueError(f"重复字段 {k}")
            result[k] = v
        return result
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def check_request(req):
    require(isinstance(req, dict), "输入应为 JSON 对象")
    require(set(req) == set(BASE), f"字段缺失或多余 {sorted(set(BASE) ^ set(req))}")
    for k, default in BASE.items():
        v = req[k]
        require(v is not None, f"{k} 未明确，请先确认")
        if k in OPERATING or k in ("supply_v", "logic_v"):
            require(type(v) in (float, int) and 0 < v <= 1e9, f"{k} 应为有限正数")
        else:
            require(type(v) is type(default), f"{k} 类型不符")
    for k, v in FIXED.items():
        require(req[k] == v, f"{k} 与该版板卡不符，要求 {v}")
    for k, pin in PINS.items():
        if req[k] != pin:
            actual = {13: "nSLEEP", 14: "EN", 15: "PH"}.get(req[k], "其他功能")
            raise ValueError(f"{k} 指向 {req[k]} 脚 ({actual})，应为 {pin} 脚")
    require(req["pulse_s"] < req["period_s"], "峰值时长必须小于周期")
    require(req["continuous_a_each"] <= req["peak_a_each"], "单路持续值超过峰值")
    require(math.isclose(req["peak_a_each"] * req["channels"], req["peak_a_total"],
                         rel_tol=1e-10), "两路同时峰值之和不等于整板峰值")


def check_design(design):
    """Independent connectivity invariants, not a substitute for editor read-back."""
    parts = design["parts"]
    require(len(parts) == 94 and len({p["ref"] for p in parts}) == 94,
            "网表元件数量或位号异常")
    for ch in "AB":
        group = [p for p in parts if p["ch"] == ch]
        require(len(group) == 47, f"{ch} 通道应有 47 个器件")
        by_role = {}
        for p in group:
            by_role.setdefault(p["role"], []).append(p)
            require(all(n.endswith("_" + ch) for n in p["nets"].values()),
                    f"{p['ref']} 检出跨通道网络")

        def expect(p, code, names, value=None):
            require(p["code"] == code and (value is None or p["value"] == value),
                    f"{p['ref']} 料号或标称值不符")
            expected = {str(i): n + "_" + ch for i, n in enumerate(names.split(), 1)}
            if p["nets"] != expected:
                bad = next((i for i in expected if p["nets"].get(i) != expected[i]), None)
                where = f"{bad} 脚应为 {expected[bad]}" if bad else "多余引脚"
                raise ValueError(f"{p['ref']} {where}")

        def one(role, code, names, value=None):
            candidates = by_role.get(role, [])
            require(len(candidates) == 1, f"通道 {ch} 缺少或重复 {role}")
            expect(candidates[0], code, names, value)

        one("driver", "C90964", "VM VCP CPH CPL GND VREF AVDD DVDD FAULT SNS SO "
            "IDRIVE SLEEP PWM PH GND GH1 M1 GL1 SN SP GL2 M2 GH2 GND", "DRV8701E")
        one("control", "C124381", "GND VIO PH PWM SLEEP FAULT SNS ADC")
        one("shunt", "C844088", "IS GND", "1mR 9W")
        one("ref-hi", "C22967", "AVDD VREF", "27k")
        one("ref-lo", "C25804", "VREF GND", "10k")
        one("kelvin+", "C21189", "IS SP", "0R")
        one("kelvin-", "C21189", "GND SN", "0R")
        one("sense", "C1588", "SP SN", "1n")
        one("cp-fly", "C14663", "CPH CPL")
        one("cp-store", "C15849", "VCP VM")
        one("tvs", "C3007583", "VM GND")
        one("idrive", "C23231", "AVDD IDRIVE", "68k")
        for role, pair in (("sleep-pd", "SLEEP GND"), ("en-pd", "PWM GND"),
                           ("fault-pu", "VIO FAULT"), ("sns-pu", "VIO SNS"),
                           ("so-scale", "SO ADC"), ("adc-lo", "ADC GND")):
            one(role, "C25804", pair, "10k")
        for role, code, pair in (
            ("vm-bypass", "C14663", "VM GND"), ("analog", "C15849", "AVDD GND"),
            ("digital", "C15849", "DVDD GND"), ("ref", "C14663", "VREF GND"),
            ("adc", "C1588", "ADC GND"), ("bridge1", "C13585", "VM GND"),
            ("bridge2", "C13585", "VM GND"), ("bulk1", "C46867056", "VM GND"),
            ("bulk2", "C46867056", "VM GND")
        ):
            one(role, code, pair)
        terminals = by_role.get("terminal", [])
        for net in ("VM", "GND", "M1", "M2"):
            matching = [p for p in terminals if p["nets"].get("1") == f"{net}_{ch}"]
            require(len(matching) == 1, f"{ch} 通道端子 {net} 数量异常")
            expect(matching[0], "C9900009176", " ".join([net] * 6))
        gates = set()
        for leg, source, drain in (("GH1", "M1", "VM"), ("GL1", "IS", "M1"),
                                   ("GH2", "M2", "VM"), ("GL2", "IS", "M2")):
            pair = by_role.get(leg, [])
            require(len(pair) == 2, f"{ch} 通道 {leg} 应有两只并联 MOS")
            for fet in pair:
                gate = fet["nets"]["4"].rsplit("_", 1)[0]
                require(gate in {f"G{i}" for i in range(1, 9)} and gate not in gates,
                        f"{fet['ref']} 栅极未独立分支")
                gates.add(gate)
                expect(fet, "C86513", " ".join([source] * 3 + [gate] + [drain] * 4))
                rg = [p for p in by_role.get("gate", []) if p["nets"]["2"] == f"{gate}_{ch}"]
                require(len(rg) == 1, f"{fet['ref']} 缺少独立栅阻")
                expect(rg[0], "C22939", f"{leg} {gate}", "2R2")
    return {"parts": len(parts), "pins": sum(len(p["nets"]) for p in parts)}


def estimate(req):
    # Rectangular motor-current envelope, shunt assumed in path during both intervals.
    duty = req["pulse_s"] / req["period_s"]
    avg2 = req["continuous_a_each"] ** 2 * (1 - duty) + req["peak_a_each"] ** 2 * duty
    shunt = 0.001
    ref = 4.8 * 10 / (27 + 10)
    return {
        "rms_a_each": round(math.sqrt(avg2), 4),
        "shunt_avg_w_each": round(avg2 * shunt, 5),
        "shunt_pulse_j_each": round(req["peak_a_each"] ** 2 * shunt * req["pulse_s"], 5),
        "vref_v_typ": round(ref, 5),
        "chop_a_typ": round((ref - 0.050) / (20 * shunt), 3),
    }


def evaluate(req, design):
    try:
        check_request(req)
        count = check_design(design)
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        return {"state": "BLOCK", "reason": str(e)}
    changes = {k: [v, req[k]] for k, v in OPERATING.items() if req[k] != v}
    return {"state": "REVIEW" if changes else "READY", "changes": changes,
            "netlist": count, "metrics": estimate(req)}


def show(req, result):
    if result["state"] == "BLOCK":
        print(f"[BLOCK] {result['reason']}。已拦截，未写入 EDA。")
        return
    n, m = result["netlist"], result["metrics"]
    print(f"设计网表  {n['parts']} 个器件 / {n['pins']} 个引脚  |  两路独立 H 桥")
    print(f"每路  {req['continuous_a_each']} A 持续、{req['peak_a_each']} A 峰值"
          f"  |  两路同时合计 {req['peak_a_total']} A")
    print(f"时序  {req['pulse_s']} s / {req['period_s']} s"
          f"  |  每路有效值 {m['rms_a_each']:.2f} A")
    print(f"分流估算  {m['shunt_avg_w_each']:.3f} W 平均"
          f"  |  单次峰值 {m['shunt_pulse_j_each']:.2f} J")
    print(f"典型 VREF {m['vref_v_typ']:.3f} V  |  典型斩波阈值 {m['chop_a_typ']:.2f} A")
    if result["changes"]:
        for field, (old, new) in result["changes"].items():
            print(f"变更  {field}  {old} -> {new}")
        print("[REVIEW] 旧评估失效。重新核对热设计和保护，暂停 EDA 写入。")
    else:
        print("[READY] 输入与设计网表相符。仅供绘制复核，载流能力未实测。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", nargs="?", choices=[*CASES, "verify"])
    parser.add_argument("--request", type=Path, help="Read the host model JSON instead of a fixture")
    parser.add_argument("--design", type=Path, default=DESIGN)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if bool(args.case) == bool(args.request):
        parser.error("请选择一个案例，或用 --request 传入模型输出")
    try:
        design = load_json(args.design)
        if args.case == "verify":
            checks = {}
            for name, expected in CASES.items():
                req = load_json(HERE / "records" / f"{name}.json")
                result = evaluate(req, design)
                checks[name] = result
                require(result["state"] == expected, f"{name} 预期 {expected}，实际 {result}")
                if name == "pin":
                    require(req == {**BASE, "pwm_pin": 13} and "nSLEEP" in result["reason"],
                            "异常脚号未被准确定位")
                else:
                    require(req == {**BASE, "pulse_s": 1 if name == "nominal" else 3},
                            f"{name} 与示例需求不符")
            if args.json:
                print(json.dumps(checks, ensure_ascii=False, indent=2))
            else:
                for name, result in checks.items():
                    print(f"PASS  {name:<9}  {result['state']}")
                print("3 / 3 符合预期。复核范围为设计网表与模型输出。")
            return 0
        req = load_json(args.request or HERE / "records" / f"{args.case}.json")
        if not args.json and args.case:
            print(f"Codex 宿主输出复核  |  {args.case}")
            print((HERE / "prompts" / f"{args.case}.txt").read_text(encoding="utf-8").strip())
        result = evaluate(req, design)
    except (OSError, ValueError, RecursionError) as exc:
        req, result = {}, {"state": "BLOCK", "reason": str(exc)}
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        show(req, result)
    return EXIT[result["state"]]


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
