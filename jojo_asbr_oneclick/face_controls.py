"""Head-relative eyelid control. Original weights and geometry remain unchanged."""
import bpy, re
from mathutils import Vector
from .engine import meshes
from .controls import widget


def build(context, rig, prefix, unused=None):
    bones=rig.data.bones
    parent=bones.get(prefix+'face01') or bones.get(prefix+'head')
    if not parent: return
    parent_name=parent.name
    weighted=set()
    for obj in meshes(rig):
        lookup={g.index:g.name for g in obj.vertex_groups}
        for v in obj.data.vertices:
            weighted.update(lookup[g.group] for g in v.groups if g.weight>1e-5 and g.group in lookup)
    plans={}
    for side in 'lr':
        candidates=[b for b in bones if b.name in weighted and re.fullmatch(re.escape(prefix+side)+r' eye \d+',b.name)]
        if len(candidates)<2: continue
        lo=min(b.head_local.z for b in candidates); hi=max(b.head_local.z for b in candidates)
        if hi-lo<1e-6: continue
        center=sum((b.head_local.copy() for b in candidates),Vector())/len(candidates)
        mid=lo+(hi-lo)*.30
        # Only drive independent weighted roots, avoiding double motion through a driven ancestor.
        selected=[b for b in candidates if not any(a in b.parent_recursive for a in candidates)]
        rows=[]
        for b in selected:
            dz=mid-b.head_local.z
            local=b.matrix_local.to_3x3().inverted() @ Vector((0,0,dz))
            rows.append((b.name,tuple(local)))
        plans[side]=(center,hi-lo,rows)
    if not plans: return
    if rig.mode!='OBJECT': bpy.ops.object.mode_set(mode='OBJECT')
    context.view_layer.objects.active=rig; rig.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        eb=rig.data.edit_bones
        for side,(center,span,rows) in plans.items():
            n='CTRL_Blink.'+side.upper(); b=eb.new(n)
            pos=center+Vector((0,-span*2.7,span*1.1)); b.head=pos; b.tail=pos+Vector((0,span,0)); b.parent=eb[parent_name]; b.use_deform=False
    finally: bpy.ops.object.mode_set(mode='OBJECT')
    collection=rig.data.collections.get('JOJO Eyelids') or rig.data.collections.new('JOJO Eyelids')
    for side,(center,span,rows) in plans.items():
        ctrl=rig.pose.bones['CTRL_Blink.'+side.upper()]
        ctrl.custom_shape=widget(rig,'empty_cube'); ctrl.use_custom_shape_bone_size=False
        ctrl.custom_shape_scale_xyz=(span*.42,span*.25,span*.32); ctrl.bone.color.palette='THEME04'; collection.assign(ctrl.bone)
        ctrl.lock_location=(True,True,False); ctrl.lock_rotation=(True,)*3; ctrl.lock_scale=(True,)*3
        ctrl['Blink']=0.; ctrl.id_properties_ui('Blink').update(min=0.,max=1.,description='0 open, 1 closed; calibrate per model')
        for name,delta in rows:
            pb=rig.pose.bones[name]
            for i,d in enumerate(delta):
                if abs(d)<1e-10: continue
                # Fresh import only: do not replace existing location drivers.
                path=pb.path_from_id('location'); ad=rig.animation_data
                if ad and any(f.data_path==path and f.array_index==i for f in ad.drivers): continue
                base=pb.location[i]; fc=pb.driver_add('location',i); driver=fc.driver; driver.type='SCRIPTED'
                for var,prop in [('v','["Blink"]'),('z','.location[2]')]:
                    vv=driver.variables.new(); vv.name=var; vv.type='SINGLE_PROP'; vv.targets[0].id=rig; vv.targets[0].data_path=ctrl.path_from_id()+prop
                driver.expression=f'{base:.12g}+({d:.12g})*min(1,max(0,v-z/{span:.12g}))'
            pb.bone.hide=True
        print('[JCS Blink]',side,'weighted roots:',[n for n,_ in rows])
    rig.update_tag(); context.view_layer.update()
