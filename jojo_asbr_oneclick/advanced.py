"""Optional IK mechanism, jaw and original corrective bone widgets."""
import bpy, math, re
from mathutils import Vector, Matrix
from .engine import identify
from .controls import widget

def prop(pb,name,value,lo,hi,desc):
    if name not in pb: pb[name]=value
    pb.id_properties_ui(name).update(min=lo,max=hi,description=desc)

def driver(owner,path,rig,pb,propname,expr='v',index=None):
    try:
        if index is None: owner.driver_remove(path)
        else: owner.driver_remove(path,index)
    except (TypeError,RuntimeError): pass
    fc=owner.driver_add(path) if index is None else owner.driver_add(path,index)
    d=fc.driver; d.type='SCRIPTED'; v=d.variables.new(); v.name='v'; v.type='SINGLE_PROP'; v.targets[0].id=rig; v.targets[0].data_path=pb.path_from_id()+'["'+propname+'"]'; d.expression=expr

def shape(rig,pb,kind,radius,group,color):
    pb.custom_shape=widget(rig,kind); pb.use_custom_shape_bone_size=False; pb.custom_shape_scale_xyz=(radius,)*3
    pb.bone.color.palette=color
    col=rig.data.collections.get(group) or rig.data.collections.new(group); col.assign(pb.bone)

def bend_vector(a,b,c,kind):
    line=c-a
    if line.length<1e-7: return Vector((0,1,0))
    axis=line.normalized(); bend=b-a-axis*(b-a).dot(axis)
    if bend.length<line.length*.005:
        hint=Vector((0,1 if kind=='Arm' else -1,0)); bend=hint-axis*hint.dot(axis)
        if bend.length<1e-7: bend=axis.cross(Vector((0,0,1)))
    return bend.normalized()

def extension(distance, rest, amount):
    return 1.0 + max(0.0, distance / max(rest, 1e-8) - 1.0) * min(1.0, max(0.0, amount))

def length_driver(owner, rig, target, anchor, endpoint):
    # Arms use explicit longitudinal scale; legs retain previous native stretch solver.
    arm=True; fc=owner.driver_add('scale',1); d=fc.driver; d.type='SCRIPTED'
    for name,other in [('dist',endpoint),('reach','MCH_Reach_'+target.name.removeprefix('CTRL_IK_'))]:
        v=d.variables.new(); v.name=name; v.type='LOC_DIFF'
        for t,bone in zip(v.targets,(anchor,other)):
            t.id=rig; t.bone_target=bone; t.transform_space='WORLD_SPACE'
    v=d.variables.new(); v.name='s'; v.type='SINGLE_PROP'; v.targets[0].id=rig; v.targets[0].data_path=target.path_from_id()+'["Stretch"]'
    d.expression=('1+max(0,dist/max(reach,0.000001)-1)*min(1,max(0,s))' if arm else 'min(1,max(0,s)) if dist>reach*1.0001 else 0')


def foot_points(rig, prefix):
    from .engine import meshes
    result={s:[] for s in 'lr'}
    for obj in meshes(rig):
        lookup={g.index:s for g in obj.vertex_groups for s in 'lr' if g.name in (prefix+s+' foot',prefix+s+' toe0')}
        if not lookup: continue
        mat=rig.matrix_world.inverted_safe() @ obj.matrix_world
        for v in obj.data.vertices:
            for g in v.groups:
                if g.group in lookup and g.weight>.25: result[lookup[g.group]].append(mat@v.co)
    return result


def build(context,rig):
    if rig.get('jcs_advanced'): return 0
    prefix=identify(rig)+'t0 '; bones=rig.data.bones; plans=[]
    # Only supported chains with real head-to-head joint lengths.
    for side in 'lr':
        for kind,parts in [('Arm',('upperarm','forearm','hand')),('Leg',('thigh','calf','foot'))]:
            names=[prefix+side+' '+p for p in parts]; bs=[bones.get(n) for n in names]
            if not all(bs): continue
            a,b,c=[x.head_local.copy() for x in bs]
            if min((b-a).length,(c-b).length)<1e-6: continue
            # Require the original hierarchy, including intermediate bones if present.
            if bs[0] not in bs[1].parent_recursive or bs[1] not in bs[2].parent_recursive: continue
            tag=kind+'.'+side.upper(); plans.append((tag,names,a,b,c,bend_vector(a,b,c,kind)))
    jaw=bones.get(prefix+'jaw'); head=bones.get(prefix+'head'); body=bones.get(prefix+'body') or bones.get(prefix+'trall')
    height=max((b.head_local.z for b in bones),default=1)-min((b.head_local.z for b in bones),default=0); unit=max(height*.035,.001)
    # Determine independent lower-mouth roots from original rest coordinates.
    follow=[]; tongue_names=[]
    if jaw:
        lips=[b for b in bones if b.name.startswith(prefix) and re.fullmatch(r'[clr] lip \d+',b.name[len(prefix):])]
        centers=[bones.get(prefix+'c lip '+n) for n in ('00','10')]
        if all(centers) and abs(centers[0].head_local.z-centers[1].head_local.z)>1e-6:
            mid=sum(b.head_local.z for b in centers)/2
            lower=[b for b in lips if b.head_local.z<mid]
        else: lower=[]
        teeth=bones.get(prefix+'lower teeth')
        if teeth: lower.append(teeth)
        tongues=[b for b in bones if b.name.startswith(prefix) and re.fullmatch(r'tongue(?:\d+)?',b.name[len(prefix):])]
        tongue_names=[b.name for b in tongues]
        candidates=lower+tongues
        for b in candidates:
            if b==jaw or jaw in b.parent_recursive or b in jaw.parent_recursive: continue
            if any(a in b.parent_recursive for a in candidates): continue
            suffix=b.name[len(prefix):]
            follow.append((b.name,'CTRL_Follow_'+suffix.replace(' ','_')))
    # Group lip controls by rest position, keeping original vertex groups intact.
    lip_plan={}
    if jaw and head:
        lip_bones=[b for b in bones if b.name.startswith(prefix) and re.fullmatch(r'[clr] lip \d+',b.name[len(prefix):])]
        centers=[bones.get(prefix+'c lip '+n) for n in ('00','10')]
        if all(centers):
            mid=sum(b.head_local.z for b in centers)/2
            for b in lip_bones:
                key='Lower' if b.head_local.z<mid else 'Upper'
                lip_plan.setdefault(key,[]).append(b.name)
            for side in 'lr':
                side_names=[b for b in lip_bones if b.name.startswith(prefix+side+' ')]
                if side_names:
                    outer=max(side_names,key=lambda b:abs(b.head_local.x)).name
                    for names in lip_plan.values():
                        if outer in names: names.remove(outer)
                    lip_plan['Corner.'+side.upper()]=[outer]
            lip_plan={k:v for k,v in lip_plan.items() if v}
            follow=[(n,h) for n,h in follow if ' lip ' not in n]
    secondary=[]
    from .engine import meshes
    weighted=set()
    for obj in meshes(rig):
        indices={g.index:g.name for g in obj.vertex_groups}
        for vert in obj.data.vertices:
            for g in vert.groups:
                if g.weight>1e-5 and g.group in indices: weighted.add(indices[g.group])
    for b in bones:
        suffix=b.name[len(prefix):] if b.name.startswith(prefix) else ''
        if b.name in weighted and re.search(r'\b(hair|cloth|belt|cape|skirt|ribbon|chain|coat|earring)\d*',suffix,re.I):
            secondary.append(b.name)
    feet=foot_points(rig,prefix)
    original_roots=[b.name for b in bones if not b.parent]; ground=min((b.head_local.z for b in bones if ' toe0' in b.name or ' foot' in b.name),default=0.0); pelvis=bones.get(prefix+'pelvis'); pelvis_name=pelvis.name if pelvis else None
    all_foot_points=feet['l']+feet['r']
    if all_foot_points: ground=min(v.z for v in all_foot_points)
    jaw_name=jaw.name if jaw else None; head_name=head.name if head else None; body_name=body.name if body else None
    if context.object and context.object.mode!='OBJECT': bpy.ops.object.mode_set(mode='OBJECT')
    context.view_layer.objects.active=rig; rig.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    eb=rig.data.edit_bones
    def make(n,a,b,parent=None,reference=None):
        x=eb.new(n); x.head=a; x.tail=b
        if reference is not None: x.matrix=reference.matrix.copy(); x.length=reference.length
        x.parent=parent; x.use_connect=False; x.use_deform=False; return x
    try:
        center=Vector((0,0,ground)); global_root=make('CTRL_Root',center,center+Vector((0,0,unit)))
        pos=eb[pelvis_name].head.copy() if pelvis_name else center+Vector((0,0,height*.5))
        torso=make('CTRL_Torso',pos,pos+Vector((0,0,unit)),global_root)
        for n in original_roots:
            old=eb[n]; old.parent=torso; old.use_connect=False
        body_bone=eb.get(body_name) if body_name else None
        pelvis_bone=eb.get(pelvis_name) if pelvis_name else None
        if pelvis_bone or body_bone:
            driven=pelvis_bone or body_bone
            pos=driven.head.copy()
            hips=make('CTRL_Hips',pos,pos+Vector((0,0,unit)),driven.parent)
            driven.parent=hips; driven.use_connect=False
            print('[JCS Hips] direct follower:',driven.name)
        for tag,names,a,b,c,pole in plans:
            orig=[eb[n] for n in names]; length=(b-a).length+(c-b).length
            root=global_root
            target=make('CTRL_IK_'+tag,c,c+Vector((0,unit,0)),root,orig[2]); target.length=unit
            make('CTRL_Pole_'+tag,b+pole*length*.65,b+pole*length*.65+Vector((0,unit,0)),root)
            if tag.startswith('Leg'):
                toe=eb.get(prefix+tag[-1].lower()+' toe0')
                if toe and (toe.head-c).length>1e-6:
                    forward=toe.head-c; forward.z=0
                    if forward.length<1e-6: forward=Vector((0,-1,0))
                    forward.normalize()
                    # Sole height from original toe joint, heel estimated behind ankle.
                    heel=c-forward*(toe.head-c).length*.45; heel.z=toe.head.z
                    points=feet[tag[-1].lower()]
                    if points:
                        low=min(v.z for v in points); sole=[v for v in points if v.z<=low+max(unit*.25,1e-6)]
                        back=min((v-c).dot(forward) for v in sole); heel=c+forward*back; heel.z=low
                    ball_pos=toe.head.copy(); ball_pos.z=heel.z
                    h=make('CTRL_Heel_'+tag,heel,heel+forward*unit,target); h.align_roll(Vector((0,0,1)))
                    ball=make('CTRL_Ball_'+tag,ball_pos,ball_pos+forward*unit,h); ball.align_roll(Vector((0,0,1)))
                    make('MCH_FootTarget_'+tag,c,c+Vector((0,unit,0)),ball,orig[2])
            m1=make('MCH_IK1_'+tag,a,b,orig[0].parent); m1.align_roll(pole)
            m2=make('MCH_IK2_'+tag,b,c,m1); m2.align_roll(pole); m2.use_connect=True
            m2.inherit_scale='NONE'
            # Separate distance anchors from the driven solver, avoiding a dependency cycle.
            anc=make('MCH_Anchor_'+tag,a,a+Vector((0,unit,0)),orig[0].parent)
            reach=make('MCH_Reach_'+tag,a+(c-a).normalized()*length,a+(c-a).normalized()*length+Vector((0,unit,0)),orig[0].parent)
            # Independent transverse-volume controls; no changes to IK solver chain.
            parents=[m1,m2,m2]
            for j,mech in enumerate((m1,m2)):
                vol=make('CTRL_Volume'+str(j+1)+'_'+tag,mech.head,mech.tail,mech,mech)
                if j==1 and tag.startswith('Arm'):
                    twist=make('MCH_Twist_'+tag,mech.head,mech.tail,vol,mech); vol=twist
                tweak=make('CTRL_Tweak'+str(j+1)+'_'+tag,mech.head,mech.tail,vol,mech)
                parents[j]=tweak
            for j,(source,parent) in enumerate(zip(orig,parents)):
                out=make('MCH_Out'+str(j)+'_'+tag,source.head,source.tail,parent,source)
                if j==2: out.inherit_scale='NONE'
            if tag.startswith('Leg'):
                toe=eb.get(prefix+tag[-1].lower()+' toe0')
                if toe:
                    toe_ref=make('CTRL_Toe_'+tag,toe.head,toe.tail,eb['MCH_Out2_'+tag],toe); toe_ref.inherit_scale='FULL'
        if jaw_name and head_name:
            j=eb[jaw_name]; h=eb[head_name]; pos=j.head+Vector((0,-unit*2,-unit*.5))
            make('CTRL_Jaw',pos,pos+Vector((0,unit,0)),h)
            make('MCH_Jaw',j.head,j.tail,j.parent,j)
            for original,name in follow:
                source=eb[original]
                make(name,source.head,source.tail,eb['MCH_Jaw'],source)
            for group,names in lip_plan.items():
                pos=sum((eb[n].head.copy() for n in names),Vector((0,0,0)))/len(names)
                parent=eb['MCH_Jaw'] if group=='Lower' else h
                master=make('CTRL_Lip_'+group,pos,pos+Vector((0,unit,0)),parent)
                for idx,n in enumerate(names):
                    src=eb[n]
                    make('MCH_Lip_'+group+'_'+str(idx),src.head,src.tail,master,src)
        for idx,n in enumerate(secondary):
            src=eb[n]
            make('MCH_Physics_'+str(idx),src.head,src.tail,src.parent,src)
    finally: bpy.ops.object.mode_set(mode='OBJECT')
    p=rig.pose.bones; hidden=rig.data.collections.get('JOJO Mechanism') or rig.data.collections.new('JOJO Mechanism')
    for pb in p:
        if pb.name.startswith('MCH_'): hidden.assign(pb.bone); pb.bone.hide=True
    hidden.is_visible=False
    rootpb=p['CTRL_Root']; shape(rig,rootpb,'ring',height*.24,'JOJO Main','THEME04'); rootpb.rotation_mode='XYZ'; rootpb.lock_scale=(True,)*3
    hipspb=p.get('CTRL_Hips')
    if hipspb:
        shape(rig,hipspb,'ring',height*.095,'JOJO Main','THEME03'); hipspb.rotation_mode='XYZ'; hipspb.lock_scale=(True,)*3
        hipspb.lock_location=(False,)*3; hipspb.lock_rotation=(False,)*3
    torso=p.get('CTRL_Torso')
    if torso:
        shape(rig,torso,'empty_cube',height*.105,'JOJO Main','THEME04'); torso.rotation_mode='XYZ'; torso.lock_scale=(True,)*3
        torso.custom_shape_translation=(0,height*.11,-height*.13)
        torso.custom_shape_scale_xyz=(height*.12,height*.075,height*.065)
        torso.lock_location=(False,)*3
        torso.lock_rotation=(False,)*3
    for tag,names,a,b,c,pole in plans:
        length=(b-a).length+(c-b).length
        target=p['CTRL_IK_'+tag]; polepb=p['CTRL_Pole_'+tag]; m1=p['MCH_IK1_'+tag]; m2=p['MCH_IK2_'+tag]
        prop(target,'IK_FK',0.,0.,1.,'0=FK original; 1=IK. Usa Snap antes de cambiar en una pose.')
        prop(target,'Stretch',0.,0.,1.,'0 conserva longitud; 1 solo alarga fuera del alcance')
        shape(rig,target,'sole' if tag.startswith('Leg') else 'hand',unit*1.05,'JOJO IK','THEME04'); shape(rig,polepb,'diamond',unit*.62,'JOJO IK','THEME09')
        if tag.startswith('Arm'):
            prop(target,'Forearm_Twist',0.,-180.,180.,'Torsion adicional del antebrazo en grados')
            twist=p['MCH_Twist_'+tag]; twist.rotation_mode='XYZ'; driver(twist,'rotation_euler',rig,target,'Forearm_Twist','v*0.0174532925199433',1)
        for j in (1,2):
            vol=p.get('CTRL_Volume'+str(j)+'_'+tag)
            if vol:
                shape(rig,vol,'ring',unit*.63,'JOJO Combat Volume','THEME05')
                vol.custom_shape_translation=(0,vol.bone.length*.5,0)
                vol.lock_location=(True,)*3; vol.lock_rotation=(True,)*3; vol.lock_scale=(False,True,False)
        for j in (1,2):
            tweak=p.get('CTRL_Tweak'+str(j)+'_'+tag)
            if tweak:
                shape(rig,tweak,'diamond',unit*.42,'JOJO Limb Tweaks','THEME05')
                tweak.rotation_mode='XYZ'; tweak.lock_scale=(True,)*3
                tweak.custom_shape_translation=(0,tweak.bone.length*.50,0)
        end_target=p.get('MCH_FootTarget_'+tag) or target
        for label in ('Heel','Ball'):
            pivot=p.get('CTRL_'+label+'_'+tag)
            if pivot:
                shape(rig,pivot,'sole' if label=='Heel' else 'diamond',unit*.65,'JOJO Foot Roll','THEME09')
                pivot.rotation_mode='XYZ'; pivot.lock_location=(True,)*3; pivot.lock_scale=(True,)*3
        target.lock_scale=(False,True,False); polepb.lock_rotation=(True,)*3; polepb.lock_scale=(True,)*3
        ik=m2.constraints.new('IK'); ik.name='JCS IK'; ik.target=rig; ik.subtarget=end_target.name; ik.pole_target=rig; ik.pole_subtarget=polepb.name; ik.chain_count=2; ik.use_stretch=False; ik.iterations=128
        # Calibrate pole orientation against the original rest elbow/knee.
        best=(float('inf'),0.)
        for i in range(72):
            angle=-math.pi+i*math.tau/72; ik.pole_angle=angle; context.view_layer.update()
            err=(m2.head-b).length_squared
            # Prefer a neutral roll when several pole angles give the same elbow.
            for mech in (m1,m2):
                q=mech.matrix.to_quaternion().rotation_difference(mech.bone.matrix_local.to_quaternion()).angle
                err+=length**2*.0005*min(q,abs(math.tau-q))**2
            if err<best[0]: best=(err,angle)
        ik.pole_angle=best[1]
        target['jcs_pole_error']=float(best[0]**.5)
        # Wrist/ankle follows the solved endpoint, not an unreachable target.
        end=p['MCH_Out2_'+tag]; rot=end.constraints.new('COPY_ROTATION'); rot.name='JCS IK End Rotation'; rot.target=rig; rot.subtarget=end_target.name; rot.owner_space='POSE'; rot.target_space='POSE'; rot.mix_mode='REPLACE'
        for mech in (m1,m2):
            mech.ik_stretch=0.0
            length_driver(mech,rig,target,'MCH_Anchor_'+tag,end_target.name)
        loc=end.constraints.new('COPY_LOCATION'); loc.name='JCS Solved Endpoint'; loc.target=rig; loc.subtarget=m2.name; loc.head_tail=1.; loc.owner_space='POSE'; loc.target_space='POSE'
        sc=end.constraints.new('COPY_SCALE'); sc.name='JCS End Scale'; sc.target=rig; sc.subtarget=target.name; sc.owner_space='POSE'; sc.target_space='POSE'
        # Display a separate solved-end marker, not a false promise of target reach.
        if tag.startswith('Leg'):
            target.custom_shape_rotation_euler=(target.bone.matrix_local.to_quaternion().inverted() @ Matrix.Rotation(math.pi,3,'Z').to_quaternion()).to_euler()
            target.custom_shape_scale_xyz=(unit*.95,unit*.95,unit*.95)
            source_end=p[names[2]]
            shape(rig,source_end,'ring',unit*.40,'JOJO Foot FK','THEME03')
        # Foot and hand keep their own orientation and do not inherit the solver's Y scale.
        toe_ctrl=p.get('CTRL_Toe_'+tag)
        if toe_ctrl:
            shape(rig,toe_ctrl,'ring',unit*.62,'JOJO Foot Roll','THEME09'); toe_ctrl.rotation_mode='XYZ'; toe_ctrl.lock_location=(True,)*3; toe_ctrl.lock_scale=(True,)*3
            toe_orig=p[prefix+tag[-1].lower()+' toe0']; tc=toe_orig.constraints.new('COPY_TRANSFORMS'); tc.name='JCS Toe Follow'; tc.target=rig; tc.subtarget=toe_ctrl.name; tc.owner_space='POSE'; tc.target_space='POSE'; tc.influence=0.
            driver(tc,'influence',rig,target,'IK_FK','min(1,max(0,v))')
            print('[JCS Foot]',tag,'weighted points:',len(feet[tag[-1].lower()]),'toe:',toe_orig.name)
        for j,n in enumerate(names):
            original=p[n]; con=original.constraints.new('COPY_TRANSFORMS'); con.name='JCS IK Blend'; con.target=rig; con.subtarget='MCH_Out'+str(j)+'_'+tag; con.target_space='POSE'; con.owner_space='POSE'; con.influence=0
            driver(con,'influence',rig,target,'IK_FK','min(1,max(0,v))')
        target['jcs_chain']='|'.join(names); target['jcs_pole']=polepb.name
    if jaw_name and head_name:
        ctrl=p['CTRL_Jaw']; mech=p['MCH_Jaw']; original=p[jaw_name]
        shape(rig,ctrl,'cylinder',unit*.34,'JOJO Face Advanced','THEME02'); ctrl.rotation_mode='XYZ'; ctrl.lock_rotation=(True,)*3; ctrl.lock_scale=(True,)*3; ctrl.lock_location=(True,True,False)
        # ASBR jaw is a chin deformation bone, not a reliable hinge.
        # Translate along the neutral face vertical, expressed in the mechanism's local basis.
        # Its existing face parent carries this vector when the head turns.
        corners=[rig.data.bones.get(prefix+s+' lip 04') for s in 'lr']
        width=(corners[0].head_local-corners[1].head_local).length if all(corners) else unit*.65
        travel=max(width*.32,1e-5)
        prop(ctrl,'Mouth_Open',0.,0.,1.,'Vertical mouth opening')
        prop(ctrl,'Jaw_Distance',travel,0.,max(width,travel),'Maximum vertical opening in armature units')
        axis=(mech.bone.matrix_local.to_3x3().inverted() @ Vector((0,0,-1))).normalized()
        mech.rotation_mode='QUATERNION'; mech.rotation_quaternion=(1,0,0,0)
        for i,component in enumerate(axis):
            fc=mech.driver_add('location',i); d=fc.driver; d.type='SCRIPTED'
            for vn,path in [('v','["Mouth_Open"]'),('a','["Jaw_Distance"]'),('z','.location[2]')]:
                var=d.variables.new(); var.name=vn; var.type='SINGLE_PROP'; var.targets[0].id=rig; var.targets[0].data_path=ctrl.path_from_id()+path
            d.expression=f'({component:.12g})*a*min(1,max(0,v-z/{travel:.12g}))'
        con=original.constraints.new('COPY_TRANSFORMS'); con.name='JCS Jaw Open'; con.target=rig; con.subtarget=mech.name; con.owner_space='POSE'; con.target_space='POSE'
        for original,name in follow:
            source=p[original]; handle=p[name]; is_tongue='tongue' in name
            shape(rig,handle,'ring' if is_tongue else 'capsule',unit*(.30 if is_tongue else .14),'JOJO Tongue' if is_tongue else ('JOJO Lips' if 'lip' in original else 'JOJO Teeth'),'THEME06' if is_tongue else 'THEME02')
            con=source.constraints.new('COPY_TRANSFORMS'); con.name='JCS Mouth Follow'; con.target=rig; con.subtarget=name; con.owner_space='POSE'; con.target_space='POSE'
            source.bone.hide=True
        for group,names in lip_plan.items():
            master=p['CTRL_Lip_'+group]
            shape(rig,master,'empty_sphere',unit*(.20 if group in ('Upper','Lower') else .11),'JOJO Lips','THEME04')
            master.rotation_mode='XYZ'; master.custom_shape_translation=(0,-unit*.25,0); master.lock_rotation=(True,)*3; master.lock_scale=(True,)*3
            for idx,n in enumerate(names):
                src=p[n]; con=src.constraints.new('COPY_TRANSFORMS'); con.name='JCS Group Lip'; con.target=rig; con.subtarget='MCH_Lip_'+group+'_'+str(idx); con.owner_space='POSE'; con.target_space='POSE'
                src.bone.hide=True
        # Original tongue segments: retain existing hierarchy and deformation weights.
        followed={n for n,_ in follow}
        for name in tongue_names:
            if name not in followed:
                pb=p[name]; shape(rig,pb,'ring',unit*.24,'JOJO Tongue','THEME06')
        from .engine import meshes
        weighted={n:0 for n in [jaw_name]+tongue_names+[b for b,_ in follow]}
        for obj in meshes(rig):
            indices={g.index:g.name for g in obj.vertex_groups if g.name in weighted}
            for vert in obj.data.vertices:
                for g in vert.groups:
                    if g.group in indices and g.weight>1e-5: weighted[indices[g.group]]+=1
        print('[JCS Mouth] original weighted vertices:',weighted,'follow:',follow)
    for pb in p:
        suffix=pb.name[len(prefix):] if pb.name.startswith(prefix) else ''
        if re.fullmatch(r'[lr] toe0',suffix):
            shape(rig,pb,'ring',unit*.48,'JOJO Foot Roll','THEME09')
        if suffix in ('spine','spine1','spine2','pelvis'):
            shape(rig,pb,'ring',height*(.085 if suffix=='pelvis' else .07),'JOJO Torso FK','THEME04')
            pb.rotation_mode='XYZ'
        if re.fullmatch(r'[lr] clavicle',suffix):
            shape(rig,pb,'arrow',unit*1.15,'JOJO Shoulders','THEME09')
            pb.custom_shape_translation=(0,pb.bone.length*.5,0)
        if re.fullmatch(r'[lr] (arm bone\d+|elbow|knee|leg (?:bone|sub)\d+|calf sup\d+|clavicle bone)',suffix):
            shape(rig,pb,'diamond',unit*.28,'JOJO Correctives','THEME05')
        if re.fullmatch(r'(?:[lr] lip \d+|c lip \d+)',suffix) and not pb.bone.hide:
            shape(rig,pb,'capsule',unit*.14,'JOJO Lips','THEME02')
        if re.fullmatch(r'[lr] mayu \d+',suffix):
            shape(rig,pb,'empty_cube',unit*.115,'JOJO Brows','THEME09')
    for pb in p:
        if pb.custom_shape and (re.search(r' (?:lip|mayu) \d+$',pb.name) or pb.name.startswith('CTRL_Follow_') and 'lip' in pb.name):
            pb.custom_shape_rotation_euler=pb.bone.matrix_local.to_quaternion().inverted().to_euler()
    # Organize existing secondary bones; this is manual animation, not simulation.
    for pb in p:
        suffix=pb.name[len(prefix):] if pb.name.startswith(prefix) else ''
        if pb.name in secondary:
            shape(rig,pb,'ring',unit*.24,'JOJO Physics','THEME06')
    physics=rig.data.collections.get('JOJO Physics')
    if physics: physics.is_visible=False
    # Secondary motion lives on hidden additive helper bones, never on manual controls.
    prop(rootpb,'Physics',0.,0.,1.,'Influence of baked secondary motion')
    for idx,n in enumerate(secondary):
        src=p[n]; helper=p['MCH_Physics_'+str(idx)]; helper.rotation_mode='QUATERNION'
        helper['jcs_physics_source']=n
        con=src.constraints.new('COPY_ROTATION'); con.name='JCS Secondary Motion'; con.target=rig; con.subtarget=helper.name; con.owner_space='LOCAL'; con.target_space='LOCAL'; con.mix_mode='AFTER'; con.influence=0.
        driver(con,'influence',rig,rootpb,'Physics','min(1,max(0,v))')
    # Remove inert original body/root handles from the animation view, not the skeleton.
    for pb in p:
        suffix=pb.name[len(prefix):] if pb.name.startswith(prefix) else ''
        if suffix in ('body','trall','face','face01','face02','pelvis') or (suffix.startswith('eyebone')):
            pb.custom_shape=None; pb.bone.hide=True
        if pb.name.startswith('CTRL_') and pb.custom_shape:
            pb.bone.color.palette='THEME04'
        if pb.custom_shape and pb.name.startswith(prefix) and pb.name not in weighted and not any(c.name in ('JOJO Shoulders','JOJO Torso FK','JOJO Body FK','JOJO Fingers') for c in pb.bone.collections):
            pb.custom_shape=None; pb.bone.hide=True
    # Original jaw is driven; do not show an inert duplicate handle.
    if jaw_name:
        p[jaw_name].bone.hide=True
    for name in ('JOJO Face FK','JOJO Correctives','JOJO Combat Volume','JOJO Foot FK','JOJO Physics','JOJO Mechanism'):
        col=rig.data.collections.get(name)
        if col: col.is_visible=False
    # A bone assigned to a visible imported collection can bypass a hidden JOJO collection.
    for pb in p:
        own=[c for c in pb.bone.collections if c.name.startswith('JOJO ')]
        if own:
            for c in list(pb.bone.collections):
                if not c.name.startswith('JOJO '): c.unassign(pb.bone)
        if not pb.custom_shape and not pb.name.startswith('CTRL_'): pb.bone.hide=True
    from . import face_controls
    face_controls.build(context,rig,prefix)
    rig['jcs_advanced']=True
    context.view_layer.update()
    for tag, *_ in plans:
        target=p['CTRL_IK_'+tag]
        # Automatic activation must not corrupt the imported pose.
        original=[p[n] for n in target['jcs_chain'].split('|')]
        baseline=[b.matrix.copy() for b in original]
        snap(context, rig, target, True)
        length=sum((baseline[i+1].translation-baseline[i].translation).length for i in (0,1))
        errors=[(float((pb.matrix.translation-m.translation).length),float(pb.matrix.to_quaternion().rotation_difference(m.to_quaternion()).angle)) for pb,m in zip(original,baseline)]
        errors=[(d,min(a,abs(math.tau-a))) for d,a in errors]
        if any(d>max(length*.035,1e-5) or a>math.radians(15) for d,a in errors):
            target['IK_FK']=0.; target['jcs_neutral_warning']=True
            for pb in original: pb.bone.hide=False
            rig.update_tag(); context.view_layer.update()
            print('[JCS Pose Guard] FK retained:',tag,errors)
        else:
            target['jcs_neutral_warning']=False
            print('[JCS Pose Guard] IK accepted:',tag,errors)
    rig.update_tag()
    context.view_layer.update()
    from .organization import organize
    organize(rig)
    print('[JCS] IK activo:', diagnose(context, rig))
    return len(plans)

def snap(context,rig,target,to_ik):
    p=rig.pose.bones; names=target['jcs_chain'].split('|'); chain=[p[n] for n in names]; pole=p[target['jcs_pole']]
    context.view_layer.update(); matrices=[b.matrix.copy() for b in chain]
    if to_ik:
        tag=target.name.removeprefix('CTRL_IK_')
        for label in ('Heel','Ball'):
            pivot=p.get('CTRL_'+label+'_'+tag)
            if pivot: pivot.rotation_euler=(0.,0.,0.)
        a,b,c=[m.translation.copy() for m in matrices]; kind=target.name.split('_')[-1].split('.')[0]
        target.matrix=matrices[-1]; target.scale=(1.,1.,1.); mat=pole.matrix.copy(); mat.translation=b+bend_vector(a,b,c,kind)*((b-a).length+(c-b).length)*.65; pole.matrix=mat
        target['IK_FK']=1.;
        for pb in chain: pb.bone.hide=True
        rig.update_tag(); context.view_layer.update()
    else:
        target['IK_FK']=0.;
        for pb in chain: pb.bone.hide=False
        rig.update_tag(); context.view_layer.update()
        for pb,mat in zip(chain,matrices): pb.matrix=mat; context.view_layer.update()
    return chain+[target,pole]


def diagnose(context, rig):
    context.view_layer.update()
    results=[]
    for target in rig.pose.bones:
        if not target.name.startswith('CTRL_IK_') or 'jcs_chain' not in target: continue
        chain=[rig.pose.bones[n] for n in target['jcs_chain'].split('|')]
        influences=[float(b.constraints['JCS IK Blend'].influence) for b in chain]
        results.append((target.name, float(target['IK_FK']), influences))
    return results


def mirror_controls(context,rig,source='L'):
    p=rig.pose.bones; other='R' if source=='L' else 'L'; reflection=Matrix.Diagonal((-1.,1.,1.,1.))
    pairs=[]
    for a in p:
        if not a.name.startswith('CTRL_') or not a.name.endswith('.'+source): continue
        b=p.get(a.name[:-1]+other)
        if b is None: continue
        # Snapshot local rest-relative delta expressed in armature rest axes.
        rest=a.bone.matrix_local.to_quaternion().to_matrix().to_4x4(); dest=b.bone.matrix_local.to_quaternion().to_matrix().to_4x4()
        delta=rest @ a.matrix_basis @ rest.inverted_safe()
        pairs.append((a,b,dest.inverted_safe() @ reflection @ delta @ reflection @ dest))
    for a,b,mat in pairs:
        b.matrix_basis=mat
        for key in ('IK_FK','Stretch','Forearm_Twist','Iris_Size'):
            if key in a and key in b: b[key]=(-a[key] if key=='Forearm_Twist' else a[key])
    rig.update_tag(); context.view_layer.update(); return len(pairs)


def inspect_rig(context,rig):
    context.view_layer.update()
    p=rig.pose.bones
    result=[]
    from .engine import meshes
    for target in p:
        if not target.name.startswith('CTRL_IK_') or 'jcs_chain' not in target: continue
        tag=target.name.removeprefix('CTRL_IK_'); names=target['jcs_chain'].split('|')
        end=p[names[-1]]; goal=p.get('MCH_FootTarget_'+tag) or target
        solver=p['MCH_IK2_'+tag]
        counts={n:0 for n in names}
        if tag.startswith('Leg'):
            toe=identify(rig)+'t0 '+tag[-1].lower()+' toe0'; counts[toe]=0
        for obj in meshes(rig):
            indices={g.index:g.name for g in obj.vertex_groups if g.name in counts}
            for vert in obj.data.vertices:
                for g in vert.groups:
                    if g.group in indices and g.weight>1e-5: counts[indices[g.group]]+=1
        scale=max((p[names[1]].bone.head_local-p[names[0]].bone.head_local).length+(p[names[2]].bone.head_local-p[names[1]].bone.head_local).length,1e-8)
        result.append(dict(limb=tag,ik=float(target['IK_FK']),stretch=float(target['Stretch']),target_gap_pct=100*(goal.head-solver.tail).length/scale,mesh_bone_gap_pct=100*(end.head-solver.tail).length/scale,weighted_vertices=counts))
    root=p.get('CTRL_Root'); torso=p.get('CTRL_Torso'); jaw=p.get('CTRL_Jaw')
    print('[JCS Rig Diagnostics]',result)
    print('[JCS Controls]',[(b.name,b.parent.name if b.parent else None,tuple(b.lock_location)) for b in (root,torso,jaw) if b])
    if torso:
        followers=[b.name for b in p if b.parent==torso]
        print('[JCS Torso] direct children:',followers)
    if jaw:
        prefix=identify(rig)+'t0 '
        relevant=[b for b in p if b.name.startswith(prefix) and re.search(r'jaw|lip|teeth|tongue',b.name)]
        print('[JCS Facial] evaluated bones:',[(b.name,b.parent.name if b.parent else None,tuple(round(x,5) for x in b.head),[(c.name,round(c.influence,3)) for c in b.constraints]) for b in relevant])
    return result
