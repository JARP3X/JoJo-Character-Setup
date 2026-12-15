import math
from mathutils import Vector, Quaternion

def bake(context, rig, start, end, strength=1.0):
    root=rig.pose.bones.get('CTRL_Root')
    if root is None or 'Physics' not in root: raise ValueError('Import a fresh character with advanced rig')
    helpers=[p for p in rig.pose.bones if p.get('jcs_physics_source') and rig.pose.bones.get(p['jcs_physics_source']) is not None]
    if not helpers: raise ValueError('No weighted secondary bones detected')
    if end<start or end-start>1200: raise ValueError('Use a range of at most 1201 frames')
    scene=context.scene; old=scene.frame_current; prior=float(root['Physics']); fps=scene.render.fps/scene.render.fps_base; dt=1/max(fps,1)
    samples={p.name:[] for p in helpers}
    try:
        for frame in range(start,end+1):
            scene.frame_set(frame)
            root['Physics']=0.; rig.update_tag(); context.view_layer.update()
            for helper in helpers:
                src=rig.pose.bones[helper['jcs_physics_source']]
                mat=rig.matrix_world@src.matrix
                samples[helper.name].append((mat.translation.copy(),mat.to_quaternion()))
        for helper in helpers:
            data=samples[helper.name]; angle=Vector((0,0,0)); velocity=Vector((0,0,0)); prev_velocity=Vector((0,0,0))
            for i,(pos,q) in enumerate(data):
                speed=(pos-data[i-1][0])/dt if i else Vector((0,0,0))
                accel=(speed-prev_velocity)/dt if i>1 else Vector((0,0,0)); prev_velocity=speed
                local=q.inverted()@accel
                target=Vector((-local.z,0,local.x))*strength*.035
                if target.length>.6: target.normalize(); target*=.6
                # Stable substepping for low frame rates.
                steps=max(1,math.ceil(dt/.012)); step=dt/steps
                for _ in range(steps):
                    velocity+=(target-angle)*90*step-velocity*13*step; angle+=velocity*step
                helper.rotation_quaternion=Quaternion(angle.normalized(),angle.length) if angle.length>1e-8 else Quaternion()
                helper.keyframe_insert('rotation_quaternion',frame=start+i,group='JOJO Physics Bake')
    finally:
        scene.frame_set(old); root['Physics']=prior; rig.update_tag(); context.view_layer.update()
    return len(helpers)
