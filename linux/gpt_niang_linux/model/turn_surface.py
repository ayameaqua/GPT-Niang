"""Register native paint layers before interpolating a camera direction.

Coordinates in the registration file are displacements in each part's own
unit rectangle. The current pose supplies its outline, size and position.
Only geometry is persisted. All colour comes from the active model.
"""
from dataclasses import dataclass
from functools import lru_cache
import math

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QImage, QPainter

FORMAT = QImage.Format.Format_ARGB32_Premultiplied
HINTS = QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.Antialiasing
WORLD = 1024


def pixels(image):
    return np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.width(), 4)


def as_image(array):
    array = np.ascontiguousarray(array)
    h, w = array.shape[:2]
    return QImage(array.data, w, h, array.strides[0], FORMAT).copy()


def blank(size):
    tile = QImage(size, size, FORMAT)
    tile.fill(Qt.GlobalColor.transparent)
    return tile


def semantic(part):
    node = part['parent']
    if part['id'] in ('@neck','neck'):
        return 'neck'
    if node in ('upper', 'apron', 'skirtFar', 'skirtNear'):
        return 'garment'
    return node


@dataclass
class PaintLayer:
    group: str
    image: QImage
    x: int
    y: int

    @property
    def rect(self):
        return (self.x, self.y, self.image.width(), self.image.height())


class TurnPainter(QPainter):
    """Painter targeting one registered material at the turn's sampling scale."""


class PaintStack:
    """Collect the normal painter calls, retaining original occlusion order."""
    def __init__(self, size):
        self.size = size
        self.layers = []
        self._painter = None
        self._canvas = blank(size)

    def begin(self, group):
        self.finish_layer()
        self._canvas.fill(Qt.GlobalColor.transparent)
        self._group = group
        self._painter = TurnPainter(self._canvas)
        self._painter.setRenderHints(HINTS)
        self._painter.scale(self.size / WORLD, self.size / WORLD)
        return self._painter

    def finish_layer(self):
        if self._painter is None:
            return
        self._painter.end()
        self._painter = None
        x, y, w, h = cv2.boundingRect(pixels(self._canvas)[:, :, 3])
        if w and h:
            self.layers.append(PaintLayer(self._group, self._canvas.copy(x, y, w, h), x, y))

    def groups(self):
        self.finish_layer()
        result = {}
        for layer in self.layers:
            x, y, w, h = layer.rect
            if layer.group in result:
                a, b, c, d = result[layer.group]
                x, y, w, h = min(a,x), min(b,y), max(a+c,x+w), max(b+d,y+h)
                w, h = w-x, h-y
            result[layer.group] = x, y, w, h
        for group,(x,y,w,h) in result.items():
            px,py = max(2,round(.08*w)),max(2,round(.08*h))
            result[group] = x-px,y-py,w+px*2,h+py*2
        return result

    def material(self, group, rect, resolve_depth=False):
        x, y, w, h = rect
        image = QImage(w, h, FORMAT)
        image.fill(Qt.GlobalColor.transparent)
        p = QPainter(image)
        last = max(i for i,layer in enumerate(self.layers) if layer.group == group)
        seen = False
        for i,layer in enumerate(self.layers[:last+1]):
            if layer.group == group:
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
                p.drawImage(layer.x-x, layer.y-y, layer.image)
                seen = True
            elif resolve_depth and seen:
                # These pixels were hidden in the native stack. Keep that
                # overlap when nonadjacent parts are lifted to their top Z.
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
                p.drawImage(layer.x-x, layer.y-y, layer.image)
        p.end()
        return image


@lru_cache(maxsize=64)
def unit_grid(w, h):
    x, y = np.meshgrid((np.arange(w, dtype=np.float32)+.5)/w,
                       (np.arange(h, dtype=np.float32)+.5)/h)
    return np.dstack((x,y))


def sample_field(field, uv):
    coords = uv * np.float32([field.shape[1], field.shape[0]]) - .5
    return cv2.remap(field, coords.astype(np.float32), None, cv2.INTER_LINEAR,
                     borderMode=cv2.BORDER_REPLICATE)


def inverse_map(field, amount, grid):
    if field is None:
        return grid
    # Solve u + amount * displacement(u) = target in source UV coordinates.
    source = grid
    for _ in range(3):
        source = grid - amount * sample_field(field, source)
    return source


def interpolate_rect(a, b, t):
    x, y, w, h = (v+(z-v)*t for v,z in zip(a,b))
    left, top = math.floor(x), math.floor(y)
    dest = left, top, max(1,math.ceil(x+w)-left), max(1,math.ceil(y+h)-top)
    # Place pixel centres in the floating rectangle. Rounding all part
    # origins at a sector's midpoint moves many outlines on the same frame.
    uv = unit_grid(*dest[2:])*np.float32([dest[2]/w,dest[3]/h])
    uv = uv + np.float32([(left-x)/w,(top-y)/h])
    return dest,uv


def signed_outline(alpha):
    occupied = np.uint8(alpha >= 128)
    return (cv2.distanceTransform(occupied,cv2.DIST_L2,3)
            - cv2.distanceTransform(1-occupied,cv2.DIST_L2,3))


def transfer_paint(a,b,t,group):
    """Resolve one contour and its registered pigments, in premultiplied BGRA."""
    aa,ba = a[:,:,3:4].astype(np.float32),b[:,:,3:4].astype(np.float32)
    h,w = a.shape[:2]
    if group in ('near','far','mouth','hornLeft','hornRight','earLeft','earRight','hairpin','ahoge','tail','neck'):
        # Registered eyes and extremities share the actual painted ink.
        return cv2.addWeighted(a,1-t,b,t,0)
    grid = unit_grid(w,h)
    arrival = .17 + .47*grid[:,:,0:1] + .18*grid[:,:,1:2]
    phase = np.clip((t-arrival)/.045+.5,0,1)
    weight = phase*phase*(3-2*phase)
    pigment = a*(1-weight) + b*weight
    mixed = aa*(1-t) + ba*t
    if min(w,h)>3 and aa.max()>=128 and ba.max()>=128:
        da,db = signed_outline(aa[:,:,0]),signed_outline(ba[:,:,0])
        distance = (1-t)*da+t*db
        coverage = np.clip(distance+.5,0,1)[:,:,None]*255
        # Preserve fractional ink, especially single-pixel curls and lashes.
        edge = min(1.,t*10,(1-t)*10)
        coverage = np.where((aa>212)&(ba>212),mixed,mixed*(1-edge)+coverage*edge)
        if group == 'hairBack':
            # A full crown in one view corresponds to lower locks in profile.
            # A transparent copy of the incoming locks at the outgoing crown
            # is unrelated to its antialiasing. Keep the anchor's own edge.
            anchor_alpha, anchor_distance = (aa,da) if t < .5 else (ba,db)
            outside = (anchor_alpha == 0) & (anchor_distance < -1.5)[:,:,None]
            coverage = np.where(outside,np.clip(distance+.5,0,1)[:,:,None]*255,coverage)
        coverage = np.minimum(coverage,np.maximum(aa,ba))
    else:
        coverage = mixed
    pigment = np.where(np.minimum(aa,ba)<24,np.where(aa>=ba,a,b),pigment)
    adjusted = pigment * (coverage/np.maximum(1.,pigment[:,:,3:4]))
    adjusted[:,:,3:4] = coverage
    return np.uint8(np.clip(adjusted,0,255))


def depth_order(stack, other):
    # Insertion also retains fading features that have just gone behind a
    # cheek. Their nearest shared neighbour fixes their place in the stack.
    order = list(dict.fromkeys(layer.group for layer in reversed(stack.layers)))[::-1]
    reference = list(dict.fromkeys(layer.group for layer in reversed(other.layers)))[::-1]
    for i,group in enumerate(reference):
        if group not in order:
            after = next((k for k in reference[i+1:] if k in order),None)
            order.insert(len(order) if after is None else order.index(after),group)
    return order


class TurnSurfaces:
    def __init__(self, path):
        with np.load(path, allow_pickle=False) as archive:
            self.fields = {name: archive[name].astype(np.float32) / 8192 for name in archive.files}

    def draw(self, painter, pair, first, second, t, place_face=None, adjust_fringe=None):
        """Move both native stacks into corresponding geometry, then resolve paint."""
        stacks = first, second
        if t <= 1e-7 and place_face is not None:
            # Use the same face and fringe layers at the imported anchor,
            # including the very first idle frame. One set of appendages is
            # drawn by the caller at both the anchor and its neighbouring yaws.
            bounds=first.groups()
            for group in dict.fromkeys(layer.group for layer in first.layers):
                rect=bounds[group]
                material=first.material(group,rect)
                if group=='skin':
                    place_face(material,rect)
                scale=WORLD/first.size
                painter.drawImage(QRectF(*(v*scale for v in rect)),material)
            return
        bounds = [stack.groups() for stack in stacks]
        materials = {}
        for group in bounds[0].keys() | bounds[1].keys():
            a = bounds[0].get(group, bounds[1].get(group))
            b = bounds[1].get(group, a)
            if group in ('far','near','hairpin','earLeft','earRight','hornLeft','hornRight'):
                # The far eye and ornament travel round the side of the skull.
                # Their visible width contracts as they pass behind the fringe.
                for i in (0,1):
                    if group in bounds[i] or 'fringe' not in bounds[i]:
                        continue
                    x,y,w,h = (b if i==0 else a)
                    old = bounds[1-i]['fringe']
                    new = bounds[i]['fringe']
                    cx = (x+w*.5-old[0])/old[2]
                    cy = (y+h*.5-old[1])/old[3]
                    hidden = (new[0]+new[2]*cx,new[1]+new[3]*cy-h*.28,1,max(1,h*.56))
                    if i == 0:
                        a = hidden
                    else:
                        b = hidden
            dest,grid = interpolate_rect(a,b,t)
            coordinates = []
            for side, rect in enumerate((a,b)):
                field = self.fields.get(f'{pair}.{group}.{side}')
                uv = inverse_map(field,t if side == 0 else 1-t,grid)
                coordinates.append(uv*np.float32(rect[2:])+np.float32(rect[:2])-.5)
            images = [stack.material(group,rect,True) if group in bounds[i] else None
                      for i,(stack,rect) in enumerate(zip(stacks,(a,b)))]
            samples = []
            for image,coords,rect in zip(images,coordinates,(a,b)):
                if image is None:
                    samples.append(np.zeros((dest[3],dest[2],4),np.uint8))
                else:
                    local = coords-np.float32(rect[:2])
                    samples.append(cv2.remap(pixels(image),local,None,cv2.INTER_LINEAR))
            material = as_image(transfer_paint(*samples,t,group))
            if group=='fringe' and adjust_fringe:
                material=adjust_fringe(material,dest)
            if group=='skin' and place_face:
                place_face(material,dest)
            materials[group] = dest[:2],material
        def composite(order):
            image=blank(first.size)
            p=QPainter(image)
            for group in order:
                pos,ink=materials[group]
                p.drawImage(*pos,ink)
            p.end()
            return image
        front = depth_order(first,second)
        back = depth_order(second,first)
        surface = composite(front)
        if back != front:
            other = composite(back)
            # All parts already have a single registered shape and paint.
            # Only actual overlap pixels differ when their depth swaps.
            swaps_hair = ('hairBack' in front and 'garment' in front and
                          (front.index('hairBack') > front.index('garment')) !=
                          (back.index('hairBack') > back.index('garment')))
            if swaps_hair:
                # A side view reveals the far arm and dress progressively from
                # the leading edge of the back hair. Keep ink opaque on either
                # side of that edge as it passes over each underlying feature.
                covered, exposed = (surface,other) if front.index('hairBack') > front.index('garment') else (other,surface)
                exposure = t if covered is surface else 1-t
                (hx,hy),hair = materials['hairBack']
                (ax,_),arm = materials.get('armNear',materials['garment'])
                width = max(1,hair.width())
                x = (np.arange(first.size,dtype=np.float32)[None,:]+.5-hx)/width
                if ax + arm.width()*.5 > hx + width*.5:
                    x = 1-x
                y = (np.arange(first.size,dtype=np.float32)[:,None]+.5-hy)/max(1,hair.height())
                arrival = .08+.84*np.clip(x+.15*(y-.5),0,1)
                reveal = np.clip(.5+(exposure-arrival)*width/2,0,1)[:,:,None]
                ink = pixels(covered)*(1-reveal)+pixels(exposed)*reveal
                surface = as_image(np.rint(ink).astype(np.uint8))
            else:
                surface = as_image(cv2.addWeighted(pixels(surface),1-t,pixels(other),t,0))
        painter.drawImage(QRectF(0,0,WORLD,WORLD),surface)
