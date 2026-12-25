"""Mặt bằng phòng (DXF, mm) -> gbXML cho IES VE (ModelIT).
Dùng: python dxf_to_gbxml.py vao.dxf ra.xml [--cao 4.0] [--wwr 0]"""
import argparse, math
import xml.etree.ElementTree as ET
import ezdxf, shapely
from shapely.geometry import Polygon, Point, LineString
from shapely.geometry.polygon import orient
from shapely.ops import unary_union, split

ap = argparse.ArgumentParser()
ap.add_argument('src'); ap.add_argument('dst')
ap.add_argument('--cao', type=float, default=4.0, help='cao tầng (m)')
ap.add_argument('--wwr', type=float, default=0.0, help='tỉ lệ kính trên tường ngoài, 0..0.9')
A = ap.parse_args()
H = A.cao
msp = ezdxf.readfile(A.src).modelspace()
X0 = 358000.0; Y0 = -262000.0
def polys(layer):
    out = []
    for e in msp.query(f'LWPOLYLINE[layer=="{layer}"]'):
        g = shapely.set_precision(Polygon([((p[0]-X0)/1000, (p[1]-Y0)/1000) for p in e.get_points()]), 0.01)
        parts = sorted(getattr(g, 'geoms', [g]), key=lambda q: -q.area)
        if len(parts) > 1:
            print('canh bao: ranh bi tach khi lam tron, bo cac manh (m2):', [round(q.area, 3) for q in parts[1:]])
        out.append(parts[0])
    return out
rooms, bounds = polys('!GV'), polys('GV_BAO')
rooms = [orient(r) for r in rooms]
names = [None]*len(rooms)
for t in msp.query('TEXT[layer=="!GV_TEN"]'):
    pt = Point((t.dxf.insert.x-X0)/1000, (t.dxf.insert.y-Y0)/1000)
    for i, r in enumerate(rooms):
        if r.contains(pt):
            names[i] = t.dxf.text

# Cắt mọi ranh tại mọi giao điểm thành các ô kín, gán mỗi ô cho một phòng.
# Nhờ vậy hai phòng kề nhau dùng chung đúng một đoạn tường.
net = shapely.union_all([p.exterior for p in rooms + bounds], grid_size=0.02)
faces = [orient(f) for f in shapely.polygonize(list(getattr(net, 'geoms', [net]))).geoms]
def rings(f):
    for ring in [f.exterior, *f.interiors]:
        c = list(ring.coords)
        yield from zip(c, c[1:])
def owner_of(f):
    pt = f.representative_point()
    return next((i for i, r in enumerate(rooms) if r.contains(pt)), None)
owner = [owner_of(f) for f in faces]
# Mảnh vụn do vẽ lệch: nhập vào phòng kề có cạnh chung dài nhất
edge_faces = {}
for k, f in enumerate(faces):
    for a, b in rings(f):
        edge_faces.setdefault(frozenset((a, b)), []).append(k)
for k, f in enumerate(faces):
    if owner[k] is None and f.area < 0.5:
        near = [(math.dist(a, b), owner[j]) for a, b in rings(f) for j in edge_faces[frozenset((a, b))]
                if owner[j] is not None]
        if near:
            owner[k] = max(near)[1]
for i in range(len(rooms)):
    g = unary_union([f for f, o in zip(faces, owner) if o == i])
    parts = sorted(getattr(g, 'geoms', [g]), key=lambda q: -q.area)
    if len(parts) > 1 and parts[1].area > 0.5:
        print('canh bao:', names[i], 'bi tach, manh bo (m2):', [round(q.area, 2) for q in parts[1:]])
    rooms[i] = orient(parts[0])

segs = []
for edge, ks in edge_faces.items():
    sides = [(k, owner[k]) for k in ks if owner[k] is not None]
    if not sides or (len(sides) == 2 and sides[0][1] == sides[1][1]):
        continue
    k, left = sides[0]
    right = sides[1][1] if len(sides) == 2 else None
    a, b = next((a, b) for a, b in rings(faces[k]) if frozenset((a, b)) == edge)   # ô nằm bên trái a->b
    outdoor = len(ks) == 1
    segs.append((a, b, left, right, outdoor))

inside = unary_union(faces)
gap = unary_union([f for f, o in zip(faces, owner) if o is None])

NS = 'http://www.gbxml.org/schema'
ET.register_namespace('', NS)
def el(parent, tag, text=None, **kw):
    e = ET.SubElement(parent, f'{{{NS}}}{tag}', kw)
    if text is not None:
        e.text = str(text)
    return e
root = ET.Element(f'{{{NS}}}gbXML', temperatureUnit='C', lengthUnit='Meters', areaUnit='SquareMeters',
                  volumeUnit='CubicMeters', useSIUnitsForResults='true', version='7.03')
campus = el(root, 'Campus', id='campus')
loc = el(campus, 'Location')
el(loc, 'ZipcodeOrPostalCode', '700000'); el(loc, 'Name', 'Ho Chi Minh City'); el(loc, 'Latitude', 10.82); el(loc, 'Longitude', 106.63)
el(loc, 'CADModelAzimuth', 0)
bld = el(campus, 'Building', id='bld', buildingType='SchoolOrUniversity')
el(bld, 'Area', round(sum(r.area for r in rooms), 2))
storey = el(bld, 'BuildingStorey', id='L01')
el(storey, 'Name', 'L01'); el(storey, 'Level', 0)

def loop(parent, pts):
    pl = el(parent, 'PolyLoop')
    for p in pts:
        cp = el(pl, 'CartesianPoint')
        for v in p:
            el(cp, 'Coordinate', f'{v:.3f}')

for i, r in enumerate(rooms):
    sp = el(bld, 'Space', id=f'sp{i}', buildingStoreyIdRef='L01')
    el(sp, 'Name', names[i]); el(sp, 'Area', f'{r.area:.2f}'); el(sp, 'Volume', f'{r.area*H:.2f}')
    ring = list(r.exterior.coords)[:-1]
    loop(el(sp, 'PlanarGeometry'), [(x, y, 0) for x, y in ring])

count, win_n = {}, 0
def surface(kind, pts, spaces, width, height, azimuth, tilt):
    n = count[kind] = count.get(kind, 0) + 1
    s = el(campus, 'Surface', id=f'{kind}{n}', surfaceType=kind,
           **({'exposedToSun': 'true'} if kind == 'ExteriorWall' else {}))
    el(s, 'Name', f'{kind}-{n}')
    for k in spaces:
        el(s, 'AdjacentSpaceId', spaceIdRef=f'sp{k}')
    rg = el(s, 'RectangularGeometry')
    el(rg, 'Azimuth', f'{azimuth:.2f}'); el(rg, 'Tilt', tilt)
    cp = el(rg, 'CartesianPoint')
    for v in pts[0]:
        el(cp, 'Coordinate', f'{v:.3f}')
    el(rg, 'Width', f'{width:.3f}'); el(rg, 'Height', f'{height:.3f}')
    loop(el(s, 'PlanarGeometry'), pts)
    return s

for a, b, left, right, outdoor in segs:
    # phòng 'left' nằm bên trái a->b, nên pháp tuyến hướng ra khỏi nó là bên phải
    L = math.dist(a, b)
    az = math.degrees(math.atan2(b[1]-a[1], -(b[0]-a[0]))) % 360
    pts = [(*a, 0), (*b, 0), (*b, H), (*a, H)]
    spaces = [left] + ([right] if right is not None else [])
    kind = 'InteriorWall' if right is not None else 'ExteriorWall' if outdoor else 'InteriorWall'
    s = surface(kind, pts, spaces, L, H, az, 90)
    if kind == 'ExteriorWall' and A.wwr > 0 and L > 0.6:
        k = math.sqrt(A.wwr)
        t0, t1, z0, z1 = (1-k)/2, (1+k)/2, H*(1-k)/2, H*(1+k)/2
        q = lambda t, z: (a[0]+(b[0]-a[0])*t, a[1]+(b[1]-a[1])*t, z)
        win_n += 1
        o = el(s, 'Opening', id=f'win{win_n}', openingType='FixedWindow')
        loop(el(o, 'PlanarGeometry'), [q(t0, z0), q(t1, z0), q(t1, z1), q(t0, z1)])

def pieces(p):
    """Cắt phòng có lỗ thành các mảnh không lỗ (PolyLoop của gbXML không chứa được lỗ)."""
    if not p.interiors:
        return [p]
    x = Polygon(p.interiors[0]).representative_point().x
    _, y0, _, y1 = p.bounds
    cut = split(p, LineString([(x, y0-1), (x, y1+1)]))
    return [q for g in cut.geoms for q in pieces(g)]

for i, whole in enumerate(rooms):
  for r in pieces(whole):
    r = orient(r)
    assert r.is_valid
    ring = list(r.exterior.coords)[:-1]                     # ngược chiều kim đồng hồ
    x0, y0, x1, y1 = r.bounds
    surface('SlabOnGrade', [(x, y, 0) for x, y in ring[::-1]], [i], x1-x0, y1-y0, 0, 180)
    surface('Ceiling', [(x, y, H) for x, y in ring], [i], x1-x0, y1-y0, 0, 0)

ET.indent(root)
ET.ElementTree(root).write(A.dst, encoding='utf-8', xml_declaration=True)

# Tự kiểm: tường của mỗi phòng phải khép kín đúng bằng chu vi
bad = []
for i, r in enumerate(rooms):
    wall = sum(math.dist(a, b) for a, b, l, rt, _ in segs if i in (l, rt))
    want = r.exterior.length + sum(h.length for h in r.interiors)
    if abs(wall - want) > 0.1:
        bad.append((names[i], round(wall, 2), round(want, 2)))
ext = sum(math.dist(a, b) for a, b, l, rt, o in segs if o)
lone = sum(math.dist(a, b) for a, b, l, rt, o in segs if rt is None and not o)
print('phong', len(rooms), count, 'cua so', win_n)
print(f'tong dt phong {sum(r.area for r in rooms):.0f} m2; dt trong bao chua co phong {gap.area:.1f} m2')
print(f'tuong ngoai {ext:.0f} m; tuong khong co phong ben kia {lone:.0f} m')
print('phong chua kin:', bad)
print('phong co lo ben trong:', [(names[i], [round(Polygon(h).area, 1) for h in r.interiors]) for i, r in enumerate(rooms) if r.interiors])
