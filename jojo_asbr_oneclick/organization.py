"""Animation-facing collections. Never delete bones or change weights."""
GROUPS=(('01 Main',True),('02 Arms & Legs',True),('03 FK',True),('04 Fingers',True),('05 Face',True),('06 Tweaks',False),('07 Combat Volume',False),('08 Face Detail',False),('JOJO Physics',False),('99 Internal',False))
MAP={'JOJO Main':'01 Main','JOJO Torso FK':'01 Main','JOJO Shoulders':'01 Main','JOJO IK':'02 Arms & Legs','JOJO Foot Roll':'02 Arms & Legs','JOJO Body FK':'03 FK','JOJO Foot FK':'03 FK','JOJO Fingers':'04 Fingers','JOJO Eyes':'05 Face','JOJO Face FK':'08 Face Detail','JOJO Face Advanced':'05 Face','JOJO Lips':'05 Face','JOJO Eyelids':'05 Face','JOJO Brows':'05 Face','JOJO Limb Tweaks':'06 Tweaks','JOJO Correctives':'06 Tweaks','JOJO Combat Volume':'07 Combat Volume','JOJO Teeth':'08 Face Detail','JOJO Tongue':'08 Face Detail','JOJO Physics':'JOJO Physics'}
def organize(rig):
    if rig.get('jcs_collection_layout')==1: return
    cols=rig.data.collections
    destinations={n:cols.get(n) or cols.new(n) for n,_ in GROUPS}
    for pb in rig.pose.bones:
        old=list(pb.bone.collections)
        names={c.name for c in old}
        options={MAP[n] for n in names if n in MAP}
        if pb.name.startswith('MCH_') or not pb.custom_shape:
            dest='99 Internal'
        elif pb.name.startswith('CTRL_Follow_') and 'teeth' in pb.name:
            dest='08 Face Detail'
        elif options:
            dest=next(n for n,_ in GROUPS if n in options)
        else: dest='99 Internal'
        destinations[dest].assign(pb.bone)
        for c in old:
            if c!=destinations[dest]: c.unassign(pb.bone)
    # Remove only empty old collections, not any bones.
    for c in reversed(list(rig.data.collections_all)):
        if c.name not in destinations and not c.bones and not c.children:
            cols.remove(c)
    for n,visible in GROUPS:
        destinations[n].is_visible=visible
    rig['jcs_collection_layout']=1
