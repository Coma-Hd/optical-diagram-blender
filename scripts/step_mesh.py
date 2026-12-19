"""Tessellate a STEP model to Blender-ready, part-local triangle indices in mm.

Run with Python and the gmsh package outside Blender:
    python step_mesh.py PBS252.step PBS252.mesh.json [--item PBS252]
"""

import argparse
import json
import math
from pathlib import Path


def triangle_part(model, surfaces, points, volume=None):
    """Keep one shared CAD coordinate system, with a vertex table per solid."""
    if volume is not None:
        # Orient each solid immediately before reading its faces. Two touching
        # solids can use the same surface with opposite outward normals.
        model.mesh.setOutwardOrientation(volume)
    index, verts, faces = {}, [], []
    for surface in surfaces:
        types, _, blocks = model.mesh.getElements(2, surface)
        if not len(types):
            raise ValueError(f"Surface {surface} has no mesh")
        for kind, nodes in zip(types, blocks):
            if kind != 2 or len(nodes) % 3:
                raise ValueError(f"Expected linear triangles on surface {surface}, got type {kind}")
            for offset in range(0, len(nodes), 3):
                face = []
                for tag in nodes[offset:offset + 3]:
                    tag = int(tag)
                    if tag not in index:
                        index[tag] = len(verts)
                        verts.append(points[tag])
                    face.append(index[tag])
                a, b, c = (verts[i] for i in face)
                u = [b[i] - a[i] for i in range(3)]
                v = [c[i] - a[i] for i in range(3)]
                if all(u[i] * v[i-1] == u[i-1] * v[i] for i in range(3)):
                    raise ValueError(f"Degenerate triangle on surface {surface}")
                faces.append(face)
    if not faces:
        raise ValueError("No triangles in a STEP part")
    if volume is None:
        name, color = "", [0, 0, 0, 255]
        bbox = [min(axis) for axis in zip(*verts)] + [max(axis) for axis in zip(*verts)]
    else:
        name = model.getEntityName(3, volume)
        color = model.getColor(3, volume)
        bbox = model.getBoundingBox(3, volume)
    return dict(name=name, color=color, bbox=bbox, verts=verts, faces=faces)


def convert(source, item):
    import gmsh

    gmsh.initialize(readConfigFiles=False)
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setString("Geometry.OCCTargetUnit", "MM")
        model = gmsh.model
        model.add(item)
        model.occ.importShapes(str(source), highestDimOnly=False, format="step")
        model.occ.synchronize()
        surfaces = {tag for _, tag in model.getEntities(2)}
        if not surfaces:
            raise ValueError("STEP contains no surfaces")
        bbox = model.getBoundingBox(-1, -1)
        gmsh.option.setNumber("Mesh.MeshSizeMin", 0.20)
        gmsh.option.setNumber("Mesh.MeshSizeMax", 1.5)
        gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 20)
        gmsh.option.setNumber("Mesh.ElementOrder", 1)
        gmsh.option.setNumber("Mesh.RecombineAll", 0)
        model.mesh.generate(2)
        tags, coords, _ = model.mesh.getNodes()
        if len(coords) != 3 * len(tags) or not all(map(math.isfinite, coords)):
            raise ValueError("Invalid mesh coordinates")
        points = {int(tag): list(map(float, coords[3*i:3*i+3])) for i, tag in enumerate(tags)}
        parts = []
        for _, volume in model.getEntities(3):
            boundary = [t for _, t in model.getBoundary([(3, volume)], oriented=False)]
            parts.append(triangle_part(model, boundary, points, volume))
            surfaces.difference_update(boundary)
        # Also preserve open sheets, including those in mixed STEP assemblies.
        if surfaces:
            parts.append(triangle_part(model, sorted(surfaces), points))
        return dict(item=item, bbox=bbox, parts=parts)
    finally:
        gmsh.finalize()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, metavar="INPUT.step")
    parser.add_argument("output", type=Path, metavar="OUTPUT.mesh.json")
    parser.add_argument("--item", help="Model identifier (default: input file stem)")
    args = parser.parse_args()
    if args.source.suffix.lower() not in {".step", ".stp"} or not args.source.is_file():
        parser.error("Expected an existing .step or .stp file")
    if args.output.exists():
        parser.error(f"Refusing to overwrite {args.output}")
    item = (args.item if args.item is not None else args.source.stem).strip()
    if not item:
        parser.error("Item name cannot be blank")
    try:
        result = convert(args.source.resolve(), item)
        payload = json.dumps(result, separators=(",", ":"), allow_nan=False)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(payload)
    except Exception as exc:
        parser.exit(1, f"STEP conversion failed: {exc}\n")
    parts = result["parts"]
    print(f"{item}: {len(parts)} parts, {sum(len(p['faces']) for p in parts)} triangles")


if __name__ == "__main__":
    main()
