import bpy
from pathlib import Path
import re
import uuid
import time
from . import engine, controls

NAMES={'3dio01':'DIO','3jtr01':'Jotaro','3wld01':'The World','3stp01':'Star Platinum'}

# Familiar aliases; unidentified families retain their original ID.
FAMILIES={'1jnt':'Jonathan Joestar','1dio':'Dio Brando','1zpl':'Will A. Zeppeli','1sdw':'Speedwagon','2jsp':'Joseph Joestar','2csr':'Caesar Zeppeli','2krs':'Kars','2wmu':'Wamuu','3dio':'DIO','3jtr':'Jotaro Kujo','3wld':'The World','3stp':'Star Platinum','3kki':'Noriaki Kakyoin','3pln':'Jean Pierre Polnareff','3abd':'Muhammad Avdol','3igy':'Iggy','3hhs':'Hol Horse','4jsk':'Josuke Higashikata','4jtr':'Jotaro Kujo','4kir':'Yoshikage Kira','4koi':'Koichi Hirose','4oky':'Okuyasu Nijimura','5grn':'Giorno Giovanna','5bct':'Bruno Bucciarati','5fgo':'Pannacotta Fugo','5nrc':'Narancia Ghirga','5mst':'Guido Mista','5dvl':'Diavolo','6jln':'Jolyne Cujoh','6pci':'Enrico Pucci','6ans':'Narciso Anasui','6whs':'Weather Report','7jny':'Johnny Joestar','7jir':'Gyro Zeppeli','7dio':'Diego Brando','7val':'Funny Valentine','8jsk':'Josuke Higashikata'}
def label(cid):
    name=NAMES.get(cid) or FAMILIES.get(cid[:4])
    return f'{name} | {cid}' if name else cid

def matches(cid,label,query,part):
    return (part=='ALL' or cid.startswith(part)) and all(w.casefold() in (label+' '+cid).casefold() for w in query.split())

def catalog(root):
    root=Path(root)
    if not root.is_dir(): raise ValueError('Selecciona la carpeta ASBR_Decoded')
    found={}
    for p in root.rglob('*.xfbin'):
        m=re.fullmatch(r'([0-9][a-z]{3}[0-9]{2})(bod1|col\d+)\.xfbin',p.name.lower())
        if not m: continue
        with p.open('rb') as f:
            if f.read(4)!=b'NUCC': continue
        cid,kind=m.groups()
        found.setdefault(cid,{}).setdefault(kind,[]).append(p)
    return {k:v for k,v in found.items() if 'bod1' in v and any(x.startswith('col') for x in v)}

def importer():
    candidates=[]
    for namespace in ('import_scene','wm','xfbin','import_xfbin'):
        group=getattr(bpy.ops,namespace)
        for name in dir(group):
            if 'xfbin' not in name.lower() and namespace not in ('xfbin','import_xfbin'): continue
            if 'export' in name.lower(): continue
            op=getattr(group,name)
            try:
                rna=op.get_rna_type(); props=rna.properties.keys()
                if 'filepath' in props and ('import' in name.lower() or namespace=='import_scene'): candidates.append((namespace+'.'+name,op))
            except Exception: continue
    if len(candidates)!=1: raise ValueError('Importador XFBIN no encontrado o ambiguo: '+str([x[0] for x in candidates])+'. Activa solo el importador XFBIN que ya funciona.')
    return candidates[0][1]

def run_import(op,path):
    props=op.get_rna_type().properties
    kwargs={'filepath':str(path)}
    if 'directory' in props: kwargs['directory']=str(path.parent)
    if 'files' in props: kwargs['files']=[{'name':path.name}]
    for key in ('import_textures','import_models','import_clumps'):
        if key in props and props[key].type=='BOOLEAN': kwargs[key]=True
    result=op('EXEC_DEFAULT',**kwargs)
    if 'FINISHED' not in result: raise RuntimeError(f'Importación fallida: {path.name}: {result}')

def _setup(context,root,cid,color,custom=True):
    entries=catalog(root).get(cid)
    if not entries: raise ValueError('Personaje no encontrado en la biblioteca NUCC')
    def one(kind):
        paths=entries.get(kind,[])
        if len(paths)!=1: raise ValueError(f'{cid} {kind}: {len(paths)} archivos. Elige una carpeta sin duplicados y con el color solicitado.')
        return paths[0]
    body,tex=one('bod1'),one('col'+str(color)); op=importer()
    if context.object and context.object.mode!='OBJECT': bpy.ops.object.mode_set(mode='OBJECT')
    before={o.as_pointer() for o in bpy.data.objects}; before_img={i.as_pointer() for i in bpy.data.images}
    print('[JCS 0.5.0] Importando modelo:', body)
    try:
        run_import(op,body)
    except Exception as exc:
        raise RuntimeError(f'Etapa MODELO: {exc}') from exc
    print('[JCS 0.5.0] Importando texturas:', tex)
    try:
        run_import(op,tex)
    except Exception as exc:
        raise RuntimeError(f'Etapa TEXTURAS: {exc}') from exc
    new=[o for o in context.scene.objects if o.as_pointer() not in before]
    rigs=[o for o in new if o.type=='ARMATURE' and re.match(re.escape(cid)+r'bod1(?:\s|$)',o.name.lower())]
    if len(rigs)!=1: raise RuntimeError(f'Se esperaban 1 armature corporal nuevo; encontrados {len(rigs)}')
    rig=rigs[0]; fresh={i.as_pointer() for i in bpy.data.images if i.as_pointer() not in before_img}
    bpy.ops.object.select_all(action='DESELECT'); rig.hide_set(False); rig.select_set(True); context.view_layer.objects.active=rig
    import inspect
    print('[JCS 0.5.0] Motor:', engine.__file__, inspect.signature(engine.materials))
    try:
        count=engine.materials(rig,color,preferred=fresh)
    except Exception as exc:
        raise RuntimeError(f'Etapa MATERIALES: {exc}') from exc
    for o in new:
        if '_eff_ghaarm_' in o.name.lower():
            o.hide_set(True); o.hide_render=True
            for child in o.children_recursive: child.hide_set(True); child.hide_render=True
    print('[JCS 0.5.0] Generando controles oculares')
    try:
        if any(b.name.startswith(cid+'t0 eyebone02_') for b in rig.data.bones):
            engine.eyes(context)
        else:
            print('[JCS] Sin huesos oculares compatibles; se conserva rig original')
    except Exception as exc:
        raise RuntimeError(f'Etapa RIG OCULAR: {exc}') from exc
    if custom:
        print('[JCS] Controles FK:',controls.decorate(rig))
        from . import advanced
        print('[JCS] Cadenas IK:',advanced.build(context,rig))
    print('[JCS 0.5.0] Importacion completa')
    return count, rig


# Track only objects created by this invocation. Never purge global orphan data.
TAG = 'jcs_import_token'

def setup(context, root, cid, color, custom=True):
    if context.mode != 'OBJECT':
        raise ValueError('Cambia a Object Mode antes de importar')
    before = {o.as_pointer() for o in bpy.data.objects}
    token = uuid.uuid4().hex
    try:
        count, rig = _setup(context, root, cid, color, custom)
    except Exception:
        # Do not call Undo inside a failed import.
        if context.object and context.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        for obj in list(bpy.data.objects):
            if obj.as_pointer() not in before:
                obj[TAG] = token
                obj['jcs_import_time'] = time.time()
                obj['jcs_import_failed'] = True
        raise
    for obj in bpy.data.objects:
        if obj.as_pointer() not in before:
            obj[TAG] = token
            obj['jcs_import_time'] = time.time()
    return count

def remove_character(context):
    if context.mode != 'OBJECT':
        raise ValueError('Cambia a Object Mode antes de eliminar')
    tagged = [o for o in context.scene.objects if o.get(TAG)]
    if not tagged:
        raise ValueError('No hay personajes importados por esta version')
    active = context.object
    token = active.get(TAG) if active else None
    if not token:
        token = max(tagged, key=lambda o: o.get('jcs_import_time', 0))[TAG]
    victims = [o for o in tagged if o.get(TAG) == token]
    if any(len(o.users_scene) > 1 for o in victims):
        raise ValueError('Hay objetos compartidos con otra escena; no se eliminaron')
    count = len(victims)
    # Leave collections and shared images/materials untouched.
    for obj in victims:
        bpy.data.objects.remove(obj, do_unlink=True)
    context.view_layer.update()
    return count
