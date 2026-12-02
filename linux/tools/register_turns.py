#!/usr/bin/env python3
"""Bake geometry-only two-way registration from the installed model's native layers."""
from dataclasses import replace
import cv2
import numpy as np
from PySide6.QtGui import QGuiApplication

from gpt_niang_linux.model.assets import model_directory
from gpt_niang_linux.model.motion import Animator, VIEWS
from gpt_niang_linux.model.render import DragonRenderer
from gpt_niang_linux.model.turn_surface import pixels


def guide(image):
    # White hair and ivory skin are close in luminance. Retain their ink and
    # chroma edges while giving the alpha silhouette a contrasting surround.
    bgra = pixels(image).astype(np.float32)
    b,g,r,a = cv2.split(bgra)
    value = .36*b + .44*g + .20*r - .9*(r-g) + 85*(1-a/255)
    return np.uint8(np.clip(value,0,255))


def bounded_field(displacement):
    # Elastic relaxation on both axes limits shear in *normalised* UV space.
    # With ||dD/du|| < 1, u+tD(u) has no folds and the inverse is unique.
    f = cv2.GaussianBlur(displacement,(0,0),1.1)
    h,w = f.shape[:2]
    for _ in range(48):
        for axis,limit in ((0,.58/h),(1,.58/w)):
            rows = f if axis == 0 else f.swapaxes(0,1)
            delta = rows[1:]-rows[:-1]
            mag = np.maximum(1e-6,np.linalg.norm(delta,axis=2,keepdims=True))
            excess = delta*np.maximum(0,1-limit/mag)*.40
            rows[:-1] += excess
            rows[1:] -= excess
    sx = np.max(np.linalg.norm(np.diff(f,axis=1),axis=2))*w
    sy = np.max(np.linalg.norm(np.diff(f,axis=0),axis=2))*h
    return f / max(1.,np.hypot(sx,sy)/.88)


def register(fields, name, first, second):
    a, b = first.groups(), second.groups()
    for group in sorted(a.keys() & b.keys()):
        if group in ('tail','near','far','mouth','hornLeft','hornRight','earLeft','earRight','hairpin','ahoge'):
            continue  # These parts project their own bones or facial anchors.
        images = [guide(stack.material(group, rect[group])) for stack,rect in ((first,a),(second,b))]
        height = max(src.shape[0] for src in images)
        width = max(src.shape[1] for src in images)
        w,h = max(48,min(256,width)), max(48,min(256,height))
        guides = [cv2.resize(src,(w,h),interpolation=cv2.INTER_AREA) for src in images]
        for side in (0,1):
            flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
            flow.setFinestScale(0)
            src,dst = guides[side],guides[1-side]
            # Padding supplies an exterior guard band for curls and sleeve ends.
            pad = 16
            frames = [cv2.copyMakeBorder(im,pad,pad,pad,pad,cv2.BORDER_CONSTANT,value=85) for im in (src,dst)]
            result = flow.calc(*frames,None)[pad:pad+h,pad:pad+w]
            result /= np.float32([w,h])
            stored = cv2.resize(result,(max(16,w//2),max(16,h//2)),interpolation=cv2.INTER_AREA)
            fields[f'{name}.{group}.{side}'] = np.rint(bounded_field(stored)*8192).astype(np.int16)


def main():
    app = QGuiApplication([])
    cv2.setNumThreads(2)
    renderer = DragonRenderer(model_directory())
    if len(renderer.rigs) != 7 or renderer.view_errors:
        raise ValueError('Registration requires the imported pack and seven complete views')
    fields = {}
    pose = Animator().pose()
    bodies = {v:renderer.turn_stack(replace(pose,view=v),512) for v in VIEWS}
    names = list(VIEWS)
    for i,name in enumerate(names):
        register(fields,'body.'+name,bodies[name],bodies[names[(i+1)%len(names)]])
    head = renderer.layered_head
    names = sorted(head.choices,key=head.choices.get)
    for i,first in enumerate(names):
        second = names[(i+1)%len(names)]
        for imported in ((False,True) if 'front-left' in (first,second) else (False,)):
            stacks = [head.paint_stack(name,imported,640) for name in (first,second)]
            register(fields,head.registration_key(first,second,imported),*stacks)
    np.savez_compressed(renderer.extension_directory / 'turn-fields.npz',**fields)


if __name__ == '__main__':
    main()
