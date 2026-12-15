import bpy,re
from mathutils import Vector

def identify(rig):
    if not rig or rig.type!='ARMATURE': raise ValueError('Selecciona el armature corporal original')
    m=re.match(r'([0-9][a-z]{3}[0-9]{2})bod1(?:\s|$)',rig.name.lower())
    if not m: raise ValueError('Armature bod1 no reconocido')
    return m.group(1)

def image(name, preferred=None):
    matches=[i for i in bpy.data.images if (i.name==name or re.fullmatch(re.escape(name)+r'(?:_\d+)?(?:\.\d+)?',i.name)) and i.has_data]
    if preferred is not None:
        fresh=[i for i in matches if i.as_pointer() in preferred]
        if fresh: matches=fresh
    if len(matches)!=1: raise ValueError(f'Textura {name}: {len(matches)} coincidencias; importa los XFBIN correctos o elimina duplicados')
    return matches[0]

def meshes(rig):
    return [o for o in bpy.context.scene.objects if o.type=='MESH' and any(m.type=='ARMATURE' and m.object==rig for m in o.modifiers)]

def materials(rig,color,preferred=None):
    cid=identify(rig); base=image(f't_{cid}_body01_d_#{color}',preferred)
    plan={}
    for o in meshes(rig):
        for slot in o.material_slots:
            mat=slot.material
            if not mat or not mat.name.startswith(cid+'bod1_'): continue
            eye=bool(re.search(r'_eye_[lr](?:\.\d+)?$',mat.name))
            if not o.data.uv_layers.get('UV_0') or (eye and not o.data.uv_layers.get('UV_1')): raise ValueError(f'UV faltante: {o.name}')
            plan[mat.name]=(mat,eye)
    if not plan: raise ValueError('No se encontraron materiales corporales asociados')
    iris=image(f't_{cid}_iris',preferred) if any(eye for _,eye in plan.values()) else None
    # New materials preserve the imported originals, replace only slots on selected rig.
    replacements={}
    for name,(old,eye) in plan.items():
        mat=old.copy(); mat.name=name.split('.JCS')[0]+'.JCS'; mat['jcs_character']=cid
        if not mat.node_tree: mat.use_nodes=True
        t=mat.node_tree; t.nodes.clear(); n=t.nodes; l=t.links
        def node(kind,name,x,y):
            a=n.new(kind); a.name=name; a.label=name; a.location=(x,y); return a
        uv=node('ShaderNodeUVMap','ASBR UV_0',-900,300); uv.uv_map='UV_0'
        d=node('ShaderNodeTexImage','ASBR Diffuse',-650,300); d.image=base; d.extension='REPEAT'; l.new(uv.outputs['UV'],d.inputs['Vector']); c=d.outputs['Color']
        if eye:
            u=node('ShaderNodeUVMap','ASBR UV_1',-900,-100); u.uv_map='UV_1'
            e=node('ShaderNodeTexImage','ASBR Iris',-650,-100); e.image=iris; e.extension='REPEAT'; l.new(u.outputs['UV'],e.inputs['Vector'])
            mix=node('ShaderNodeMixRGB','ASBR Eye Mix',-300,300); l.new(e.outputs['Alpha'],mix.inputs[0]); l.new(c,mix.inputs[1]); l.new(e.outputs['Color'],mix.inputs[2]); c=mix.outputs[0]
        sh=node('ShaderNodeBsdfPrincipled','JCS Base',0,300); sh.inputs['Roughness'].default_value=.45; l.new(c,sh.inputs['Base Color'])
        out=node('ShaderNodeOutputMaterial','Output',350,300); l.new(sh.outputs['BSDF'],out.inputs['Surface']); replacements[old]=mat
    for o in meshes(rig):
        for slot in o.material_slots:
            old = slot.material
            if old in replacements:
                replacement = replacements[old]
                slot.link = 'OBJECT'
                slot.material = replacement
    return len(replacements)

def eyes(context):
    rig=context.object; cid=identify(rig); face=f'{cid}t0 face01'; names=['CTRL_Eyes','CTRL_Eye.L','CTRL_Eye.R']; targets={}
    for s in 'lr':
        b=f'{cid}t0 eyebone02_{s}'
        if b not in rig.data.bones or face not in rig.data.bones: raise ValueError('Esqueleto ocular incompatible')
        mats={slot.material for o in meshes(rig) for slot in o.material_slots if slot.material and re.match(cid+r'bod1_eye_'+s+r'(?:\.|$)',slot.material.name)}
        if len(mats)!=1: raise ValueError(f'Material ocular {s} ambiguo')
        mat=mats.pop(); t=mat.node_tree
        if not t: raise ValueError('Material sin nodos')
        e=next((n for n in t.nodes if n.type=='TEX_IMAGE' and n.image and 'iris' in n.image.name.lower()),None)
        u=next((n for n in t.nodes if n.type=='UVMAP' and n.uv_map=='UV_1'),None)
        if not e or not u: raise ValueError('Ejecuta Build ASBR Materials primero')
        targets[s]=(t,e,u)
    if rig.mode!='OBJECT': bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.mode_set(mode='EDIT'); bs=rig.data.edit_bones
    p=[bs[f'{cid}t0 eyebone02_{s}'].head.copy() for s in 'lr']; span=(p[0]-p[1]).length
    if span<1e-7:
        bpy.ops.object.mode_set(mode='OBJECT'); raise ValueError('Separacion ocular invalida')
    offset=Vector((0,-span*2.58,0))
    for name,pos,parent in zip(names,[(p[0]+p[1])/2+offset+Vector((0,0,-span*1.12)),p[0]+offset,p[1]+offset],[face,names[0],names[0]]):
        if name not in bs:
            b=bs.new(name); b.head=pos; b.tail=pos+Vector((0,span*.43,0)); b.parent=bs[parent]; b.use_deform=False
    bpy.ops.object.mode_set(mode='OBJECT'); col=rig.data.collections.get('JOJO Eyes') or rig.data.collections.new('JOJO Eyes')
    for name in names:
        b=rig.pose.bones[name]; b.lock_location=(False,True,False); b.lock_rotation=(True,)*3; b.lock_scale=(False,True,False); col.assign(b.bone); b.bone.color.palette='THEME04'
    master=rig.pose.bones[names[0]]
    if 'Iris_Size' not in master: master['Iris_Size']=1.0
    master.id_properties_ui('Iris_Size').update(min=.3,max=2.)
    if 'Eye_Travel' not in master: master['Eye_Travel']=.18
    master.id_properties_ui('Eye_Travel').update(min=.02,max=.45,description='Limite de desplazamiento UV; calibrar por personaje')
    def driver(sock,i,expr,paths):
        sock.driver_remove('default_value',i); d=sock.driver_add('default_value',i).driver; d.type='SCRIPTED'
        for v in list(d.variables): d.variables.remove(v)
        for name,path in paths.items():
            v=d.variables.new(); v.name=name; v.type='SINGLE_PROP'; v.targets[0].id=rig; v.targets[0].data_path=path
        d.expression=expr
    mp=master.path_from_id(); sp=mp+'["Iris_Size"]'; tp=mp+'["Eye_Travel"]'; gain=8*.05822/span
    for s,name in zip('lr',names[1:]):
        t,e,u=targets[s]; m=t.nodes.get('JOJO_IRIS_MAPPING') or t.nodes.new('ShaderNodeMapping'); m.name='JOJO_IRIS_MAPPING'; m.vector_type='POINT'; e.extension='REPEAT'; t.links.new(u.outputs['UV'],m.inputs['Vector']); t.links.new(m.outputs['Vector'],e.inputs['Vector']); ep=rig.pose.bones[name].path_from_id()
        for i,j in [(0,0),(1,2)]:
            paths={'s':sp,'q':mp+f'.scale[{j}]','k':ep+f'.scale[{j}]'}
            size='max(0.05,s*q*k)'
            driver(m.inputs['Location'],i,f'0.5-0.5/{size}-max(-t,min(t,(m+e)*{gain:.9g}))',{**paths,'m':mp+f'.location[{j}]','e':ep+f'.location[{j}]','t':tp})
            driver(m.inputs['Scale'],i,f'1/{size}',paths)
    rig.show_in_front=True; context.view_layer.update()
    for t,_,_ in targets.values():
        for fc in t.animation_data.drivers:
            if 'JOJO_IRIS_MAPPING' in fc.data_path and not fc.driver.is_valid:
                print('[JCS] Revisar driver:',fc.data_path,fc.array_index)
