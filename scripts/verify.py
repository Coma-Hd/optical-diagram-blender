"""Open a generated .blend with --background --disable-autoexec --python-exit-code 1 -P verify.py."""
import bpy, json, math
from mathutils import Matrix
s=bpy.context.scene
info=json.loads(s['layout_json'])
assert s.camera and s.camera.type=='CAMERA'
assert s.camera.data.type=='ORTHO'
assert len(bpy.data.scenes)==1
assert [s.render.resolution_x,s.render.resolution_y]==info.get('resolution',[3600,2025])
assert s.render.resolution_percentage==100
labels=[o for o in s.objects if o.type=='FONT']
art=next(c for c in s.collection.children if c.name.startswith('04 '))
assert not art.hide_render
expected={i:x['text'] for i,x in enumerate(info.get('labels',[])) if 'text' in x}
assert {o['label_index'] for o in labels}==set(expected)
to_digits=str.maketrans('₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹','0123456789'*2)
for index,text in expected.items():
    runs=sorted((o for o in labels if o['label_index']==index),key=lambda o:o.location.x)
    assert ''.join(o.data.body for o in runs)==text.translate(to_digits),text
    assert all(o['label_text']==text for o in runs),text
cam=s.camera.matrix_world
view=cam.to_3x3().col[2]
elevation=math.degrees(math.asin(max(-1,min(1,view.z))))
assert abs(elevation-info.get('camera',{}).get('elevation',53))<1e-3
identity=Matrix.Identity(3)
for o in labels:
    f=o.data.font
    assert f and (f.packed_file or f.filepath=='<builtin>'), (o.name, f)
    local=cam.inverted()@o.matrix_world
    assert o.parent==s.camera and local.translation.z<0
    assert all(col.length<1e-5 for col in (local.to_3x3()-identity).col),o.name
    shader=next(n for n in o.active_material.node_tree.nodes if n.type=='EMISSION')
    if not info.get('colored_labels',False):
        assert max(shader.inputs[0].default_value[:3])==0,o.name
for o in s.objects:
    m=o.active_material
    if m and 'face_clear' in m:
        assert m['transmission']>0 and m['face_clear']>=m['rim_clear']>=0,m.name
images=[i for i in bpy.data.images if i.source=='FILE' and i.users]
assert all(i.packed_file for i in images)
assert len(images)==sum('image' in item for item in info.get('labels',[]))
cad=sorted(n.get('file') for n in info['nodes'].values() if n.get('kind')=='cad')
assert len(cad)==len([o for o in s.objects if o.get('part')])
assert all(len(o.data.polygons)>0 for o in s.objects if o.type=='MESH')
print('OPTICS_VERIFIED',json.dumps(dict(scene=s.name,objects=len(s.objects),cad=len(cad),
    labels=len(expected),text_runs=len(labels),fonts=sorted({o.data.font.name for o in labels}),
    elevation_deg=round(elevation,3),packed_images=len(images),camera=s.camera.name,
    resolution=[s.render.resolution_x,s.render.resolution_y]),ensure_ascii=True))

