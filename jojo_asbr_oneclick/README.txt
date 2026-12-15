JoJo Character Setup 0.4.7 — Control Cleanup / Secondary Motion (experimental)
Install ZIP from disk, keep XFBIN importer enabled, restart Blender and import fresh.
One-click import, original textures/weights, search, remove, IK/FK retained.
Use CTRL_Torso (offset shape) and CTRL_Hips, not the hidden original body/pelvis.
Face: CTRL_Jaw plus Upper/Lower and corner lip controls where recognized.
Physics: animate body first, choose timeline frame range, then Bake Secondary Motion.
Physics Influence 0 disables additive motion, 1 enables it. Re-bake after editing body animation.
No collision, gravity or real-time spring simulation. Bake adds keys only to hidden MCH_Physics bones.
No Rigify integration in this version. Not runtime-tested in Blender.
If torso/jaw/feet fail, use Rig Diagnostics and send console output; provide a saved .blend of the failing imported character.

0.5.0 — Animation Workspace
New imports only: existing rig collections and animation data are not migrated.
Five primary groups (Main, Arms & Legs, FK, Fingers, Face), optional Tweaks,
Combat Volume, Face Detail, Physics, and hidden Internal. Empty collections
may be omitted by the animation panel. No bone or vertex group is deleted.
Jaw opening defaults to 0.32 times the mouth width instead of 0.50.
This reduces default travel, not a calibrated dental deformation fix.
Physics remains baked secondary motion without collision simulation.
Syntax checked; Blender runtime and visual deformation not tested.
