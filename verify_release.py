"""Read-only, offline verification of the files in an unmodified R1 checkout."""
from pathlib import Path
from hashlib import sha256
import csv
import json
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'eda'))
from cam import verify_exports
from replay import check_sch, check_board
from agent.check import evaluate, require, load_json


def main():
    spec = load_json(ROOT / 'design.json')
    refs = {v['ref']: v['code'] for v in spec['parts']}
    with (ROOT / 'BOM.csv').open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    bom = {}
    for row in rows:
        keys = row['位号'].split()
        require(len(keys) == int(row['数量']), 'BOM 行数量错误')
        for ref in keys:
            require(ref not in bom, '重复位号 ' + ref)
            bom[ref] = row['立创编号']
    require(len(rows) == 16 and len(refs) == 94 and bom == refs, 'BOM 与设计不匹配')
    print('BOM 16 种物料，94 个位号和编号一致。')
    run = load_json(ROOT / 'agent/records/run.json')
    replay = load_json(ROOT / 'agent/records/replay.json')
    for table in (run['sha256'], replay['source_sha256_lf']):
        for name, expected in table.items():
            data = (ROOT / name).read_bytes().replace(b'\r\n', b'\n')
            require(sha256(data).hexdigest() == expected, '运行记录版本不一致 ' + name)
    for name, expected in zip(('nominal','pulse','pin'),run['cases'],strict=True):
        observed = evaluate(load_json(ROOT / f'agent/records/{name}.json'), spec)
        require(observed == expected['result'], name + ' 与模型运行记录不符')
    print('三例结果与运行记录一致，已检查重放输入文件校验值。')
    fmt = load_json(ROOT / 'reports/format.json')
    cam = load_json(ROOT / 'cam/manifest.json')
    for path, digest in fmt['sha256'].items():
        data = (ROOT / 'hardware/DRV8701E-Dual-R1' / path).read_bytes()
        require(sha256(data).hexdigest() == digest, '工程校验值不符 ' + path)
    require(len(fmt['sha256']) == 5, '工程文件数不符')
    require(all(f['ok'] and f['summary']['error']==f['summary']['warning']==0
                for f in fmt['files'].values()), '格式报告异常')
    report = load_json(ROOT / 'reports/reopen.json')
    check_sch(report['schematic'],spec['parts'])
    check_board(report['pcb'])
    require(report['matchedAndConnected'] and report['layerIds']['stack']==[1,15,16,2]
            and report['pads']=={'physical':390, 'mismatch':[]}, '回读报告异常')
    for file in ('gerber-review.zip', 'positions.tsv', 'pcb.png'):
        data = (ROOT / 'cam' / file).read_bytes()
        require(sha256(data).hexdigest()==cam[file]['sha256'], '导出文件变化 ' + file)
    actual = verify_exports(ROOT / 'cam')
    comparison = load_json(ROOT / 'reports/compare.json')
    transfer = load_json(ROOT / 'reports/import-148.json')
    require(comparison['original']['sha256'] == transfer['previous_sha256']
            and transfer['folder_sha256'] == fmt['sha256'], '工程版本与导入复验记录不一致')
    archive = ROOT / 'hardware/DRV8701E-Dual-R1.epro2'
    require(sha256(archive.read_bytes()).hexdigest() == transfer['archive']['sha256'],
            '单文件工程校验值不符')
    with ZipFile(archive) as z:
        require(z.testzip() is None and json.loads(z.read('project2.json'))['title'] == archive.stem
                and archive.stem + '.epru' in z.namelist(), '专业版导入包不完整')
    checks = transfer['checks']
    require({'original', 'compatible', 'exportSource', 'importEprj2', 'importEprj3'} == set(checks)
            and all(len({c[k] for c in checks.values()}) == 1
                    for k in ('pcb_png_sha256', 'positions_tsv_sha256')), '导入前后图像或坐标不一致')
    reread = transfer['common_results']
    check_sch(reread['schematic'], spec['parts'])
    check_board(reread['pcb'])
    require(reread['matchedAndConnected'] and reread['layerIds']['stack'] == [1,15,16,2]
            and reread['pads'] == {'physical':390, 'mismatch':[]} and reread['cam'] == actual,
            '导入后的焊盘、制版检查或叠层不符')
    print('单文件导入包、两种本地工程回读记录及文件夹工程版本核对通过。')
    require(actual == cam['checks'] == comparison['original']['cam']
            == comparison['fromEmptyProject']['cam'], 'CAM 对照不符')
    print('工程 5 个文件、四铜层、钻孔、坐标和飞针数据通过离线核对。')
    print('本次读取已存的 DRC 报告。重跑原生检查请使用 eda/inspect_board.py。未验证实物载流能力。')


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()
