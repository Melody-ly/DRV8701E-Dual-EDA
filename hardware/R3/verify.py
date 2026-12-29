"""Read-only R3 release checks. No EDA access or third-party Python modules."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'eda'))
from layout import design
from power import plan


def require(valid, message):
    if not valid:
        raise ValueError(message)


def read(path):
    return json.loads((ROOT / path).read_bytes())


def digest(path):
    return sha256((ROOT / path).read_bytes()).hexdigest()


def main():
    report = read('inspection.json')
    archive = report['archive']
    file = ROOT / 'DRV8701E-Dual-R3.epro2'
    require(archive['name'] == file.name and digest(file) == archive['sha256'], '工程校验值')
    with ZipFile(file) as z:
        require(z.testzip() is None and json.loads(z.read('project2.json'))['title'] == file.stem
                and file.stem + '.epru' in z.namelist(), '导入包内容')
    record = report['common_results']
    pcb = record['pcb']
    sch = record['schematic']
    require(record['matchedAndConnected'] and record['layerIds']['stack'] == [1, 15, 16, 2]
            and record['pads'] == {'physical': 348, 'mismatch': []}, '导入回读')
    require(sch['matched'] == sch['pins'] == 332 and sch['count'] == 92 and sch['nets'] == 66
            and not sch['errors'] and not sch['drc'] and not sch['overlap']['overlaps'], '原理图')
    require(pcb['d']['state'] == 'passed' and not pcb['nets']
            and pcb['d']['totalCount'] == pcb['d']['failedItems'] == pcb['rats']['total'] == 0,
            'PCB DRC 或飞线记录')
    layout, copper, routes = design(), plan(), read('eda/signals.json')
    # The editor merges collinear tracks and splits them at T junctions.
    require(len(copper['power']) == 156 and len(routes['signals']) == 410
            and pcb['lines'] == 562
            and len(copper['vias']) + len(routes['svias']) == pcb['vias'] == 613
            and len(copper['fills']) == pcb['fills'] == 153
            and len(copper['planes']) == pcb['pours'] == 3, '走线或铜区数量')
    cam = read('cam/manifest.json')
    require(cam['checks'] == record['cam'], '制造数据记录')
    for name in ('positions.tsv', 'pcb.png', 'gerber-review.zip'):
        value = digest('cam/' + name)
        require(value == cam[name]['sha256'], name)
        if name != 'gerber-review.zip':
            for kind in ('eprj2', 'eprj3'):
                require(report['checks'][kind][name] == value, kind + ' ' + name)
    with (ROOT / 'cam/positions.tsv').open(encoding='utf-8-sig', newline='') as f:
        parts = list(csv.DictReader(f, delimiter='\t'))
    require(len(parts) == 92 and {p['Designator'] for p in parts} == set(layout['pos']), '位号')
    for row in parts:
        x, y, angle = layout['pos'][row['Designator']]
        require(row['Layer'] == 'T' and abs(float(row['Mid X'].removesuffix('mm')) - x) < .002
                and abs(float(row['Mid Y'].removesuffix('mm')) - y) < .002
                and abs((float(row['Rotation']) - angle + 180) % 360 - 180) < .01, row['Designator'])
    with ZipFile(ROOT / 'cam/gerber-review.zip') as z:
        require(z.testzip() is None and all(b'G36*' in z.read(x['filename'])
                for x in record['cam']['copper'].values()), '铜层')
        outline = z.read('Gerber_BoardOutlineLayer.GKO')
        coords = [(int(x), int(y)) for x, y in re.findall(rb'X(-?\d+)Y(-?\d+)', outline)]
        require(b'%FSLAX45Y45*%' in outline and b'%MOMM*%' in outline
                and [(min(v), max(v)) for v in zip(*coords)] == [(0, 8800000), (0, 6750000)]
                and [layout['width'], layout['height']] == [88, 67.5], '尺寸')
        for kind, count in {'PTH_Through': 643, 'PTH_Through_Via': 613, 'NPTH_Through': 4}.items():
            holes = z.read('Drill_' + kind + '.DRL')
            require(sum(line.startswith(b'X') for line in holes.splitlines()) == count, kind)
        holes = z.read('Drill_NPTH_Through.DRL')
        require(b'T01C3.20000' in holes and set(layout['mounts']) ==
                {(float(x), float(y)) for x, y in re.findall(rb'X([0-9.]+)Y([0-9.]+)', holes)}, '孔位')
        probe = json.loads(z.read('FlyingProbeTesting.json'))
        nets = {p['ref'] + '_' + k: v for p in read('design.json')['parts']
                for k, v in p['nets'].items()}
        rows = probe['pins']['rows']
        require(probe['lengthUnit'] == 'mil' and {p[1] for p in rows} == set(nets)
                and all(nets[p[1]] == p[6] for p in rows), '飞针网名')
        points = {(p[1], p[2], p[3]) for p in rows}
        require(len(points) == 348, '焊盘数')
        for ref, pads in read('eda/pads.json')['out'].items():
            for n, net, x, y, *_ in pads:
                key = ref + '_' + n
                require(nets[key] == net and any(pin == key and abs(a * .0254 - x) < .002
                        and abs(b * .0254 - y) < .002 for pin, a, b in points), key)
    expected = {'J2':'VM','J3':'GND','J5':'M2_A','J4':'M1_A','J15':'M2_B','J14':'M1_B'}
    design_parts = read('design.json')['parts']
    require({p['ref']: p['nets']['1'] for p in design_parts if not p['code']} == expected, '直焊点')
    with (ROOT / 'BOM.csv').open(encoding='utf-8-sig',newline='') as f:
        bom=list(csv.DictReader(f))
    require(len(bom)==15 and sum(int(r['数量']) for r in bom)==86
            and all(len(r['位号'].split())==int(r['数量']) for r in bom)
            and {i:r['立创编号'] for r in bom for i in r['位号'].split()}==
            {p['ref']:p['code'] for p in design_parts if p['code']}, 'BOM')
    require(not read('mech/mechanical.json')['mechanical_conflict'], '机械间距')
    mask=read('mech/mask.json')
    for side, count in [('top',352),('bottom',34)]:
        layer=mask[side]
        require(layer['mask_opening_count']==count and layer['different_net_mask_web'][0]>0 and
                layer['opening_to_via_copper'][0]>0 and layer['opening_to_via_drill'][0]>0, side+' 阻焊')
    require(all(x['warning']==x['error']==0 for x in report['formatSummary'].values()), '格式')
    require({read('model/'+k+'.json')['geometry_sha256'] for k in
            ('final','top','bottom','hot','fine','discs')} == {'6b86a83e974d679d8f8a9e18fa9f9552f4ade5cab764690acaa69c4504b21a36'},'模型记录')
    print('R3 两种导入记录、四铜层、88 × 67.5 mm 板框、4 孔、92 个器件和 348 个焊盘均一致。')
    print('已核对存档的 0 违规、0 飞线结果。未重新运行 EDA 或进行实板载流测试。')


if __name__ == '__main__':
    main()
