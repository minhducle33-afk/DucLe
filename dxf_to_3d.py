"""Dựng mô hình 3D (DXF) từ mặt bằng phòng. Dùng: python dxf_to_3d.py vao.dxf ra.dxf [cao_tuong day_tuong day_san]  (mm)"""
import sys
import ezdxf
from ezdxf.math.triangulation import mapbox_earcut_2d
from shapely.geometry import Polygon, Point
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

src, dst = sys.argv[1:3]
H, T, S = [float(v) for v in sys.argv[3:6]] + [3850, 200, 150][len(sys.argv[3:6]):]

msp = ezdxf.readfile(src).modelspace()
def polys(layer):
    return [Polygon([p[:2] for p in e.get_points()]) for e in msp.query(f'LWPOLYLINE[layer=="{layer}"]')]
rooms, bounds = polys('!GV'), polys('GV_BAO')
names = {}
for t in msp.query('TEXT[layer=="!GV_TEN"]'):
    pt = Point(t.dxf.insert.x, t.dxf.insert.y)
    for i, r in enumerate(rooms):
        if r.contains(pt):
            names[i] = (t.dxf.text, pt)

doc = ezdxf.new('R2010', setup=True)
doc.units = 4  # mm
out = doc.modelspace()
for name, color in (('3D_SAN', 8), ('3D_TUONG', 2), ('3D_TEN_PHONG', 3)):
    doc.layers.add(name, color=color)

def parts(g):
    return [p for p in getattr(g, 'geoms', [g]) if p.geom_type == 'Polygon' and p.area > 1e4]

def prism(poly, z0, z1, layer, name):
    """Khối đùn kín (kể cả lỗ) bằng 3DFACE, gói trong 1 block; ẩn đường chéo tam giác."""
    poly = orient(poly.simplify(1))
    rings = [list(r.coords)[:-1] for r in [poly.exterior, *poly.interiors]]
    key = lambda p: (round(p[0], 2), round(p[1], 2))
    edges = {frozenset((key(a), key(b))) for r in rings for a, b in zip(r, r[1:] + r[:1])}
    blk = doc.blocks.new(name)
    at = {'layer': '0'}
    for tri in mapbox_earcut_2d(rings[0], rings[1:]):
        p = [(v[0], v[1]) for v in tri][:3]
        if (p[1][0]-p[0][0])*(p[2][1]-p[0][1]) - (p[1][1]-p[0][1])*(p[2][0]-p[0][0]) < 0:
            p.reverse()
        hide = [frozenset((key(p[i]), key(p[(i+1) % 3]))) not in edges for i in range(3)]
        for z, q, h in ((z1, p, hide), (z0, p[::-1], [hide[1], hide[0], hide[2]])):
            f = blk.add_3dface([(x, y, z) for x, y in q] + [(*q[2], z)], dxfattribs=at)
            f.dxf.invisible_edges = h[0]*1 + h[1]*2 + h[2]*8
    for r in rings:
        for a, b in zip(r, r[1:] + r[:1]):
            blk.add_3dface([(*a, z0), (*b, z0), (*b, z1), (*a, z1)], dxfattribs=at)
    out.add_blockref(name, (0, 0, 0), dxfattribs={'layer': layer})

holes = unary_union([rooms[i] for i, (n, _) in names.items() if '-VOI-' in n])
walls_all = unary_union([r.exterior.buffer(T/2, join_style='mitre', mitre_limit=2) for r in rooms + bounds])
for k, b in enumerate(bounds, 1):
    outer = b.buffer(T/2, join_style='mitre', mitre_limit=2)
    for j, p in enumerate(parts(outer.difference(holes)), 1):
        prism(p, -S, 0, '3D_SAN', f'SAN_{k}_{j}')
    for j, p in enumerate(parts(walls_all.intersection(outer)), 1):
        prism(p, 0, H, '3D_TUONG', f'TUONG_{k}_{j}')
for n, pt in names.values():
    out.add_text(n, height=350, dxfattribs={'layer': '3D_TEN_PHONG'}).set_placement((pt.x, pt.y, 10))

doc.set_modelspace_vport(height=230000, center=(380000, -160000))
assert not doc.audit().errors
doc.saveas(dst)
print('phong', len(rooms), 'co ten', len(names), 'khoi', len(doc.modelspace().query('INSERT')))
