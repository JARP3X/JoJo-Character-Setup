"""Non-destructive FK widgets on original deformation bones."""
import bpy, re, math

def widget(rig, kind):
    name='JCS Widget '+kind+' '+rig.name
    obj=bpy.data.objects.get(name)
    if obj and obj.type=='MESH' and obj.get('jcs_widget'): return obj
    if kind=='empty_cube':
        verts=[(x,y,z) for x in (-1,1) for y in (-1,1) for z in (-1,1)]
        edges=[(i,j) for i in range(8) for j in range(i+1,8) if sum(a!=b for a,b in zip(verts[i],verts[j]))==1]
    elif kind=='empty_sphere':
        verts=[]; edges=[]
        for axis in range(3):
            start=len(verts)
            for i in range(24):
                v=[0.,0.,0.]; v[(axis+1)%3]=math.cos(i*math.tau/24); v[(axis+2)%3]=math.sin(i*math.tau/24); verts.append(tuple(v))
            edges.extend((start+i,start+(i+1)%24) for i in range(24))
    elif kind=='cylinder':
        verts=[(math.cos(i*math.tau/16),y,math.sin(i*math.tau/16)*.55) for y in (-.65,.65) for i in range(16)]
        edges=[(j*16+i,j*16+(i+1)%16) for j in range(2) for i in range(16)]+[(i,i+16) for i in range(0,16,4)]
    elif kind=='capsule':
        verts=[(math.cos(i*math.tau/24)*1.5,0,math.sin(i*math.tau/24)*.55) for i in range(24)]
    elif kind=='arrow':
        verts=[(-.35,0,-.35),(-.35,1.05,-.35),(-.8,1.05,-.35),(0,1.85,-.35),(.8,1.05,-.35),(.35,1.05,-.35),(.35,0,-.35)]
    elif kind=='hand':
        verts=[(-.8,-.35,0),(-1,.6,0),(-.65,1.35,0),(.65,1.35,0),(1,.6,0),(.8,-.35,0)]
    elif kind=='diamond':
        verts=[(-1,0,0),(0,0,1),(1,0,0),(0,0,-1)]
    elif kind=='sole':
        verts=[(-.65,-.4,0),(-.85,.65,0),(-.7,1.8,0),(0,2.1,0),(.7,1.8,0),(.85,.65,0),(.65,-.4,0)]
    elif kind=='torso':
        verts=[(-1,0,-.45),(-1,0,.45),(-.65,0,.7),(.65,0,.7),(1,0,.45),(1,0,-.45),(.65,0,-.7),(-.65,0,-.7)]
    elif kind=='box':
        verts=[(-1,0,-1),(-1,0,1),(1,0,1),(1,0,-1)]
    else:
        verts=[(math.cos(i*math.tau/24),0,math.sin(i*math.tau/24)) for i in range(24)]
    mesh=bpy.data.meshes.new(name); mesh.from_pydata(verts,edges if kind in ('cylinder','empty_cube','empty_sphere') else [(i,(i+1)%len(verts)) for i in range(len(verts))],[]); mesh.update()
    obj=bpy.data.objects.new(name,mesh); obj['jcs_widget']=True
    bpy.context.scene.collection.objects.link(obj); obj.hide_render=True; obj.hide_set(True)
    return obj

def decorate(rig):
    from .engine import identify
    cid=identify(rig); prefix=cid+'t0 '; groups={}; shapes={}
    eye_positions=[rig.data.bones.get(prefix+'eyebone02_'+s) for s in 'lr']
    span=(eye_positions[0].head_local-eye_positions[1].head_local).length if all(eye_positions) else 0
    height=max((b.head_local.z for b in rig.data.bones),default=1)-min((b.head_local.z for b in rig.data.bones),default=0)
    span=span or max(height*.032,.0001)
    def group(name):
        if name not in groups: groups[name]=rig.data.collections.get(name) or rig.data.collections.new(name)
        return groups[name]
    def shape(pb,kind,radius,color,collection):
        if kind not in shapes: shapes[kind]=widget(rig,kind)
        pb.custom_shape=shapes[kind]; pb.use_custom_shape_bone_size=False; pb.custom_shape_scale_xyz=(radius,)*3
        pb.bone.color.palette=color; group(collection).assign(pb.bone)
    count=0
    for pb in rig.pose.bones:
        name=pb.name
        if name in ('CTRL_Eyes','CTRL_Eye.L','CTRL_Eye.R'):
            shape(pb,'diamond' if name=='CTRL_Eyes' else 'box',span*(.35 if name=='CTRL_Eyes' else .21),'THEME04','JOJO Eyes'); continue
        if not name.startswith(prefix): continue
        suffix=name[len(prefix):]
        if re.fullmatch(r'[lr] finger\d+',suffix):
            shape(pb,'ring',max(span*.11,pb.bone.length*.22),'THEME03','JOJO Fingers'); pb.custom_shape_translation=(0,pb.bone.length*.5,0)
        elif suffix in ('jaw','c lip 00','c lip 10') or re.fullmatch(r'[lr] (lip|mayu|eye|cheek) \d+',suffix):
            shape(pb,'ring',span*(.12 if suffix=='jaw' else .085),'THEME02','JOJO Face FK')
        elif suffix in ('pelvis','spine','spine1','spine2','neck','head','body') or re.fullmatch(r'[lr] (clavicle|upperarm|forearm|hand|thigh|calf|foot|toe0)',suffix):
            shape(pb,'ring',span*(.72 if suffix in ('pelvis','body','spine','spine1','spine2') else .56),'THEME03','JOJO Body FK')
        else: continue
        count+=1
    rig.show_in_front=True
    return count
