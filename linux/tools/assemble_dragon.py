#!/usr/bin/env python3
"""Reproduce selected source islands and explicit per-view bindings.

Selection locators choose a complete component, never clip to a shared atlas
cell. Geometry and joints live in rig-layouts.json and are reviewed together.
"""
import json
import hashlib
import argparse
import numpy as np
import cv2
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
        edges = np.float32(material['edgesUV'])
        width, height = 128, (len(edges)-1)*16+1
        # Invert the same two affine triangles used to display each section.
        # A bilinear quad has a different diagonal near the tapered leaf.
        for key in ('src','reverseSrc'):
            # Reflection swaps the affine diagonal. Reverse the source
            # sections before sampling so both atlases have the runtime split.
            section = edges if key == 'src' else edges[:,::-1]
            u = ((np.arange(width*4)+.5)/(width*4))[None,:,None]
            station = (np.arange(height*4)+.5)/(height*4)*(len(edges)-1)
            index = station.astype(int)
            v = (station-index)[:,None,None]
            a,b = section[index,0,None,:],section[index,1,None,:]
            c,d = section[index+1,1,None,:],section[index+1,0,None,:]
            uv = np.where(u>=v,(1-u)*a+(u-v)*b+v*c,(1-v)*a+u*c+(v-u)*d)
            source = source.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
            sw,sh = source.width(),source.height()
            ink = np.frombuffer(source.constBits(),np.uint8).reshape(sh,sw,4)
            atlas4 = cv2.remap(ink,(uv*np.float32([sw,sh])-.5).astype(np.float32),
                               None,cv2.INTER_LINEAR)
            rgba = cv2.resize(atlas4,(width,height),interpolation=cv2.INTER_AREA)
            atlas = QImage(rgba.data,width,height,rgba.strides[0],source.format())
            if not atlas.save(str(ROOT / material[key])):
                raise OSError(material[key])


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
    paths=sorted([*ROOT.rglob('*.png'),*ROOT.glob('*/rig.json'),ROOT/'views.json',ROOT/'rig-layouts.json',ROOT/'source-selections.json',*ROOT.glob('puppet.json'),*ROOT.glob('head.json'),ROOT/'turn-tail.json',*ROOT.glob('turn-fields.npz')])
    hashes={str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    (ROOT/'asset-hashes.json').write_text(json.dumps({'schemaVersion':1,'generator':'built-in image_gen.imagegen; component extraction and explicit Qt bindings','sha256':hashes},indent=2)+'\n')


if __name__=='__main__':main()
