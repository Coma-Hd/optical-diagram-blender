"""Optional drawing checks, run in Blender on an exported project.

blender -b --factory-startup --disable-autoexec project.blend --python-exit-code 1 \
    -P scripts/geometry_check.py -- geometry.json
"""
import json
import math
from pathlib import Path
import re
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree


def node_id(root, nodes):
    if root is None:
        return None
    if 'node_id' in root:
        return root['node_id']
    # Older projects have only object names, sometimes with Blender's copy suffix.
    if root.name in nodes:
        return root.name
    return re.sub(r'\.\d{3,}$', '', root.name)


def world_bvh(obj, graph):
    ev = obj.evaluated_get(graph)
    mesh = ev.to_mesh()
    try:
        return BVHTree.FromPolygons([ev.matrix_world @ v.co for v in mesh.vertices],
                                    [tuple(f.vertices) for f in mesh.polygons])
    finally:
        ev.to_mesh_clear()


def check_spans(config, hardware, points, mm, warnings):
    spans = []
    for i, path in enumerate(config['paths']):
        if path.get('style') in ('fiber', 'pcf', 'pigtail'):
            continue
        ids = path['via']
        r = path.get('r', 1.65)
        radii = r if isinstance(r, list) else [r] * len(ids)
        for j, (ka, kb) in enumerate(zip(ids, ids[1:])):
            start, end = points[ka], points[kb]
            axis = (end - start).normalized()
            u = axis.orthogonal().normalized()
            v = axis.cross(u)
            # A perpendicular section also works for beams leaving the XY plane.
            offsets = [Vector((0, 0, 0))]
            for k in range(16):
                angle = k * math.tau / 16
                offsets.append(u * math.cos(angle) + v * math.sin(angle))
            hits = {}
            for ray, offset in enumerate(offsets):
                a = start + offset * radii[j] / mm
                b = end + offset * radii[j + 1] / mm
                delta = b - a
                direction = delta.normalized()
                for owner, name, tree in hardware:
                    if owner in (ka, kb):
                        continue
                    if tree.ray_cast(a, direction, delta.length)[0] is not None:
                        hits.setdefault(name, []).append(ray)
            if hits:
                warnings.append(f'{ka} -> {kb}: check non-endpoint surfaces. '
                                'A transparent or intentionally shared surface can also trigger a hit.')
            spans.append(dict(path=path.get('name', i), via=[ka, kb], hits=hits))
    return spans


def segment_distance(a, b, c, d):
    """Minimum distance for two non-degenerate finite segments."""
    u, v, w = b - a, d - c, a - c
    uu, uv, vv = u.dot(u), u.dot(v), v.dot(v)
    uw, vw = u.dot(w), v.dot(w)
    clamp = lambda x: max(0., min(1., x))
    # The minimum is either interior, or at a projection from one of the four ends.
    candidates = [(0., clamp(vw / vv)), (1., clamp((vw + uv) / vv)),
                  (clamp(-uw / uu), 0.), (clamp((uv - uw) / uu), 1.)]
    det = uu * vv - uv * uv
    if det > 1e-9 * uu * vv:
        s, t = (uv * vw - vv * uw) / det, (uu * vw - uv * uw) / det
        if 0. <= s <= 1. and 0. <= t <= 1.:
            candidates.append((s, t))
    return min((w + u * s - v * t).length for s, t in candidates)


def clearance(points, radius, closed):
    """Return the closest nonlocal jacket gap within two extra radii."""
    # Split long spans so midpoint searches remain local even on long straight leads.
    pieces = []
    arc = 0.
    if closed:
        points = points + points[:1]
    for i, (a, b) in enumerate(zip(points, points[1:])):
        length = (b - a).length
        if length < 1e-7:
            continue
        count = max(1, math.ceil(length / (2 * radius)))
        if len(pieces) + count > 100000:
            raise ValueError('very long or thin fiber, inspect at drawing scale')
        for k in range(count):
            p, q = a.lerp(b, k / count), a.lerp(b, (k + 1) / count)
            pieces.append((p, q, arc + length * (k + .5) / count, i))
        arc += length
    if not pieces:
        raise ValueError('empty fiber')
    tree = KDTree(len(pieces))
    for i, (a, b, _, _) in enumerate(pieces):
        tree.insert((a + b) * .5, i)
    tree.balance()
    best = 4 * radius
    pair = None
    for i, (a, b, x, first) in enumerate(pieces):
        for _, j, _ in tree.find_range((a + b) * .5, best + 2 * radius):
            if j <= i:
                continue
            c, d, y, second = pieces[j]
            separation = y - x
            if closed:
                separation = min(separation, arc - separation)
            if separation < 6 * radius:
                continue
            distance = segment_distance(a, b, c, d)
            if distance < best:
                best, pair = distance, [first, second]
    return dict(jacket_gap_mm=best - 2 * radius if pair else None,
                segments=pair, search_gap_mm=2 * radius)


def check_fibers(scene, mm, warnings):
    results = []
    for obj in scene.objects:
        if obj.type != 'CURVE' or obj.hide_render:
            continue
        if not obj.get('fiber') and not any(c.name.startswith('06 ') for c in obj.users_collection):
            continue
        scale = obj.matrix_world.to_scale()
        radius = obj.data.bevel_depth * mm * max(scale)
        for index, spline in enumerate(obj.data.splines):
            name = f'{obj.name} [{index}]'
            if (radius <= 0 or spline.type != 'POLY' or max(scale) - min(scale) > 1e-5
                    or any(abs(p.radius - 1) > 1e-5 for p in spline.points)):
                warnings.append(name + ': skipped, expected a circular constant-radius polyline')
                continue
            points = [(obj.matrix_world @ p.co.xyz) * mm for p in spline.points]
            try:
                result = clearance(points, radius, spline.use_cyclic_u)
            except ValueError as error:
                warnings.append(f'{name}: {error}')
                continue
            results.append(dict(name=name, radius_mm=radius, **result))
            gap = result['jacket_gap_mm']
            if gap is not None and gap < .1 * radius:
                warnings.append(f'{name}: possible self-contact, drawing gap {gap:.4g} mm')
    return results


def main(destination):
    scene = bpy.context.scene
    config = json.loads(scene['layout_json'])
    mm = 1000 * scene.unit_settings.scale_length
    nodes = config['nodes']
    points = {k: Vector((d['at'] + [0])[:3]) / mm for k, d in nodes.items()}
    warnings, hardware = [], []
    graph = bpy.context.evaluated_depsgraph_get()
    for collection in scene.collection.children:
        if collection.hide_render or not collection.name.startswith(('01 ', '02 ')):
            continue
        for obj in collection.objects:
            if obj.type == 'MESH' and not obj.hide_render:
                hardware.append((node_id(obj.parent, nodes), obj.name, world_bvh(obj, graph)))
            if obj.type == 'EMPTY':
                key = node_id(obj, nodes)
                if key in points and (obj.matrix_world.translation - points[key]).length * mm > .001:
                    warnings.append(f'{key}: moved relative to embedded beam coordinates')
    if not hardware:
        warnings.append('No hardware meshes found in collections 01 and 02')
    spans = check_spans(config, hardware, points, mm, warnings)
    fibers = check_fibers(scene, mm, warnings)
    report = dict(
        scope='Drawing checks only. Uses embedded straight spans and evaluated hardware meshes. '
              'Ray 0 is the axis, rays 1–16 sample the envelope. Endpoints, halos, arrows and fiber '
              'jackets are excluded from beam tests. Hits are geometric, irrespective of transmission. '
              'Fiber checks compare separate portions of each polyline, excluding neighbors within six '
              'radii along the curve. Null gap means no pair closer than the search gap. '
              'This does not establish real optical performance, physical clearance or alignment.',
        rays_cast=len(spans) * 17, spans=spans, fibers=fibers, warnings=warnings)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open('x', encoding='utf-8') as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print('OPTICS_GEOMETRY', json.dumps(dict(spans=len(spans), fibers=len(fibers), warnings=warnings)))


if __name__ == '__main__':
    main(Path(sys.argv[sys.argv.index('--') + 1]))
