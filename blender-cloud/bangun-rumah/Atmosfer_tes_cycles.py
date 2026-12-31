#!/usr/bin/env python3
"""
Modul Atmospheric Scattering + Kabut Jarak — Blender 4.2.9 LTS
Headless: blender -b --python atmosfer_kabut_jarak.py -- --mode sore

Dapat diimpor oleh scene Blender lain:
    from atmosfer_kabut_jarak import buat_atmosfer

CLI flag:
    --mode {pagi,siang,sore,malam}   Mode atmosfer (default: sore)
    --mist FLOAT                    Override kepadatan kabut (0.0 .. 1.0)
    --cycles-test                   Render uji cepat Cycles CPU 540x960
    --output PATH                   Override path file PNG keluaran
"""

import math
import os
import random
import sys

import bmesh
import bpy
from mathutils import Euler, Vector, Matrix

# ==============================================================================
# KONFIGURASI GLOBAL & PRESET 4 MODE ATMOSFER
# ==============================================================================

SEED = 42029
RNG = random.Random(SEED)

ATMOSFER_PRESETS = {
    "pagi": {
        "sky_horizon": (0.98, 0.72, 0.56, 1.0),
        "sky_mid": (0.50, 0.72, 0.96, 1.0),
        "sky_zenith": (0.14, 0.36, 0.78, 1.0),
        "world_strength": 1.15,
        "sun_color": (1.0, 0.84, 0.68),
        "sun_energy": 3.4,
        "sun_angle_deg": 4.2,
        "sun_rot_deg": (72.0, 8.0, -34.0),
        "mist_color": (0.88, 0.78, 0.74, 1.0),
        "mist_density": 0.56,
        "mist_start": 20.0,
        "mist_depth": 115.0,
        "warung_light_energy": 110.0,
        "show_sun_disc": False,
        "show_god_rays": False,
        "exposure": -0.05,
    },
    "siang": {
        "sky_horizon": (0.60, 0.84, 1.0, 1.0),
        "sky_mid": (0.20, 0.54, 0.98, 1.0),
        "sky_zenith": (0.05, 0.24, 0.78, 1.0),
        "world_strength": 1.35,
        "sun_color": (1.0, 0.95, 0.84),
        "sun_energy": 4.8,
        "sun_angle_deg": 2.4,
        "sun_rot_deg": (34.0, 12.0, 32.0),
        "mist_color": (0.66, 0.84, 0.99, 1.0),
        "mist_density": 0.38,
        "mist_start": 28.0,
        "mist_depth": 135.0,
        "warung_light_energy": 40.0,
        "show_sun_disc": False,
        "show_god_rays": False,
        "exposure": -0.20,
    },
    "sore": {
        "sky_horizon": (1.0, 0.44, 0.14, 1.0),
        "sky_mid": (0.86, 0.38, 0.36, 1.0),
        "sky_zenith": (0.14, 0.18, 0.46, 1.0),
        "world_strength": 1.25,
        "sun_color": (1.0, 0.58, 0.24),
        "sun_energy": 4.1,
        "sun_angle_deg": 4.8,
        "sun_rot_deg": (80.0, 4.0, 20.0),
        "mist_color": (0.98, 0.56, 0.28, 1.0),
        "mist_density": 0.58,
        "mist_start": 22.0,
        "mist_depth": 115.0,
        "warung_light_energy": 220.0,
        "show_sun_disc": True,
        "show_god_rays": True,
        "exposure": -0.10,
    },
    "malam": {
        "sky_horizon": (0.09, 0.14, 0.28, 1.0),
        "sky_mid": (0.03, 0.06, 0.16, 1.0),
        "sky_zenith": (0.008, 0.015, 0.055, 1.0),
        "world_strength": 0.55,
        "sun_color": (0.52, 0.68, 1.0),
        "sun_energy": 0.72,
        "sun_angle_deg": 3.5,
        "sun_rot_deg": (52.0, -10.0, -28.0),
        "mist_color": (0.07, 0.11, 0.22, 1.0),
        "mist_density": 0.52,
        "mist_start": 18.0,
        "mist_depth": 105.0,
        "warung_light_energy": 460.0,
        "show_sun_disc": False,
        "show_god_rays": False,
        "exposure": 0.15,
    },
}


# ==============================================================================
# UTILITAS
# ==============================================================================

def _set_bsdf(bsdf, name, value):
    if name in bsdf.inputs:
        bsdf.inputs[name].default_value = value


def _hash2(ix, iy):
    n = ix * 374761393 + iy * 668265263 + SEED * 1442695041
    n = (n ^ (n >> 13)) * 1274126177
    n = n ^ (n >> 16)
    return (n & 0x7FFFFFFF) / 2147483647.0


def _smooth(t):
    return t * t * (3.0 - 2.0 * t)


def value_noise(x, y):
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = _smooth(x - ix), _smooth(y - iy)
    a = _hash2(ix, iy)
    b = _hash2(ix + 1, iy)
    c = _hash2(ix, iy + 1)
    d = _hash2(ix + 1, iy + 1)
    return a + (b - a) * fx + (c - a) * fy + (a - b - c + d) * fx * fy


def ridged_fbm(x, y, octaves=4):
    val = 0.0
    amp = 0.55
    freq = 1.0
    norm = 0.0
    for _ in range(octaves):
        r = 1.0 - abs(value_noise(x * freq, y * freq) * 2.0 - 1.0)
        val += amp * (r * r)
        norm += amp
        freq *= 2.1
        amp *= 0.48
    return val / max(norm, 1e-6)


# ==============================================================================
# FUNGSI UTAMA MODUL ATMOSFER: buat_atmosfer(mode)
# ==============================================================================

def _build_sun_disc_and_halo(col):
    """Piringan matahari lembut + halo glow di langit sore (aligned dengan arah kamera)."""
    objs = []
    # Piringan inti matahari
    mat_core = bpy.data.materials.new("Sun_Disc_Core")
    mat_core.use_nodes = True
    nt = mat_core.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (1.0, 0.86, 0.54, 1.0)
    em.inputs["Strength"].default_value = 26.0
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])

    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=3, radius=3.8)
    m = bpy.data.meshes.new("Sun_Disc")
    bm.to_mesh(m)
    bm.free()
    disc = bpy.data.objects.new("Sun_Disc", m)
    disc.location = (18.0, 118.0, 29.0)
    disc.data.materials.append(mat_core)
    col.objects.link(disc)
    objs.append(disc)

    # Halo lembut transparan dengan gradient radial
    mat_halo = bpy.data.materials.new("Sun_Disc_Halo")
    mat_halo.use_nodes = True
    nt_h = mat_halo.node_tree
    nt_h.nodes.clear()
    out_h = nt_h.nodes.new("ShaderNodeOutputMaterial")
    mix_h = nt_h.nodes.new("ShaderNodeMixShader")
    transp = nt_h.nodes.new("ShaderNodeBsdfTransparent")
    em_h = nt_h.nodes.new("ShaderNodeEmission")
    em_h.inputs["Color"].default_value = (1.0, 0.56, 0.20, 1.0)
    em_h.inputs["Strength"].default_value = 6.5

    lw = nt_h.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.62
    ramp = nt_h.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.72, 0.72, 0.72, 1.0)
    ramp.color_ramp.elements[1].position = 0.82
    ramp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    nt_h.links.new(lw.outputs["Facing"], ramp.inputs["Fac"])
    nt_h.links.new(ramp.outputs["Color"], mix_h.inputs["Fac"])
    nt_h.links.new(transp.outputs["BSDF"], mix_h.inputs[1])
    nt_h.links.new(em_h.outputs["Emission"], mix_h.inputs[2])
    nt_h.links.new(mix_h.outputs["Shader"], out_h.inputs["Surface"])

    bm_h = bmesh.new()
    bmesh.ops.create_icosphere(bm_h, subdivisions=3, radius=13.5)
    mh = bpy.data.meshes.new("Sun_Halo")
    bm_h.to_mesh(mh)
    bm_h.free()
    halo = bpy.data.objects.new("Sun_Halo", mh)
    halo.location = (18.0, 120.0, 29.0)
    halo.data.materials.append(mat_halo)
    col.objects.link(halo)
    objs.append(halo)
    return objs


def _build_faux_god_rays(col):
    """Sinar miring sore (god ray semu) ringan dari bidang transparan gradasi."""
    mat = bpy.data.materials.new("GodRay_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (1.0, 0.68, 0.30, 1.0)
    em.inputs["Strength"].default_value = 1.65

    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])

    # Pudar halus ke kanan-kiri & bawah-atas
    ramp_y = nt.nodes.new("ShaderNodeValToRGB")
    ramp_y.color_ramp.elements[0].position = 0.0
    ramp_y.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    e_m = ramp_y.color_ramp.elements.new(0.45)
    e_m.color = (0.14, 0.14, 0.14, 1.0)
    ramp_y.color_ramp.elements[-1].position = 1.0
    ramp_y.color_ramp.elements[-1].color = (0.0, 0.0, 0.0, 1.0)
    nt.links.new(sep.outputs["X"], ramp_y.inputs["Fac"])

    nt.links.new(ramp_y.outputs["Color"], mix.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])

    rays = []
    configs = [
        (4.0, 56.0, 19.0, 6.5, 44.0, -32.0),
        (13.0, 64.0, 22.0, 8.2, 48.0, -34.0),
        (-5.5, 50.0, 16.5, 5.2, 38.0, -30.0),
    ]
    for idx, (x, y, z, w, h, rot_y) in enumerate(configs):
        bm = bmesh.new()
        v0 = bm.verts.new((-w * 0.5, 0.0, -h * 0.5))
        v1 = bm.verts.new((w * 0.5, 0.0, -h * 0.5))
        v2 = bm.verts.new((w * 0.5, 0.0, h * 0.5))
        v3 = bm.verts.new((-w * 0.5, 0.0, h * 0.5))
        bm.faces.new((v0, v1, v2, v3))
        m = bpy.data.meshes.new(f"GodRay_{idx}")
        bm.to_mesh(m)
        bm.free()
        o = bpy.data.objects.new(f"GodRay_{idx}", m)
        o.location = (x, y, z)
        o.rotation_euler = Euler((0.0, math.radians(rot_y), math.radians(10.0)), "XYZ")
        o.data.materials.append(mat)
        col.objects.link(o)
        rays.append(o)
    return rays


def buat_atmosfer(mode="sore", mist_density=None):
    """
    Mengatur langit gradasi, matahari/bulan, kabut jarak (mist pass),
    piringan matahari + god ray semu (khusus sore), serta lampu warung.
    mode: 'pagi' | 'siang' | 'sore' | 'malam'
    """
    mode = str(mode).lower().strip()
    if mode not in ATMOSFER_PRESETS:
        raise ValueError(f"Mode '{mode}' tidak dikenal. Pilih: pagi, siang, sore, malam.")

    cfg = ATMOSFER_PRESETS[mode]
    density = cfg["mist_density"] if mist_density is None else max(0.0, min(1.0, float(mist_density)))
    scene = bpy.context.scene

    # Koleksi atmosfer terpisah agar mudah diperbarui
    col_atm = bpy.data.collections.get("Atmosfer")
    if col_atm is None:
        col_atm = bpy.data.collections.new("Atmosfer")
        scene.collection.children.link(col_atm)
    for obj in list(col_atm.objects):
        bpy.data.objects.remove(obj, do_unlink=True)

    # 1. Shader World gradasi horizon terang -> zenit dalam
    world = scene.world or bpy.data.worlds.new("Atmosfer_World")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    out.location = (600, 0)
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.location = (340, 0)
    bg.inputs["Strength"].default_value = cfg["world_strength"]

    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-560, 0)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-360, 0)
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-80, 40)
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = cfg["sky_horizon"]
    e_mid = ramp.color_ramp.elements.new(0.24)
    e_mid.color = cfg["sky_mid"]
    ramp.color_ramp.elements[-1].position = 0.72
    ramp.color_ramp.elements[-1].color = cfg["sky_zenith"]
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # 2. Matahari / Bulan (SUN key light)
    sun_d = bpy.data.lights.new("Atmosfer_Sun", type="SUN")
    sun_d.energy = cfg["sun_energy"]
    sun_d.color = cfg["sun_color"]
    sun_d.angle = math.radians(cfg["sun_angle_deg"])
    sun_o = bpy.data.objects.new("Atmosfer_Sun", sun_d)
    sun_o.rotation_euler = Euler(tuple(math.radians(a) for a in cfg["sun_rot_deg"]), "XYZ")
    col_atm.objects.link(sun_o)

    # 3. Piringan matahari + halo & sinar miring sore (god rays ringan)
    if cfg["show_sun_disc"]:
        _build_sun_disc_and_halo(col_atm)
    if cfg["show_god_rays"]:
        _build_faux_god_rays(col_atm)

    # 4. Kabut jarak (Mist Pass -> Compositor Mix ke warna kabut)
    scene.view_layers[0].use_pass_mist = True
    world.mist_settings.start = cfg["mist_start"]
    world.mist_settings.depth = cfg["mist_depth"]
    world.mist_settings.falloff = "QUADRATIC"

    scene.use_nodes = True
    cnt = scene.node_tree
    cnt.nodes.clear()
    rl = cnt.nodes.new("CompositorNodeRLayers")
    rl.location = (-360, 0)
    comp = cnt.nodes.new("CompositorNodeComposite")
    comp.location = (420, 0)

    math_d = cnt.nodes.new("CompositorNodeMath")
    math_d.operation = "MULTIPLY"
    math_d.location = (-100, -160)
    math_d.inputs[1].default_value = density
    nt_c = cnt.links
    nt_c.new(rl.outputs["Mist"], math_d.inputs[0])

    mix = cnt.nodes.new("CompositorNodeMixRGB")
    mix.blend_type = "MIX"
    mix.location = (160, 0)
    mix.inputs[2].default_value = cfg["mist_color"]
    nt_c.new(math_d.outputs["Value"], mix.inputs["Fac"])
    nt_c.new(rl.outputs["Image"], mix.inputs[1])
    nt_c.new(mix.outputs["Image"], comp.inputs["Image"])

    # 5. Sesuaikan kekuatan lampu warung bila sudah ada di scene
    warung_l = bpy.data.objects.get("Warung_PointLight")
    if warung_l and warung_l.type == "LIGHT":
        warung_l.data.energy = cfg["warung_light_energy"]

    scene.view_settings.exposure = cfg["exposure"]
    return mode


# ==============================================================================
# LANSKAP SEDERHANA BUKTI KEDALAMAN UDARA (GUNUNG BERLAPIS, SUNGAI, WARUNG)
# ==============================================================================

def _simple_mat(name, col, rough=0.75, em=None, em_s=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    _set_bsdf(b, "Base Color", (*col, 1.0))
    _set_bsdf(b, "Roughness", rough)
    if em is not None and em_s > 0.0:
        _set_bsdf(b, "Emission Color", (*em, 1.0))
        _set_bsdf(b, "Emission Strength", em_s)
    return m


def _river_x(y):
    return 2.4 * math.sin(y * 0.06) + 0.8 * math.cos(y * 0.03)


def _terrain_z(x, y):
    rcx = _river_x(y)
    dist = abs(x - rcx)
    wall = max(0.0, (dist - 1.8) / 14.0)
    ridge = ridged_fbm(x * 0.032 + 7.2, y * 0.028 - 3.5, octaves=4)
    far = max(0.0, min(1.0, (y - 16.0) / 62.0))
    z = 0.28 + (wall ** 1.6) * (7.5 + 16.0 * ridge) + (far ** 1.75) * (10.0 + 30.0 * ridge)
    if dist < 2.6:
        s = _smooth(dist / 2.6)
        z = -0.65 * (1.0 - s) + z * s
    dw = math.hypot(x + 3.2, y - 6.0)
    if dw < 3.4:
        s = _smooth(max(0.0, min(1.0, (dw - 1.6) / 1.8)))
        z = 0.58 * (1.0 - s) + z * s
    return z


def build_landscape():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    col = bpy.data.collections.new("Lanskap")
    bpy.context.scene.collection.children.link(col)

    mat_mtn = _simple_mat("Mtn_Base", (0.09, 0.34, 0.08), rough=0.86)
    mat_far = _simple_mat("Mtn_Far", (0.14, 0.28, 0.16), rough=0.90)
    mat_river = _simple_mat("River_Water", (0.04, 0.54, 0.68), rough=0.06)
    mat_wood_d = _simple_mat("Wood_Dark", (0.18, 0.09, 0.03), rough=0.50)
    mat_wall = _simple_mat("Warung_Wall", (0.90, 0.78, 0.56), rough=0.72)
    mat_roof = _simple_mat("Warung_Roof", (0.70, 0.16, 0.05), rough=0.55)
    mat_bulb = _simple_mat("Warm_Bulb", (1.0, 0.80, 0.34), rough=0.15, em=(1.0, 0.72, 0.28), em_s=16.0)
    mat_pine = _simple_mat("Pine_Green", (0.04, 0.30, 0.06), rough=0.74)

    # Bidang lembah & gunung dekat-menengah
    nx, ny = 96, 110
    bm = bmesh.new()
    grid = []
    for j in range(ny + 1):
        y = -18.0 + 118.0 * j / ny
        row = []
        for i in range(nx + 1):
            x = -52.0 + 104.0 * i / nx
            row.append(bm.verts.new((x, y, _terrain_z(x, y))))
        grid.append(row)
    for j in range(ny):
        for i in range(nx):
            bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
    m = bpy.data.meshes.new("Mountains_Main")
    bm.to_mesh(m)
    bm.free()
    for p in m.polygons:
        p.use_smooth = True
    mo = bpy.data.objects.new("Mountains_Main", m)
    mo.data.materials.append(mat_mtn)
    col.objects.link(mo)

    # Punggungan gunung berlapis jauh agar efek mist bertingkat jelas
    for layer_idx, (ly, base_h, amp_h, seed_off) in enumerate([(86.0, 6.0, 26.0, 2.3), (108.0, 12.0, 34.0, 8.7)]):
        bm_r = bmesh.new()
        steps = 64
        top_v = []
        bot_v = []
        for i in range(steps + 1):
            t = i / steps
            rx = -68.0 + 136.0 * t
            rh = base_h + amp_h * ridged_fbm(rx * 0.04 + seed_off, ly * 0.02, octaves=4)
            top_v.append(bm_r.verts.new((rx, ly, rh)))
            bot_v.append(bm_r.verts.new((rx, ly, -4.0)))
        for i in range(steps):
            bm_r.faces.new((bot_v[i], bot_v[i + 1], top_v[i + 1], top_v[i]))
        mr = bpy.data.meshes.new(f"Ridge_Layer_{layer_idx}")
        bm_r.to_mesh(mr)
        bm_r.free()
        ro = bpy.data.objects.new(f"Ridge_Layer_{layer_idx}", mr)
        ro.data.materials.append(mat_far)
        col.objects.link(ro)

    # Sungai berkelok
    bm_w = bmesh.new()
    lv, rv = [], []
    for j in range(90):
        y = -18.0 + 112.0 * j / 89.0
        cx = _river_x(y)
        lv.append(bm_w.verts.new((cx - 2.3, y, 0.0)))
        rv.append(bm_w.verts.new((cx + 2.3, y, 0.0)))
    for j in range(89):
        bm_w.faces.new((lv[j], rv[j], rv[j + 1], lv[j + 1]))
    mw = bpy.data.meshes.new("River")
    bm_w.to_mesh(mw)
    bm_w.free()
    wo = bpy.data.objects.new("River", mw)
    wo.data.materials.append(mat_river)
    col.objects.link(wo)

    # Warung kecil sebagai jangkar foreground
    wx, wy = -3.2, 6.0
    wz = _terrain_z(wx, wy)
    for name, loc, scl, mat in [
        ("Warung_Body", (wx, wy, wz + 0.92), (2.2, 1.8, 1.65), mat_wall),
        ("Warung_Door", (wx - 0.45, wy - 0.92, wz + 0.72), (0.60, 0.08, 1.25), mat_wood_d),
        ("Warung_Win", (wx + 0.45, wy - 0.92, wz + 1.05), (0.85, 0.08, 0.65), mat_bulb),
    ]:
        bm_b = bmesh.new()
        bmesh.ops.create_cube(bm_b, size=1.0)
        bmesh.ops.scale(bm_b, vec=scl, verts=bm_b.verts)
        mb = bpy.data.meshes.new(name)
        bm_b.to_mesh(mb)
        bm_b.free()
        ob = bpy.data.objects.new(name, mb)
        ob.location = loc
        ob.data.materials.append(mat)
        col.objects.link(ob)

    # Atap miring warung
    bm_rf = bmesh.new()
    v0 = bm_rf.verts.new((wx - 1.4, wy - 1.2, wz + 1.72))
    v1 = bm_rf.verts.new((wx + 1.4, wy - 1.2, wz + 1.72))
    v2 = bm_rf.verts.new((wx - 1.4, wy + 1.2, wz + 1.72))
    v3 = bm_rf.verts.new((wx + 1.4, wy + 1.2, wz + 1.72))
    v4 = bm_rf.verts.new((wx - 1.4, wy, wz + 2.62))
    v5 = bm_rf.verts.new((wx + 1.4, wy, wz + 2.62))
    bm_rf.faces.new((v0, v1, v5, v4))
    bm_rf.faces.new((v2, v4, v5, v3))
    bm_rf.faces.new((v0, v4, v2))
    bm_rf.faces.new((v1, v3, v5))
    bmesh.ops.recalc_face_normals(bm_rf, faces=bm_rf.faces)
    mrf = bpy.data.meshes.new("Warung_Roof")
    bm_rf.to_mesh(mrf)
    bm_rf.free()
    orf = bpy.data.objects.new("Warung_Roof", mrf)
    orf.data.materials.append(mat_roof)
    col.objects.link(orf)

    # Lampu hangat warung (energinya otomatis diatur buat_atmosfer)
    ld = bpy.data.lights.new("Warung_PointLight", type="POINT")
    ld.color = (1.0, 0.70, 0.30)
    ld.energy = 220.0
    ld.shadow_soft_size = 0.25
    lo = bpy.data.objects.new("Warung_PointLight", ld)
    lo.location = (wx + 0.35, wy - 1.30, wz + 1.15)
    col.objects.link(lo)

    # Pohon pinus sederhana tersebar di lembah
    bm_p = bmesh.new()
    bmesh.ops.create_cone(bm_p, cap_ends=True, segments=7, radius1=0.14, radius2=0.09, depth=1.0,
                          matrix=Matrix.Translation((0, 0, 0.5)))
    for r1, h, cz in [(0.92, 1.5, 1.4), (0.72, 1.3, 2.2), (0.48, 1.1, 2.9)]:
        bmesh.ops.create_cone(bm_p, cap_ends=True, segments=8, radius1=r1, radius2=0.06, depth=h,
                              matrix=Matrix.Translation((0, 0, cz)))
    mp = bpy.data.meshes.new("Pine_Shared")
    bm_p.to_mesh(mp)
    bm_p.free()
    mp.materials.append(mat_pine)

    for i in range(110):
        px = RNG.uniform(-34.0, 34.0)
        py = RNG.uniform(2.0, 56.0)
        if abs(px - _river_x(py)) < 3.4 or math.hypot(px - wx, py - wy) < 4.0:
            continue
        pz = _terrain_z(px, py)
        if pz > 12.5:
            continue
        po = bpy.data.objects.new(f"Pine_{i}", mp)
        po.location = (px, py, pz - 0.1)
        s = RNG.uniform(0.75, 1.45)
        po.scale = (s, s, s * RNG.uniform(0.9, 1.15))
        po.rotation_euler = Euler((0.0, 0.0, RNG.uniform(0.0, math.tau)), "XYZ")
        col.objects.link(po)

    # Kamera tetap untuk perbandingan 4 mode
    cam_d = bpy.data.cameras.new("Main_Camera")
    cam_d.lens = 30.0
    cam_d.clip_end = 260.0
    cam_o = bpy.data.objects.new("Main_Camera", cam_d)
    cam_o.location = Vector((-1.4, -4.8, 2.8))
    cam_o.rotation_euler = (Vector((0.2, 34.0, 8.2)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
    col.objects.link(cam_o)
    bpy.context.scene.camera = cam_o


def parse_args():
    mode = "sore"
    mist = None
    cycles_test = False
    output_path = None
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    i = 0
    while i < len(args):
        if args[i] == "--mode" and i + 1 < len(args):
            mode = args[i + 1].lower()
            i += 2
        elif args[i] == "--mist" and i + 1 < len(args):
            mist = float(args[i + 1])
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
        eng = "cycles_test" if cycles_test else "eevee"
        output_path = os.path.abspath(f"atmosfer_{mode}_{eng}.png")
    return mode, mist, cycles_test, output_path


def configure_render(cycles_test, output_path):
    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = output_path
    scene.render.resolution_percentage = 100
    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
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
            scene.eevee.taa_render_samples = 64


def main():
    mode, mist, cycles_test, output_path = parse_args()
    build_landscape()
    buat_atmosfer(mode, mist_density=mist)
    configure_render(cycles_test, output_path)
    print(f"[INFO] Render atmosfer mode={mode} | engine={bpy.context.scene.render.engine} | output={output_path}")
    bpy.ops.render.render(write_still=True)
    print("[SELESAI] Render tersimpan:", output_path)


if __name__ == "__main__":
    main()