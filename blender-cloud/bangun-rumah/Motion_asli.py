#!/usr/bin/env python3
"""
Modul Motion Blur + Color Grading Sinematik — Blender 4.2.9 LTS (Headless)
Headless: blender -b --python motion_blur_color_grading.py -- --grading hangat_sore

Dapat diimpor oleh scene Blender lain:
    from motion_blur_color_grading import atur_grading, atur_motion_blur

CLI flag:
    --grading {netral,hangat_sore,malam_biru,jenuh_kartun}  Default: hangat_sore
    --tanpa-blur                                            Matikan motion blur
    --frame N                                               Frame still (default: 48)
    --cycles-test                                           Uji cepat Cycles 540x960
    --output PATH                                           Override path PNG
"""

import math
import os
import sys

import bmesh
import bpy
from mathutils import Euler, Vector

# ==============================================================================
# KONFIGURASI GLOBAL & PRESET COLOR GRADING
# ==============================================================================

SEED = 42029
TOTAL_FRAMES = 96
FPS = 24

GRADING_PRESETS = {
    "netral": {
        "look": "AgX - Base Contrast",
        "exposure": -0.05,
        "gamma_cm": 1.00,
        "lift": (1.00, 1.00, 1.00),
        "gamma": (1.00, 1.00, 1.00),
        "gain": (1.00, 1.00, 1.00),
        "saturation": 1.04,
        "value": 1.00,
        "vignette_strength": 0.16,
        "glare_threshold": 1.6,
        "glare_mix": -0.78,
        "sky_horizon": (0.60, 0.80, 0.98, 1.0),
        "sky_zenith": (0.10, 0.34, 0.80, 1.0),
        "sun_color": (1.0, 0.94, 0.84),
        "sun_energy": 4.2,
        "lamp_energy": 140.0,
    },
    "hangat_sore": {
        "look": "AgX - Medium High Contrast",
        "exposure": -0.08,
        "gamma_cm": 1.02,
        "lift": (0.98, 0.96, 0.95),
        "gamma": (1.04, 0.99, 0.92),
        "gain": (1.08, 0.97, 0.84),
        "saturation": 1.12,
        "value": 1.02,
        "vignette_strength": 0.22,
        "glare_threshold": 1.1,
        "glare_mix": -0.55,
        "sky_horizon": (1.0, 0.56, 0.26, 1.0),
        "sky_zenith": (0.16, 0.24, 0.58, 1.0),
        "sun_color": (1.0, 0.72, 0.40),
        "sun_energy": 4.5,
        "lamp_energy": 280.0,
    },
    "malam_biru": {
        "look": "AgX - Medium High Contrast",
        "exposure": -0.25,
        "gamma_cm": 1.04,
        "lift": (0.90, 0.95, 1.05),
        "gamma": (0.90, 0.96, 1.08),
        "gain": (0.86, 0.96, 1.14),
        "saturation": 1.06,
        "value": 0.98,
        "vignette_strength": 0.26,
        "glare_threshold": 0.85,
        "glare_mix": -0.38,
        "sky_horizon": (0.08, 0.16, 0.34, 1.0),
        "sky_zenith": (0.015, 0.03, 0.10, 1.0),
        "sun_color": (0.50, 0.68, 1.0),
        "sun_energy": 1.1,
        "lamp_energy": 520.0,
    },
    "jenuh_kartun": {
        "look": "AgX - Punchy",
        "exposure": 0.02,
        "gamma_cm": 0.98,
        "lift": (0.99, 0.99, 1.01),
        "gamma": (1.03, 1.02, 1.00),
        "gain": (1.06, 1.04, 1.00),
        "saturation": 1.24,
        "value": 1.04,
        "vignette_strength": 0.12,
        "glare_threshold": 1.4,
        "glare_mix": -0.68,
        "sky_horizon": (0.52, 0.82, 1.0, 1.0),
        "sky_zenith": (0.05, 0.28, 0.90, 1.0),
        "sun_color": (1.0, 0.93, 0.74),
        "sun_energy": 4.8,
        "lamp_energy": 200.0,
    },
}


# ==============================================================================
# MODUL PUBLIK: MOTION BLUR & COLOR GRADING
# ==============================================================================

def atur_motion_blur(aktif=True, shutter=0.52):
    """Mengaktifkan/mematikan motion blur bawaan render dengan shutter wajar."""
    scene = bpy.context.scene
    scene.render.use_motion_blur = bool(aktif)
    scene.render.motion_blur_shutter = float(shutter)
    if hasattr(scene.render, "motion_blur_position"):
        scene.render.motion_blur_position = "CENTER"
    if hasattr(scene, "eevee") and hasattr(scene.eevee, "motion_blur_steps"):
        scene.eevee.motion_blur_steps = 4


def atur_grading(mode="hangat_sore"):
    """
    Mengatur Color Management + Compositor (Color Balance, Hue/Sat, Glare lampu,
    dan Vignette lembut yang tidak menghancurkan area gelap).
    mode: 'netral' | 'hangat_sore' | 'malam_biru' | 'jenuh_kartun'
    """
    mode = str(mode).lower().strip()
    if mode not in GRADING_PRESETS:
        raise ValueError(f"Mode grading '{mode}' tidak dikenal. Pilih: {', '.join(GRADING_PRESETS)}")

    cfg = GRADING_PRESETS[mode]
    scene = bpy.context.scene

    # 1. Color Management (AgX + fallback aman)
    try:
        scene.view_settings.view_transform = "AgX"
    except Exception:
        pass
    try:
        scene.view_settings.look = cfg["look"]
    except Exception:
        try:
            scene.view_settings.look = "AgX - Medium High Contrast"
        except Exception:
            pass
    scene.view_settings.exposure = cfg["exposure"]
    scene.view_settings.gamma = cfg["gamma_cm"]

    # 2. Sesuaikan warna langit & cahaya bila objek standar tersedia
    world = scene.world
    if world and world.use_nodes:
        ramp = next((n for n in world.node_tree.nodes if n.type == "VALTORGB"), None)
        if ramp and len(ramp.color_ramp.elements) >= 2:
            ramp.color_ramp.elements[0].color = cfg["sky_horizon"]
            ramp.color_ramp.elements[-1].color = cfg["sky_zenith"]

    sun_o = bpy.data.objects.get("Sun_Key")
    if sun_o and sun_o.type == "LIGHT":
        sun_o.data.color = cfg["sun_color"]
        sun_o.data.energy = cfg["sun_energy"]

    lamp_o = bpy.data.objects.get("Warung_Light")
    if lamp_o and lamp_o.type == "LIGHT":
        lamp_o.data.energy = cfg["lamp_energy"]

    # 3. Compositor Node Pipeline: Render -> Glare -> Color Balance -> Hue/Sat -> Vignette
    scene.use_nodes = True
    nt = scene.node_tree
    nt.nodes.clear()

    rl = nt.nodes.new("CompositorNodeRLayers")
    rl.location = (-720, 0)

    glare = nt.nodes.new("CompositorNodeGlare")
    glare.location = (-480, 0)
    glare.glare_type = "FOG_GLOW"
    glare.quality = "MEDIUM"
    glare.threshold = cfg["glare_threshold"]
    glare.mix = cfg["glare_mix"]
    glare.size = 7
    nt.links.new(rl.outputs["Image"], glare.inputs["Image"])

    cb = nt.nodes.new("CompositorNodeColorBalance")
    cb.location = (-220, 0)
    cb.correction_method = "LIFT_GAMMA_GAIN"
    cb.lift = cfg["lift"]
    cb.gamma = cfg["gamma"]
    cb.gain = cfg["gain"]
    nt.links.new(glare.outputs["Image"], cb.inputs["Image"])

    hsv = nt.nodes.new("CompositorNodeHueSat")
    hsv.location = (60, 0)
    hsv.inputs["Saturation"].default_value = cfg["saturation"]
    hsv.inputs["Value"].default_value = cfg["value"]
    nt.links.new(cb.outputs["Image"], hsv.inputs["Image"])

    # Vignette lembut dari Ellipse Mask + Blur
    mask = nt.nodes.new("CompositorNodeEllipseMask")
    mask.location = (-220, -280)
    mask.width = 1.08
    mask.height = 1.08

    blur = nt.nodes.new("CompositorNodeBlur")
    blur.location = (40, -280)
    blur.filter_type = "GAUSS"
    blur.use_relative = True
    blur.factor_x = 32.0
    blur.factor_y = 32.0
    nt.links.new(mask.outputs["Mask"], blur.inputs["Image"])

    map_v = nt.nodes.new("CompositorNodeMapRange")
    map_v.location = (260, -280)
    map_v.inputs["From Min"].default_value = 0.0
    map_v.inputs["From Max"].default_value = 1.0
    map_v.inputs["To Min"].default_value = 1.0 - cfg["vignette_strength"]
    map_v.inputs["To Max"].default_value = 1.0
    nt.links.new(blur.outputs["Image"], map_v.inputs["Value"])

    mix_v = nt.nodes.new("CompositorNodeMixRGB")
    mix_v.blend_type = "MULTIPLY"
    mix_v.location = (480, 0)
    mix_v.inputs["Fac"].default_value = 1.0
    nt.links.new(hsv.outputs["Image"], mix_v.inputs[1])
    nt.links.new(map_v.outputs["Value"], mix_v.inputs[2])

    comp = nt.nodes.new("CompositorNodeComposite")
    comp.location = (720, 0)
    nt.links.new(mix_v.outputs["Image"], comp.inputs["Image"])
    return mode


# ==============================================================================
# SCENE UJI KONTINU 96 FRAME (WARUNG, POHON, JALAN, MOTOR BERGERAK, PUSH-IN)
# ==============================================================================

def _set_bsdf(bsdf, name, value):
    if name in bsdf.inputs:
        bsdf.inputs[name].default_value = value


def _simple_mat(name, col, rough=0.55, metallic=0.0, em=None, em_s=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    _set_bsdf(b, "Base Color", (*col, 1.0))
    _set_bsdf(b, "Roughness", rough)
    _set_bsdf(b, "Metallic", metallic)
    if em is not None and em_s > 0.0:
        _set_bsdf(b, "Emission Color", (*em, 1.0))
        _set_bsdf(b, "Emission Strength", em_s)
    return m


def _add_box(col, name, center, size, mat, bevel=0.0, parent=None):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    if bevel > 0.0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=2, affect="EDGES", clamp_overlap=True)
    m = bpy.data.meshes.new(name)
    bm.to_mesh(m)
    bm.free()
    o = bpy.data.objects.new(name, m)
    o.location = center
    o.data.materials.append(mat)
    if parent is not None:
        o.parent = parent
    col.objects.link(o)
    return o


def _add_cyl(col, name, center, r1, r2, h, mat, segs=18, rot=(0, 0, 0), parent=None):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=r1, radius2=r2, depth=h)
    m = bpy.data.meshes.new(name)
    bm.to_mesh(m)
    bm.free()
    for p in m.polygons:
        p.use_smooth = True
    o = bpy.data.objects.new(name, m)
    o.location = center
    o.rotation_euler = Euler(rot, "XYZ")
    o.data.materials.append(mat)
    if parent is not None:
        o.parent = parent
    col.objects.link(o)
    return o


def _set_linear_interp(obj):
    if obj.animation_data and obj.animation_data.action:
        for fc in obj.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"


def build_test_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = TOTAL_FRAMES
    scene.render.fps = FPS

    col = bpy.data.collections.new("Scene_Uji")
    scene.collection.children.link(col)

    mat_asphalt = _simple_mat("Mat_Asphalt", (0.06, 0.065, 0.075), rough=0.86)
    mat_line = _simple_mat("Mat_Line", (0.95, 0.94, 0.90), rough=0.62)
    mat_walk = _simple_mat("Mat_Sidewalk", (0.58, 0.55, 0.50), rough=0.76)
    mat_wall = _simple_mat("Mat_Wall", (0.90, 0.78, 0.56), rough=0.72)
    mat_roof = _simple_mat("Mat_Roof", (0.72, 0.17, 0.05), rough=0.52)
    mat_wood = _simple_mat("Mat_Wood", (0.28, 0.13, 0.045), rough=0.45)
    mat_trunk = _simple_mat("Mat_Trunk", (0.18, 0.10, 0.05), rough=0.88)
    mat_leaf = _simple_mat("Mat_Leaf", (0.06, 0.40, 0.07), rough=0.65)
    mat_moto = _simple_mat("Mat_MotoRed", (0.86, 0.12, 0.08), rough=0.22, metallic=0.40)
    mat_tire = _simple_mat("Mat_Tire", (0.035, 0.035, 0.04), rough=0.86)
    mat_metal = _simple_mat("Mat_Metal", (0.70, 0.72, 0.75), rough=0.26, metallic=0.92)
    mat_bulb = _simple_mat("Mat_Lamp", (1.0, 0.80, 0.36), rough=0.14, em=(1.0, 0.72, 0.28), em_s=18.0)

    # Jalan aspal, marka putih putus-putus, dan trotoar
    _add_box(col, "Road", (0.0, -3.6, -0.10), (36.0, 10.0, 0.20), mat_asphalt)
    for i in range(-7, 8):
        _add_box(col, f"Dash_{i+7}", (i * 2.4, -3.6, 0.01), (1.25, 0.14, 0.02), mat_line)
    _add_box(col, "Sidewalk", (0.0, 1.8, 0.07), (36.0, 4.4, 0.14), mat_walk, bevel=0.015)

    # Warung kecil di belakang trotoar (diam & tajam)
    _add_box(col, "Warung_Body", (-0.2, 3.2, 1.25), (3.6, 2.6, 2.35), mat_wall, bevel=0.02)
    _add_box(col, "Warung_Door", (-1.15, 1.88, 0.98), (0.80, 0.08, 1.72), mat_wood)
    _add_box(col, "Warung_Win", (0.50, 1.88, 1.38), (1.65, 0.08, 0.96), mat_bulb)

    bm_r = bmesh.new()
    v0 = bm_r.verts.new((-2.35, 1.45, 2.40))
    v1 = bm_r.verts.new((1.95, 1.45, 2.40))
    v2 = bm_r.verts.new((-2.35, 4.85, 2.40))
    v3 = bm_r.verts.new((1.95, 4.85, 2.40))
    v4 = bm_r.verts.new((-2.35, 3.15, 3.65))
    v5 = bm_r.verts.new((1.95, 3.15, 3.65))
    bm_r.faces.new((v0, v1, v5, v4))
    bm_r.faces.new((v2, v4, v5, v3))
    bm_r.faces.new((v0, v4, v2))
    bm_r.faces.new((v1, v3, v5))
    bmesh.ops.recalc_face_normals(bm_r, faces=bm_r.faces)
    mr = bpy.data.meshes.new("Warung_Roof")
    bm_r.to_mesh(mr)
    bm_r.free()
    ro = bpy.data.objects.new("Warung_Roof", mr)
    ro.data.materials.append(mat_roof)
    col.objects.link(ro)

    # Pohon di sebelah kanan warung
    _add_cyl(col, "Tree_Trunk", (2.8, 2.4, 1.6), 0.16, 0.11, 3.1, mat_trunk, segs=12)
    for idx, (ox, oy, oz, rad) in enumerate([(0.0, 0.0, 3.6, 1.05), (-0.6, -0.2, 3.1, 0.72), (0.58, 0.18, 3.2, 0.76)]):
        bm_l = bmesh.new()
        bmesh.ops.create_icosphere(bm_l, subdivisions=2, radius=rad)
        ml = bpy.data.meshes.new(f"Canopy_{idx}")
        bm_l.to_mesh(ml)
        bm_l.free()
        lo = bpy.data.objects.new(f"Canopy_{idx}", ml)
        lo.location = (2.8 + ox, 2.4 + oy, oz)
        lo.data.materials.append(mat_leaf)
        col.objects.link(lo)

    # Sepeda motor bergerak melintas (parent empty ber-keyframe kontinu)
    moto_root = bpy.data.objects.new("Motor_Gerak", None)
    moto_root.location = (-10.5, -1.9, 0.0)
    col.objects.link(moto_root)

    _add_cyl(col, "Moto_Wheel_R", (-0.62, 0.0, 0.34), 0.34, 0.34, 0.12, mat_tire, rot=(math.radians(90), 0, 0), parent=moto_root)
    _add_cyl(col, "Moto_Wheel_F", (0.62, 0.0, 0.34), 0.34, 0.34, 0.12, mat_tire, rot=(math.radians(90), 0, 0), parent=moto_root)
    _add_cyl(col, "Moto_Rim_R", (-0.62, 0.0, 0.34), 0.16, 0.16, 0.14, mat_metal, rot=(math.radians(90), 0, 0), parent=moto_root)
    _add_cyl(col, "Moto_Rim_F", (0.62, 0.0, 0.34), 0.16, 0.16, 0.14, mat_metal, rot=(math.radians(90), 0, 0), parent=moto_root)
    _add_box(col, "Moto_Body", (0.0, 0.0, 0.72), (1.18, 0.34, 0.32), mat_moto, bevel=0.05, parent=moto_root)
    _add_box(col, "Moto_Seat", (-0.28, 0.0, 0.90), (0.64, 0.28, 0.12), mat_tire, bevel=0.03, parent=moto_root)
    _add_cyl(col, "Moto_Handle", (0.44, 0.0, 1.06), 0.024, 0.024, 0.72, mat_metal, rot=(math.radians(90), 0, 0), parent=moto_root)
    _add_cyl(col, "Moto_Headlight", (0.62, 0.0, 0.90), 0.08, 0.07, 0.10, mat_bulb, rot=(0, math.radians(90), 0), parent=moto_root)

    # Animasi motor bergerak cepat halus melewati depan kamera
    moto_root.location = (-13.0, -1.85, 0.0)
    moto_root.keyframe_insert(data_path="location", frame=1)
    moto_root.location = (13.0, -1.85, 0.0)
    moto_root.keyframe_insert(data_path="location", frame=TOTAL_FRAMES)
    _set_linear_interp(moto_root)

    # Langit gradasi
    world = bpy.data.worlds.new("Grading_World")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 1.25
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (1.0, 0.56, 0.26, 1.0)
    ramp.color_ramp.elements[1].color = (0.16, 0.24, 0.58, 1.0)
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Cahaya matahari & lampu hangat warung
    sun_d = bpy.data.lights.new("Sun_Key", type="SUN")
    sun_d.energy = 4.4
    sun_d.color = (1.0, 0.72, 0.40)
    sun_d.angle = math.radians(3.4)
    sun_o = bpy.data.objects.new("Sun_Key", sun_d)
    sun_o.rotation_euler = Euler((math.radians(58.0), math.radians(10.0), math.radians(36.0)), "XYZ")
    col.objects.link(sun_o)

    w_ld = bpy.data.lights.new("Warung_Light", type="POINT")
    w_ld.energy = 260.0
    w_ld.color = (1.0, 0.70, 0.28)
    w_ld.shadow_soft_size = 0.25
    w_lo = bpy.data.objects.new("Warung_Light", w_ld)
    w_lo.location = (0.50, 1.25, 1.48)
    col.objects.link(w_lo)

    # Kamera vertikal push-in pelan kontinu
    cam_d = bpy.data.cameras.new("Main_Camera")
    cam_d.lens = 30.0
    cam_o = bpy.data.objects.new("Main_Camera", cam_d)
    cam_o.location = Vector((-1.9, -9.2, 2.25))
    cam_o.rotation_euler = (Vector((0.2, 2.2, 1.85)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
    col.objects.link(cam_o)
    scene.camera = cam_o

    cam_o.keyframe_insert(data_path="location", frame=1)
    cam_o.location = Vector((-1.5, -7.8, 2.05))
    cam_o.keyframe_insert(data_path="location", frame=TOTAL_FRAMES)
    _set_linear_interp(cam_o)


def parse_args():
    grading = "hangat_sore"
    tanpa_blur = False
    frame = 48
    cycles_test = False
    output_path = None
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    i = 0
    while i < len(args):
        if args[i] == "--grading" and i + 1 < len(args):
            grading = args[i + 1].lower()
            i += 2
        elif args[i] == "--tanpa-blur":
            tanpa_blur = True
            i += 1
        elif args[i] == "--frame" and i + 1 < len(args):
            frame = max(1, min(TOTAL_FRAMES, int(args[i + 1])))
            i += 2
        elif args[i] == "--cycles-test":
            cycles_test = True
            i += 1
        elif args[i] == "--output" and i + 1 < len(args):
            output_path = args[i + 1]
            i += 2
        else:
            i += 1
    if output_path is None:
        blur_tag = "noblur" if tanpa_blur else "blur"
        eng = "cycles_test" if cycles_test else "eevee"
        output_path = os.path.abspath(f"grading_{grading}_{blur_tag}_f{frame:03d}_{eng}.png")
    return grading, tanpa_blur, frame, cycles_test, output_path


def configure_render(cycles_test, output_path):
    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = output_path
    scene.render.resolution_percentage = 100
    if cycles_test:
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = 40
        scene.cycles.use_denoising = False
        scene.render.resolution_x = 540
        scene.render.resolution_y = 960
    else:
        try:
            scene.render.engine = "BLENDER_EEVEE_NEXT"
        except Exception:
            scene.render.engine = "BLENDER_EEVEE"
        scene.render.resolution_x = 1080
        scene.render.resolution_y = 1920
        if hasattr(scene.eevee, "taa_render_samples"):
            scene.eevee.taa_render_samples = 48


def main():
    grading, tanpa_blur, frame, cycles_test, output_path = parse_args()
    build_test_scene()
    atur_motion_blur(aktif=not tanpa_blur, shutter=0.52)
    atur_grading(grading)
    configure_render(cycles_test, output_path)
    bpy.context.scene.frame_set(frame)
    print(f"[INFO] Render grading={grading} | blur={not tanpa_blur} | frame={frame} | engine={bpy.context.scene.render.engine}")
    bpy.ops.render.render(write_still=True)
    print("[SELESAI] Render tersimpan:", output_path)


if __name__ == "__main__":
    main()