#!/usr/bin/env python3
"""Reproduce selected source islands and explicit per-view bindings.

Selection locators choose a complete component, never clip to a shared atlas
cell. Geometry and joints live in rig-layouts.json and are reviewed together.
"""
import json
import hashlib
import argparse
import math
from pathlib import Path
from PySide6.QtGui import QGuiApplication, QImage
from extract_dragon import extract_all

ROOT=Path(__file__).resolve().parents[1]/'models/dragon'


def build_turn_atlases():
    """Sample corresponding cross-sections from the existing tail paintings."""
    for material in json.loads((ROOT / 'turn-tail.json').read_text()).values():
        source = QImage(str(ROOT / material['source']))
        if source.isNull():
            raise ValueError(material['source'])
        edges = material['edgesUV']
        atlas = QImage(128, (len(edges)-1)*16+1, QImage.Format.Format_RGBA8888)
        atlas.fill(0)
        for y in range(atlas.height()):
            position = y / 16
            i = min(int(position), len(edges)-2)
            mix = position-i
            left, right = [[a+(b-a)*mix for a, b in zip(p, q)]
                           for p, q in zip(edges[i], edges[i+1])]
            for x in range(atlas.width()):
                u = x / (atlas.width()-1)
                px = math.floor((left[0]+(right[0]-left[0])*u)*source.width())
                py = math.floor((left[1]+(right[1]-left[1])*u)*source.height())
                if 0 <= px < source.width() and 0 <= py < source.height():
                    atlas.setPixelColor(x, y, source.pixelColor(px, py))
        if not atlas.save(str(ROOT / material['src'])):
            raise OSError(material['src'])


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--hashes-only',action='store_true');args=parser.parse_args()
    app=QGuiApplication([])
    if not args.hashes_only:
        extract_all(ROOT)
        build_turn_atlases()
        layouts=json.loads((ROOT/'rig-layouts.json').read_text())
        manifest={}
        for view,rig in layouts['views'].items():
            (ROOT/view/'rig.json').write_text(json.dumps(rig,ensure_ascii=False,indent=2)+'\n')
            manifest[view]={'rig':f'{view}/rig.json','status':rig['status']}
        (ROOT/'views.json').write_text(json.dumps({'schemaVersion':1,'views':manifest},indent=2)+'\n')
        print(f'Assembled {len(manifest)} explicit view rigs')
    paths=sorted([*ROOT.rglob('*.png'),*ROOT.glob('*/rig.json'),ROOT/'views.json',ROOT/'rig-layouts.json',ROOT/'source-selections.json',*ROOT.glob('puppet.json'),*ROOT.glob('head.json'),ROOT/'turn-tail.json'])
    hashes={str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    (ROOT/'asset-hashes.json').write_text(json.dumps({'schemaVersion':1,'generator':'built-in image_gen.imagegen; component extraction and explicit Qt bindings','sha256':hashes},indent=2)+'\n')


if __name__=='__main__':main()
