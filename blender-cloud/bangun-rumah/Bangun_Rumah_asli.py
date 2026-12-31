#!/usr/bin/env python3
"""
Geometri Prosedural Bangun Rumah — Warung Kopi 2 Lantai
Target: Blender 4.2.9 LTS (headless: blender -b --python bangun_rumah_warung_kopi.py)

Fitur utama:
- 100% prosedural (tanpa GUI, tanpa aset eksternal, tanpa add-on).
- Koleksi bertahap: 01_Lahan, 02_Fondasi, 03_LantaiBawah, 04_LantaiAtas,
  05_Atap, 06_Detail, 07_Interior.
- Fungsi atur_tahap(n) untuk menampilkan tahap 1..n (default semua tampil).
- CLI flag:
    --tahap N        Render still tahap 1..N saja (1..7).
    --cycles-test    Render cepat Cycles 540x960 untuk uji pencahayaan/material.
    --output PATH    Override path file PNG keluaran.
- Seed acak deterministik (SEED = 42029).
"""

import math
import os
import random
import sys

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

# ==============================================================================
# KONFIGURASI GLOBAL & SEED DETERMINISTIK
# ==============================================================================

SEED = 42029
RNG = random.Random(SEED)

# Dimensi bangunan (meter, sumbu Z ke atas, fasad depan menghadap -Y)
LOT_W = 4.80           # Lebar bangunan (X: -2.40 .. +2.40)
LOT_D = 6.20           # Kedalaman bangunan (Y: 0.00 .. +6.20)
HALF_W = LOT_W * 0.5
WALL_T = 0.20          # Ketebalan dinding nyata

ROAD_Y_MIN = -14.0
ROAD_Y_MAX = -2.60
SIDEWALK_Y_MAX = -0.70
SIDEWALK_Z = 0.14

SLAB_Z_TOP = 0.42      # Permukaan pelat lantai dasar
GF_H = 3.10            # Tinggi lantai bawah
GF_TOP = SLAB_Z_TOP + GF_H        # 3.52
MID_SLAB_T = 0.22
UF_FLOOR = GF_TOP + MID_SLAB_T    # 3.74
UF_H = 2.96            # Tinggi lantai atas
UF_TOP = UF_FLOOR + UF_H          # 6.70

ROOF_OVERHANG_X = 0.48
ROOF_OVERHANG_Y = 0.62
ROOF_PITCH_H = 1.95    # Tinggi bubungan dari dinding atas

STAGE_NAMES = [
    "01_Lahan",
    "02_Fondasi",
    "03_LantaiBawah",
    "04_LantaiAtas",
    "05_Atap",
    "06_Detail",
    "07_Interior",
]

COLLECTIONS = {}
MATERIALS = {}


# ==============================================================================
# UTILITAS CLI, KOLEKSI & TAHAPAN
# ==============================================================================

def parse_args():
    """Membaca argumen CLI setelah pemisah '--' saat dijalankan lewat Blender."""
    tahap = None
    cycles_test = False
    output_path = None

    if "--" in sys.argv:
        args = sys.argv[sys.argv.index("--") + 1:]
    else:
        args = []

    i = 0
    while i < len(args):
        a = args[i]
        if a == "--tahap" and i + 1 < len(args):
            tahap = int(args[i + 1])
            tahap = max(1, min(len(STAGE_NAMES), tahap))
            i += 2
        elif a == "--cycles-test":
            cycles_test = True
            i += 1
        elif a == "--output" and i + 1 < len(args):
            output_path = args[i + 1]
            i += 2
        else:
            i += 1

    if output_path is None:
        tag = f"tahap{tahap}" if tahap is not None else "full"
        engine_tag = "cycles_test" if cycles_test else "eevee"
        output_path = os.path.abspath(f"render_warung_kopi_{tag}_{engine_tag}.png")

    return tahap, cycles_test, output_path


def clear_scene():
    """Menghapus semua objek, mesh, curve, material, light, dan camera default."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    COLLECTIONS.clear()
    MATERIALS.clear()


def init_collections():
    """Membuat struktur koleksi per tahap plus koleksi 00_Scene."""
    scene_col = bpy.context.scene.collection
    col_scene = bpy.data.collections.new("00_Scene")
    scene_col.children.link(col_scene)
    COLLECTIONS["00_Scene"] = col_scene

    for name in STAGE_NAMES:
        col = bpy.data.collections.new(name)
        scene_col.children.link(col)
        COLLECTIONS[name] = col


def link_obj(obj, stage_name):
    """Memasukkan objek ke koleksi tahap yang sesuai."""
    col = COLLECTIONS[stage_name]
    col.objects.link(obj)
    return obj


def atur_tahap(n):
    """
    Menampilkan tahap 1..n dan menyembunyikan tahap sisanya (baik viewport maupun render).
    Koleksi 00_Scene (kamera & cahaya) selalu aktif.
    """
    n = max(0, min(len(STAGE_NAMES), int(n)))
    for idx, name in enumerate(STAGE_NAMES, start=1):
        col = COLLECTIONS.get(name)
        if col is None:
            continue
        hidden = idx > n
        col.hide_viewport = hidden
        col.hide_render = hidden
        for obj in col.objects:
            obj.hide_viewport = hidden
            obj.hide_render = hidden


# ==============================================================================
# UTILITAS MATERIAL PROSEDURAL (BLENDER 4.2.9 LTS)
# ==============================================================================

def _set_bsdf(bsdf, name, value):
    """Set input socket Principled BSDF secara aman untuk Blender 4.2."""
    if name in bsdf.inputs:
        bsdf.inputs[name].default_value = value


def make_material(name, builder_fn):
    """Membuat dan menyimpan material prosedural ke cache MATERIALS."""
    if name in MATERIALS:
        return MATERIALS[name]
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (250, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    builder_fn(mat, nt, bsdf)
    MATERIALS[name] = mat
    return mat


def _add_coord_mapping(nt, scale=(1.0, 1.0, 1.0), coord_type="Object"):
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-850, 0)
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.location = (-650, 0)
    mp.inputs["Scale"].default_value = scale
    nt.links.new(tc.outputs[coord_type], mp.inputs["Vector"])
    return mp


def _add_bump(nt, bsdf, height_socket, strength=0.15, distance=0.02):
    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (30, -240)
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = distance
    nt.links.new(height_socket, bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return bump


def build_materials():
    """Membangun seluruh material prosedural warna jenuh bersih."""

    def plaster(col_a, col_b, scale=6.0, rough=0.72, bump_s=0.12):
        def _b(mat, nt, bsdf):
            mp = _add_coord_mapping(nt, (scale, scale, scale))
            noise = nt.nodes.new("ShaderNodeTexNoise")
            noise.location = (-400, 80)
            noise.inputs["Scale"].default_value = 3.5
            noise.inputs["Detail"].default_value = 8.0
            noise.inputs["Roughness"].default_value = 0.62
            nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])

            ramp = nt.nodes.new("ShaderNodeValToRGB")
            ramp.location = (-130, 120)
            ramp.color_ramp.elements[0].position = 0.30
            ramp.color_ramp.elements[0].color = (*col_a, 1.0)
            ramp.color_ramp.elements[1].position = 0.72
            ramp.color_ramp.elements[1].color = (*col_b, 1.0)
            nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
            nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])

            _set_bsdf(bsdf, "Roughness", rough)
            _set_bsdf(bsdf, "Specular IOR Level", 0.35)
            _add_bump(nt, bsdf, noise.outputs["Fac"], strength=bump_s, distance=0.015)
        return _b

    def brick_mat():
        def _b(mat, nt, bsdf):
            mp = _add_coord_mapping(nt, (1.6, 1.6, 1.6))
            brick = nt.nodes.new("ShaderNodeTexBrick")
            brick.location = (-380, 120)
            brick.offset = 0.5
            brick.inputs["Color1"].default_value = (0.58, 0.14, 0.06, 1.0)
            brick.inputs["Color2"].default_value = (0.39, 0.09, 0.04, 1.0)
            brick.inputs["Mortar"].default_value = (0.66, 0.62, 0.56, 1.0)
            brick.inputs["Scale"].default_value = 4.6
            brick.inputs["Mortar Size"].default_value = 0.025
            brick.inputs["Mortar Smooth"].default_value = 0.15
            brick.inputs["Brick Width"].default_value = 0.52
            brick.inputs["Row Height"].default_value = 0.22
            nt.links.new(mp.outputs["Vector"], brick.inputs["Vector"])

            noise = nt.nodes.new("ShaderNodeTexNoise")
            noise.location = (-380, -180)
            noise.inputs["Scale"].default_value = 18.0
            noise.inputs["Detail"].default_value = 6.0
            nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])

            mix_bump = nt.nodes.new("ShaderNodeMath")
            mix_bump.operation = "MULTIPLY_ADD"
            mix_bump.location = (-130, -180)
            mix_bump.inputs[1].default_value = 0.25
            nt.links.new(noise.outputs["Fac"], mix_bump.inputs[0])
            nt.links.new(brick.outputs["Fac"], mix_bump.inputs[2])

            nt.links.new(brick.outputs["Color"], bsdf.inputs["Base Color"])
            _set_bsdf(bsdf, "Roughness", 0.80)
            _add_bump(nt, bsdf, mix_bump.outputs["Value"], strength=0.35, distance=0.02)
        return _b

    def wood_mat(col_a, col_b, scale=4.0, rough=0.45):
        def _b(mat, nt, bsdf):
            mp = _add_coord_mapping(nt, (scale, scale * 0.22, scale))
            wave = nt.nodes.new("ShaderNodeTexWave")
            wave.location = (-400, 100)
            wave.wave_type = "BANDS"
            wave.bands_direction = "X"
            wave.inputs["Scale"].default_value = 5.5
            wave.inputs["Distortion"].default_value = 4.2
            wave.inputs["Detail"].default_value = 5.0
            nt.links.new(mp.outputs["Vector"], wave.inputs["Vector"])

            ramp = nt.nodes.new("ShaderNodeValToRGB")
            ramp.location = (-130, 120)
            ramp.color_ramp.elements[0].position = 0.22
            ramp.color_ramp.elements[0].color = (*col_a, 1.0)
            ramp.color_ramp.elements[1].position = 0.78
            ramp.color_ramp.elements[1].color = (*col_b, 1.0)
            nt.links.new(wave.outputs["Fac"], ramp.inputs["Fac"])
            nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])

            _set_bsdf(bsdf, "Roughness", rough)
            _set_bsdf(bsdf, "Coat Weight", 0.15)
            _set_bsdf(bsdf, "Coat Roughness", 0.35)
            _add_bump(nt, bsdf, wave.outputs["Fac"], strength=0.14, distance=0.008)
        return _b

    def glass_mat(tint=(0.86, 0.96, 1.0), rough=0.04, alpha=0.22, trans=0.88):
        def _b(mat, nt, bsdf):
            _set_bsdf(bsdf, "Base Color", (*tint, 1.0))
            _set_bsdf(bsdf, "Roughness", rough)
            _set_bsdf(bsdf, "IOR", 1.50)
            _set_bsdf(bsdf, "Transmission Weight", trans)
            _set_bsdf(bsdf, "Alpha", alpha)
            _set_bsdf(bsdf, "Specular IOR Level", 0.85)
            mat.blend_method = "BLEND" if hasattr(mat, "blend_method") else "OPAQUE"
            if hasattr(mat, "use_backface_culling"):
                mat.use_backface_culling = False
        return _b

    def roof_tile_mat():
        def _b(mat, nt, bsdf):
            mp = _add_coord_mapping(nt, (3.2, 3.2, 3.2))
            wave = nt.nodes.new("ShaderNodeTexWave")
            wave.location = (-420, 140)
            wave.wave_type = "BANDS"
            wave.bands_direction = "Y"
            wave.wave_profile = "SIN"
            wave.inputs["Scale"].default_value = 9.0
            wave.inputs["Distortion"].default_value = 0.6
            nt.links.new(mp.outputs["Vector"], wave.inputs["Vector"])

            noise = nt.nodes.new("ShaderNodeTexNoise")
            noise.location = (-420, -140)
            noise.inputs["Scale"].default_value = 7.5
            noise.inputs["Detail"].default_value = 6.0
            nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])

            ramp = nt.nodes.new("ShaderNodeValToRGB")
            ramp.location = (-130, 140)
            ramp.color_ramp.elements[0].position = 0.25
            ramp.color_ramp.elements[0].color = (0.58, 0.13, 0.03, 1.0)
            ramp.color_ramp.elements[1].position = 0.78
            ramp.color_ramp.elements[1].color = (0.82, 0.24, 0.05, 1.0)
            nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
            nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])

            _set_bsdf(bsdf, "Roughness", 0.56)
            _set_bsdf(bsdf, "Specular IOR Level", 0.45)
            _add_bump(nt, bsdf, wave.outputs["Fac"], strength=0.35, distance=0.025)
        return _b

    def asphalt_mat():
        def _b(mat, nt, bsdf):
            mp = _add_coord_mapping(nt, (5.5, 5.5, 5.5))
            noise = nt.nodes.new("ShaderNodeTexNoise")
            noise.location = (-420, 80)
            noise.inputs["Scale"].default_value = 12.0
            noise.inputs["Detail"].default_value = 10.0
            noise.inputs["Roughness"].default_value = 0.75
            nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])

            ramp = nt.nodes.new("ShaderNodeValToRGB")
            ramp.location = (-140, 120)
            ramp.color_ramp.elements[0].position = 0.30
            ramp.color_ramp.elements[0].color = (0.045, 0.048, 0.055, 1.0)
            ramp.color_ramp.elements[1].position = 0.75
            ramp.color_ramp.elements[1].color = (0.095, 0.10, 0.112, 1.0)
            nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
            nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])

            _set_bsdf(bsdf, "Roughness", 0.88)
            _add_bump(nt, bsdf, noise.outputs["Fac"], strength=0.28, distance=0.015)
        return _b

    def simple_mat(color, rough=0.5, metallic=0.0, emission=None, emission_strength=0.0):
        def _b(mat, nt, bsdf):
            _set_bsdf(bsdf, "Base Color", (*color, 1.0))
            _set_bsdf(bsdf, "Roughness", rough)
            _set_bsdf(bsdf, "Metallic", metallic)
            if emission is not None and emission_strength > 0.0:
                _set_bsdf(bsdf, "Emission Color", (*emission, 1.0))
                _set_bsdf(bsdf, "Emission Strength", emission_strength)
        return _b

    # Daftar material
    make_material("Soil", plaster((0.18, 0.12, 0.06), (0.29, 0.19, 0.10), scale=3.5, rough=0.92, bump_s=0.35))
    make_material("Grass", plaster((0.06, 0.30, 0.05), (0.14, 0.46, 0.07), scale=8.0, rough=0.82, bump_s=0.30))
    make_material("Asphalt", asphalt_mat())
    make_material("RoadLine", simple_mat((0.95, 0.94, 0.90), rough=0.65))
    make_material("Concrete", plaster((0.46, 0.45, 0.43), (0.60, 0.59, 0.56), scale=4.2, rough=0.78, bump_s=0.18))
    make_material("Sidewalk", plaster((0.55, 0.52, 0.47), (0.68, 0.65, 0.60), scale=3.0, rough=0.74, bump_s=0.16))
    make_material("WallCream", plaster((0.88, 0.78, 0.60), (0.95, 0.86, 0.69), scale=2.5, rough=0.72, bump_s=0.10))
    make_material("WallWarm", plaster((0.80, 0.58, 0.30), (0.90, 0.68, 0.38), scale=2.5, rough=0.72, bump_s=0.11))
    make_material("WallTeal", plaster((0.06, 0.34, 0.38), (0.09, 0.44, 0.48), scale=3.0, rough=0.68, bump_s=0.10))
    make_material("BrickAccent", brick_mat())
    make_material("WoodDark", wood_mat((0.12, 0.055, 0.022), (0.24, 0.11, 0.045), scale=3.5, rough=0.42))
    make_material("WoodWarm", wood_mat((0.28, 0.13, 0.045), (0.48, 0.24, 0.085), scale=3.8, rough=0.46))
    make_material("WoodLight", wood_mat((0.48, 0.29, 0.12), (0.68, 0.43, 0.19), scale=4.0, rough=0.50))
    make_material("GlassStore", glass_mat((0.86, 0.96, 1.0), rough=0.03, alpha=0.18, trans=0.92))
    make_material("GlassUpper", glass_mat((0.16, 0.32, 0.48), rough=0.06, alpha=0.75, trans=0.35))
    make_material("RoofTile", roof_tile_mat())
    make_material("RoofRidge", simple_mat((0.52, 0.10, 0.025), rough=0.52))
    make_material("IronDark", simple_mat((0.05, 0.055, 0.065), rough=0.34, metallic=0.88))
    make_material("MetalSilver", simple_mat((0.68, 0.70, 0.73), rough=0.28, metallic=0.92))
    make_material("GutterDark", simple_mat((0.16, 0.17, 0.19), rough=0.38, metallic=0.80))
    make_material("AwningRed", plaster((0.66, 0.07, 0.06), (0.78, 0.11, 0.08), scale=8.0, rough=0.78, bump_s=0.12))
    make_material("AwningCream", plaster((0.92, 0.86, 0.72), (0.97, 0.93, 0.82), scale=8.0, rough=0.78, bump_s=0.12))
    make_material("SignBg", wood_mat((0.055, 0.032, 0.02), (0.11, 0.065, 0.035), scale=3.0, rough=0.38))
    make_material("SignGold", simple_mat((0.98, 0.76, 0.18), rough=0.24, metallic=0.85))
    make_material("LeafGreen", plaster((0.04, 0.28, 0.04), (0.13, 0.50, 0.08), scale=6.0, rough=0.62, bump_s=0.22))
    make_material("LeafDark", plaster((0.02, 0.18, 0.03), (0.08, 0.34, 0.05), scale=6.5, rough=0.64, bump_s=0.22))
    make_material("Bark", plaster((0.13, 0.08, 0.04), (0.24, 0.15, 0.08), scale=5.0, rough=0.90, bump_s=0.45))
    make_material("Terracotta", plaster((0.64, 0.20, 0.08), (0.78, 0.28, 0.12), scale=5.0, rough=0.70, bump_s=0.16))
    make_material("TireRubber", simple_mat((0.035, 0.036, 0.040), rough=0.86))
    make_material("MotoBody", simple_mat((0.04, 0.36, 0.48), rough=0.22, metallic=0.45))
    make_material("MotoSeat", simple_mat((0.06, 0.05, 0.045), rough=0.68))
    make_material("HeadlightGlow", simple_mat((1.0, 0.96, 0.85), rough=0.10, emission=(1.0, 0.95, 0.78), emission_strength=2.5))
    make_material("TailLight", simple_mat((0.85, 0.04, 0.03), rough=0.20, emission=(0.9, 0.05, 0.03), emission_strength=1.2))
    make_material("WarmBulb", simple_mat((1.0, 0.82, 0.42), rough=0.15, emission=(1.0, 0.72, 0.28), emission_strength=18.0))
    make_material("InteriorFloor", plaster((0.42, 0.26, 0.13), (0.52, 0.34, 0.18), scale=4.0, rough=0.52, bump_s=0.08))
    make_material("InteriorBack", plaster((0.28, 0.17, 0.10), (0.36, 0.22, 0.13), scale=3.0, rough=0.75, bump_s=0.10))
    make_material("DarkRoom", simple_mat((0.04, 0.04, 0.05), rough=0.90))
    make_material("JarRed", simple_mat((0.78, 0.12, 0.07), rough=0.22))
    make_material("JarAmber", simple_mat((0.86, 0.46, 0.06), rough=0.22))
    make_material("JarGreen", simple_mat((0.12, 0.56, 0.18), rough=0.22))
    make_material("JarCoffee", simple_mat((0.16, 0.07, 0.03), rough=0.35))
    make_material("CupWhite", simple_mat((0.95, 0.93, 0.88), rough=0.20))
    make_material("CableBlack", simple_mat((0.025, 0.025, 0.03), rough=0.55))


# ==============================================================================
# HELPER GEOMETRI BMESH (TANPA BPY.OPS)
# ==============================================================================

def add_box(name, center, size, mat_name, stage, rot=(0.0, 0.0, 0.0), bevel=0.0, segs=2):
    """Membuat balok berdimensi nyata dengan bevel opsional."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    if bevel > 0.0:
        bmesh.ops.bevel(
            bm,
            geom=list(bm.edges),
            offset=bevel,
            segments=segs,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    obj.location = center
    obj.rotation_euler = Euler(rot, "XYZ")
    obj.data.materials.append(MATERIALS[mat_name])
    for poly in mesh.polygons:
        poly.use_smooth = bevel > 0.0
    return link_obj(obj, stage)


def add_cylinder(name, center, radius_bottom, radius_top, depth, mat_name, stage,
                 segments=20, rot=(0.0, 0.0, 0.0), smooth=True):
    """Membuat silinder/kerucut terpancung."""
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=segments,
        radius1=radius_bottom,
        radius2=radius_top,
        depth=depth,
    )
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    obj.location = center
    obj.rotation_euler = Euler(rot, "XYZ")
    obj.data.materials.append(MATERIALS[mat_name])
    for poly in mesh.polygons:
        poly.use_smooth = smooth
    return link_obj(obj, stage)


def add_sphere(name, center, radius, mat_name, stage, scale=(1.0, 1.0, 1.0), subdivisions=2):
    """Membuat icosphere halus untuk daun gumpalan / lampu / detail."""
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdivisions, radius=radius)
    bmesh.ops.scale(bm, vec=scale, verts=bm.verts)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    obj.location = center
    obj.data.materials.append(MATERIALS[mat_name])
    for poly in mesh.polygons:
        poly.use_smooth = True
    return link_obj(obj, stage)


def add_torus(name, center, major_r, minor_r, mat_name, stage,
              major_seg=24, minor_seg=12, rot=(0.0, 0.0, 0.0)):
    """Membuat torus prosedural (mis. ban motor)."""
    bm = bmesh.new()
    rings = []
    for i in range(major_seg):
        theta = 2.0 * math.pi * i / major_seg
        ct, st = math.cos(theta), math.sin(theta)
        ring = []
        for j in range(minor_seg):
            phi = 2.0 * math.pi * j / minor_seg
            cp, sp = math.cos(phi), math.sin(phi)
            x = (major_r + minor_r * cp) * ct
            y = (major_r + minor_r * cp) * st
            z = minor_r * sp
            ring.append(bm.verts.new((x, y, z)))
        rings.append(ring)

    for i in range(major_seg):
        ni = (i + 1) % major_seg
        for j in range(minor_seg):
            nj = (j + 1) % minor_seg
            bm.faces.new((rings[i][j], rings[ni][j], rings[ni][nj], rings[i][nj]))

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    obj.location = center
    obj.rotation_euler = Euler(rot, "XYZ")
    obj.data.materials.append(MATERIALS[mat_name])
    for poly in mesh.polygons:
        poly.use_smooth = True
    return link_obj(obj, stage)


def add_prism_wall_y(name, y0, y1, x_min, x_max, z_min, z_max, openings, mat_name, stage, bevel=0.008):
    """
    Membangun dinding sepanjang sumbu X (menghadap Y) dengan lubang bukaan NYATA.
    openings: list of (ox0, ox1, oz0, oz1).
    Metode interval grid menjamin topologi bersih tanpa artefak boolean.
    """
    xs = sorted(set([x_min, x_max] + [v for op in openings for v in (op[0], op[1]) if x_min <= v <= x_max]))
    zs = sorted(set([z_min, z_max] + [v for op in openings for v in (op[2], op[3]) if z_min <= v <= z_max]))

    created = []
    yc = 0.5 * (y0 + y1)
    yt = abs(y1 - y0)
    idx = 0
    for i in range(len(xs) - 1):
        xa, xb = xs[i], xs[i + 1]
        xc = 0.5 * (xa + xb)
        xw = xb - xa
        if xw < 1e-4:
            continue
        for j in range(len(zs) - 1):
            za, zb = zs[j], zs[j + 1]
            zc = 0.5 * (za + zb)
            zw = zb - za
            if zw < 1e-4:
                continue
            in_opening = any(op[0] <= xc <= op[1] and op[2] <= zc <= op[3] for op in openings)
            if in_opening:
                continue
            idx += 1
            created.append(add_box(f"{name}_{idx}", (xc, yc, zc), (xw, yt, zw), mat_name, stage, bevel=bevel, segs=1))
    return created


def add_prism_wall_x(name, x0, x1, y_min, y_max, z_min, z_max, openings, mat_name, stage, bevel=0.008):
    """
    Membangun dinding sepanjang sumbu Y (menghadap X) dengan lubang bukaan NYATA.
    openings: list of (oy0, oy1, oz0, oz1).
    """
    ys = sorted(set([y_min, y_max] + [v for op in openings for v in (op[0], op[1]) if y_min <= v <= y_max]))
    zs = sorted(set([z_min, z_max] + [v for op in openings for v in (op[2], op[3]) if z_min <= v <= z_max]))

    created = []
    xc = 0.5 * (x0 + x1)
    xt = abs(x1 - x0)
    idx = 0
    for i in range(len(ys) - 1):
        ya, yb = ys[i], ys[i + 1]
        yc = 0.5 * (ya + yb)
        yw = yb - ya
        if yw < 1e-4:
            continue
        for j in range(len(zs) - 1):
            za, zb = zs[j], zs[j + 1]
            zc = 0.5 * (za + zb)
            zw = zb - za
            if zw < 1e-4:
                continue
            in_opening = any(op[0] <= yc <= op[1] and op[2] <= zc <= op[3] for op in openings)
            if in_opening:
                continue
            idx += 1
            created.append(add_box(f"{name}_{idx}", (xc, yc, zc), (xt, yw, zw), mat_name, stage, bevel=bevel, segs=1))
    return created


def add_curve_wire(name, points, radius, mat_name, stage, resolution=12):
    """Membuat kabel melengkung dari kurva 3D."""
    curve_data = bpy.data.curves.new(name, type="CURVE")
    curve_data.dimensions = "3D"
    curve_data.bevel_depth = radius
    curve_data.bevel_resolution = 4
    curve_data.resolution_u = resolution

    spline = curve_data.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for i, pt in enumerate(points):
        spline.points[i].co = (pt[0], pt[1], pt[2], 1.0)

    obj = bpy.data.objects.new(name, curve_data)
    obj.data.materials.append(MATERIALS[mat_name])
    return link_obj(obj, stage)


def add_window_frame(name, center_x, center_y, z0, z1, width, orientation,
                     frame_mat, glass_mat, stage, mullions_x=1, mullions_z=0,
                     sill=True, depth=0.22):
    """Membuat kusen jendela/etalase berbingkai + kaca + ambang (sill)."""
    ft = 0.055  # ketebalan kusen
    zc = 0.5 * (z0 + z1)
    h = z1 - z0
    if orientation == "Y":
        # Menghadap -Y / +Y
        add_box(f"{name}_FrameTop", (center_x, center_y, z1 - ft * 0.5), (width, depth, ft), frame_mat, stage, bevel=0.005)
        add_box(f"{name}_FrameBot", (center_x, center_y, z0 + ft * 0.5), (width, depth, ft), frame_mat, stage, bevel=0.005)
        add_box(f"{name}_FrameL", (center_x - width * 0.5 + ft * 0.5, center_y, zc), (ft, depth, h), frame_mat, stage, bevel=0.005)
        add_box(f"{name}_FrameR", (center_x + width * 0.5 - ft * 0.5, center_y, zc), (ft, depth, h), frame_mat, stage, bevel=0.005)
        # Kaca tipis di tengah
        add_box(f"{name}_Glass", (center_x, center_y, zc), (width - ft * 1.4, 0.014, h - ft * 1.4), glass_mat, stage)
        # Mullions vertikal
        if mullions_x > 0:
            for k in range(1, mullions_x + 1):
                mx = (center_x - width * 0.5) + width * k / (mullions_x + 1)
                add_box(f"{name}_MulX_{k}", (mx, center_y, zc), (0.04, 0.06, h - ft), frame_mat, stage, bevel=0.003)
        # Mullions horizontal
        if mullions_z > 0:
            for k in range(1, mullions_z + 1):
                mz = z0 + h * k / (mullions_z + 1)
                add_box(f"{name}_MulZ_{k}", (center_x, center_y, mz), (width - ft, 0.06, 0.036), frame_mat, stage, bevel=0.003)
        if sill:
            add_box(f"{name}_Sill", (center_x, center_y - 0.05, z0 - 0.02), (width + 0.14, depth + 0.12, 0.05), "Concrete", stage, bevel=0.008)
    else:
        # Menghadap -X / +X
        add_box(f"{name}_FrameTop", (center_x, center_y, z1 - ft * 0.5), (depth, width, ft), frame_mat, stage, bevel=0.005)
        add_box(f"{name}_FrameBot", (center_x, center_y, z0 + ft * 0.5), (depth, width, ft), frame_mat, stage, bevel=0.005)
        add_box(f"{name}_FrameL", (center_x, center_y - width * 0.5 + ft * 0.5, zc), (depth, ft, h), frame_mat, stage, bevel=0.005)
        add_box(f"{name}_FrameR", (center_x, center_y + width * 0.5 - ft * 0.5, zc), (depth, ft, h), frame_mat, stage, bevel=0.005)
        add_box(f"{name}_Glass", (center_x, center_y, zc), (0.014, width - ft * 1.4, h - ft * 1.4), glass_mat, stage)
        if mullions_x > 0:
            for k in range(1, mullions_x + 1):
                my = (center_y - width * 0.5) + width * k / (mullions_x + 1)
                add_box(f"{name}_MulY_{k}", (center_x, my, zc), (0.06, 0.04, h - ft), frame_mat, stage, bevel=0.003)
        if sill:
            add_box(f"{name}_Sill", (center_x - 0.05, center_y, z0 - 0.02), (depth + 0.12, width + 0.14, 0.05), "Concrete", stage, bevel=0.008)


# ==============================================================================
# TAHAP 1: LAHAN (01_Lahan)
# ==============================================================================

def build_tahap_01_lahan():
    s = "01_Lahan"
    # Bidang tanah luas
    add_box("Ground_Soil", (0.0, 4.5, -0.15), (36.0, 16.0, 0.30), "Soil", s)
    # Rumput tepi kiri/kanan dan samping rumah
    add_box("Grass_Left", (-9.5, 3.0, 0.02), (14.2, 7.6, 0.05), "Grass", s, bevel=0.01)
    add_box("Grass_Right", (9.5, 3.0, 0.02), (14.2, 7.6, 0.05), "Grass", s, bevel=0.01)
    add_box("Grass_Strip_Left", (-3.25, -0.35, 0.07), (1.70, 0.72, 0.14), "Grass", s, bevel=0.012)
    add_box("Grass_Strip_Right", (3.65, -0.35, 0.07), (2.50, 0.72, 0.14), "Grass", s, bevel=0.012)

    # Jalan aspal gelap di depan
    add_box("Road_Asphalt", (0.0, -8.30, -0.06), (36.0, 11.40, 0.12), "Asphalt", s)

    # Marka garis putih putus-putus di tengah jalan
    for i in range(-6, 7):
        dash_x = i * 2.55
        add_box(f"Road_Dash_{i+6}", (dash_x, -6.30, 0.006), (1.35, 0.13, 0.012), "RoadLine", s)

    # Marka tepi jalan (garis tipis menerus)
    add_box("Road_EdgeLine", (0.0, -2.92, 0.005), (36.0, 0.08, 0.010), "RoadLine", s)

    # Trotoar bersegmen dengan kanstin/curb beveled
    slab_w = 1.60
    for i in range(-10, 11):
        sx = i * slab_w
        add_box(
            f"Sidewalk_Tile_{i+10}",
            (sx, -1.62, SIDEWALK_Z * 0.5),
            (slab_w - 0.03, 1.88, SIDEWALK_Z),
            "Sidewalk",
            s,
            bevel=0.012,
        )
        add_box(
            f"Curb_Stone_{i+10}",
            (sx, -2.60, SIDEWALK_Z * 0.5 + 0.015),
            (slab_w - 0.025, 0.18, SIDEWALK_Z + 0.03),
            "Concrete",
            s,
            bevel=0.018,
        )


# ==============================================================================
# TAHAP 2: FONDASI (02_Fondasi)
# ==============================================================================

def build_tahap_02_fondasi():
    s = "02_Fondasi"
    # Pelat fondasi beton utama bertepi membulat (bevel)
    add_box(
        "Foundation_Slab",
        (0.0, LOT_D * 0.5 - 0.12, SLAB_Z_TOP * 0.5),
        (LOT_W + 0.38, LOT_D + 0.62, SLAB_Z_TOP),
        "Concrete",
        s,
        bevel=0.035,
        segs=3,
    )
    # Sabuk plinth batu bata gelap di dasar fondasi
    add_box(
        "Foundation_Plinth",
        (0.0, LOT_D * 0.5 - 0.05, 0.22),
        (LOT_W + 0.16, LOT_D + 0.22, 0.28),
        "Concrete",
        s,
        bevel=0.015,
    )
    # Apron/teras kecil rata depan pintu
    add_box(
        "Front_Apron",
        (0.0, -0.52, SIDEWALK_Z + 0.025),
        (LOT_W + 0.30, 0.42, 0.05),
        "Sidewalk",
        s,
        bevel=0.012,
    )
    # Tangga masuk 2 anak tangga di depan pintu warung (X = -1.95 .. -0.85)
    add_box(
        "Entrance_Step_1",
        (-1.42, -0.68, 0.21),
        (1.26, 0.36, 0.14),
        "Concrete",
        s,
        bevel=0.016,
        segs=2,
    )
    add_box(
        "Entrance_Step_2",
        (-1.42, -0.44, 0.34),
        (1.18, 0.30, 0.16),
        "Concrete",
        s,
        bevel=0.016,
        segs=2,
    )


# ==============================================================================
# TAHAP 3: LANTAI BAWAH — WARUNG KOPI (03_LantaiBawah)
# ==============================================================================

def build_tahap_03_lantai_bawah():
    s = "03_LantaiBawah"

    # Bukaan dinding depan lantai bawah (pintu + etalase besar)
    door_x0, door_x1, door_z0, door_z1 = -1.90, -0.94, SLAB_Z_TOP, SLAB_Z_TOP + 2.15
    shop_x0, shop_x1, shop_z0, shop_z1 = -0.52, 2.04, SLAB_Z_TOP + 0.72, SLAB_Z_TOP + 2.15

    # Dinding depan terbagi: bawah bata aksen, atas plester krem
    add_prism_wall_y(
        "GF_FrontWall_Brick", 0.0, WALL_T, -HALF_W, HALF_W,
        SLAB_Z_TOP, SLAB_Z_TOP + 0.72,
        [(door_x0, door_x1, door_z0, door_z1)],
        "BrickAccent", s, bevel=0.008,
    )
    add_prism_wall_y(
        "GF_FrontWall_Plaster", 0.0, WALL_T, -HALF_W, HALF_W,
        SLAB_Z_TOP + 0.72, GF_TOP,
        [(door_x0, door_x1, door_z0, door_z1), (shop_x0, shop_x1, shop_z0, shop_z1)],
        "WallCream", s, bevel=0.008,
    )

    # Dinding samping kiri (terlihat dari kamera 3/4) dengan jendela samping kecil
    add_prism_wall_x(
        "GF_LeftWall", -HALF_W, -HALF_W + WALL_T, 0.0, LOT_D,
        SLAB_Z_TOP, GF_TOP,
        [(2.10, 3.30, SLAB_Z_TOP + 1.10, SLAB_Z_TOP + 2.15)],
        "WallCream", s, bevel=0.008,
    )
    # Dinding samping kanan
    add_prism_wall_x(
        "GF_RightWall", HALF_W - WALL_T, HALF_W, 0.0, LOT_D,
        SLAB_Z_TOP, GF_TOP,
        [],
        "WallCream", s, bevel=0.008,
    )
    # Dinding belakang
    add_prism_wall_y(
        "GF_BackWall", LOT_D - WALL_T, LOT_D, -HALF_W, HALF_W,
        SLAB_Z_TOP, GF_TOP,
        [],
        "WallCream", s, bevel=0.008,
    )

    # Pilaster sudut beton/bata untuk aksen dimensi bukan kotak polos
    for side_name, px in [("L", -HALF_W + 0.05), ("R", HALF_W - 0.05)]:
        add_box(f"GF_CornerPilaster_{side_name}", (px, -0.02, SLAB_Z_TOP + GF_H * 0.5),
                (0.24, 0.14, GF_H), "WallTeal", s, bevel=0.012)

    # Sabuk lis/ledge beton pemisah lantai bawah & atas
    add_box("Mid_Floor_Slab", (0.0, LOT_D * 0.5 - 0.05, GF_TOP + MID_SLAB_T * 0.5),
            (LOT_W + 0.24, LOT_D + 0.22, MID_SLAB_T), "Concrete", s, bevel=0.018)

    # Jendela samping kiri
    add_window_frame(
        "GF_SideWin", -HALF_W + WALL_T * 0.5, 2.70,
        SLAB_Z_TOP + 1.10, SLAB_Z_TOP + 2.15, 1.20,
        "X", "WoodDark", "GlassUpper", s, mullions_x=1, sill=True, depth=0.22,
    )

    # Kusen dan daun pintu warung (pintu panel kayu + kaca atas)
    dcx = 0.5 * (door_x0 + door_x1)
    dw = door_x1 - door_x0
    dh = door_z1 - door_z0
    add_box("GF_DoorFrame_L", (door_x0 + 0.035, 0.10, door_z0 + dh * 0.5), (0.07, 0.24, dh), "WoodDark", s, bevel=0.005)
    add_box("GF_DoorFrame_R", (door_x1 - 0.035, 0.10, door_z0 + dh * 0.5), (0.07, 0.24, dh), "WoodDark", s, bevel=0.005)
    add_box("GF_DoorFrame_T", (dcx, 0.10, door_z1 - 0.035), (dw, 0.24, 0.07), "WoodDark", s, bevel=0.005)

    # Daun pintu sedikit terbuka agar terasa hidup
    add_box("GF_Door_LeafBot", (dcx, 0.12, door_z0 + 0.52), (dw - 0.12, 0.055, 0.96), "WoodWarm", s, bevel=0.006)
    add_box("GF_Door_LeafTopL", (door_x0 + 0.14, 0.12, door_z0 + 1.54), (0.12, 0.055, 1.10), "WoodWarm", s, bevel=0.005)
    add_box("GF_Door_LeafTopR", (door_x1 - 0.14, 0.12, door_z0 + 1.54), (0.12, 0.055, 1.10), "WoodWarm", s, bevel=0.005)
    add_box("GF_Door_LeafRail", (dcx, 0.12, door_z1 - 0.12), (dw - 0.12, 0.055, 0.12), "WoodWarm", s, bevel=0.005)
    add_box("GF_Door_Glass", (dcx, 0.12, door_z0 + 1.50), (dw - 0.34, 0.015, 0.92), "GlassStore", s)
    add_cylinder("GF_Door_Handle", (door_x1 - 0.16, 0.05, door_z0 + 1.02), 0.018, 0.018, 0.18, "SignGold", s, segments=12)

    # Etalase kaca transparan berbingkai kayu
    scx = 0.5 * (shop_x0 + shop_x1)
    sw = shop_x1 - shop_x0
    add_window_frame(
        "GF_Etalase", scx, 0.10, shop_z0, shop_z1, sw,
        "Y", "WoodDark", "GlassStore", s, mullions_x=2, mullions_z=0, sill=False, depth=0.22,
    )
    # Ambang kayu panjang (counter sill) menonjol sedikit ke depan etalase
    add_box("GF_Etalase_Ledge", (scx, 0.02, shop_z0 - 0.015), (sw + 0.14, 0.44, 0.05), "WoodWarm", s, bevel=0.010)

    # Toples-toples kecil berwarna-warni di balik kaca etalase
    jar_colors = ["JarRed", "JarAmber", "JarCoffee", "JarGreen", "JarAmber", "JarRed"]
    for i, jmat in enumerate(jar_colors):
        jx = shop_x0 + 0.24 + i * 0.39
        jh = 0.20 + (i % 2) * 0.06
        jr = 0.068 + (i % 3) * 0.008
        add_cylinder(f"Etalase_Jar_{i}", (jx, 0.14, shop_z0 + 0.02 + jh * 0.5), jr, jr, jh, jmat, s, segments=18)
        add_cylinder(f"Etalase_JarLid_{i}", (jx, 0.14, shop_z0 + 0.02 + jh + 0.016), jr + 0.005, jr + 0.005, 0.032, "SignGold", s, segments=18)

    # Papan nama terbaca "WARUNG KOPI" di atas etalase
    sign_x, sign_y, sign_z = scx, -0.14, GF_TOP - 0.44
    add_box("Sign_Board", (sign_x, sign_y + 0.05, sign_z), (2.48, 0.09, 0.52), "SignBg", s, bevel=0.012)
    add_box("Sign_BorderTop", (sign_x, sign_y + 0.01, sign_z + 0.24), (2.52, 0.04, 0.04), "SignGold", s, bevel=0.005)
    add_box("Sign_BorderBot", (sign_x, sign_y + 0.01, sign_z - 0.24), (2.52, 0.04, 0.04), "SignGold", s, bevel=0.005)
    add_box("Sign_BorderL", (sign_x - 1.24, sign_y + 0.01, sign_z), (0.04, 0.04, 0.52), "SignGold", s, bevel=0.005)
    add_box("Sign_BorderR", (sign_x + 1.24, sign_y + 0.01, sign_z), (0.04, 0.04, 0.52), "SignGold", s, bevel=0.005)

    # Teks 3D headless "WARUNG KOPI"
    font_curve = bpy.data.curves.new(name="Sign_Text_Curve", type="FONT")
    font_curve.body = "WARUNG KOPI"
    font_curve.align_x = "CENTER"
    font_curve.align_y = "CENTER"
    font_curve.size = 0.285
    font_curve.extrude = 0.018
    font_curve.bevel_depth = 0.004
    font_curve.space_character = 1.06
    text_obj = bpy.data.objects.new("Sign_Text", font_curve)
    text_obj.location = (sign_x, sign_y - 0.005, sign_z - 0.005)
    text_obj.rotation_euler = Euler((math.radians(90.0), 0.0, 0.0), "XYZ")
    text_obj.data.materials.append(MATERIALS["SignGold"])
    link_obj(text_obj, s)

    # Awning / kanopi miring bergaris merah-krem di depan warung
    awning_w = LOT_W - 0.16
    n_stripes = 12
    stripe_w = awning_w / n_stripes
    awning_angle = math.radians(22.0)
    awning_depth = 1.18
    awning_y = -awning_depth * 0.46
    awning_z = SLAB_Z_TOP + 2.28
    for i in range(n_stripes):
        sx = -awning_w * 0.5 + stripe_w * (i + 0.5)
        mat_s = "AwningRed" if i % 2 == 0 else "AwningCream"
        add_box(
            f"Awning_Stripe_{i}",
            (sx, awning_y, awning_z),
            (stripe_w + 0.003, awning_depth, 0.045),
            mat_s,
            s,
            rot=(awning_angle, 0.0, 0.0),
            bevel=0.008,
        )
        # Rumbai (valance) depan awning
        add_box(
            f"Awning_Valance_{i}",
            (sx, awning_y - awning_depth * 0.46, awning_z - 0.26),
            (stripe_w + 0.003, 0.035, 0.18),
            mat_s,
            s,
            bevel=0.006,
        )
    # Braket besi penyangga awning
    for bx in (-2.05, 0.0, 2.05):
        add_box(
            f"Awning_Bracket_{bx:.1f}",
            (bx, -0.46, awning_z - 0.18),
            (0.035, 0.92, 0.035),
            "IronDark",
            s,
            rot=(math.radians(-18.0), 0.0, 0.0),
        )


# ==============================================================================
# TAHAP 4: LANTAI ATAS — HUNIAN & BALKON (04_LantaiAtas)
# ==============================================================================

def build_tahap_04_lantai_atas():
    s = "04_LantaiAtas"

    # Bukaan lantai atas: pintu balkon (kiri) + 2 jendela kamar (kanan)
    bdoor_x0, bdoor_x1, bdoor_z0, bdoor_z1 = -1.80, -0.84, UF_FLOOR, UF_FLOOR + 2.12
    win1_x0, win1_x1, win_z0, win_z1 = -0.18, 0.78, UF_FLOOR + 0.92, UF_FLOOR + 2.10
    win2_x0, win2_x1 = 1.06, 1.98

    add_prism_wall_y(
        "UF_FrontWall", 0.0, WALL_T, -HALF_W, HALF_W,
        UF_FLOOR, UF_TOP,
        [
            (bdoor_x0, bdoor_x1, bdoor_z0, bdoor_z1),
            (win1_x0, win1_x1, win_z0, win_z1),
            (win2_x0, win2_x1, win_z0, win_z1),
        ],
        "WallWarm", s, bevel=0.008,
    )

    # Dinding samping kiri dengan 2 jendela atas
    add_prism_wall_x(
        "UF_LeftWall", -HALF_W, -HALF_W + WALL_T, 0.0, LOT_D,
        UF_FLOOR, UF_TOP,
        [
            (1.30, 2.35, UF_FLOOR + 0.95, UF_FLOOR + 2.05),
            (3.75, 4.80, UF_FLOOR + 0.95, UF_FLOOR + 2.05),
        ],
        "WallWarm", s, bevel=0.008,
    )
    add_prism_wall_x(
        "UF_RightWall", HALF_W - WALL_T, HALF_W, 0.0, LOT_D,
        UF_FLOOR, UF_TOP,
        [],
        "WallWarm", s, bevel=0.008,
    )
    add_prism_wall_y(
        "UF_BackWall", LOT_D - WALL_T, LOT_D, -HALF_W, HALF_W,
        UF_FLOOR, UF_TOP,
        [],
        "WallWarm", s, bevel=0.008,
    )

    # Pilaster sudut atas
    for side_name, px in [("L", -HALF_W + 0.05), ("R", HALF_W - 0.05)]:
        add_box(f"UF_CornerPilaster_{side_name}", (px, -0.02, UF_FLOOR + UF_H * 0.5),
                (0.24, 0.14, UF_H), "WallCream", s, bevel=0.012)

    # Bidang gelap di belakang jendela lantai atas agar ada kedalaman ruang
    add_box("UF_InteriorBacking_Front", (0.85, 0.38, UF_FLOOR + 1.50), (2.75, 0.05, 1.95), "DarkRoom", s)
    add_box("UF_InteriorBacking_Left", (-HALF_W + 0.42, 3.05, UF_FLOOR + 1.50), (0.05, 4.20, 1.95), "DarkRoom", s)

    # Pintu balkon
    bcx = 0.5 * (bdoor_x0 + bdoor_x1)
    bw = bdoor_x1 - bdoor_x0
    add_window_frame(
        "UF_BalconyDoor", bcx, 0.10, bdoor_z0, bdoor_z1, bw,
        "Y", "WoodDark", "GlassUpper", s, mullions_x=0, mullions_z=1, sill=False, depth=0.22,
    )
    add_cylinder("UF_BalconyDoor_Handle", (bdoor_x1 - 0.12, 0.02, bdoor_z0 + 1.02), 0.016, 0.016, 0.14, "SignGold", s, segments=12)

    # Jendela depan lantai atas
    add_window_frame(
        "UF_Win1", 0.5 * (win1_x0 + win1_x1), 0.10, win_z0, win_z1, win1_x1 - win1_x0,
        "Y", "WoodDark", "GlassUpper", s, mullions_x=1, mullions_z=1, sill=True, depth=0.22,
    )
    add_window_frame(
        "UF_Win2", 0.5 * (win2_x0 + win2_x1), 0.10, win_z0, win_z1, win2_x1 - win2_x0,
        "Y", "WoodDark", "GlassUpper", s, mullions_x=1, mullions_z=1, sill=True, depth=0.22,
    )
    # Topi-topi beton (rain hood) di atas jendela depan lantai atas
    add_box("UF_Front_Hood", (0.90, -0.18, win_z1 + 0.10), (2.46, 0.44, 0.08), "Concrete", s, bevel=0.010)

    # Jendela samping kiri + topi-topi beton
    for idx, wy in enumerate((1.825, 4.275), start=1):
        add_window_frame(
            f"UF_SideWin_{idx}", -HALF_W + WALL_T * 0.5, wy,
            UF_FLOOR + 0.95, UF_FLOOR + 2.05, 1.05,
            "X", "WoodDark", "GlassUpper", s, mullions_x=1, mullions_z=0, sill=True, depth=0.22,
        )
        add_box(f"UF_SideHood_{idx}", (-HALF_W - 0.16, wy, UF_FLOOR + 2.13), (0.38, 1.24, 0.07), "Concrete", s, bevel=0.010)

    # Balkon kecil berpagar besi (menjorok di depan pintu balkon)
    bal_x0, bal_x1 = -2.18, -0.20
    bal_y0, bal_y1 = -1.12, 0.04
    bal_cx = 0.5 * (bal_x0 + bal_x1)
    bal_w = bal_x1 - bal_x0
    bal_d = bal_y1 - bal_y0
    add_box("Balcony_Slab", (bal_cx, 0.5 * (bal_y0 + bal_y1), UF_FLOOR - 0.08), (bal_w, bal_d, 0.16), "Concrete", s, bevel=0.018)

    # Pagar besi rapat (tiang-tiang vertikal)
    rail_z_bot = UF_FLOOR + 0.10
    rail_z_top = UF_FLOOR + 1.02
    rail_h = rail_z_top - rail_z_bot
    rail_zc = 0.5 * (rail_z_bot + rail_z_top)

    # Handrail depan, kiri, kanan
    add_box("Balcony_RailTop_F", (bal_cx, bal_y0 + 0.04, rail_z_top), (bal_w, 0.055, 0.045), "IronDark", s, bevel=0.006)
    add_box("Balcony_RailBot_F", (bal_cx, bal_y0 + 0.04, rail_z_bot), (bal_w, 0.04, 0.035), "IronDark", s, bevel=0.004)
    add_box("Balcony_RailTop_L", (bal_x0 + 0.04, 0.5 * (bal_y0 + bal_y1), rail_z_top), (0.055, bal_d, 0.045), "IronDark", s, bevel=0.006)
    add_box("Balcony_RailBot_L", (bal_x0 + 0.04, 0.5 * (bal_y0 + bal_y1), rail_z_bot), (0.04, bal_d, 0.035), "IronDark", s, bevel=0.004)
    add_box("Balcony_RailTop_R", (bal_x1 - 0.04, 0.5 * (bal_y0 + bal_y1), rail_z_top), (0.055, bal_d, 0.045), "IronDark", s, bevel=0.006)
    add_box("Balcony_RailBot_R", (bal_x1 - 0.04, 0.5 * (bal_y0 + bal_y1), rail_z_bot), (0.04, bal_d, 0.035), "IronDark", s, bevel=0.004)

    # Tiang sudut pagar lebih tebal
    for pn, (px, py) in enumerate([
        (bal_x0 + 0.04, bal_y0 + 0.04),
        (bal_x1 - 0.04, bal_y0 + 0.04),
        (bal_x0 + 0.04, bal_y1 - 0.04),
        (bal_x1 - 0.04, bal_y1 - 0.04),
    ]):
        add_box(f"Balcony_Post_{pn}", (px, py, rail_zc), (0.055, 0.055, rail_h + 0.10), "IronDark", s, bevel=0.005)

    # Tiang-tiang vertikal rapat depan
    n_bal_f = 16
    for i in range(1, n_bal_f):
        bx = bal_x0 + 0.04 + (bal_w - 0.08) * i / n_bal_f
        add_box(f"Balcony_BarF_{i}", (bx, bal_y0 + 0.04, rail_zc), (0.022, 0.022, rail_h), "IronDark", s)
    # Tiang vertikal sisi kiri & kanan
    n_bal_s = 9
    for side_label, sx in [("L", bal_x0 + 0.04), ("R", bal_x1 - 0.04)]:
        for i in range(1, n_bal_s):
            by = bal_y0 + 0.04 + (bal_d - 0.08) * i / n_bal_s
            add_box(f"Balcony_Bar{side_label}_{i}", (sx, by, rail_zc), (0.022, 0.022, rail_h), "IronDark", s)

    # Sabuk ring-balok atas sebelum atap
    add_box("Roof_RingBeam", (0.0, LOT_D * 0.5, UF_TOP + 0.08), (LOT_W + 0.18, LOT_D + 0.18, 0.16), "Concrete", s, bevel=0.015)


# ==============================================================================
# TAHAP 5: ATAP GENTENG MIRING DUA SISI (05_Atap)
# ==============================================================================

def _create_gable_wall(name, x_center, thickness, y_min, y_max, z_base, z_peak, mat_name, stage):
    """Membuat dinding segitiga (gunungan) di sisi kiri dan kanan atap."""
    yc = 0.5 * (y_min + y_max)
    x0 = x_center - thickness * 0.5
    x1 = x_center + thickness * 0.5

    bm = bmesh.new()
    v0 = bm.verts.new((x0, y_min, z_base))
    v1 = bm.verts.new((x0, y_max, z_base))
    v2 = bm.verts.new((x0, yc, z_peak))
    v3 = bm.verts.new((x1, y_min, z_base))
    v4 = bm.verts.new((x1, y_max, z_base))
    v5 = bm.verts.new((x1, yc, z_peak))
    bm.faces.new((v0, v2, v1))
    bm.faces.new((v3, v4, v5))
    bm.faces.new((v0, v1, v4, v3))
    bm.faces.new((v1, v2, v5, v4))
    bm.faces.new((v2, v0, v3, v5))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(MATERIALS[mat_name])
    return link_obj(obj, stage)


def build_tahap_05_atap():
    s = "05_Atap"
    z_base = UF_TOP + 0.14
    yc = LOT_D * 0.5
    z_peak = z_base + ROOF_PITCH_H

    # Gunungan (dinding segitiga) kiri & kanan
    _create_gable_wall("Roof_Gable_L", -HALF_W + WALL_T * 0.5, WALL_T, 0.0, LOT_D, z_base - 0.02, z_peak, "WallCream", s)
    _create_gable_wall("Roof_Gable_R", HALF_W - WALL_T * 0.5, WALL_T, 0.0, LOT_D, z_base - 0.02, z_peak, "WallCream", s)

    # Geometri bidang atap miring dua sisi (depan menghadap -Y, belakang menghadap +Y)
    roof_w = LOT_W + ROOF_OVERHANG_X * 2.0
    half_span = LOT_D * 0.5 + ROOF_OVERHANG_Y
    # Tinggi ujung atap menjorok mengikuti kemiringan
    slope = ROOF_PITCH_H / (LOT_D * 0.5)
    eave_z = z_peak - slope * half_span
    slope_len = math.sqrt(half_span ** 2 + (z_peak - eave_z) ** 2)
    pitch_angle = math.atan2(z_peak - eave_z, half_span)

    # Alas dek kayu atap + baris-baris genteng 3D prosedural
    for side_label, sign in [("Front", -1.0), ("Back", 1.0)]:
        mid_y = yc + sign * (half_span * 0.5)
        mid_z = 0.5 * (z_peak + eave_z)
        ang = sign * (-pitch_angle)  # Depan miring turun ke -Y, belakang turun ke +Y

        # Dek alas atap tipis gelap
        add_box(
            f"Roof_Deck_{side_label}",
            (0.0, mid_y, mid_z - 0.04),
            (roof_w, slope_len, 0.08),
            "WoodDark",
            s,
            rot=(ang, 0.0, 0.0),
        )

        # Baris-baris genteng 3D bertumpuk (bmesh tunggal per sisi untuk kecepatan)
        bm = bmesh.new()
        n_rows = 12
        n_cols = 20
        tile_w = roof_w / n_cols
        tile_len = slope_len / n_rows
        for r in range(n_rows):
            t_along = (r + 0.5) / n_rows  # 0 di bubungan, 1 di talang
            dist_from_ridge = t_along * slope_len
            local_y = sign * dist_from_ridge
            # Kemiringan + sedikit overlap antar baris
            jitter_z = (RNG.random() - 0.5) * 0.006
            for c in range(n_cols):
                tx = -roof_w * 0.5 + tile_w * (c + 0.5)
                mat_loc = Matrix.Translation((tx, yc + local_y * math.cos(pitch_angle), z_peak - local_y * sign * math.sin(pitch_angle) + 0.045 + jitter_z))
                mat_rot = Euler((ang + sign * math.radians(3.2), 0.0, 0.0), "XYZ").to_matrix().to_4x4()
                mat_scl = Matrix.Diagonal((tile_w * 0.92, tile_len * 1.12, 0.042, 1.0))
                bmesh.ops.create_cube(bm, size=1.0, matrix=mat_loc @ mat_rot @ mat_scl)

                # Rusuk lengkung genteng (nok/gelombang) agar tampak jelas dari bawah
                rib_loc = Matrix.Translation((tx + tile_w * 0.36, yc + local_y * math.cos(pitch_angle), z_peak - local_y * sign * math.sin(pitch_angle) + 0.068 + jitter_z))
                rib_scl = Matrix.Diagonal((tile_w * 0.24, tile_len * 1.10, 0.032, 1.0))
                bmesh.ops.create_cube(bm, size=1.0, matrix=rib_loc @ mat_rot @ rib_scl)

        mesh = bpy.data.meshes.new(f"Roof_Tiles_{side_label}")
        bm.to_mesh(mesh)
        bm.free()
        tile_obj = bpy.data.objects.new(f"Roof_Tiles_{side_label}", mesh)
        tile_obj.data.materials.append(MATERIALS["RoofTile"])
        for poly in mesh.polygons:
            poly.use_smooth = True
        link_obj(tile_obj, s)

        # Lisplang kayu di ujung overhang depan & belakang
        eave_y = yc + sign * half_span
        add_box(
            f"Roof_Fascia_{side_label}",
            (0.0, eave_y, eave_z - 0.06),
            (roof_w + 0.04, 0.055, 0.22),
            "WoodDark",
            s,
            bevel=0.006,
        )

    # Lisplang samping (bargeboard) kiri & kanan
    for side_label, sx in [("L", -roof_w * 0.5), ("R", roof_w * 0.5)]:
        for slope_label, sign in [("F", -1.0), ("B", 1.0)]:
            mid_y = yc + sign * (half_span * 0.5)
            mid_z = 0.5 * (z_peak + eave_z) - 0.04
            add_box(
                f"Roof_Barge_{side_label}_{slope_label}",
                (sx, mid_y, mid_z),
                (0.06, slope_len + 0.04, 0.20),
                "WoodDark",
                s,
                rot=(sign * (-pitch_angle), 0.0, 0.0),
                bevel=0.006,
            )

    # Bubungan (ridge cap) bersegmen di puncak atap
    n_ridge = 20
    r_step = roof_w / n_ridge
    for i in range(n_ridge):
        rx = -roof_w * 0.5 + r_step * (i + 0.5)
        add_cylinder(
            f"Roof_Ridge_{i}",
            (rx, yc, z_peak + 0.08),
            0.105, 0.105, r_step * 1.08,
            "RoofRidge", s,
            segments=12,
            rot=(0.0, math.radians(90.0), 0.0),
        )

    # Talang air depan (horizontal gutter) + pipa talang turun di sudut kiri depan
    gutter_y = yc - half_span - 0.07
    add_cylinder(
        "Roof_Gutter_Front",
        (0.0, gutter_y, eave_z - 0.13),
        0.075, 0.075, roof_w + 0.06,
        "GutterDark", s,
        segments=14,
        rot=(0.0, math.radians(90.0), 0.0),
    )
    # Pipa talang vertikal di kiri depan turun ke tanah
    pipe_x = -HALF_W - 0.08
    pipe_z_top = eave_z - 0.13
    add_cylinder(
        "Roof_Downspout",
        (pipe_x, -0.08, pipe_z_top * 0.5),
        0.042, 0.042, pipe_z_top,
        "GutterDark", s,
        segments=14,
    )
    # Siku penghubung talang ke pipa
    add_cylinder(
        "Roof_Downspout_Elbow",
        (pipe_x, 0.5 * (gutter_y - 0.08), pipe_z_top - 0.06),
        0.040, 0.040, abs(gutter_y - (-0.08)) + 0.05,
        "GutterDark", s,
        segments=12,
        rot=(math.radians(78.0), 0.0, 0.0),
    )


# ==============================================================================
# TAHAP 6: DETAIL EKSTERIOR (06_Detail)
# ==============================================================================

def _build_potted_plant(name, x, y, z_ground, scale, stage):
    """Membuat pot terakota dengan tanaman rimbun."""
    pot_h = 0.34 * scale
    pot_r1 = 0.12 * scale
    pot_r2 = 0.18 * scale
    add_cylinder(f"{name}_Pot", (x, y, z_ground + pot_h * 0.5), pot_r1, pot_r2, pot_h, "Terracotta", stage, segments=16)
    add_cylinder(f"{name}_Rim", (x, y, z_ground + pot_h - 0.025 * scale), pot_r2 * 1.08, pot_r2 * 1.08, 0.05 * scale, "Terracotta", stage, segments=16)
    add_cylinder(f"{name}_Soil", (x, y, z_ground + pot_h - 0.015 * scale), pot_r2 * 0.90, pot_r2 * 0.90, 0.03 * scale, "Soil", stage, segments=14)
    # Rumpun daun
    for i in range(5):
        ang = i * (2.0 * math.pi / 5.0) + RNG.uniform(-0.2, 0.2)
        ox = x + math.cos(ang) * 0.08 * scale
        oy = y + math.sin(ang) * 0.08 * scale
        oz = z_ground + pot_h + 0.18 * scale + (i % 2) * 0.08 * scale
        mat_l = "LeafGreen" if i % 2 == 0 else "LeafDark"
        add_sphere(f"{name}_Leaf_{i}", (ox, oy, oz), 0.14 * scale, mat_l, stage, scale=(1.0, 1.0, 0.82), subdivisions=2)
    add_sphere(f"{name}_LeafTop", (x, y, z_ground + pot_h + 0.30 * scale), 0.16 * scale, "LeafGreen", stage, scale=(0.95, 0.95, 0.88), subdivisions=2)


def _build_street_tree(x, y, z_ground, stage):
    """Membuat pohon kecil di trotoar dengan bak pohon, batang bercabang, dan gumpalan daun."""
    # Bak pohon beton
    add_box("Tree_Pit_Base", (x, y, z_ground + 0.07), (0.98, 0.98, 0.14), "Concrete", stage, bevel=0.015)
    add_box("Tree_Pit_Soil", (x, y, z_ground + 0.085), (0.78, 0.78, 0.12), "Soil", stage)
    # Batang utama
    add_cylinder("Tree_Trunk_1", (x, y, z_ground + 1.15), 0.13, 0.095, 2.25, "Bark", stage, segments=12, rot=(0.03, -0.04, 0.0))
    # Cabang-cabang
    add_cylinder("Tree_Branch_L", (x - 0.30, y - 0.10, z_ground + 2.45), 0.075, 0.04, 1.10, "Bark", stage, segments=10, rot=(0.15, -0.52, 0.1))
    add_cylinder("Tree_Branch_R", (x + 0.28, y + 0.08, z_ground + 2.52), 0.072, 0.038, 1.05, "Bark", stage, segments=10, rot=(-0.12, 0.48, -0.1))
    add_cylinder("Tree_Branch_F", (x + 0.04, y - 0.26, z_ground + 2.65), 0.060, 0.032, 0.90, "Bark", stage, segments=10, rot=(0.45, 0.08, 0.0))

    # Gumpalan daun (clustered foliage blobs)
    blobs = [
        (0.0, 0.0, 3.35, 0.78, (1.12, 1.05, 0.85), "LeafGreen"),
        (-0.58, -0.18, 2.95, 0.56, (1.05, 0.95, 0.82), "LeafDark"),
        (0.55, 0.14, 3.02, 0.58, (1.08, 1.00, 0.80), "LeafGreen"),
        (0.08, -0.52, 3.05, 0.50, (1.00, 0.92, 0.80), "LeafDark"),
        (-0.22, 0.48, 3.12, 0.52, (1.05, 1.00, 0.84), "LeafGreen"),
        (0.28, -0.18, 3.65, 0.48, (1.00, 1.00, 0.86), "LeafGreen"),
    ]
    for idx, (ox, oy, oz, rad, scl, mat_l) in enumerate(blobs):
        add_sphere(f"Tree_Canopy_{idx}", (x + ox, y + oy, z_ground + oz), rad, mat_l, stage, scale=scl, subdivisions=2)


def _build_utility_pole(x, y, z_ground, stage):
    """Tiang listrik beton dengan palang isolator & kabel melengkung (kurva 3D)."""
    pole_h = 7.80
    add_cylinder("Pole_Main", (x, y, z_ground + pole_h * 0.5), 0.13, 0.085, pole_h, "Concrete", stage, segments=14)
    # Palang atas besi
    arm_z = z_ground + pole_h - 0.55
    add_box("Pole_CrossArm_1", (x, y, arm_z), (0.08, 1.35, 0.08), "IronDark", stage, bevel=0.008)
    add_box("Pole_CrossArm_2", (x, y, arm_z - 0.72), (0.07, 1.05, 0.07), "IronDark", stage, bevel=0.008)
    # Isolator keramik kecil
    for off_y in (-0.52, 0.0, 0.52):
        add_cylinder(f"Pole_Ins_{off_y:.2f}", (x, y + off_y, arm_z + 0.09), 0.045, 0.032, 0.12, "CupWhite", stage, segments=12)

    # Kabel melengkung catenary sepanjang sumbu X
    for wire_idx, (dy, dz, sag) in enumerate([(-0.52, 0.12, 0.62), (0.0, 0.12, 0.58), (0.52, 0.12, 0.66), (-0.40, -0.68, 0.48)]):
        for span_sign, x_end in [("L", x - 11.5), ("R", x + 13.5)]:
            pts = []
            steps = 14
            for k in range(steps + 1):
                t = k / steps
                px = x + (x_end - x) * t
                pz = arm_z + dz - sag * 4.0 * t * (1.0 - t)
                pts.append((px, y + dy, pz))
            add_curve_wire(f"Wire_{wire_idx}_{span_sign}", pts, 0.014, "CableBlack", stage)


def _build_motorcycle(x, y, z_ground, yaw_deg, stage):
    """Sepeda motor sederhana terparkir rapi di tepi jalan depan."""
    yaw = math.radians(yaw_deg)
    ca, sa = math.cos(yaw), math.sin(yaw)

    def to_world(lx, ly, lz):
        return (x + lx * ca - ly * sa, y + lx * sa + ly * ca, z_ground + lz)

    wheel_r = 0.27
    minor_r = 0.055
    wheel_z = wheel_r + minor_r  # Tepat menapak z_ground

    # Roda depan & belakang
    for label, lx in [("Rear", -0.58), ("Front", 0.58)]:
        add_torus(
            f"Moto_Tire_{label}", to_world(lx, 0.0, wheel_z),
            wheel_r, minor_r, "TireRubber", stage,
            major_seg=22, minor_seg=10,
            rot=(math.radians(90.0), 0.0, yaw),
        )
        add_cylinder(
            f"Moto_Hub_{label}", to_world(lx, 0.0, wheel_z),
            0.09, 0.09, 0.08, "MetalSilver", stage,
            segments=12, rot=(math.radians(90.0), 0.0, yaw),
        )

    # Spakbor depan & belakang
    add_box("Moto_Fender_F", to_world(0.56, 0.0, wheel_z + 0.30), (0.34, 0.14, 0.045), "MotoBody", stage, rot=(0.0, math.radians(16.0), yaw), bevel=0.01)
    add_box("Moto_Fender_R", to_world(-0.62, 0.0, wheel_z + 0.28), (0.36, 0.15, 0.045), "MotoBody", stage, rot=(0.0, math.radians(-18.0), yaw), bevel=0.01)

    # Rangka mesin bawah
    add_box("Moto_Engine", to_world(-0.08, 0.0, 0.44), (0.56, 0.24, 0.28), "IronDark", stage, rot=(0.0, 0.0, yaw), bevel=0.025)
    # Bodi utama / tangki
    add_box("Moto_Body", to_world(0.06, 0.0, 0.72), (0.72, 0.28, 0.24), "MotoBody", stage, rot=(0.0, math.radians(-8.0), yaw), bevel=0.045, segs=3)
    # Jok motor
    add_box("Moto_Seat", to_world(-0.34, 0.0, 0.76), (0.62, 0.24, 0.12), "MotoSeat", stage, rot=(0.0, math.radians(-5.0), yaw), bevel=0.035, segs=2)
    # Knalpot
    add_cylinder("Moto_Exhaust", to_world(-0.42, -0.17, 0.36), 0.038, 0.045, 0.62, "MetalSilver", stage, segments=12, rot=(0.0, math.radians(82.0), yaw))

    # Garpu depan
    for side_l, ly in [("L", 0.085), ("R", -0.085)]:
        add_cylinder(f"Moto_Fork_{side_l}", to_world(0.49, ly, 0.60), 0.024, 0.024, 0.62, "MetalSilver", stage, segments=10, rot=(0.0, math.radians(-22.0), yaw))

    # Setang (handlebars)
    add_cylinder("Moto_Handlebar", to_world(0.36, 0.0, 0.96), 0.020, 0.020, 0.68, "IronDark", stage, segments=10, rot=(math.radians(90.0), 0.0, yaw))
    # Lampu depan & belakang
    add_cylinder("Moto_Headlight", to_world(0.50, 0.0, 0.85), 0.075, 0.065, 0.12, "HeadlightGlow", stage, segments=14, rot=(0.0, math.radians(90.0), yaw))
    add_box("Moto_Taillight", to_world(-0.68, 0.0, 0.74), (0.06, 0.12, 0.07), "TailLight", stage, rot=(0.0, 0.0, yaw), bevel=0.01)
    # Standar samping (kickstand)
    add_cylinder("Moto_Stand", to_world(-0.08, -0.18, 0.18), 0.012, 0.012, 0.36, "IronDark", stage, segments=8, rot=(math.radians(24.0), 0.0, yaw))


def _build_exterior_bench_table(stage):
    """Bangku kayu panjang & meja kecil di trotoar depan warung."""
    z0 = SIDEWALK_Z
    # Meja kecil depan etalase kanan
    tx, ty = 1.25, -1.42
    add_box("Ext_Table_Top", (tx, ty, z0 + 0.62), (0.78, 0.56, 0.045), "WoodWarm", stage, bevel=0.010)
    for lx in (-0.31, 0.31):
        for ly in (-0.21, 0.21):
            add_box(f"Ext_Table_Leg_{lx:.2f}_{ly:.2f}", (tx + lx, ty + ly, z0 + 0.30), (0.048, 0.048, 0.60), "WoodDark", stage, bevel=0.005)
    # Dua cangkir kopi di atas meja
    add_cylinder("Ext_Cup_1", (tx - 0.16, ty - 0.06, z0 + 0.685), 0.038, 0.044, 0.085, "CupWhite", stage, segments=16)
    add_cylinder("Ext_Cup_2", (tx + 0.18, ty + 0.08, z0 + 0.685), 0.038, 0.044, 0.085, "CupWhite", stage, segments=16)

    # Bangku kayu panjang
    bx, by = 1.25, -1.96
    add_box("Ext_Bench_Seat", (bx, by, z0 + 0.42), (1.36, 0.36, 0.048), "WoodWarm", stage, bevel=0.010)
    for lx in (-0.54, 0.54):
        add_box(f"Ext_Bench_Leg_{lx:.2f}", (bx + lx, by, z0 + 0.20), (0.06, 0.30, 0.40), "WoodDark", stage, bevel=0.006)
    add_box("Ext_Bench_Crossbar", (bx, by, z0 + 0.14), (1.06, 0.04, 0.045), "WoodDark", stage)


def build_tahap_06_detail():
    s = "06_Detail"
    _build_utility_pole(-3.95, -2.32, SIDEWALK_Z, s)
    _build_street_tree(3.45, -1.68, SIDEWALK_Z, s)
    _build_potted_plant("Pot_Front_L", -2.28, -0.52, SIDEWALK_Z, 1.05, s)
    _build_potted_plant("Pot_Front_R", 2.18, -0.52, SIDEWALK_Z, 1.15, s)
    _build_potted_plant("Pot_Balcony", -1.92, -0.82, UF_FLOOR, 0.72, s)
    _build_exterior_bench_table(s)
    _build_motorcycle(-2.15, -3.12, 0.0, 14.0, s)


# ==============================================================================
# TAHAP 7: INTERIOR WARUNG KOPI (07_Interior)
# ==============================================================================

def build_tahap_07_interior():
    s = "07_Interior"
    z0 = SLAB_Z_TOP + 0.01

    # Lantai interior kayu hangat + dinding partisi belakang yang terlihat dari etalase
    add_box("Int_Floor", (0.0, LOT_D * 0.5, z0), (LOT_W - 0.38, LOT_D - 0.38, 0.02), "InteriorFloor", s)
    add_box("Int_BackDisplayWall", (0.45, 2.35, z0 + 1.50), (3.45, 0.10, 3.00), "InteriorBack", s)

    # Meja counter panjang di belakang etalase
    cx, cy = 0.75, 0.92
    add_box("Int_Counter_Base", (cx, cy, z0 + 0.44), (2.45, 0.56, 0.88), "WoodDark", s, bevel=0.012)
    add_box("Int_Counter_Top", (cx, cy, z0 + 0.90), (2.56, 0.68, 0.055), "WoodLight", s, bevel=0.012)

    # Bangku-bangku kayu bulat (bar stools) di depan counter
    for idx, sx in enumerate((0.05, 0.75, 1.45)):
        sy = 1.56
        add_cylinder(f"Int_Stool_Seat_{idx}", (sx, sy, z0 + 0.62), 0.16, 0.16, 0.045, "WoodWarm", s, segments=16)
        for ang in (0.0, 2.1, 4.2):
            lx = sx + math.cos(ang) * 0.11
            ly = sy + math.sin(ang) * 0.11
            add_cylinder(f"Int_Stool_Leg_{idx}_{ang:.1f}", (lx, ly, z0 + 0.30), 0.018, 0.022, 0.60, "IronDark", s, segments=8)

    # Rak dinding dengan gelas/toples terlihat jelas melalui etalase
    for r_idx, rz in enumerate((z0 + 1.38, z0 + 1.88)):
        add_box(f"Int_Shelf_{r_idx}", (0.72, 2.15, rz), (2.25, 0.28, 0.04), "WoodWarm", s, bevel=0.006)
        for k in range(7):
            kx = -0.22 + k * 0.31
            if (k + r_idx) % 2 == 0:
                add_cylinder(f"Int_Jar_{r_idx}_{k}", (kx, 2.15, rz + 0.11), 0.055, 0.055, 0.18, "JarCoffee" if k % 3 == 0 else "JarAmber", s, segments=14)
                add_cylinder(f"Int_JarLid_{r_idx}_{k}", (kx, 2.15, rz + 0.21), 0.060, 0.060, 0.025, "SignGold", s, segments=14)
            else:
                add_cylinder(f"Int_Cup_{r_idx}_{k}", (kx, 2.15, rz + 0.065), 0.042, 0.048, 0.095, "CupWhite", s, segments=14)

    # Dua lampu gantung hangat menyala di dalam warung
    for idx, lx in enumerate((0.15, 1.35)):
        ly = 1.05
        cord_top = GF_TOP - 0.02
        lamp_z = SLAB_Z_TOP + 2.38
        add_cylinder(f"Int_LampCord_{idx}", (lx, ly, 0.5 * (cord_top + lamp_z)), 0.008, 0.008, cord_top - lamp_z, "IronDark", s, segments=8)
        add_cylinder(f"Int_LampShade_{idx}", (lx, ly, lamp_z), 0.19, 0.06, 0.16, "IronDark", s, segments=18)
        add_sphere(f"Int_LampBulb_{idx}", (lx, ly, lamp_z - 0.05), 0.068, "WarmBulb", s, subdivisions=2)

        # Cahaya point hangat yang menyinari interior & keluar dari etalase
        ld = bpy.data.lights.new(name=f"Int_PointLight_{idx}", type="POINT")
        ld.energy = 260.0
        ld.color = (1.0, 0.68, 0.30)
        ld.shadow_soft_size = 0.22
        lo = bpy.data.objects.new(name=f"Int_PointLight_{idx}", object_data=ld)
        lo.location = (lx, ly, lamp_z - 0.14)
        link_obj(lo, s)


# ==============================================================================
# PENCAHAYAAN, LANGIT BIRU, KAMERA & PENGATURAN RENDER
# ==============================================================================

def setup_world():
    """Langit biru jenuh bersih dengan gradien vertikal (horizon terang -> zenit biru)."""
    world = bpy.data.worlds.new("Sky_World")
    bpy.context.scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    out.location = (550, 0)
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.location = (280, 0)
    bg.inputs["Strength"].default_value = 1.25

    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-580, 0)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-380, 0)
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-100, 40)
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.58, 0.80, 1.0, 1.0)     # Horizon biru muda cerah
    e_mid = ramp.color_ramp.elements.new(0.28)
    e_mid.color = (0.19, 0.52, 0.96, 1.0)
    ramp.color_ramp.elements[-1].position = 0.85
    ramp.color_ramp.elements[-1].color = (0.05, 0.24, 0.78, 1.0)   # Zenit biru jenuh

    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def setup_lights():
    """Matahari hangat samping-atas dengan bayangan lembut + fill ambient langit halus."""
    sun_data = bpy.data.lights.new(name="Sun_Key", type="SUN")
    sun_data.energy = 4.2
    sun_data.color = (1.0, 0.90, 0.72)
    sun_data.angle = math.radians(3.2)   # Bayangan lembut
    sun_obj = bpy.data.objects.new(name="Sun_Key", object_data=sun_data)
    sun_obj.location = (8.0, -9.0, 12.0)
    # Arah dari kanan-depan-atas menyinari fasad depan dan balkon dengan kontras 3/4
    sun_obj.rotation_euler = Euler((math.radians(48.0), math.radians(14.0), math.radians(36.0)), "XYZ")
    link_obj(sun_obj, "00_Scene")

    # Fill halus dari arah langit kiri-depan agar bayangan tidak hitam pekat
    fill_data = bpy.data.lights.new(name="Sky_Fill", type="AREA")
    fill_data.energy = 140.0
    fill_data.color = (0.64, 0.82, 1.0)
    fill_data.size = 10.0
    fill_obj = bpy.data.objects.new(name="Sky_Fill", object_data=fill_data)
    fill_obj.location = (-10.0, -8.5, 6.5)
    direction = Vector((0.0, 1.5, 3.2)) - fill_obj.location
    fill_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    link_obj(fill_obj, "00_Scene")


def setup_camera():
    """Kamera vertikal 1080x1920, sudut 3/4 agak rendah dari seberang jalan."""
    cam_data = bpy.data.cameras.new(name="Main_Camera")
    cam_data.lens = 31.0
    cam_data.clip_start = 0.1
    cam_data.clip_end = 150.0
    cam_obj = bpy.data.objects.new(name="Main_Camera", object_data=cam_data)
    cam_obj.location = Vector((-7.65, -13.10, 2.35))
    target = Vector((0.10, 0.90, 3.80))
    cam_obj.rotation_euler = (target - cam_obj.location).to_track_quat("-Z", "Y").to_euler()
    link_obj(cam_obj, "00_Scene")
    bpy.context.scene.camera = cam_obj


def configure_render(cycles_test, output_path):
    """Mengatur resolusi, mesin render (Eevee Next default / Cycles test), dan manajemen warna."""
    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = output_path
    scene.render.resolution_percentage = 100

    # Color management AgX untuk warna jenuh bersih
    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = -0.15

    if cycles_test:
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = 48
        scene.cycles.use_denoising = False
        scene.render.resolution_x = 540
        scene.render.resolution_y = 960
    else:
        # Blender 4.2.9 LTS memakai BLENDER_EEVEE_NEXT
        try:
            scene.render.engine = "BLENDER_EEVEE_NEXT"
        except Exception:
            scene.render.engine = "BLENDER_EEVEE"
        scene.render.resolution_x = 1080
        scene.render.resolution_y = 1920
        if hasattr(scene.eevee, "taa_render_samples"):
            scene.eevee.taa_render_samples = 64
        if hasattr(scene.eevee, "use_raytracing"):
            scene.eevee.use_raytracing = True


# ==============================================================================
# EKSEKUSI UTAMA
# ==============================================================================

def build_scene():
    clear_scene()
    init_collections()
    build_materials()
    build_tahap_01_lahan()
    build_tahap_02_fondasi()
    build_tahap_03_lantai_bawah()
    build_tahap_04_lantai_atas()
    build_tahap_05_atap()
    build_tahap_06_detail()
    build_tahap_07_interior()
    setup_world()
    setup_lights()
    setup_camera()


def main():
    tahap, cycles_test, output_path = parse_args()
    build_scene()

    if tahap is not None:
        atur_tahap(tahap)
    else:
        atur_tahap(len(STAGE_NAMES))

    configure_render(cycles_test, output_path)
    print(f"[INFO] Render tahap={tahap or 'SEMUA'} | engine={bpy.context.scene.render.engine} | output={output_path}")
    bpy.ops.render.render(write_still=True)
    print("[SELESAI] Render berhasil disimpan:", output_path)


if __name__ == "__main__":
    main()