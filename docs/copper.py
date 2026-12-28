"""DC test of explicit A-channel copper. Run from repo root with Python + NumPy."""
from argparse import ArgumentParser
from collections import defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'eda'))
from layout import local
from power import plan


def mesh(pitch, um, plate, temp):
    # rho in mOhm*um, foil and barrel plating in um, all other lengths in mm.
    rho = 17.24 * (1 + 0.00393 * (temp - 20))
    square = rho / um
    depth = {1: 0, 16: 1.3, 2: 1.6}
    cells, labels, edges = {}, {}, defaultdict(list)
    layout, power = local(), plan()

    def fill(net, layer, x0, y0, x1, y1, label=None):
        # Sample centres of square cells. Collapse equipotential pads to a single node.
        for u in range(round(x0 / pitch), round(x1 / pitch)):
            for v in range(round(y0 / pitch), round(y1 / pitch)):
                key = (net, layer, u, v)
                if label is not None and cells.get(key) not in (None, label):
                    raise RuntimeError(f'Coincident contacts {key}')
                cells[key] = label

    for name, layer, x0, y0, x1, y1 in power['fills']:
        if name.endswith('_A'):
            fill(name[:-2], layer, x0, y0, x1, y1)

    # Relative contact dimensions from the editor's placed pad read-back, rounded.
    # Ideal header contacts at the centres of the six plated pins on each connected
    # layer. The motor terminals share a node so the load's own drop is excluded.
    for j, net, name in [('J2', 'VM', '+'), ('J3', 'GND', '-'),
                         ('J4', 'M1', 'load'), ('J5', 'M2', 'load')]:
        x, y, rot = layout[j]
        assert rot == 0
        for dx in (-6.55, 6.55):
            for dy in (-6.4, 0, 6.4):
                for layer in depth:
                    key = (net, layer, math.floor((x + dx) / pitch), math.floor((y + dy) / pitch))
                    if key in cells:
                        cells[key] = name
    for i in range(1, 9):
        ref = f'Q{i}'
        x, y, rot = layout[ref]
        assert rot == 0
        phase = 'M1' if i < 5 else 'M2'
        src, drain = (phase, 'VM') if i in (1, 2, 5, 6) else ('IS', phase)
        for dx in (-1.905, -0.635, 0.635):
            fill(src, 1, x + dx - .35, y - 3.635, x + dx + .35, y - 2.365, ref + 'S')
        fill(drain, 1, x - 2.45, y - 1.86, x + 2.45, y + 2.64, ref + 'D')
        for dx in (-1.905, -.635, .635, 1.905):
            fill(drain, 1, x + dx - .35, y + 2.5, x + dx + .35, y + 3.5, ref + 'D')
    x, y, rot = layout['R1']
    assert rot == 90
    for dy, net in [(-4.5, 'IS'), (4.5, 'GND')]:
        fill(net, 1, x - 2.75, y + dy - 1.65, x + 2.75, y + dy + 1.65, net)

    for idx, (key, label) in enumerate(cells.items()):
        cells[key] = labels.setdefault(label, idx) if label else idx
    for (net, layer, i, j), a in cells.items():
        for x, y in [(i + 1, j), (i, j + 1)]:
            b = cells.get((net, layer, x, y))
            if b is not None and a != b:
                edges[net].append((a, b, square))
    for name, x, y, drill, _ in power['vias']:
        if not name.endswith('_A'):
            continue
        # Explicit fill only. Ignore automatic pours, annuli and drill voids.
        nodes = []
        for layer, z in depth.items():
            key = name[:-2], layer, math.floor(x / pitch), math.floor(y / pitch)
            if key in cells:
                nodes.append((z, cells[key]))
        for (z1, a), (z2, b) in zip(nodes, nodes[1:]):
            if a != b:
                edges['barrel'].append((a, b, rho * (z2 - z1) / (math.pi * drill * plate)))
    edges['shunt'].append((labels['IS'], labels['GND'], 1.0))
    return len(cells), labels, edges


def solve(count, labels, copper, active, fet_mohm):
    # Force 1 A through the selected diagonal. The negative input is at 0 mV.
    banks = {f'Q{i}': [(labels[f'Q{i}D'], labels[f'Q{i}S'], fet_mohm)] for i in active}
    parts = {**copper, **banks}
    mat = np.asarray([edge for rows in parts.values() for edge in rows])
    a, b = mat[:, 0].astype(int), mat[:, 1].astype(int)
    g = 1 / mat[:, 2]
    ground, feed = labels['-'], labels['+']
    diag = np.bincount(a, g, count) + np.bincount(b, g, count)
    diag[diag == 0] = 1
    rhs = np.zeros(count)
    rhs[feed] = 1

    def laplace(v):
        flux = (v[a] - v[b]) * g
        out = np.bincount(a, flux, count) - np.bincount(b, flux, count)
        out[ground] = 0
        return out

    # Diagonally preconditioned conjugate gradient on the grounded Laplacian.
    v = np.zeros(count)
    r = rhs.copy()
    p = r / diag
    rz = np.sum(r * p)
    for _ in range(5000):
        w = laplace(p)
        scale = rz / np.sum(p * w)
        v += scale * p
        r -= scale * w
        if np.max(np.abs(r)) < 1e-10:
            break
        z = r / diag
        new = np.sum(r * z)
        p = z + (new / rz) * p
        rz = new
    if not np.max(np.abs(rhs - laplace(v))) < 1e-8:
        raise RuntimeError('KCL residual too large. Check contact and copper continuity.')
    contrib, start = {}, 0
    power = (v[a] - v[b]) ** 2 * g
    for tag, rows in parts.items():
        contrib[tag] = float(power[start:start + len(rows)].sum())
        start += len(rows)
    if abs(sum(contrib.values()) - v[feed]) > 1e-6:
        raise RuntimeError('Power balance failed')
    fractions = {k: (v[i] - v[j]) / r for k, [(i, j, r)] in banks.items()}
    if any(abs(sum(pair) - 1) > 1e-6 for pair in (list(fractions.values())[:2],
                                                 list(fractions.values())[2:])):
        raise RuntimeError('Parallel currents do not sum to 1 A')
    return v[feed], contrib, fractions


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--grid', type=float, default=.4, help='mesh pitch, mm')
    parser.add_argument('--copper', type=float, default=35, help='foil on each layer, um')
    parser.add_argument('--plate', type=float, default=20, help='hole wall, um')
    parser.add_argument('--temp', type=float, default=20, help='copper temperature, deg C')
    parser.add_argument('--fet', type=float, default=2.2, help='each MOSFET resistance, mOhm')
    args = parser.parse_args()
    if not (.1 <= args.grid <= .5 and 0 < args.copper and 0 < args.plate and
            -40 <= args.temp <= 160 and 0 < args.fet):
        parser.error('Use a 0.1 to 0.5 mm grid and positive physical parameters.')
    model = mesh(args.grid, args.copper, args.plate, args.temp)
    print('A-channel explicit fills only. DC estimate, no thermal or current rating.')
    # Exclude logic edits, routes and dynamically rebuilt polygons from this signature.
    copper_shape = {k: [row for row in rows if row[0] in
                       {'VM_A', 'GND_A', 'IS_A', 'M1_A', 'M2_A'}
                       and (k == 'fills' or row[2] > 29)]
                    for k, rows in plan().items() if k in ('vias', 'fills')}
    copper_shape['pads'] = {k: v for k, v in local().items() if k.startswith('Q')
                            or k in ('R1', 'J2', 'J3', 'J4', 'J5')}
    raw = json.dumps(copper_shape, sort_keys=True, separators=(',', ':'))
    print('Geometry signature', sha256(raw.encode()).hexdigest()[:12])
    print(vars(args))
    for ph, active in [(1, (1, 2, 7, 8)), (0, (5, 6, 3, 4))]:
        total, parts, frac = solve(*model, active, args.fet)
        cu = {k: v for k, v in parts.items() if k in model[2] and k != 'shunt'}
        print(f'PH={ph} Cu={sum(cu.values()):.4f} mOhm, path={total:.4f} mOhm')
        print('  mOhm', ' '.join(f'{k}={v:.4f}' for k, v in cu.items()))
        print('  60A ', ' '.join(f'{k}={60 * f:.2f}A' for k, f in frac.items()))
        print(f'  DC drop at 60 A {total * 60:.2f} mV, loss {total * 3.6:.2f} W, '
              f'30 A loss {total * .9:.2f} W, cycle mean {total * .945:.2f} W')


if __name__ == '__main__':
    main()
