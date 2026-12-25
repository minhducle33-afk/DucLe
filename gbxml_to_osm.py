"""gbXML -> OpenStudio (.osm). Dùng: python gbxml_to_osm.py vao.xml ra.osm   (cần: pip install openstudio)"""
import sys
import xml.etree.ElementTree as ET
import openstudio

src, dst = sys.argv[1:3]
tr = openstudio.gbxml.GbXMLReverseTranslator()
model = tr.loadModel(openstudio.path(src)).get()
for e in tr.errors():
    print('loi:', e.logMessage())

# Đặt lại tên phòng theo bản vẽ (bộ chuyển đổi đặt tên theo id)
ns = '{http://www.gbxml.org/schema}'
names = {s.get('id'): s.findtext(ns+'Name') for s in ET.parse(src).iter(ns+'Space')}
for sp in model.getSpaces():
    name = names.get(sp.nameString())
    if name:
        zone = sp.thermalZone()
        sp.setName(name)
        if zone.is_initialized():
            zone.get().setName(name + ' Zone')

model.save(openstudio.path(dst), True)
spaces = model.getSpaces()
print('phong', len(spaces), 'be mat', len(model.getSurfaces()), 'cua so', len(model.getSubSurfaces()),
      f'dt san {sum(s.floorArea() for s in spaces):.0f} m2', f'the tich {sum(s.volume() for s in spaces):.0f} m3')
