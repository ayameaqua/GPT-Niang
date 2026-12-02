"""Registered cross-sections of one tail, including its narrow end-on view."""
import json
import math

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from .kinematics import skin_point
from .silhouette import draw_quad

NODES = ('rootUV', 'midUV', 'lowUV', 'thinUV', 'leafBaseUV', 'tipUV')


def interpolate(a, b, t):
    return tuple(x + (y-x)*t for x, y in zip(a, b))


class TurningTail:
    def __init__(self, directory, views):
        book = json.loads((directory / 'turn-tail.json').read_text())
        self.surfaces = {}
        for name in ('front', 'back', 'back-right', 'front-right'):
            spec = views[name]
            self.surfaces[name] = self.surface(directory, book['side'], spec, spec.get('flipX', False))
        for reverse in (False, True):
            spec = book['end']
            # Both end-on poses share the same root. The leaf curls towards
            # the outgoing side. The transverse samples preserve their winding.
            x, y, w, h = spec['box']
            if reverse:
                x = 850 - x - w
            frame = dict(box=[x, y, w, h])
            for key, (u, v) in zip(NODES, spec['nodes']):
                frame[key] = (1-u if reverse else u, v)
            self.surfaces[reverse] = self.surface(directory, spec, frame, reverse)

    @staticmethod
    def surface(directory, material, frame, mirror):
        x, y, w, h = frame['box']
        source = material.get('reverseSrc') if mirror else None
        texture = QImage(str(directory / (source or material['src'])))
        if texture.isNull():
            raise ValueError('缺少尾巴转面材质')
        if mirror and not source:
            texture = texture.flipped(Qt.Orientation.Horizontal)
        nodes = [(x+frame[key][0]*w, y+frame[key][1]*h) for key in NODES]
        sections = []
        for edges in material['edgesUV']:
            points = [(x+(1-u if mirror else u)*w, y+v*h) for u, v in edges]
            center = interpolate(*points, .5)
            start, end = reversed(points) if mirror else points
            direction = math.atan2(end[1]-start[1], end[0]-start[0])
            sections.append((center, math.dist(*points)*.5, direction))
        # Keep any authored oblique sections relative to the local tangent.
        # Absolute transverse angles wind in opposite directions on the two
        # sides of a U. Interpolating them directly can twist the leaf inside out.
        relative = []
        centers = [row[0] for row in sections]
        for i, (center, radius, angle) in enumerate(sections):
            normal = TurningTail.normal_angle(centers, i)
            relative.append((center, radius, (angle - normal + math.pi) % (2*math.pi) - math.pi))
        return nodes, relative, texture

    @staticmethod
    def normal_angle(points, i):
        before, after = points[max(0, i-1)], points[min(len(points)-1, i+1)]
        return math.atan2(after[0]-before[0], before[1]-after[1])

    def transition(self, first, second, fraction):
        if (first, second) not in (('back', 'back-right'), ('front-right', 'front')):
            return None
        end_on = first == 'front-right'
        if fraction < .5:
            return self.surfaces[first], self.surfaces[end_on], fraction * 2
        return self.surfaces[end_on], self.surfaces[second], fraction * 2 - 1

    @staticmethod
    def nodes(transition):
        a, b, mix = transition
        return [interpolate(p, q, mix) for p, q in zip(a[0], b[0])]

    def draw(self, painter, transition, posed, blend_material):
        a, b, mix = transition
        guide = self.nodes(transition)
        sections = []
        count = len(a[1])
        centers = [interpolate(start[0], end[0], mix) for start, end in zip(a[1], b[1])]
        for i, ((_, radius, angle), (_, other_radius, other_angle)) in enumerate(zip(a[1], b[1])):
            center = centers[i]
            station = i / (count-1) * (len(guide)-1)
            bone = min(int(station), len(guide)-2)
            weights = [float(k == bone) for k in range(len(guide)-1)]
            delta = (other_angle - angle + math.pi) % (2*math.pi) - math.pi
            orientation = self.normal_angle(centers, i) + angle + delta*mix
            nx, ny = math.cos(orientation), math.sin(orientation)
            r = radius + (other_radius-radius)*mix
            edges = [(center[0]+k*nx, center[1]+k*ny) for k in (-r, r)]
            sections.append([skin_point(edge, guide, posed, weights) for edge in edges])

        # Match pigment in longitudinal UV space. Every station has one
        # outline; front-facing and rear-facing scales cannot swap in one tick.
        atlas = blend_material(a[2], b[2], mix)
        previous = None
        for i, edges in enumerate(sections):
            if previous is not None:
                y0 = (i-1)*atlas.height()/(count-1)
                y1 = i*atlas.height()/(count-1)
                uv = ((0,y0), (atlas.width(),y0), (atlas.width(),y1), (0,y1))
                draw_quad(painter, atlas, uv, [*previous, *reversed(edges)])
            previous = edges
