bl_info={'name':'JoJo Character Setup - ASBR OneClick 0.5.0','author':'JCS','version':(0,5,0),'blender':(5,2,0),'location':'View3D > Sidebar > JoJo','category':'Import-Export'}
import bpy
from . import pipeline
from . import engine, controls, advanced, physics
import importlib
importlib.reload(engine)
importlib.reload(controls)
importlib.reload(advanced)
importlib.reload(pipeline)

class JCS_Entry(bpy.types.PropertyGroup):
    cid: bpy.props.StringProperty()
    label: bpy.props.StringProperty()
    colors: bpy.props.StringProperty()

class JCS_OT_scan(bpy.types.Operator):
    bl_idname='jcs.scan_library'; bl_label='Scan ASBR Library'
    def execute(self,context):
        try:
            s=context.scene; data=pipeline.catalog(bpy.path.abspath(s.jcs_root)); s.jcs_entries.clear()
            for cid,files in sorted(data.items()):
                e=s.jcs_entries.add(); e.cid=cid; e.label=pipeline.label(cid); e.colors=', '.join(sorted(k[3:] for k in files if k.startswith('col')))
            s.jcs_index=0; self.report({'INFO'},f'{len(data)} modelos con texturas'); return {'FINISHED'}
        except Exception as e: self.report({'ERROR'},str(e)); return {'CANCELLED'}

class JCS_UL_entries(bpy.types.UIList):
    def filter_items(self,context,data,propname):
        s=context.scene
        query=' '.join((s.jcs_search,self.filter_name))
        flags=[self.bitflag_filter_item if pipeline.matches(e.cid,e.label,query,s.jcs_part) else 0 for e in getattr(data,propname)]
        return flags, []
    def draw_item(self,context,layout,data,item,icon,active_data,active_propname,index):
        layout.label(text=item.label)

class JCS_OT_import(bpy.types.Operator):
    bl_idname='jcs.import_character'; bl_label='Import Character'; bl_options={'REGISTER','UNDO'}
    def execute(self,context):
        s=context.scene
        try:
            if not s.jcs_entries: raise ValueError('Escanea la biblioteca primero')
            entry=s.jcs_entries[s.jcs_index]
            if not pipeline.matches(entry.cid,entry.label,s.jcs_search,s.jcs_part): raise ValueError('Selecciona un personaje visible en los resultados')
            cid=entry.cid
            n=pipeline.setup(context,bpy.path.abspath(s.jcs_root),cid,s.jcs_color,s.jcs_custom)
            self.report({'INFO'},f'{cid}: modelo, {n} materiales y controles compatibles importados'); return {'FINISHED'}
        except Exception as e:
            import traceback; traceback.print_exc()
            self.report({'WARNING'},repr(e)+' | Si hay objetos parciales usa Remove Character. Revisa consola.'); return {'FINISHED'}

class JCS_OT_remove(bpy.types.Operator):
    bl_idname='jcs.remove_character'; bl_label='Remove Character'; bl_options={'UNDO'}
    bl_description='Elimina el personaje seleccionado o el ultimo importado; conserva recursos compartidos'
    def invoke(self,context,event):
        return context.window_manager.invoke_confirm(self,event)
    def execute(self,context):
        try:
            n=pipeline.remove_character(context)
            self.report({'INFO'},f'{n} objetos eliminados'); return {'FINISHED'}
        except Exception as e:
            import traceback; traceback.print_exc()
            self.report({'WARNING'},str(e)); return {'FINISHED'}

class JCS_OT_key_pose(bpy.types.Operator):
    bl_idname='jcs.key_pose'; bl_label='Key Selected Controls'; bl_options={'UNDO'}
    @classmethod
    def poll(cls,context):
        return context.mode=='POSE' and context.object is not None and context.object.type=='ARMATURE'
    def execute(self,context):
        rig=context.object; frame=context.scene.frame_current
        selected=context.selected_pose_bones or []
        if not selected:
            self.report({'WARNING'},'Selecciona los controles en Pose Mode'); return {'CANCELLED'}
        for pb in selected:
            pb.keyframe_insert('location',frame=frame,group=pb.name)
            rotation={'QUATERNION':'rotation_quaternion','AXIS_ANGLE':'rotation_axis_angle'}.get(pb.rotation_mode,'rotation_euler')
            pb.keyframe_insert(rotation,frame=frame,group=pb.name)
            pb.keyframe_insert('scale',frame=frame,group=pb.name)
            for prop in ('Iris_Size','Eye_Travel','IK_FK','Stretch','Forearm_Twist','Mouth_Open','Jaw_Distance','Physics','Blink'):
                if prop in pb: pb.keyframe_insert(data_path='["'+prop+'"]',frame=frame,group=pb.name)
        self.report({'INFO'},f'{len(selected)} controles: frame {frame}'); return {'FINISHED'}

class JCS_OT_controls_only(bpy.types.Operator):
    bl_idname='jcs.controls_only'; bl_label='Toggle Control View'; bl_options={'UNDO'}
    @classmethod
    def poll(cls,context):
        return context.mode=='POSE' and context.object is not None and context.object.type=='ARMATURE' and any(p.custom_shape and p.custom_shape.get('jcs_widget') for p in context.object.pose.bones)
    def execute(self,context):
        rig=context.object; hidden=bool(rig.get('jcs_controls_only',False))
        for pb in rig.pose.bones:
            if pb.custom_shape and pb.custom_shape.get('jcs_widget'): continue
            if not hidden:
                pb['jcs_prev_hide']=bool(pb.bone.hide); pb.bone.hide=True
            elif 'jcs_prev_hide' in pb:
                pb.bone.hide=bool(pb['jcs_prev_hide']); del pb['jcs_prev_hide']
        rig['jcs_controls_only']=not hidden
        return {'FINISHED'}

class JCS_OT_snap(bpy.types.Operator):
    bl_idname='jcs.snap_ik'; bl_label='Snap IK/FK'; bl_options={'UNDO'}
    target: bpy.props.StringProperty()
    to_ik: bpy.props.BoolProperty()
    def execute(self,context):
        try:
            rig=context.object; advanced.snap(context,rig,rig.pose.bones[self.target],self.to_ik)
            return {'FINISHED'}
        except Exception as e:
            self.report({'WARNING'},str(e)); return {'FINISHED'}

class JCS_OT_enable_ik(bpy.types.Operator):
    bl_idname='jcs.enable_ik'; bl_label='Activate All IK'; bl_options={'UNDO'}
    @classmethod
    def poll(cls,context):
        return context.object is not None and context.object.type=='ARMATURE' and context.mode in {'OBJECT','POSE'}
    def execute(self,context):
        rig=context.object
        targets=[p for p in rig.pose.bones if p.name.startswith('CTRL_IK_') and 'jcs_chain' in p]
        if not targets:
            self.report({'WARNING'},'No se encontraron cadenas IK en este rig'); return {'CANCELLED'}
        for target in targets:
            if target['IK_FK'] < 0.999: advanced.snap(context,rig,target,True)
        rig.update_tag(); context.view_layer.update()
        results=advanced.diagnose(context,rig); print('[JCS IK]',results)
        bad=[r for r in results if any(v<0.999 for v in r[2])]
        if bad: self.report({'WARNING'},'Drivers IK sin influencia; revisa consola')
        else: self.report({'INFO'},f'{len(results)} cadenas IK activadas')
        return {'FINISHED'}

class JCS_OT_mouth(bpy.types.Operator):
    bl_idname='jcs.mouth_pose'; bl_label='Set Mouth Opening'; bl_options={'UNDO'}
    amount: bpy.props.FloatProperty(default=1.,min=0.,max=1.)
    @classmethod
    def poll(cls,context):
        return context.object is not None and context.object.type=='ARMATURE' and context.object.pose.bones.get('CTRL_Jaw') is not None
    def execute(self,context):
        rig=context.object; ctrl=rig.pose.bones['CTRL_Jaw']
        name=engine.identify(rig)+'t0 jaw'
        context.view_layer.update(); before=rig.pose.bones[name].matrix.copy()
        ctrl['Mouth_Open']=self.amount
        rig.update_tag(); context.view_layer.update()
        after=rig.pose.bones[name].matrix.copy()
        print('[JCS Mouth] opening:',self.amount,'jaw delta:',tuple(after.translation-before.translation))
        self.report({'INFO'},'Mouth Open: '+str(self.amount))
        return {'FINISHED'}

class JCS_OT_mirror(bpy.types.Operator):
    bl_idname='jcs.mirror_controls'; bl_label='Mirror Controls'; bl_options={'UNDO'}
    source: bpy.props.EnumProperty(items=[('L','Left',''),('R','Right','')],default='L')
    @classmethod
    def poll(cls,context):
        return context.object is not None and context.object.type=='ARMATURE' and context.mode=='POSE'
    def execute(self,context):
        n=advanced.mirror_controls(context,context.object,self.source)
        self.report({'INFO'},f'{n} controles reflejados'); return {'FINISHED'}

class JCS_OT_both_stretch(bpy.types.Operator):
    bl_idname='jcs.both_stretch'; bl_label='Set Both Arm Stretch'; bl_options={'UNDO'}
    amount: bpy.props.FloatProperty(default=1.,min=0.,max=1.)
    def execute(self,context):
        rig=context.object
        for side in 'LR':
            pb=rig.pose.bones.get('CTRL_IK_Arm.'+side)
            if pb and 'Stretch' in pb: pb['Stretch']=self.amount
        rig.update_tag(); context.view_layer.update(); return {'FINISHED'}

class JCS_OT_diagnose(bpy.types.Operator):
    bl_idname='jcs.rig_diagnostics'; bl_label='Rig Diagnostics'
    @classmethod
    def poll(cls,context):
        return context.object is not None and context.object.type=='ARMATURE'
    def execute(self,context):
        rows=advanced.inspect_rig(context,context.object)
        self.report({'INFO'},f'{len(rows)} chains. Full report: Window > Toggle System Console')
        return {'FINISHED'}

class JCS_OT_physics_bake(bpy.types.Operator):
    bl_idname='jcs.physics_bake'; bl_label='Bake Secondary Motion'; bl_options={'UNDO'}
    @classmethod
    def poll(cls,context):
        return context.object is not None and context.object.type=='ARMATURE' and context.object.pose.bones.get('CTRL_Root') is not None
    def execute(self,context):
        try:
            rig=context.object; scene=context.scene
            n=physics.bake(context,rig,scene.frame_start,scene.frame_end,scene.jcs_physics_strength)
            rig.pose.bones['CTRL_Root']['Physics']=1.; rig.update_tag(); context.view_layer.update()
            self.report({'INFO'},f'Baked {n} secondary bones'); return {'FINISHED'}
        except Exception as e:
            self.report({'ERROR'},str(e)); return {'FINISHED'}

def active_rig(context):
    rig=context.object
    return rig if rig and rig.type=='ARMATURE' and rig.get('jcs_advanced') else None

class JCS_PT_panel(bpy.types.Panel):
    bl_label='JoJo Character Setup'; bl_idname='JCS_PT_panel'; bl_space_type='VIEW_3D'; bl_region_type='UI'; bl_category='JoJo'
    def draw(self,context):
        l=self.layout; s=context.scene
        row=l.row(align=True); row.prop(s,'jcs_root',text='Library'); row.operator('jcs.scan_library',text='',icon='FILE_REFRESH')
        l.prop(s,'jcs_search',icon='VIEWZOOM'); l.prop(s,'jcs_part',text='Part')
        l.template_list('JCS_UL_entries','',s,'jcs_entries',s,'jcs_index',rows=5)
        if s.jcs_entries and s.jcs_index<len(s.jcs_entries): l.label(text='Colors: '+s.jcs_entries[s.jcs_index].colors)
        l.prop(s,'jcs_color'); l.prop(s,'jcs_custom'); l.operator('jcs.import_character',icon='IMPORT'); l.operator('jcs.remove_character',icon='TRASH')

class JCS_RigPanel:
    bl_space_type='VIEW_3D'; bl_region_type='UI'; bl_category='JoJo'
    @classmethod
    def poll(cls,context): return active_rig(context) is not None

class JCS_PT_animation(JCS_RigPanel,bpy.types.Panel):
    bl_label='Animation'; bl_idname='JCS_PT_animation'
    def draw(self,context):
        l=self.layout; rig=active_rig(context)
        l.prop(rig.data,'use_mirror_x',text='X Mirror')
        row=l.row(align=True); row.operator('jcs.mirror_controls',text='L → R').source='L'; row.operator('jcs.mirror_controls',text='R → L').source='R'
        l.operator('jcs.key_pose')
        from .organization import GROUPS
        for name,_ in GROUPS:
            col=rig.data.collections.get(name)
            if col and name not in ('99 Internal','JOJO Physics') and col.bones: l.prop(col,'is_visible',text=name)

class JCS_PT_limb(JCS_RigPanel,bpy.types.Panel):
    bl_label='IK / FK & Stretch'; bl_idname='JCS_PT_limb'; bl_options={'DEFAULT_CLOSED'}
    def draw(self,context):
        l=self.layout; rig=active_rig(context); s=context.scene
        l.prop(s,'jcs_limb',text='Limb'); pb=rig.pose.bones.get('CTRL_IK_'+s.jcs_limb)
        if not pb or 'IK_FK' not in pb: l.label(text='No compatible chain'); return
        l.label(text='IK' if pb['IK_FK']>.999 else 'FK / Blend')
        if pb.get('jcs_neutral_warning') and pb['IK_FK']<.999: l.label(text='Pose guard: FK retained',icon='ERROR')
        row=l.row(align=True)
        for direction,label in ((True,'Snap to IK'),(False,'Snap to FK')):
            op=row.operator('jcs.snap_ik',text=label); op.target=pb.name; op.to_ik=direction
        l.prop(pb,'["Stretch"]',slider=True)
        if 'Forearm_Twist' in pb: l.prop(pb,'["Forearm_Twist"]')

class JCS_PT_face(JCS_RigPanel,bpy.types.Panel):
    bl_label='Face'; bl_idname='JCS_PT_face'; bl_options={'DEFAULT_CLOSED'}
    def draw(self,context):
        l=self.layout; rig=active_rig(context); p=rig.pose.bones
        jaw=p.get('CTRL_Jaw')
        if jaw:
            l.prop(jaw,'["Mouth_Open"]',slider=True); l.prop(jaw,'["Jaw_Distance"]',text='Opening Range')
        master=p.get('CTRL_Eyes')
        if master and 'Iris_Size' in master: l.prop(master,'["Iris_Size"]')
        for side in 'LR':
            b=p.get('CTRL_Blink.'+side)
            if b: l.prop(b,'["Blink"]',text='Blink '+side,slider=True)

class JCS_PT_physics(JCS_RigPanel,bpy.types.Panel):
    bl_label='Physics'; bl_idname='JCS_PT_physics'; bl_options={'DEFAULT_CLOSED'}
    def draw(self,context):
        l=self.layout; rig=active_rig(context); root=rig.pose.bones.get('CTRL_Root'); pc=rig.data.collections.get('JOJO Physics')
        if pc: l.prop(pc,'is_visible',text='Hair & Clothes')
        if root and 'Physics' in root:
            l.prop(root,'["Physics"]',text='Influence',slider=True); l.prop(context.scene,'jcs_physics_strength'); l.operator('jcs.physics_bake')
            l.label(text='Baked motion; no collisions')

class JCS_PT_tools(JCS_RigPanel,bpy.types.Panel):
    bl_label='Tools / Diagnostics'; bl_idname='JCS_PT_tools'; bl_options={'DEFAULT_CLOSED'}
    def draw(self,context):
        l=self.layout; rig=active_rig(context)
        l.operator('jcs.enable_ik'); l.operator('jcs.rig_diagnostics'); l.operator('jcs.controls_only')
        row=l.row(align=True); row.operator('jcs.both_stretch',text='Arm Stretch On').amount=1.; row.operator('jcs.both_stretch',text='Off').amount=0.
        master=rig.pose.bones.get('CTRL_Eyes')
        if master and 'Eye_Travel' in master: l.prop(master,'["Eye_Travel"]')
        col=rig.data.collections.get('99 Internal')
        if col: l.prop(col,'is_visible',text='Internal (debug)')

classes=(JCS_Entry,JCS_OT_scan,JCS_UL_entries,JCS_OT_import,JCS_OT_remove,JCS_OT_key_pose,JCS_OT_controls_only,JCS_OT_snap,JCS_OT_enable_ik,JCS_OT_mouth,JCS_OT_mirror,JCS_OT_both_stretch,JCS_OT_diagnose,JCS_OT_physics_bake,JCS_PT_panel,JCS_PT_animation,JCS_PT_limb,JCS_PT_face,JCS_PT_physics,JCS_PT_tools)
def register():
    for c in classes: bpy.utils.register_class(c)
    bpy.types.Scene.jcs_root=bpy.props.StringProperty(name='ASBR folder',subtype='DIR_PATH')
    bpy.types.Scene.jcs_entries=bpy.props.CollectionProperty(type=JCS_Entry)
    bpy.types.Scene.jcs_index=bpy.props.IntProperty(default=0,min=0)
    bpy.types.Scene.jcs_color=bpy.props.IntProperty(name='Color index',default=0,min=0,max=99)
    bpy.types.Scene.jcs_search=bpy.props.StringProperty(name='Search',description='Nombre o ID del personaje',options={'TEXTEDIT_UPDATE'})
    bpy.types.Scene.jcs_part=bpy.props.EnumProperty(name='JoJo Part',items=[('ALL','All parts',''),('0','Common / Other','')]+[(str(i),n,'') for i,n in enumerate(['Phantom Blood','Battle Tendency','Stardust Crusaders','Diamond is Unbreakable','Golden Wind','Stone Ocean','Steel Ball Run','JoJolion'],1)],default='ALL')
    bpy.types.Scene.jcs_physics_strength=bpy.props.FloatProperty(name='Motion Strength',default=1.,min=0.,max=3.)
    bpy.types.Scene.jcs_limb=bpy.props.EnumProperty(items=[(v,v.replace('.',' '),'') for v in ('Arm.L','Arm.R','Leg.L','Leg.R')])
    bpy.types.Scene.jcs_custom=bpy.props.BoolProperty(name='Advanced animation rig',default=True)
def unregister():
    for p in ('jcs_root','jcs_entries','jcs_index','jcs_color','jcs_search','jcs_part','jcs_custom','jcs_physics_strength','jcs_limb'): delattr(bpy.types.Scene,p)
    for c in reversed(classes): bpy.utils.unregister_class(c)
