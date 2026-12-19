"""Write a standalone project with a camera-framed workspace from one scene library.
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P publish.py -- LIBRARY.blend PROJECT.blend
"""
import bpy, sys
from pathlib import Path

if not bpy.app.background or '--factory-startup' not in sys.argv or bpy.data.filepath:
    raise RuntimeError('Use a new background process with --factory-startup')
a=sys.argv[sys.argv.index('--')+1:]
source,dest=Path(a[0]).resolve(strict=True), Path(a[1]).resolve()
if dest.exists() or dest.suffix.lower()!='.blend':
    raise ValueError('Choose a new .blend output')
original=list(bpy.data.scenes)
with bpy.data.libraries.load(str(source),link=False) as (data,out):
    assert len(data.scenes)==1, data.scenes
    out.scenes=list(data.scenes)
s=out.scenes[0]
assert s.camera and 'layout_json' in s
bpy.context.window.scene=s
for scene in original:
    bpy.data.scenes.remove(scene)
bpy.data.orphans_purge(do_recursive=True)
s.render.filepath='//labeled.png'
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type!='VIEW_3D': continue
        sp=area.spaces.active
        sp.camera=s.camera
        sp.region_3d.view_perspective='CAMERA'
        sp.region_3d.view_camera_zoom=13
        sp.overlay.show_overlays=False
        sp.shading.color_type='MATERIAL'
        sp.shading.light='STUDIO'
        sp.shading.show_cavity=True
        sp.clip_end=s.camera.data.clip_end
for o in s.objects:
    if o.is_shadow_catcher:
        o.hide_set(True)
bpy.context.view_layer.update()
dest.parent.mkdir(parents=True,exist_ok=True)
assert 'FINISHED' in bpy.ops.wm.save_as_mainfile(filepath=str(dest),compress=True,relative_remap=False)
print('OPTICS_PUBLISHED',dest)

