"""Blender 4.5+ optical diagram renderer. Use mcp_render.py, or blender -b --factory-startup -P draw.py -- layout.json out [--preview]."""
import bpy, bmesh, json, math, os, re, runpy, sys, traceback, time
from pathlib import Path
from mathutils import Vector, Matrix
from math import sin, cos, pi, radians

if 'JOB' not in globals():
    args = sys.argv[sys.argv.index('--')+1:]
    JOB = [args[0],args[1],'--preview' in args]
src, dst, preview = JOB
set_density=runpy.run_path(str(Path(__file__).with_name('png_resolution.py')))['set_density']
src, dst = Path(src).resolve(), Path(dst).resolve()
if dst.exists() and any(dst.iterdir()):
    raise FileExistsError("Use a new output directory")
if bpy.app.is_job_running('RENDER'):
    raise RuntimeError("Another render is active")
D = json.loads(src.read_text(encoding='utf-8-sig'))
dst.mkdir(exist_ok=True,parents=True)
start = time.time()
def record(file,data):
    tmp = dst/(file+'.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    tmp.replace(dst/file)
def status(state,**values):
    record('status.json',dict(state=state,seconds=round(time.time()-start,2),**values))
status('building')
V=Vector
X,Y,Z=V((1,0,0)),V((0,1,0)),V((0,0,1))
U=.1   # Blender units per millimetre
def v(a):
    return V(tuple(a)+(0,)*(3-len(a)))
def unit(a):
    a=v(a)
    if a.length < 1e-7: raise ValueError('Degenerate optical axis')
    return a.normalized()
def frame(axis,up=None):
    n=unit(axis)
    up=v(up) if up is not None else (Z if abs(n.z)<.98 else Y)
    u=unit(up-n*up.dot(n))
    return Matrix((u.cross(n),u,n)).transposed()
def rel(name):
    return (src.parent / name).resolve(strict=True)
def create_scene():
    global s, optics, bodies, paths, art, stage, mat, P, report, cables
    s=bpy.data.scenes.new(D.get('name','Optical layout'))
    if bpy.context.window: bpy.context.window.scene=s
    s.unit_settings.system='METRIC'
    s.unit_settings.scale_length=.01
    s['layout_json']=json.dumps(D,ensure_ascii=False)
    def coll(title):
        c=bpy.data.collections.new(title)
        s.collection.children.link(c)
        return c
    optics=coll('01   |   CAD optics')
    bodies=coll('02   |   Schematic components')
    paths=coll('03   |   Light paths')
    art=coll('04   |   Annotations and insets')
    stage=coll('05   |   Camera and studio')
    cables=coll('06   |   Fiber paths')
    mat={}
    materials()
    custom_finishes()
    P={k:v(d['at'])*U for k,d in D['nodes'].items()}
    report={'name':s.name,'positions_mm':{k:list(p/U) for k,p in P.items()},
            'reflections':{},'CAD':{},'connections':[],'labels':[],'warnings':[],'assumptions':D.get('assumptions',[])}
    report['transmissive_materials']={m.name:dict(face=m['face_clear'],rim=m['rim_clear'],
        transmission=m['transmission']) for m in mat.values() if 'face_clear' in m}
    for k,d in D['nodes'].items(): component(k,d)
    for i,r in enumerate(D['paths']): beam(i,r)
    report['straight_errors']={}
    for a,k,b in D.get('straight',[]):
        err=(unit(P[k]-P[a])-unit(P[b]-P[k])).length
        report['straight_errors'][' / '.join((a,k,b))]=err
        if err>2e-5: raise ValueError(f'{a}, {k}, {b} are not collinear in this order')
    edges={frozenset((a,b)) for path in D['paths'] for a,b in zip(path['via'],path['via'][1:])}
    for k,entry in report['reflections'].items():
        a,_,b=entry['via']
        if any(frozenset((other,k)) not in edges for other in (a,b)):
            raise ValueError(f'{k} requires paths to both adjacent reflection nodes')
    studio()
    annotate()
    if D.get('angle_cue'): adjustment()
    record('audit.json',report)
def obj(col,name,data,at,rot=None,parent=None):
    o=bpy.data.objects.new(name,data)
    col.objects.link(o)
    if parent is not None: o.parent=parent
    o.location=at
    if rot is not None: o.rotation_euler=rot.to_euler()
    return o
def surface(name,c,metal=0,rough=.22,glass=0,clear=0):
    m=bpy.data.materials.new(name)
    m.use_nodes=True
    m.diffuse_color=(*c,1)
    t=m.node_tree
    p=t.nodes.get('Principled BSDF')
    for k,val in [('Base Color',(*c,1)),('Metallic',metal),('Roughness',rough),('Transmission Weight',glass),('IOR',1.46)]:
        p.inputs[k].default_value=val
    if clear:
        # Let the direct view through a plate coexist with its refracted image.
        # The clear component fades towards the rim to retain a polished silhouette.
        clear=float(D.get('glass_clear',{}).get(name,clear))
        if not 0<=clear<=1: raise ValueError('glass_clear values must be in [0, 1]')
        rim=.52*clear
        m['face_clear'],m['rim_clear'],m['transmission']=clear,rim,glass
        m.diffuse_color=(*c,1-.75*clear)
        mix=t.nodes.new('ShaderNodeMixShader')
        facing=t.nodes.new('ShaderNodeLayerWeight')
        fade=t.nodes.new('ShaderNodeMath')
        fade.operation='MULTIPLY_ADD'
        fade.inputs[1].default_value=rim-clear
        fade.inputs[2].default_value=clear
        t.links.new(facing.outputs['Facing'],fade.inputs[0])
        t.links.new(fade.outputs[0],mix.inputs[0])
        t.links.new(p.outputs[0],mix.inputs[1])
        t.links.new(t.nodes.new('ShaderNodeBsdfTransparent').outputs[0],mix.inputs[2])
        t.links.new(mix.outputs[0],t.nodes.get('Material Output').inputs[0])
    shadow=D.get('shadow',.29)
    if shadow < 1:
        out=t.nodes.get('Material Output')
        old=out.inputs[0].links[0].from_socket
        switch=t.nodes.new('ShaderNodeMixShader')
        fade=t.nodes.new('ShaderNodeMath')
        fade.operation='MULTIPLY'
        fade.inputs[1].default_value=1-shadow
        t.links.new(t.nodes.new('ShaderNodeLightPath').outputs['Is Shadow Ray'],fade.inputs[0])
        t.links.new(fade.outputs[0],switch.inputs[0])
        t.links.new(old,switch.inputs[1])
        t.links.new(t.nodes.new('ShaderNodeBsdfTransparent').outputs[0],switch.inputs[2])
        t.links.new(switch.outputs[0],out.inputs[0])
    mat[name]=m
def luminous(name,c,alpha=1,edge=0):
    m=bpy.data.materials.new(name)
    m.diffuse_color=(*c,1)
    m.use_nodes=True
    t=m.node_tree
    t.nodes.clear()
    N,L=t.nodes.new,t.links.new
    em=N('ShaderNodeEmission')
    em.inputs[0].default_value=(*c,1)
    shader=em
    if alpha<1:
        shader=N('ShaderNodeMixShader')
        shader.inputs[0].default_value=alpha
        L(N('ShaderNodeBsdfTransparent').outputs[0],shader.inputs[1])
        L(em.outputs[0],shader.inputs[2])
        if edge:
            f=N('ShaderNodeLayerWeight')
            f.inputs['Blend'].default_value=.5
            mult=N('ShaderNodeMath')
            mult.operation='MULTIPLY_ADD'
            mult.inputs[1].default_value=edge
            mult.inputs[2].default_value=alpha
            L(f.outputs['Facing'],mult.inputs[0])
            L(mult.outputs[0],shader.inputs[0])
    L(shader.outputs[0],N('ShaderNodeOutputMaterial').inputs[0])
    if hasattr(m,'cycles'): m.cycles.emission_sampling='NONE'
    mat[name]=m
    return m
def materials():
    surface('graphite',(.031,.049,.073),.68,.31)
    surface('dark',(.007,.013,.025),.54,.32)
    surface('steel',(.38,.48,.59),.86,.22)
    surface('glass',(.40,.78,.99),.015,.055,.86,.68)
    surface('plate',(.31,.67,.98),.035,.065,.81,.66)
    # Multiple crossings of the outer cube and its internal coating compound opacity.
    surface('splitter_glass',(.35,.81,.99),.012,.048,.87,.83)
    surface('splitter_film',(.19,.68,.96),.028,.055,.80,.78)
    surface('mirror',(.38,.68,.91),.45,.11,.08)
    surface('violet',(.54,.20,.84),.05,.085,.64,.42)
    surface('jade',(.10,.77,.52),.03,.075,.80,.57)
    surface('sapphire',(.14,.37,.87),.035,.075,.82,.60)
    surface('white',(1,1,1),0,.7)
    luminous('led',(.02,.86,.55))
    for k,c in D.get('colors',{}).items(): luminous(k,c)
    luminous('ink',(0,0,0))
def mesh(col,name,verts,faces,m,at=(0,0,0),R=None,parent=None,bevel=0,smooth=False,fix=False):
    data=bpy.data.meshes.new(name)
    data.from_pydata(verts,[],faces)
    if fix:
        bm=bmesh.new()
        bm.from_mesh(data)
        bmesh.ops.recalc_face_normals(bm,faces=bm.faces[:])
        bm.to_mesh(data)
        bm.free()
    data.update()
    if smooth:
        data.polygons.foreach_set('use_smooth',[True]*len(data.polygons))
        data.set_sharp_from_angle(angle=radians(29))
    data.materials.append(mat[m])
    o=obj(col,name,data,at,R,parent)
    if bevel:
        mod=o.modifiers.new('Polished edges','BEVEL')
        mod.width=bevel*U
        mod.segments=4
        o.modifiers.new('Facet normals','WEIGHTED_NORMAL')
    return o
def box(parent,name,pos,dims,m,b=.25):
    w,h,d=[a*.5*U for a in dims]
    verts=[(i*w,j*h,k*d) for k in (-1,1) for i,j in [(-1,-1),(1,-1),(1,1),(-1,1)]]
    return mesh(bodies,name,verts,[(3,2,1,0),(4,5,6,7)]+[(i,(i+1)%4,(i+1)%4+4,i+4) for i in range(4)],m,v(pos)*U,parent=parent,bevel=b)
def revolved(col,name,profile,m,at,R=None,parent=None,bevel=0,cap=True,segments=96):
    verts=[]
    faces=[]
    for j,(z,r) in enumerate(profile):
        for i in range(segments):
            a=2*pi*i/segments
            verts.append((r*cos(a)*U,r*sin(a)*U,z*U))
            if j:
                u=(j-1)*segments+i
                w=(j-1)*segments+(i+1)%segments
                faces.append((u,w,w+segments,u+segments))
    if cap:
        faces.extend([tuple(reversed(range(segments))),tuple(range(len(verts)-segments,len(verts)))])
    return mesh(col,name,verts,faces,m,at,R,parent,bevel,smooth=True)
def disc(parent,name,r,h,z,m,b=.12,x=0,y=0):
    return revolved(bodies,name,[(-h/2,r),(h/2,r)],m,v([x,y,z])*U,parent=parent,bevel=b)
def component(k,d):
    kind=d.get('kind','point')
    if kind=='point': return
    pos=P[k]
    if 'reflect' in d:
        prev,nxt=d['reflect']
        a,b=unit(pos-P[prev]),unit(P[nxt]-pos)
        axis=unit(b-a)
        err=(a-2*a.dot(axis)*axis-b).length
        if err>2e-5: raise ValueError(f'{k}: reflection error {err}')
        report['reflections'][k]=dict(via=[prev,k,nxt],normal=list(axis),error=err)
    elif 'along' in d:
        a,b=d['along']
        axis=unit(P[b]-P[a])
    else: axis=unit(d.get('axis',[1,0,0]))
    R=frame(axis,d.get('up'))
    scale=d.get('scale',1.)
    if scale<=0: raise ValueError('Scale must be positive')
    parent=obj(optics if kind=='cad' else bodies,k,None,pos,R)
    parent['node_id']=k
    parent.empty_display_type='PLAIN_AXES'
    parent.empty_display_size=.35
    parent.scale=(scale,)*3
    parent['description']=d.get('note',kind)
    m=d.get('material')
    r=d.get('radius',12.7)
    t=d.get('thickness',4.)
    if kind=='cad':
        path=rel(d['file'])
        model=json.loads(path.read_text(encoding='utf-8-sig'))
        origin=v(d.get('origin',[0,0,0]))
        srcR=frame(d.get('cad_axis',[0,0,1]),d.get('cad_up',[0,1,0])).transposed()
        parent['part']=model['item']
        parent['source']=d.get('url','')
        report['CAD'][k]=dict(item=model['item'],display_scale=scale,origin=list(origin),parts=len(model['parts']),url=parent['source'])
        selected=d.get('show_parts',list(range(len(model['parts']))))
        if not selected or any(type(i) is not int or not 0<=i<len(model['parts']) for i in selected):
            raise ValueError('show_parts must select existing zero-based CAD solids')
        report['CAD'][k]['shown_parts']=sorted(set(selected))
        for i,p in enumerate(model['parts']):
            if i not in selected: continue
            verts=[srcR@((v(a)-origin)*U) for a in p['verts']]
            name=k+' | '+model['item']+' | '+str(i)
            mesh(optics,name,verts,p['faces'],d.get('parts',{}).get(str(i),m or 'glass'),parent=parent,smooth=True,fix=True)
    elif kind=='pump_module':
        pump_module(parent)
    elif kind=='sesam':
        box(parent,'SESAM | gold base',(0,0,-5.7),(21,23,6.5),'SESAM | gold carrier',.65)
        box(parent,'SESAM | substrate',(0,0,-1.5),(16,16,2.7),'graphite',.28)
        box(parent,'SESAM | active layer',(0,0,-.095),(12.5,12.5,.19),'SESAM | absorber',.05)
    elif kind=='splitter':
        if 'reflect' not in d or abs(a.dot(b))>1e-4:
            raise ValueError('A cube splitter requires a 90 degree reflected path')
        side=d.get('side',25.4)
        parent.rotation_euler=Matrix((b,a.cross(b),a)).transposed().to_euler()
        box(parent,k+' | cube',[0,0,0],[side]*3,m or 'splitter_glass',.28)
        coating=box(parent,k+' | diagonal',[0,0,0],[side*1.39,side*.99,.12],d.get('coating','splitter_film'),.02)
        coating.rotation_euler.y=-pi/4
    elif kind in ('box','crystal','cube','screen'):
        l,w,h=d.get('size',[25.4]*3 if kind=='cube' else [24,12,12])
        box(parent,k+' | body',[0,0,0],[w,h,l],m or ('violet' if kind=='crystal' else 'glass'),d.get('bevel',.4))
    elif kind in ('mirror','plate','disc','etalon'):
        disc(parent,k+' | substrate',r,t,-t/2 if kind=='mirror' else 0,m or {'mirror':'mirror','etalon':'jade'}.get(kind,'plate'))
    elif kind=='lens':
        sag=d.get('sag',min(r*.25,t*.65))
        if not 0<sag<t or sag>r: raise ValueError('Invalid lens sag')
        roc=(r*r+sag*sag)/(2*sag)
        profile=[(-t/2,r)]+[(t/2-roc+math.sqrt(max(0,roc**2-u**2)),u) for u in [r*(1-j/24) for j in range(24)]]
        revolved(bodies,k+' | lens',profile,m or 'glass',V((0,0,0)),parent=parent,bevel=.055)
    elif kind=='source':
        l,w,h=d.get('size',[47,35,28])
        box(parent,k+' | laser head',[0,0,-l/2-6],[w,h,l],m or 'graphite',1.4)
        box(parent,k+' | front bezel',[0,0,-6],[w*.98,h*.98,2.4],'dark',.64)
        box(parent,k+' | rear cap',[0,0,-l-5],[w*.99,h*.99,2.6],'dark',.6)
        for z,depth,rad,finish in [(-3.8,2.8,.425,'steel'),(-2,2.4,.39,'dark'),(-.7,1.4,.304,'steel'),(-.25,.6,.276,'sapphire')]:
            disc(parent,k+' | aperture',h*rad,depth,z,finish)
        for i in range(9):
            box(parent,k+' | cooling fin',[0,h*.5,-l*(.27+.067*i)-6],[w*.72,.68,l*.029],'dark',.19)
        for i in [-1,1]:
            for j in [-1,1]:
                disc(parent,k+' | fastener',.89,.6,-4.7,'steel',.1,w*.397*i,h*.387*j)
        box(parent,k+' | status lamp',[-w*.27,h*.501,-l*.14-6],[w*.13,.24,.92],'led',.095)
    else: raise ValueError('Unknown component: '+kind)

def pump_module(parent):
    """Build a schematic 60 x 52 x 14 mm package. The fibre starts at the origin."""
    if 'LD | satin gold' not in mat:
        surface('LD | satin gold', (.93, .64, .17), .64, .32)
        surface('LD | plated sidewalls', (.69, .38, .077), .59, .28)
        surface('LD | copper spreader', (.64, .29, .137), .69, .29)
        surface('LD | nickel', (.59, .65, .71), .68, .285)
        surface('LD | ceramic', (.79, .78, .73), .05, .37)

        # A broad diagonal finish across the lid keeps the centre readable
        # even when the studio lights are nearly normal to the package.
        tree = mat['LD | satin gold'].node_tree
        coords = tree.nodes.new('ShaderNodeTexCoord')
        direction = tree.nodes.new('ShaderNodeVectorMath')
        direction.operation = 'DOT_PRODUCT'
        direction.inputs[1].default_value = (.42, 0, .58)
        ramp = tree.nodes.new('ShaderNodeValToRGB')
        ramp.color_ramp.interpolation = 'EASE'
        ramp.color_ramp.elements[0].color = (.82, .48, .084, 1)
        ramp.color_ramp.elements[1].color = (.79, .435, .061, 1)
        ramp.color_ramp.elements.new(.36).color = (.96, .68, .167, 1)
        ramp.color_ramp.elements.new(.68).color = (1, .834, .384, 1)
        tree.links.new(coords.outputs['Generated'], direction.inputs[0])
        tree.links.new(direction.outputs['Value'], ramp.inputs[0])
        tree.links.new(ramp.outputs[0], tree.nodes['Principled BSDF'].inputs['Base Color'])

    def part(name, xyz, size, finish, bevel=.16):
        return box(parent, 'LD | ' + name, xyz, size, finish, bevel)

    def cap(name, x, y, z, radius, height, finish, sides=40):
        # Circular heads point up (+Y); the ferrule below points along +Z.
        return revolved(bodies, 'LD | ' + name, [(-height/2, radius), (height/2, radius)],
                        finish, v([x, y, z])*U, frame((0, 1, 0)), parent,
                        bevel=min(.09, height*.2), segments=sides)

    # Flanged heat spreader, hermetic case, weld line and stepped cover.
    part('mounting flange', (0, -5.7, -38), (26, 2.6, 44), 'LD | copper spreader', .54)
    part('mounting foot', (0, -4.18, -38), (22.2, .50, 31.7), 'LD | nickel', .19)
    part('housing', (0, .48, -38), (21.2, 8.9, 30.8), 'LD | plated sidewalls', .66)
    part('lid joint', (0, 4.96, -38), (21.65, .46, 31.06), 'graphite', .16)
    part('lid rim', (0, 5.4, -38), (21.8, .65, 31.2), 'LD | nickel', .22)
    part('lid', (0, 6.24, -38), (21.4, 1.52, 30.9), 'LD | satin gold', .56)

    # Two seven-lead banks and four mounting screws with inset hex sockets.
    for side in (-1, 1):
        part('ceramic feedthrough', (11.4*side, .1, -38), (2.2, 3.25, 27.6), 'LD | ceramic', .35)
        for j in range(7):
            z = -38 + (j-3)*4.0
            part('contact pad', (12.62*side, .10, z), (.84, 1.9, 2.1), 'LD | plated sidewalls')
            part('terminal', (19.40*side, .1, z), (13.2, .83, 1.24), 'LD | nickel', .145)
        for z in (-19.28, -56.72):
            x = side*9.46
            cap('washer', x, -4.24, z, 2.25, .38, 'steel')
            cap('bolt', x, -3.59, z, 1.78, .98, 'LD | nickel')
            cap('hex socket', x, -3.08, z, .91, .08, 'dark', 6)

    # Metal transition from the hermetic housing to the flexible pigtail.
    disc(parent, 'LD | ferrule seat', 4.32, 3.1, -21.36, 'LD | plated sidewalls', .26)
    disc(parent, 'LD | ferrule', 3.64, 8.9, -15.63, 'LD | nickel', .19)
    for z in (-19.42, -12.17):
        disc(parent, 'LD | ferrule band', 3.81, .65, z, 'steel', .13)
    revolved(bodies, 'LD | strain relief',
             [(-11.38, 3.32), (-10.43, 3.32), (-2.1, 1.72), (-1.4, 1.62)],
             'graphite', v((0, 0, 0)), parent=parent, bevel=.15, segments=48)
    disc(parent, 'LD | fibre guide', 1.32, 1.55, -.775, 'LD | nickel', .12)

def custom_finishes():
    surface('Fiber | platinum gray',(.28,.35,.43),.46,.275)
    surface('Fiber | amethyst',(.238,.055,.482),.14,.226)
    surface('Coated collimator',(.23,.725,.99),.035,.055,.77,.56)
    surface('Fluoride crystal',(.32,.82,.86),.03,.068,.74,.50)
    surface('OC | translucent',(.20,.50,.91),.11,.07,.70,.46)
    surface('Indigo retarder',(.19,.49,.90),.045,.081,.76,.52)
    surface('SESAM | gold carrier',(.96,.56,.087),.69,.21)
    surface('SESAM | absorber',(.063,.018,.090),.37,.15)
    luminous('Adjustment | black',(0,0,0))
    jacket=mat['Fiber | amethyst'].node_tree.nodes.get('Principled BSDF')
    jacket.inputs['Coat Weight'].default_value=.34
    jacket.inputs['Coat Roughness'].default_value=.17

def route_cable(collection,name,points,radius,finish):
    c=bpy.data.curves.new(name,'CURVE')
    c.dimensions='3D'
    c.resolution_u=2
    c.bevel_depth=radius*U
    c.bevel_resolution=5
    c.use_fill_caps=True
    poly=c.splines.new('POLY')
    poly.points.add(len(points)-1)
    for p,q in zip(poly.points,points):
        p.co=(*q,1)
    c.materials.append(mat[finish])
    o=obj(collection,name,c,(0,0,0))
    return o

def smooth_cable(points):
    """Centripetal Catmull-Rom through each specified point, with straight end tangents."""
    if len(points)==2:
        return points
    result=[]
    extended=[2*points[0]-points[1],*points,2*points[-1]-points[-2]]
    for i in range(len(points)-1):
        p,q,r,s=extended[i:i+4]
        a,b,c=[(y-x).length**.5 for x,y in ((p,q),(q,r),(r,s))]
        if min(a,b,c)<1e-6:
            raise ValueError('Consecutive fiber control points must differ')
        m1=b*((q-p)/a-(r-p)/(a+b)+(r-q)/b)
        m2=b*((r-q)/b-(s-q)/(b+c)+(s-r)/c)
        for j in range(32):
            t=j/32
            result.append((2*t**3-3*t*t+1)*q+(t**3-2*t*t+t)*m1+
                          (-2*t**3+3*t*t)*r+(t**3-t*t)*m2)
    return result+[points[-1]]

def coil_points(d,A,B,r):
    """Wind along the two terminals, with optional lift away from the coil plane."""
    axis=unit(B-A)
    up=v(d.get('up',Z if abs(axis.dot(Y))>.98 else Y))
    up=unit(up-axis*axis.dot(up))
    normal=up.cross(axis)
    count=d.get('turns',2)
    if type(count) is not int or not 1<=count<=100:
        raise ValueError('turns must be an integer from 1 to 100')
    length=(B-A).length/U
    rx,ry,pitch,depth=[n*U for n in d.get('coil',[.2*length,.20*length,.17*length,max(.08*length,4*r)])]
    if min(rx,ry,pitch)<=0 or pitch*count>=(B-A).length:
        raise ValueError('Positive radii and pitch required, with turns * pitch below terminal distance')
    points=[A]
    for i in range(320*count+1):
        t=i/(320*count)
        theta=2*pi*count*t
        run=pitch*count*(t-.5)+rx*sin(theta)
        # Match straight leads at both terminals without flattening the first crossover.
        fade=min(1.,24*count*min(t,1-t))
        lift=depth*sin(theta)*fade*fade*(3-2*fade)
        points.append((A+B)*.5+axis*run+up*(ry*(1-cos(theta)))+normal*lift)
    return points+[B]

def pigtail_points(d,A,B):
    # A leftward exit and rightward return, with the loop placed beyond both ports.
    cx=min(A.x,B.x)-d.get('lead',16)*U
    ymid=(A.y+B.y)*.5
    dy=(B.y-A.y)*.5
    if abs(dy)<1e-5: raise ValueError('Use separate Y positions or specify pigtail points')
    radius=U*d.get('loop_radius',30)
    depth=U*d.get('depth',11)
    points=[A]
    for i in range(801):
        t=i/800
        theta=5*pi*t
        inset=sin(pi*t)**2
        x=cx-radius*((1-.417*inset)*sin(theta)+.233*inset)
        y=ymid-dy*(1-.54*inset)*cos(theta)
        z=A.z+(B.z-A.z)*t*t*(3-2*t)+depth*sin(2*pi*t)*sin(pi*t)
        points.append(V((x,y,z)))
    return points+[B]

def check_cable(name,points,r):
    """Screen non-neighboring sections for self-contact using a spatial index."""
    from mathutils.kdtree import KDTree
    lengths=[0.]
    for a,b in zip(points,points[1:]):
        lengths.append(lengths[-1]+(b-a).length)
    total=lengths[-1]
    samples=max(2,min(25000,math.ceil(total/(r*U*.25))+1))
    step=total/(samples-1)
    tree=KDTree(samples)
    pts=[]
    seg=1
    for j in range(samples):
        t=j*step
        while seg<len(points)-1 and lengths[seg]<t: seg+=1
        frac=(t-lengths[seg-1])/max(1e-12,lengths[seg]-lengths[seg-1])
        p=points[seg-1].lerp(points[seg],min(frac,1.))
        tree.insert(p,j)
        pts.append(p)
    tree.balance()
    hit=False
    for j,p in enumerate(pts):
        if any(abs(i-j)*step>6*r*U for _,i,_ in tree.find_range(p,2*r*U)):
            hit=True
            break
    if hit: report['warnings'].append(name+' may touch itself. Review the coil pitch, depth and radius.')
    report.setdefault('fiber_checks',{})[name]=dict(samples=samples,possible_self_contact=hit,
        sample_step_mm=round(step/U,5),length_as_drawn_mm=round(total/U,3))

def fiber_path(d):
    ids=d['via']
    style=d['style']
    name=d['name']
    radius=d.get('r',1.2)
    if not isinstance(radius,(int,float)) or not radius>0: raise ValueError('Fiber r must be a positive radius')
    if len(ids)<2: raise ValueError('A fiber requires at least two nodes')
    A,B=P[ids[0]],P[ids[-1]]
    controls=d.get('points',[])
    if controls and len(ids)!=2: raise ValueError('Use two via nodes with intermediate points')
    if controls or style=='fiber' or len(ids)>2:
        points=smooth_cable([A,*[v(q)*U for q in controls],B] if controls else [P[k] for k in ids])
    elif style=='pcf':
        points=coil_points(d,A,B,radius)
    else:
        points=pigtail_points(d,A,B)
    finish='Fiber | amethyst' if style=='pcf' else 'Fiber | platinum gray'
    o=route_cable(cables,name,points,radius,d.get('material',finish))
    o['fiber']=True
    if d.get('ferrule',style=='pigtail'):
        R=frame(B-points[-2])
        revolved(cables,name+' | micro ferrule',[(-5.8,1.62),(-.4,1.62),(0,1.35)],'steel',B,R,bevel=.085)
        revolved(cables,name+' | exit glass',[(-.14,1.01),(.14,1.01)],'glass',B,R,bevel=.05)
    report['connections'].append(dict(name=name,via=ids,style=style,radius=radius))
    check_cable(name,points,radius)

def spectrum(d):
    a,b=d['via']
    A,B=P[a],P[b]
    L=(B-A).length/U
    R=frame(B-A)
    name=d['name']
    r=d.get('r',1.65)
    if not isinstance(r,(int,float)) or not r>0: raise ValueError('Spectrum r must be a positive radius')
    stops=d.get('stops',[(0,(.40,.036,.84)),(.18,(.125,.076,.94)),(.32,(.028,.34,.93)),
           (.45,(.022,.74,.60)),(.55,(.23,.83,.115)),(.69,(.995,.83,.032)),
           (.78,(1,.385,.018)),(.92,(.985,.09,.036)),(1,(1,.055,.055))])
    if (not 2<=len(stops)<=32 or stops[0][0]!=0 or stops[-1][0]!=1
        or any(a[0]>=b[0] for a,b in zip(stops,stops[1:]))):
        raise ValueError('Spectrum stops must increase strictly from 0 to 1')
    body=luminous(name,stops[0][1],d.get('opacity',.74))
    nt=body.node_tree
    tc=nt.nodes.new('ShaderNodeTexCoord')
    split=nt.nodes.new('ShaderNodeSeparateXYZ')
    ramp=nt.nodes.new('ShaderNodeValToRGB')
    nt.links.new(tc.outputs['Generated'],split.inputs[0])
    nt.links.new(split.outputs['Z'],ramp.inputs[0])
    cr=ramp.color_ramp
    cr.interpolation='EASE'
    cr.elements.remove(cr.elements[1])
    cr.elements[0].color=(*stops[0][1],1)
    for t,c in stops[1:]: cr.elements.new(t).color=(*c,1)
    nt.links.new(ramp.outputs[0],nt.nodes.get('Emission').inputs[0])
    tip=min(4.5*r,L*.33) if d.get('arrow',True) else 0
    segments=[(name,[(0,r),(L-tip,r)])]
    if tip:
        luminous(name+' | tip',stops[-1][1],.8)
        segments.append((name+' | tip',[(L-tip,r*2.23),(L,.003)]))
    for matID,profile in segments:
        o=revolved(paths,matID,profile,matID,A,R,cap=True,segments=64)
        o.visible_shadow=o.visible_glossy=o.visible_diffuse=False
    report['connections'].append(dict(name=name,via=[a,b],style='spectrum',radius=r))

def adjustment():
    # Camera-space angle cue, separate from the actual optical path.
    spec={} if D['angle_cue'] is True else D['angle_cue']
    key=spec.get('node','OC')
    center=orient.transposed()@(P[key]-cam.location)
    radius=spec.get('radius',.049)*span
    def plane(x,y):
        return cam.location+orient@V((center.x+x,center.y+y,-span))
    def arc(t):
        return plane(radius*cos(t),radius*sin(t))
    lo,hi=radians(spec.get('start',-104)),radians(spec.get('end',-29))
    if radius<=0 or not 0<hi-lo<2*pi: raise ValueError('Invalid angle_cue radius or arc')
    pts=[arc(lo+(hi-lo)*j/60) for j in range(61)]
    o=route_cable(art,key+' | adjustable angle',pts,span*.00145/U,'Adjustment | black')
    o.visible_shadow=o.visible_diffuse=o.visible_glossy=o.visible_transmission=False
    for t,sign in [(lo,-1),(hi,1)]:
        dx=-sign*sin(t)
        dy=sign*cos(t)
        x=radius*cos(t)
        y=radius*sin(t)
        l=span*.013
        width=span*.0068
        verts=[plane(x+dx*l*.81,y+dy*l*.81),plane(x-dx*l*.27-dy*width,y-dy*l*.27+dx*width),plane(x-dx*l*.27+dy*width,y-dy*l*.27-dx*width)]
        o=mesh(art,key+' | angle pointer',verts,[(0,1,2)],'Adjustment | black')
        o.visible_shadow=o.visible_diffuse=o.visible_glossy=o.visible_transmission=False


def beam(i,d):
    d=dict(d)
    d.setdefault('name','Beam '+str(i+1))
    if d.get('style') in ('fiber','pigtail','pcf'): return fiber_path(d)
    if d.get('style')=='spectrum': return spectrum(d)
    ids=d['via']
    if len(ids)<2: raise ValueError('Path requires at least two nodes')
    if d.get('closed') and ids[0]!=ids[-1]: raise ValueError('Open resonator path')
    r=d.get('r',1.65)
    rr=r if isinstance(r,list) else [r]*len(ids)
    if len(rr)!=len(ids) or min(rr)<=0: raise ValueError('Invalid beam radii')
    name=d.get('name','Beam '+str(i+1))
    env=name+' | envelope'
    warm={'red':[.98,.105,.125], 'orange':[1,.385,.046], 'yellow':[1,.666,.050]}
    default=('red','orange','yellow')[i%3]
    color=d.get('color',d.get('tone',default))
    if isinstance(color,str): color=warm[color]
    alpha=d.get('opacity',.33)
    edge=d.get('edge',.095)
    glow=d.get('glow',0 if d.get('style')=='dashed' else .082)
    core=d.get('core',.30)
    if not (0<=alpha<=1 and 0<=alpha+edge<=1 and 0<=glow<=1 and 0<=core<=1):
        raise ValueError('Check opacity, opacity+edge, core and glow ranges for '+name)
    luminous(env,color,alpha,edge)
    if glow:
        luminous(name+' | halo', color,glow,-glow)
    if core:
        hot=[.86*x+.39 for x in color]
        luminous(name+' | core',d.get('core_color',hot),.61)
    if d.get('arrow'): luminous(name+' | direction',color,.50)
    report['connections'].append(dict(name=name,via=ids,radii=rr,color=color,opacity=alpha,glow=glow))
    for j,(ka,kb) in enumerate(zip(ids,ids[1:])):
        A,B=P[ka],P[kb]
        axis=unit(B-A)
        L=(B-A).length/U
        R=frame(axis)
        arrow=min(rr[j+1]*6.3,L*.36) if d.get('arrow') and j==len(ids)-2 else 0
        parts=[(env,[(0,rr[j]),(L-arrow,rr[j+1])],False)]
        if glow: parts.append((name+' | halo',[(0,rr[j]*1.85),(L-arrow,rr[j+1]*1.85)],False))
        if core: parts.append((name+' | core',[(0,core*rr[j]),(L-arrow,core*rr[j+1])],False))
        if arrow: parts.append((name+' | direction',[(L-arrow,rr[j+1]*2.26),(L,.005)],True))
        if d.get('style')=='dashed':
            dash_len=L-arrow
            period=d.get('period',11.2)
            duty=d.get('duty',.584)
            if period<=0 or not 0<duty<1:
                raise ValueError('Dash period must be positive, duty strictly between 0 and 1')
            count=max(2,round(dash_len/period))
            if count>500: raise ValueError('Increase dash period to stay within 500 dashes per segment')
            # Center a dash on each endpoint, including both reflective turns.
            period=dash_len/count
            pieces=[]
            for n in range(count+1):
                z1=max(0,period*(n-.5*duty))
                z2=min(dash_len,period*(n+.5*duty))
                def rr_at(z): return rr[j]+(rr[j+1]-rr[j])*z/dash_len
                # Short fillets give each printed dash a rounded end.
                delta=min(.54,(z2-z1)*.24)
                p=[(z1,rr_at(z1)*.81),(z1+delta,rr_at(z1+delta)),(z2-delta,rr_at(z2-delta)),(z2,rr_at(z2)*.81)]
                pieces.append((env,p,True))
                if glow: pieces.append((name+' | halo',[(z,r*1.85) for z,r in p],False))
                if core: pieces.append((name+' | core',[(z1,core*rr_at(z1)),(z2,core*rr_at(z2))],True))
            if arrow: pieces.append(parts[-1])
            parts=pieces
        for m,prof,cap in parts:
            o=revolved(paths,m+' | '+ka+' - '+kb,prof,m,A,R,cap=cap,segments=48)
            o.visible_shadow=False
            o.visible_diffuse=False
            o.visible_glossy=False
            o.visible_volume_scatter=False

def studio():
    global cam,W,H,span,orient
    C=D.get('camera',{})
    W,H=D.get('resolution',[3600,2025])
    ppi=float(D.get('ppi',600))
    if not 1<=ppi<=10000: raise ValueError('Invalid print density')
    report['print']=dict(ppi=ppi,width_mm=round(W/ppi*25.4,2),height_mm=round(H/ppi*25.4,2))
    s.render.engine='CYCLES'
    s.render.resolution_x=W
    s.render.resolution_y=H
    s.render.resolution_percentage=min(100,max(1,round(150000/W))) if preview else 100
    s.render.image_settings.file_format='PNG'
    s.render.image_settings.color_mode='RGB'
    s.render.image_settings.color_depth='8' if preview else '16'
    s.view_settings.view_transform='Standard'
    s.cycles.samples=20 if preview else D.get('samples',64)
    s.cycles.use_denoising=True
    s.cycles.adaptive_threshold=.075 if preview else .031
    s.cycles.transparent_max_bounces=24
    s.cycles.transmission_bounces=9
    s.cycles.max_bounces=12
    s.cycles.caustics_refractive=False
    s.cycles.caustics_reflective=False
    s.cycles.sample_clamp_indirect=3
    report['backend']='CPU'
    if D.get('gpu',True):
        prefs=bpy.context.preferences.addons.get('cycles')
        if prefs:
            for mode in ['OPTIX','CUDA','HIP','METAL','ONEAPI']:
                try:
                    cp=prefs.preferences
                    cp.compute_device_type=mode
                    cp.get_devices()
                    if not any(d.type==mode for d in cp.devices): continue
                    for d in cp.devices: d.use=d.type==mode
                    s.cycles.device='GPU'
                    report['backend']=mode
                    break
                except (TypeError,RuntimeError): pass
    yaw,el=map(radians,[C.get('yaw',0),C.get('elevation',53)])
    view=V((sin(yaw)*cos(el),-cos(yaw)*cos(el),sin(el)))
    orient=Matrix((V((cos(yaw),sin(yaw),0)),V((-sin(yaw)*sin(el),cos(yaw)*sin(el),cos(el))),view)).transposed()
    bpy.context.view_layer.update()
    corners=[o.matrix_world@V(p) for o in s.objects if o.type in ('MESH','CURVE') for p in o.bound_box]
    if not corners: raise ValueError('Empty layout')
    projected=[orient.transposed()@p for p in corners]
    lo=V(tuple(min(x) for x in zip(*projected)))
    hi=V(tuple(max(x) for x in zip(*projected)))
    span=max((hi.x-lo.x)/C.get('fill_x',.86),(hi.y-lo.y)*W/H/C.get('fill_y',.71))
    target=orient@((lo+hi)*.5+V((C.get('shift_x',0)*span,C.get('shift_y',0)*span*H/W,0)))
    cam=obj(stage,'Orthographic',bpy.data.cameras.new('Optical layout'),target+view*(span*3+(hi-lo).z),orient)
    cam.data.type='ORTHO'
    cam.data.ortho_scale=span
    cam.data.clip_end=max(1000,10*span+(hi-lo).z*2)
    s.camera=cam
    report['camera']=dict(scale=span,yaw=math.degrees(yaw),elevation=math.degrees(el),resolution=[W,H])
    if not 45<=round(math.degrees(el),5)<=60:
        report['warnings'].append('View elevation outside the default 45–60 degree band')
    s.world=bpy.data.worlds.new('White studio')
    s.world.use_nodes=True
    s.world.node_tree.nodes.get('Background').inputs[1].default_value=.48
    for name,where,power,size in [('Softbox',(-.48,-.62,1.16),4.45,.98),('Rim',(-.42,.82,.72),3.35,.77),('Fill',(.80,.40,1.28),5.1,.91)]:
        data=bpy.data.lights.new(name,'AREA')
        data.energy=power*span**2
        data.shape='DISK'
        data.size=size*span
        lamp=obj(stage,name,data,target+V(where)*span)
        lamp.rotation_euler=(-V(where)).to_track_quat('-Z','Y').to_euler()
    zmin=min(p.z for p in corners)-C.get('clearance',9)*U
    floor=mesh(stage,'Soft shadows',[(i*span*4,j*span*4,0) for i,j in [(-1,-1),(1,-1),(1,1),(-1,1)]],[(0,1,2,3)],'white',(target.x,target.y,zmin))
    floor.is_shadow_catcher=True
    s.render.film_transparent=True
    s.use_nodes=True
    t=s.node_tree
    t.nodes.clear()
    layer=t.nodes.new('CompositorNodeRLayers')
    layer.scene=s
    over=t.nodes.new('CompositorNodeAlphaOver')
    over.inputs[1].default_value=(*D.get('background',[1,1,1]),1)
    t.links.new(layer.outputs['Image'],over.inputs[2])
    t.links.new(over.outputs[0],t.nodes.new('CompositorNodeComposite').inputs[0])
    bpy.context.view_layer.update()
    for area in (bpy.context.screen.areas if bpy.context.screen else []):
        if area.type=='VIEW_3D':
            sp=area.spaces.active
            sp.region_3d.view_perspective='CAMERA'
            sp.overlay.show_overlays=False
            sp.shading.color_type='MATERIAL'
            sp.clip_end=cam.data.clip_end

def paper_font():
    """Use a local face. The portable package contains no font binaries."""
    fontpath=D.get('font') or os.environ.get('OPTICAL_FONT')
    if fontpath:
        chosen=rel(Path(fontpath).expanduser())
    else:
        roots=[Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts',
            Path('/System/Library/Fonts/Supplemental'),Path('/Library/Fonts'),
            Path.home()/'Library/Fonts',Path.home()/'.fonts',Path.home()/'.local/share/fonts',
            Path('/usr/share/fonts/truetype/msttcorefonts'),Path('/usr/share/fonts/truetype/liberation2'),
            Path('/usr/share/fonts/truetype/liberation'),Path('/usr/share/fonts/truetype/dejavu')]
        names=['arial.ttf','Arial.ttf','Arial_Regular.ttf','LiberationSans-Regular.ttf','DejaVuSans.ttf']
        chosen=next((base/file for file in names for base in roots if (base/file).is_file()),None)
    font=bpy.data.fonts.load(str(chosen)) if chosen else bpy.data.fonts.get('Bfont')
    if chosen: font.pack()
    report['font']=chosen.name if chosen else 'Bfont'
    if not fontpath and 'arial' not in report['font'].lower():
        report['warnings'].append('Arial unavailable. Using '+report['font'])
    return font

def text_runs(body):
    # Arial often omits Unicode subscripts. Keep digits editable in that same face.
    digits='₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹'
    convert=str.maketrans(digits,'0123456789'*2)
    for run in re.findall(r'[₀-₉]+|[⁰¹²³⁴⁵⁶⁷⁸⁹]+|[^₀-₉⁰¹²³⁴⁵⁶⁷⁸⁹]+',body):
        shift=0 if run[0] not in digits else (-.15 if run[0] in digits[:10] else .34)
        yield run.translate(convert),(.70 if shift else 1.),shift

def annotate():
    ratio=span/W
    def project(p):
        a=orient.transposed()@(p-cam.location)
        return W/2+a.x/ratio,H/2+a.y/ratio
    def place(x,y):
        return cam.location+orient@V(((x-W/2)*ratio,(y-H/2)*ratio,-span))
    def bounds(pts):
        x,y=zip(*pts)
        return min(x),min(y),max(x),max(y)
    def overlap(a,b):
        g=W*.003
        return a[0]<b[2]+g and a[2]>b[0]-g and a[1]<b[3]+g and a[3]>b[1]-g
    rects=[(o.name,bounds([project(o.matrix_world@V(p)) for p in o.bound_box])) for c in (optics,bodies) for o in c.objects if o.type=='MESH']
    font=paper_font() if any('text' in a for a in D.get('labels',[])) else None
    for index,a in enumerate(D.get('labels',[])):
        x,y=project(P[a['node']]) if 'node' in a else [a['uv'][0]*W,a['uv'][1]*H]
        dx,dy=a.get('offset',[0,0])
        x+=dx*W
        y+=dy*W
        if 'image' in a:
            img=bpy.data.images.load(str(rel(a['image'])))
            img.pack()
            l,t,r,b=a.get('crop',[0,0,*img.size])
            iw,ih=img.size
            if not 0<=l<r<=iw or not 0<=t<b<=ih: raise ValueError('Image crop out of bounds')
            w=W*a['width']
            h=w*(b-t)/(r-l)
            body=a.get('name','Inset')
            m=luminous(body,[1,1,1])
            nt=m.node_tree
            tex=nt.nodes.new('ShaderNodeTexImage')
            tex.image=img
            nt.links.new(tex.outputs[0],nt.nodes.get('Emission').inputs[0])
            o=mesh(art,body,[(i*w*ratio/2,j*h*ratio/2,0) for i,j in [(-1,-1),(1,-1),(1,1),(-1,1)]],[(0,1,2,3)],body,place(x,y),orient)
            uv=o.data.uv_layers.new()
            for loop,(u,vv) in zip(uv.data,[(l,b),(r,b),(r,t),(l,t)]):
                loop.uv=(u/iw,1-vv/ih)
        else:
            body=a['text']
            if not body.strip(): raise ValueError('Empty text label')
            size=span*a.get('size',D.get('label_size',.0285))
            color=a.get('color','ink') if D.get('colored_labels',False) else 'ink'
            if color in ('muted','output') and color not in mat: color='ink'
            pieces=[]
            for run,scale,shift in text_runs(body):
                data=bpy.data.curves.new(run,'FONT')
                data.body=run
                data.align_x='LEFT'
                data.align_y='TOP_BASELINE'
                data.font=font
                data.size=size*scale
                data.materials.append(mat[color])
                # All text lies on the camera plane, with an identical upright baseline.
                o=obj(art,run,data,(0,0,-span),parent=cam)
                o['label_index']=index
                o['label_text']=body
                o.visible_shadow=o.visible_diffuse=o.visible_glossy=o.visible_transmission=False
                pieces.append((o,shift))
            bpy.context.view_layer.update()
            cursor=0
            pts=[]
            for o,shift in pieces:
                l,t,r,b=bounds([(p[0],p[1]) for p in o.bound_box])
                o.location.x=cursor-l
                o.location.y=size*shift
                pts.extend([(cursor,t+o.location.y),(cursor+r-l,b+o.location.y)])
                cursor+=r-l+size*.045
            l,t,r,b=bounds(pts)
            w,h=(r-l)/ratio,(b-t)/ratio
            for o,_ in pieces:
                o.location.x+=(x-W/2)*ratio-(l+r)*.5
                o.location.y+=(y-H/2)*ratio-(t+b)*.5
        o.visible_shadow=o.visible_diffuse=o.visible_glossy=o.visible_transmission=False
        rect=(x-w/2,y-h/2,x+w/2,y+h/2)
        item=dict(label=body,rect_px=[round(q,1) for q in rect])
        if 'text' in a:
            item.update(color=color,rotation_deg=0,height_px=round(h,1),size=round(size/span,5))
        report['labels'].append(item)
        if min(rect[0],rect[1],W-rect[2],H-rect[3]) < .012*W:
            report['warnings'].append(body+' near or beyond frame')
        for key,other in rects:
            if overlap(rect,other): report['warnings'].append(body+' may overlap '+key)
        rects.append((body,rect))
    bpy.context.view_layer.update()

def render():
    try:
        for mode in (['preview'] if preview else ['labeled','clean']):
            status('rendering',mode=mode)
            art.hide_render=mode=='clean'
            s.render.filepath=str(dst/(mode+'.png'))
            result=bpy.ops.render.render(scene=s.name,write_still=True)
            if 'FINISHED' not in result or not (dst/(mode+'.png')).is_file():
                raise RuntimeError('Render did not complete')
            if not preview: set_density(dst/(mode+'.png'),report['print']['ppi'])
        status('done',scene=s.name,warnings=report['warnings'])
    except Exception:
        status('error',error=traceback.format_exc())
        if bpy.app.background: raise
    finally:
        art.hide_render=False
        s.render.filepath='//labeled.png'
    return None

try:
    create_scene()
    s.render.filepath='//labeled.png'
    if not preview:
        bpy.data.libraries.write(str(dst/'optics.blend'),{s},fake_user=True,compress=True)
    if bpy.app.background: render()
    else:
        status('queued')
        bpy.app.timers.register(render,first_interval=1.2)
        print('OPTICS_QUEUED',s.name,report['backend'],report['warnings'])
except Exception:
    status('error',error=traceback.format_exc())
    raise

