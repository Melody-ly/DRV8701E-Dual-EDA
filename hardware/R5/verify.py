"""Offline R5 release checks. Python standard library only, no EDA session."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(ROOT / 'eda')]
from cam_r5 import verify_exports
from layout import design
from power import plan


def require(valid, message):
    if not valid:
        raise ValueError(message)


def read(path):
    return json.loads((ROOT / path).read_bytes())


def digest(path):
    return sha256((ROOT / path).read_bytes()).hexdigest()


def check_archive(report):
    file = ROOT / 'DRV8701E-Dual-R5.epro2'
    archive = report['archive']
    require(archive['name'] == file.name and archive['sha256'] == digest(file)
            and archive['importOption'] == 'ImportDocument', '工程文件或导入方式')
    with ZipFile(file) as z:
        require(z.testzip() is None and json.loads(z.read('project2.json'))['title'] == file.stem
                and file.stem + '.epru' in z.namelist(), '工程归档内容')
    formats = report['formatSummary']
    require(len(formats) == 4 and all(t['warning'] == t['error'] == 0 for t in formats.values()),
            '格式检查')
    require(set(report['checks']) == {'eprj2', 'eprj3'}, '导入记录')


def check_design(record, parts):
    pcb, sch = record['pcb'], record['schematic']
    require(record['matchedAndConnected'] and record['layerIds']['stack'] == [1, 15, 16, 2]
            and record['pads'] == {'physical': 352, 'mismatch': []}, '导入回读')
    layers = [t for t in record['stackup'] if t['kind'] in ('copper', 'dielectric')]
    require([t['layerId'] for t in layers] == [1, 361, 15, 362, 16, 363, 2]
            and all(abs(t['thicknessMil'] * .0254 - mm) < .0001 for t, mm in
                    zip(layers, [.035, .25, .035, .94, .035, .25, .035])), '叠层和铜厚')
    require(sch['matched'] == sch['pins'] == 332 and sch['nets'] == 66
            and sch['count'] == len(parts) == sch['overlap']['checkedCount'] == 89
            and not sch['errors'] and not sch['drc'] and not sch['overlap']['overlaps']
            and not sch['overlap']['uncheckedComponents'], '原理图检查')
    require(pcb['d']['state'] == 'passed' and not pcb['nets'] and not pcb['d']['violations']
            and not pcb['rats']['items'] and not pcb['rats']['hasMore']
            and pcb['d']['totalCount'] == pcb['d']['failedItems'] == pcb['rats']['total'] == 0,
            'PCB 规则检查或飞线记录')
    layout, copper, routes = design(), plan(), read('eda/signals.json')
    require(json.loads(json.dumps(layout)) == read('eda/layout.json') and
            json.loads(json.dumps(copper)) == read('eda/power.json'), '布局和功率铜区生成结果')
    require([layout['width'], layout['height']] == [88, 92], '板框')
    # The editor merges collinear segments and splits tracks at junctions.
    require(len(copper['power']) == 156 and len(routes['signals']) == 408
            and pcb['lines'] == 562 and len(copper['vias']) == 796
            and len(copper['vias']) + len(routes['svias']) == pcb['vias'] == 814
            and len(copper['fills']) == pcb['fills'] == 246
            and len(copper['planes']) == pcb['pours'] == 3, '走线或铜区数量')
    pads = read('eda/pads.json')
    require(not pads['mismatch'] and set(pads['out']) == set(parts) == set(layout['pos'])
            and sum(map(len, pads['out'].values())) == 352, '物理焊盘')
    for ref, rows in pads['out'].items():
        nets = parts[ref]['nets']
        require({row[0] for row in rows} == set(nets) and all(nets[r[0]] == r[1] for r in rows),
                ref + ' 焊盘网络')
    return layout, pads['out']


def check_cam(report, layout):
    folder = ROOT / 'cam'
    manifest = read('cam/manifest.json')
    for name in ('positions.tsv', 'pcb.png', 'gerber-review.zip'):
        value = digest(folder / name)
        require(value == manifest[name]['sha256'], name)
        if name != 'gerber-review.zip':
            for kind in ('eprj2', 'eprj3'):
                require(report['checks'][kind][name] == value, kind + ' ' + name)
    cam = verify_exports(folder)
    require(cam == manifest['checks'] == report['common_results']['cam']
            and [cam[k] for k in ('logicalPins', 'distinctNets', 'probeRecords')] == [332, 66, 390],
            '制造数据与导入报告')
    with (folder / 'positions.tsv').open(encoding='utf-8-sig', newline='') as f:
        rows = {r['Designator']: r for r in csv.DictReader(f, delimiter='\t')}
    with ZipFile(folder / 'gerber-review.zip') as z:
        holes = z.read('Drill_NPTH_Through.DRL')
        require(b'T01C3.20000' in holes and set(layout['mounts']) ==
                {(float(x), float(y)) for x, y in re.findall(rb'X([0-9.]+)Y([0-9.]+)', holes)}, '安装孔')
        drill = z.read('Drill_PTH_Through.DRL').decode('ascii')
        tools = dict(re.findall(r'^(T\d+)C([\d.]+)$', drill, re.M))
        drilled = set()
        for line in drill.splitlines():
            if line in tools:
                diameter = float(tools[line])
            elif m := re.fullmatch(r'X([\d.]+)Y([\d.]+)', line):
                if diameter >= 2:
                    drilled.add((float(m[1]), float(m[2]), diameter))
    return rows, drilled


def check_assembly(parts, rows, pads, drilled):
    with (ROOT / 'BOM.csv').open(encoding='utf-8-sig', newline='') as f:
        bom = list(csv.DictReader(f))
    refs = {ref: row for row in bom for ref in row['位号'].split()}
    checked = read('mech/bom.json')
    require(checked['schematic_matches_pcb'] and len(bom) == checked['supplier_codes'] == 17
            and sum(int(r['数量']) for r in bom) == checked['references'] == 89
            and all(len(r['位号'].split()) == int(r['数量']) for r in bom)
            and {i: r['立创编号'] for i, r in refs.items()} == {i: p['code'] for i, p in parts.items()},
            'BOM 料号或数量')
    mech = read('mech/mechanical.json')
    require(not mech['mechanical_conflict'] and not mech['intersections']
            and mech['board_with_terminal_bodies_wh'] == [88, 99.8] and mech['board'] == [88, 92]
            and mech['components'] == 89 and mech['pads'] == 354
            and mech['numbered_electrical_pads'] == 352 and mech['unnumbered_mounting_pads'] == 2,
            '机械间距或轮廓')
    expected = {
        'J2': ('C428722', {'3': 'VM', '4': 'GND'}, [44, 87.4], 2.95, '+Y'),
        'J4': ('C475108', {'1': 'M2_A', '2': 'M1_A'}, [22, 11.45], 2.3, '-Y'),
        'J14': ('C475108', {'1': 'M2_B', '2': 'M1_B'}, [66, 11.45], 2.3, '-Y'),
    }
    require(set(expected) == set(mech['terminals']) == set(checked['custom_terminals']), '端子位号')
    for ref, (code, nets, origin, bore, face) in expected.items():
        row, body, entry = rows[ref], mech['terminals'][ref], checked['custom_terminals'][ref]
        require(entry['code'] == refs[ref]['立创编号'] == code
                and entry['mpn'] == refs[ref]['厂商型号或库名'] == body['mpn']
                and entry['footprint'] == refs[ref]['封装'] == row['Footprint'], ref + ' 端子选型')
        require(body['wire_face'] == face and not body['issues']
                and body['physical_pads'] == int(row['Pins']) == 4
                and parts[ref]['nets'] == nets and body['footprint_origin'] == origin,
                ref + ' 引脚、方向或坐标')
        for field in ['Ref', 'Mid']:
            require(all(abs(float(row[field + ' ' + axis].removesuffix('mm')) - v)
                        < .002 for axis, v in zip('XY', origin)), ref + ' ' + field)
        for side, number in zip(['left', 'right'], nets):
            group = body[side + '_as_viewed_from_top']
            require(len(group) == 2, ref + ' 分组')
            for pad in group:
                x, y = pad['centre']
                if pad['bore_type'] == 'SLOT':
                    require(ref == 'J2' and pad['number'] == pad['net'] == ''
                            and pad['bore_wh'] == [.85, 1.95] and y == 90.4
                            and x == (37.25 if side == 'left' else 50.75), '固定槽')
                    continue
                require(pad['number'] == number and pad['net'] == nets[number]
                        and pad['bore_wh'] == [bore, bore] and (x, y, bore) in drilled
                        and any(n == nets[number] and i == number and abs(a - x) < .002
                                and abs(b - y) < .002 for i, n, a, b, *_ in pads[ref]), ref + ' 钻孔位置')
                drilled.remove((x, y, bore))
    require(not drilled, '多余端子孔')
    solder, mask = read('mech/solder.json'), read('mech/mask.json')
    require(solder['pad_count'] == 354 and solder['via_count'] == mask['vias'] == 814
            and not solder['via_drill_under_pad_opening'] and not solder['via_ring_under_pad_opening']
            and not solder['distinct_components_merged_copper_pairs'], '焊盘与过孔间距')
    for side, count in [('top', 358), ('bottom', 40)]:
        layer = mask[side]
        require(layer['mask_opening_count'] == count and layer['different_net_mask_web'][0] > 0
                and layer['opening_to_via_copper'][0] > 0 and layer['opening_to_via_drill'][0] > 0,
                side + ' 阻焊')


def check_models():
    for case in ('final', 'top', 'bottom', 'hot', 'fine', 'lead', 'annuli'):
        data = read('model/' + case + '.json')
        require(data['geometry_sha256'] == 'cc7ca5b219bc8f18fb381479fedb871ae0b53a8eb6da76b1732d9b317e8a689d'
                and len(data['terminals']) == 10 and data['example_A_per_channel'] == 10, case + ' 模型几何')
        for state in ('PH11', 'PH00', 'PH10', 'PH01'):
            result = data[state]
            loss = result['board_loss_10A_each_W']
            require(0 <= result['max_KCL_residual_A'] < 1e-8
                    and abs(loss - sum(result['board_loss_by_element_10A_each_W'].values())) < .0001
                    and 0 < result['input_loss_W'] < loss
                    and abs(result['input_loss_W'] - .4 * result['input_effective_mohm']) < .0001, case + ' ' + state)


def main():
    report = read('inspection.json')
    parts = {p['ref']: p for p in read('design.json')['parts']}
    check_archive(report)
    layout, pads = check_design(report['common_results'], parts)
    rows, drilled = check_cam(report, layout)
    check_assembly(parts, rows, pads, drilled)
    check_models()
    print('R5 两种导入记录、四铜层、88 × 92 mm 板框、89 个器件和 352 个电气焊盘均一致。')
    print('已核对 J2 的 3 脚 VM、4 脚 GND、两处独立固定槽及两组电机端子。')
    print('存档显示 0 违规、0 飞线。本次未启动 EDA、重新求解模型或进行载流试验。')


if __name__ == '__main__':
    main()
