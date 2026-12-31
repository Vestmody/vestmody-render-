#!/usr/bin/env python3
"""
Bank Material PBR Prosedural (15 Material) + Papan Contoh Still — Blender 4.2.9 LTS
Headless: blender -b --python bank_material_pbr.py

Dapat diimpor oleh scene Blender lain tanpa memicu render:
    from bank_material_pbr import MATERIAL_BANK, build_all_materials, buat_material_kayu_papan

CLI flag:
    --cycles-test    Render cepat Cycles CPU 540x960 untuk uji lokal.
    --output PATH    Override path file PNG keluaran.
"""

import math
import os
import random
import sys

import bmesh
import bpy
from mathutils import Euler, Vector

# ==============================================================================
# KONFIGURASI GLOBAL & SEED DETERMINISTIK
# ==============================================================================

SEED = 42029
RNG = random.Random(SEED)

# Dictionary publik yang menampung seluruh 15 material (nama_key -> bpy.types.Material)
MATERIAL_BANK = {}


# ==============================================================================
# UTILITAS NODE SHADER (BLENDER 4.2.9 LTS SAFE)
# ==============================================================================

def _set_bsdf(bsdf, name, value):
    if name in bsdf.inputs:
        bsdf.inputs[name].default_value = value


def _new_material(name):
    """Membuat material kosong dengan Principled BSDF & Output siap pakai."""
    existing = bpy.data.materials.get(name)
    if existing is not None:
        bpy.data.materials.remove(existing, do_unlink=True)
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (720, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (380, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat, nt, bsdf


def _coord_mapping(nt, scale=(1.0, 1.0, 1.0), coord_type="Object", rotation=(0.0,0.0,0.0)):
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-960, 0)
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.location = (-760, 0)
    mp.inputs["Scale"].default_value = scale
    mp.inputs["Rotation"].default_value = rotation
    nt.links.new(tc.outputs[coord_type], mp.inputs["Vector"])
    return tc, mp


def _add_bump(nt, bsdf, height_socket, strength=0.18, distance=0.02, normal_in=None, loc=(140, -240)):
    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = loc
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = distance
    nt.links.new(height_socket, bump.inputs["Height"])
    if normal_in is not None:
        nt.links.new(normal_in, bump.inputs["Normal"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return bump


def _add_ramp(nt, fac_socket, stops, loc=(-100, 120)):
    """stops: list of (pos, (r, g, b, a))."""
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = loc
    cr = ramp.color_ramp
    cr.elements[0].position = stops[0][0]
    cr.elements[0].color = stops[0][1]
    cr.elements[1].position = stops[-1][0]
    cr.elements[1].color = stops[-1][1]
    for pos, col in stops[1:-1]:
        e = cr.elements.new(pos)
        e.color = col
    nt.links.new(fac_socket, ramp.inputs["Fac"])
    return ramp


def _register(key, mat):
    MATERIAL_BANK[key] = mat
    return mat


# ==============================================================================
# 15 MODUL MATERIAL PBR PROSEDURAL (REUSABLE)
# ==============================================================================

def buat_material_kayu_papan():
    """1. Kayu papan: serat memanjang wave+noise, mata kayu sesekali, roughness ikut serat."""
    mat, nt, bsdf = _new_material("Mat_KayuPapan")
    _, mp = _coord_mapping(nt, (3.2, 0.75, 3.2))

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-540, -140)
    noise.inputs["Scale"].default_value = 6.5
    noise.inputs["Detail"].default_value = 6.0
    noise.inputs["Roughness"].default_value = 0.55
    nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])

    knot = nt.nodes.new("ShaderNodeTexVoronoi")
    knot.location = (-540, 220)
    knot.inputs["Scale"].default_value = 2.6
    nt.links.new(mp.outputs["Vector"], knot.inputs["Vector"])

    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.location = (-340, 80)
    wave.wave_type = "BANDS"
    wave.bands_direction = "X"
    wave.inputs["Scale"].default_value = 3.4
    wave.inputs["Distortion"].default_value = 14.0
    wave.inputs["Detail"].default_value = 2.2
    wave.inputs["Detail Scale"].default_value = 2.6
    nt.links.new(mp.outputs["Vector"], wave.inputs["Vector"])

    # Campur wave + noise + sedikit mata kayu
    mix_knot = nt.nodes.new("ShaderNodeMix")
    mix_knot.data_type = "FLOAT"
    mix_knot.location = (-180, 120)
    mix_knot.inputs["Factor"].default_value = 0.22
    nt.links.new(wave.outputs["Fac"], mix_knot.inputs["A"])
    nt.links.new(knot.outputs["Distance"], mix_knot.inputs["B"])

    ramp = _add_ramp(nt, mix_knot.outputs["Result"], [
        (0.15, (0.16, 0.06, 0.015, 1.0)),
        (0.52, (0.42, 0.18, 0.05, 1.0)),
        (0.86, (0.62, 0.32, 0.10, 1.0)),
    ], loc=(0, 160))
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])

    rough_map = nt.nodes.new("ShaderNodeMapRange")
    rough_map.location = (60, -40)
    rough_map.inputs["To Min"].default_value = 0.34
    rough_map.inputs["To Max"].default_value = 0.62
    nt.links.new(wave.outputs["Fac"], rough_map.inputs["Value"])
    nt.links.new(rough_map.outputs["Result"], bsdf.inputs["Roughness"])

    _set_bsdf(bsdf, "Coat Weight", 0.16)
    _set_bsdf(bsdf, "Coat Roughness", 0.32)
    _add_bump(nt, bsdf, mix_knot.outputs["Result"], strength=0.14, distance=0.01)
    return _register("kayu_papan", mat)


def buat_material_kayu_lapuk():
    """2. Kayu tua lapuk: serat retak, warna abu-cokelat, bump kasar."""
    mat, nt, bsdf = _new_material("Mat_KayuLapuk")
    _, mp = _coord_mapping(nt, (4.2, 0.85, 4.2))

    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.location = (-460, 140)
    wave.wave_type = "BANDS"
    wave.bands_direction = "X"
    wave.inputs["Scale"].default_value = 8.5
    wave.inputs["Distortion"].default_value = 7.5
    wave.inputs["Detail"].default_value = 8.0
    nt.links.new(mp.outputs["Vector"], wave.inputs["Vector"])

    crack = nt.nodes.new("ShaderNodeTexVoronoi")
    crack.location = (-460, -140)
    crack.feature = "DISTANCE_TO_EDGE"
    crack.inputs["Scale"].default_value = 4.5
    nt.links.new(mp.outputs["Vector"], crack.inputs["Vector"])

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-460, -340)
    noise.inputs["Scale"].default_value = 18.0
    noise.inputs["Detail"].default_value = 10.0
    nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "FLOAT"
    mix.location = (-200, 40)
    mix.inputs["Factor"].default_value = 0.38
    nt.links.new(wave.outputs["Fac"], mix.inputs["A"])
    nt.links.new(crack.outputs["Distance"], mix.inputs["B"])

    ramp = _add_ramp(nt, mix.outputs["Result"], [
        (0.10, (0.07, 0.055, 0.04, 1.0)),
        (0.45, (0.20, 0.16, 0.12, 1.0)),
        (0.82, (0.36, 0.31, 0.25, 1.0)),
    ], loc=(10, 150))
    crack_dark = _add_ramp(nt, crack.outputs["Distance"], [
        (0.0, (0.05, 0.04, 0.03, 1.0)),
        (0.10, (0.05, 0.04, 0.03, 1.0)),
        (0.22, (1.0, 1.0, 1.0, 1.0)),
    ], loc=(10, -60))
    crack_dark.color_ramp.interpolation = "CONSTANT"
    mul = nt.nodes.new("ShaderNodeMix")
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.location = (190, 150)
    mul.inputs["Factor"].default_value = 1.0
    nt.links.new(ramp.outputs["Color"], mul.inputs["A"])
    nt.links.new(crack_dark.outputs["Color"], mul.inputs["B"])
    nt.links.new(mul.outputs["Result"], bsdf.inputs["Base Color"])

    _set_bsdf(bsdf, "Roughness", 0.92)
    _add_bump(nt, bsdf, mix.outputs["Result"], strength=0.65, distance=0.035)
    return _register("kayu_lapuk", mat)


def buat_material_batu_alam():
    """3. Batu alam: voronoi+noise, permukaan tidak rata, lumut hijau di celah bawah."""
    mat, nt, bsdf = _new_material("Mat_BatuAlam")
    _, mp = _coord_mapping(nt, (3.2, 3.2, 3.2))

    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.location = (-520, 140)
    vor.feature = "DISTANCE_TO_EDGE"
    vor.inputs["Scale"].default_value = 4.6
    nt.links.new(mp.outputs["Vector"], vor.inputs["Vector"])

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-520, -120)
    noise.inputs["Scale"].default_value = 11.0
    noise.inputs["Detail"].default_value = 9.0
    noise.inputs["Roughness"].default_value = 0.72
    nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])

    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-520, -340)
    nt.links.new(mp.outputs["Vector"], sep.inputs["Vector"])

    # Mask lumut kuat di celah dan bagian bawah
    moss_z = nt.nodes.new("ShaderNodeMapRange")
    moss_z.location = (-300, -320)
    moss_z.inputs["From Min"].default_value = -0.35
    moss_z.inputs["From Max"].default_value = 0.45
    moss_z.inputs["To Min"].default_value = 1.0
    moss_z.inputs["To Max"].default_value = 0.0
    nt.links.new(sep.outputs["Z"], moss_z.inputs["Value"])

    stone_ramp = _add_ramp(nt, noise.outputs["Fac"], [
        (0.18, (0.055, 0.06, 0.07, 1.0)),
        (0.50, (0.16, 0.17, 0.18, 1.0)),
        (0.82, (0.34, 0.33, 0.31, 1.0)),
    ], loc=(-220, 160))
    # Lumut: bercak noise tidak beraturan, hanya di celah voronoi + bagian bawah
    moss_noise = nt.nodes.new("ShaderNodeTexNoise")
    moss_noise.location = (-520, -520)
    moss_noise.inputs["Scale"].default_value = 5.0
    moss_noise.inputs["Detail"].default_value = 7.0
    nt.links.new(mp.outputs["Vector"], moss_noise.inputs["Vector"])
    moss_patch = _add_ramp(nt, moss_noise.outputs["Fac"], [
        (0.52, (0.0, 0.0, 0.0, 1.0)),
        (0.66, (1.0, 1.0, 1.0, 1.0)),
    ], loc=(-300, -520))
    crevice = nt.nodes.new("ShaderNodeMapRange")
    crevice.location = (-300, -660)
    crevice.inputs["From Min"].default_value = 0.0
    crevice.inputs["From Max"].default_value = 0.35
    crevice.inputs["To Min"].default_value = 1.0
    crevice.inputs["To Max"].default_value = 0.15
    nt.links.new(vor.outputs["Distance"], crevice.inputs["Value"])
    moss_mul1 = nt.nodes.new("ShaderNodeMath")
    moss_mul1.operation = "MULTIPLY"
    moss_mul1.location = (-80, -520)
    nt.links.new(moss_patch.outputs["Color"], moss_mul1.inputs[0])
    nt.links.new(crevice.outputs["Result"], moss_mul1.inputs[1])
    moss_mul2 = nt.nodes.new("ShaderNodeMath")
    moss_mul2.operation = "MULTIPLY"
    moss_mul2.location = (60, -420)
    nt.links.new(moss_mul1.outputs["Value"], moss_mul2.inputs[0])
    nt.links.new(moss_z.outputs["Result"], moss_mul2.inputs[1])

    mix_moss = nt.nodes.new("ShaderNodeMix")
    mix_moss.data_type = "RGBA"
    mix_moss.location = (80, 140)
    mix_moss.inputs["B"].default_value = (0.03, 0.28, 0.02, 1.0)
    nt.links.new(moss_mul2.outputs["Value"], mix_moss.inputs["Factor"])
    nt.links.new(stone_ramp.outputs["Color"], mix_moss.inputs["A"])
    nt.links.new(mix_moss.outputs["Result"], bsdf.inputs["Base Color"])

    _set_bsdf(bsdf, "Roughness", 0.86)
    bump_mix = nt.nodes.new("ShaderNodeMath")
    bump_mix.operation = "MULTIPLY_ADD"
    bump_mix.location = (-160, -140)
    bump_mix.inputs[1].default_value = 0.55
    nt.links.new(vor.outputs["Distance"], bump_mix.inputs[0])
    nt.links.new(noise.outputs["Fac"], bump_mix.inputs[2])
    _add_bump(nt, bsdf, bump_mix.outputs["Value"], strength=0.7, distance=0.04)
    return _register("batu_alam", mat)


def buat_material_bata_merah():
    """4. Bata merah: brick texture dengan mortar, variasi warna per bata, bump mortar tenggelam."""
    mat, nt, bsdf = _new_material("Mat_BataMerah")
    # Rotasi X 90: sumbu Y tekstur brick mengikuti Z dunia -> baris bata horizontal di muka dinding
    _, mp = _coord_mapping(nt, (1.5, 1.5, 1.5), rotation=(math.radians(90), 0, 0))

    brick = nt.nodes.new("ShaderNodeTexBrick")
    brick.location = (-440, 140)
    brick.offset = 0.5
    brick.inputs["Color1"].default_value = (0.48, 0.075, 0.02, 1.0)
    brick.inputs["Color2"].default_value = (0.30, 0.045, 0.015, 1.0)
    brick.inputs["Mortar"].default_value = (0.52, 0.47, 0.38, 1.0)
    brick.inputs["Scale"].default_value = 3.0
    brick.inputs["Mortar Size"].default_value = 0.018
    brick.inputs["Mortar Smooth"].default_value = 0.05
    brick.inputs["Brick Width"].default_value = 0.55
    brick.inputs["Row Height"].default_value = 0.24
    brick.inputs["Bias"].default_value = -0.25
    nt.links.new(mp.outputs["Vector"], brick.inputs["Vector"])

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-440, -180)
    noise.inputs["Scale"].default_value = 22.0
    noise.inputs["Detail"].default_value = 8.0
    nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])

    # Variasi warna per bata + noda noise di atas pola brick
    var_mix = nt.nodes.new("ShaderNodeMix")
    var_mix.data_type = "RGBA"
    var_mix.blend_type = "MULTIPLY"
    var_mix.location = (-120, 140)
    var_mix.inputs["Factor"].default_value = 0.55
    nt.links.new(brick.outputs["Color"], var_mix.inputs["A"])
    nt.links.new(noise.outputs["Color"], var_mix.inputs["B"])
    nt.links.new(var_mix.outputs["Result"], bsdf.inputs["Base Color"])
    _set_bsdf(bsdf, "Roughness", 0.88)

    inv = nt.nodes.new("ShaderNodeMath")
    inv.operation = "SUBTRACT"
    inv.location = (-180, -140)
    inv.inputs[0].default_value = 1.0
    nt.links.new(brick.outputs["Fac"], inv.inputs[1])

    mix_b = nt.nodes.new("ShaderNodeMath")
    mix_b.operation = "MULTIPLY_ADD"
    mix_b.location = (0, -180)
    mix_b.inputs[1].default_value = 0.20
    nt.links.new(noise.outputs["Fac"], mix_b.inputs[0])
    nt.links.new(inv.outputs["Value"], mix_b.inputs[2])
    _add_bump(nt, bsdf, mix_b.outputs["Value"], strength=0.45, distance=0.025)
    return _register("bata_merah", mat)


def buat_material_plester_dinding():
    """5. Plester dinding: noise sangat halus, noda air tipis di bawah, krem hangat."""
    mat, nt, bsdf = _new_material("Mat_PlesterDinding")
    _, mp = _coord_mapping(nt, (4.0, 4.0, 4.0))

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-480, 120)
    noise.inputs["Scale"].default_value = 3.0
    noise.inputs["Detail"].default_value = 8.0
    noise.inputs["Roughness"].default_value = 0.62
    nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])

    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-480, -140)
    nt.links.new(mp.outputs["Vector"], sep.inputs["Vector"])

    stain_map = nt.nodes.new("ShaderNodeMapRange")
    stain_map.location = (-260, -140)
    stain_map.inputs["From Min"].default_value = -0.75
    stain_map.inputs["From Max"].default_value = 0.25
    stain_map.inputs["To Min"].default_value = 0.68
    stain_map.inputs["To Max"].default_value = 0.0
    nt.links.new(sep.outputs["Z"], stain_map.inputs["Value"])

    base_ramp = _add_ramp(nt, noise.outputs["Fac"], [
        (0.22, (0.68, 0.54, 0.36, 1.0)),
        (0.55, (0.84, 0.71, 0.52, 1.0)),
        (0.85, (0.93, 0.82, 0.64, 1.0)),
    ], loc=(-180, 160))

    mix_stain = nt.nodes.new("ShaderNodeMix")
    mix_stain.data_type = "RGBA"
    mix_stain.location = (90, 140)
    mix_stain.inputs["B"].default_value = (0.42, 0.34, 0.22, 1.0)
    nt.links.new(stain_map.outputs["Result"], mix_stain.inputs["Factor"])
    nt.links.new(base_ramp.outputs["Color"], mix_stain.inputs["A"])
    nt.links.new(mix_stain.outputs["Result"], bsdf.inputs["Base Color"])

    _set_bsdf(bsdf, "Roughness", 0.76)
    _add_bump(nt, bsdf, noise.outputs["Fac"], strength=0.09, distance=0.01)
    return _register("plester_dinding", mat)


def buat_material_genteng():
    """6. Genteng tanah liat: baris melengkung wave/bump, variasi oranye-cokelat, lumut tipis."""
    mat, nt, bsdf = _new_material("Mat_Genteng")
    _, mp = _coord_mapping(nt, (2.4, 2.4, 2.4), rotation=(math.radians(90), 0, 0))

    wave_x = nt.nodes.new("ShaderNodeTexWave")
    wave_x.location = (-500, 160)
    wave_x.wave_type = "BANDS"
    wave_x.bands_direction = "X"
    wave_x.wave_profile = "SIN"
    wave_x.inputs["Scale"].default_value = 4.2
    nt.links.new(mp.outputs["Vector"], wave_x.inputs["Vector"])

    wave_y = nt.nodes.new("ShaderNodeTexWave")
    wave_y.location = (-500, -40)
    wave_y.wave_type = "BANDS"
    wave_y.bands_direction = "Y"
    wave_y.wave_profile = "SAW"
    wave_y.inputs["Scale"].default_value = 6.0
    nt.links.new(mp.outputs["Vector"], wave_y.inputs["Vector"])

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-500, -260)
    noise.inputs["Scale"].default_value = 6.0
    noise.inputs["Detail"].default_value = 6.0
    nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])

    col_ramp = _add_ramp(nt, noise.outputs["Fac"], [
        (0.18, (0.36, 0.07, 0.015, 1.0)),
        (0.55, (0.62, 0.15, 0.03, 1.0)),
        (0.88, (0.80, 0.26, 0.06, 1.0)),
    ], loc=(-180, 180))

    moss_ramp = _add_ramp(nt, noise.outputs["Fac"], [
        (0.68, (0.0, 0.0, 0.0, 1.0)),
        (0.86, (0.35, 0.35, 0.35, 1.0)),
    ], loc=(-180, -260))

    mix_col = nt.nodes.new("ShaderNodeMix")
    mix_col.data_type = "RGBA"
    mix_col.location = (110, 140)
    mix_col.inputs["B"].default_value = (0.14, 0.32, 0.06, 1.0)
    nt.links.new(moss_ramp.outputs["Color"], mix_col.inputs["Factor"])
    nt.links.new(col_ramp.outputs["Color"], mix_col.inputs["A"])
    # Shading alur: lembah kolom + bayangan bawah tiap baris genteng
    groove = _add_ramp(nt, wave_x.outputs["Fac"], [
        (0.0, (0.28, 0.28, 0.28, 1.0)),
        (0.45, (1.0, 1.0, 1.0, 1.0)),
        (1.0, (0.45, 0.45, 0.45, 1.0)),
    ], loc=(-180, 340))
    row_shade = _add_ramp(nt, wave_y.outputs["Fac"], [
        (0.0, (0.30, 0.30, 0.30, 1.0)),
        (0.25, (1.0, 1.0, 1.0, 1.0)),
    ], loc=(-180, -420))
    shade_mul = nt.nodes.new("ShaderNodeMix")
    shade_mul.data_type = "RGBA"
    shade_mul.blend_type = "MULTIPLY"
    shade_mul.location = (260, 140)
    shade_mul.inputs["Factor"].default_value = 1.0
    nt.links.new(mix_col.outputs["Result"], shade_mul.inputs["A"])
    nt.links.new(groove.outputs["Color"], shade_mul.inputs["B"])
    shade_mul2 = nt.nodes.new("ShaderNodeMix")
    shade_mul2.data_type = "RGBA"
    shade_mul2.blend_type = "MULTIPLY"
    shade_mul2.location = (300, 40)
    shade_mul2.inputs["Factor"].default_value = 1.0
    nt.links.new(shade_mul.outputs["Result"], shade_mul2.inputs["A"])
    nt.links.new(row_shade.outputs["Color"], shade_mul2.inputs["B"])
    nt.links.new(shade_mul2.outputs["Result"], bsdf.inputs["Base Color"])

    bump_sum = nt.nodes.new("ShaderNodeMath")
    bump_sum.operation = "MULTIPLY_ADD"
    bump_sum.location = (-160, -40)
    bump_sum.inputs[1].default_value = 0.72
    nt.links.new(wave_x.outputs["Fac"], bump_sum.inputs[0])
    nt.links.new(wave_y.outputs["Fac"], bump_sum.inputs[2])

    _set_bsdf(bsdf, "Roughness", 0.56)
    _set_bsdf(bsdf, "Specular IOR Level", 0.45)
    _add_bump(nt, bsdf, bump_sum.outputs["Value"], strength=0.85, distance=0.05)
    return _register("genteng", mat)


def buat_material_kaca_bening():
    """7. Kaca bening: transparan, roughness sangat rendah, pantulan tajam, ketebalan semu."""
    mat, nt, bsdf = _new_material("Mat_KacaBening")
    _set_bsdf(bsdf, "Base Color", (0.88, 0.97, 1.0, 1.0))
    _set_bsdf(bsdf, "Roughness", 0.03)
    _set_bsdf(bsdf, "IOR", 1.50)
    _set_bsdf(bsdf, "Transmission Weight", 0.94)
    _set_bsdf(bsdf, "Alpha", 0.24)
    _set_bsdf(bsdf, "Specular IOR Level", 0.90)
    _set_bsdf(bsdf, "Coat Weight", 0.45)
    _set_bsdf(bsdf, "Coat Roughness", 0.02)
    return _register("kaca_bening", mat)


def buat_material_kaca_buram():
    """8. Kaca buram/etalase: transparan sebagian, roughness sedang, objek belakang samar."""
    mat, nt, bsdf = _new_material("Mat_KacaBuram")
    _, mp = _coord_mapping(nt, (16.0, 16.0, 16.0))
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-400, -120)
    noise.inputs["Scale"].default_value = 35.0
    noise.inputs["Detail"].default_value = 4.0
    nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])

    _set_bsdf(bsdf, "Base Color", (0.82, 0.91, 0.94, 1.0))
    _set_bsdf(bsdf, "Roughness", 0.38)
    _set_bsdf(bsdf, "IOR", 1.48)
    _set_bsdf(bsdf, "Transmission Weight", 0.80)
    _set_bsdf(bsdf, "Alpha", 0.56)
    _set_bsdf(bsdf, "Specular IOR Level", 0.65)
    _add_bump(nt, bsdf, noise.outputs["Fac"], strength=0.05, distance=0.004)
    return _register("kaca_buram", mat)


def buat_material_besi_tua():
    """9. Logam besi tua: abu gelap, karat oranye mask noise, roughness tinggi di karat."""
    mat, nt, bsdf = _new_material("Mat_BesiTua")
    _, mp = _coord_mapping(nt, (4.2, 4.2, 4.2))

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-500, 80)
    noise.inputs["Scale"].default_value = 6.5
    noise.inputs["Detail"].default_value = 10.0
    noise.inputs["Roughness"].default_value = 0.72
    nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])

    rust_mask = _add_ramp(nt, noise.outputs["Fac"], [
        (0.46, (0.0, 0.0, 0.0, 1.0)),
        (0.66, (1.0, 1.0, 1.0, 1.0)),
    ], loc=(-220, 120))

    mix_col = nt.nodes.new("ShaderNodeMix")
    mix_col.data_type = "RGBA"
    mix_col.location = (80, 180)
    mix_col.inputs["A"].default_value = (0.14, 0.15, 0.17, 1.0)  # Besi gelap
    mix_col.inputs["B"].default_value = (0.58, 0.19, 0.04, 1.0)  # Karat oranye
    nt.links.new(rust_mask.outputs["Color"], mix_col.inputs["Factor"])
    nt.links.new(mix_col.outputs["Result"], bsdf.inputs["Base Color"])

    # Metallic: tinggi di besi, rendah di karat
    met_map = nt.nodes.new("ShaderNodeMapRange")
    met_map.location = (80, -20)
    met_map.inputs["To Min"].default_value = 0.94
    met_map.inputs["To Max"].default_value = 0.08
    nt.links.new(rust_mask.outputs["Color"], met_map.inputs["Value"])
    nt.links.new(met_map.outputs["Result"], bsdf.inputs["Metallic"])

    # Roughness: rendah di logam, tinggi di karat
    rgh_map = nt.nodes.new("ShaderNodeMapRange")
    rgh_map.location = (80, -190)
    rgh_map.inputs["To Min"].default_value = 0.30
    rgh_map.inputs["To Max"].default_value = 0.88
    nt.links.new(rust_mask.outputs["Color"], rgh_map.inputs["Value"])
    nt.links.new(rgh_map.outputs["Result"], bsdf.inputs["Roughness"])

    _add_bump(nt, bsdf, noise.outputs["Fac"], strength=0.28, distance=0.015)
    return _register("besi_tua", mat)


def buat_material_seng_gelombang():
    """10. Seng gelombang: gelombang teratur bump+normal, karat tipis, pantulan logam."""
    mat, nt, bsdf = _new_material("Mat_SengGelombang")
    _, mp = _coord_mapping(nt, (5.0, 5.0, 5.0))

    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.location = (-500, 140)
    wave.wave_type = "BANDS"
    wave.bands_direction = "X"
    wave.wave_profile = "SIN"
    wave.inputs["Scale"].default_value = 6.5
    nt.links.new(mp.outputs["Vector"], wave.inputs["Vector"])

    rust_n = nt.nodes.new("ShaderNodeTexNoise")
    rust_n.location = (-500, -120)
    rust_n.inputs["Scale"].default_value = 7.0
    rust_n.inputs["Detail"].default_value = 8.0
    nt.links.new(mp.outputs["Vector"], rust_n.inputs["Vector"])

    rust_mask = _add_ramp(nt, rust_n.outputs["Fac"], [
        (0.58, (0.0, 0.0, 0.0, 1.0)),
        (0.76, (0.75, 0.75, 0.75, 1.0)),
    ], loc=(-220, -120))

    mix_col = nt.nodes.new("ShaderNodeMix")
    mix_col.data_type = "RGBA"
    mix_col.location = (80, 140)
    mix_col.inputs["A"].default_value = (0.64, 0.67, 0.71, 1.0)
    mix_col.inputs["B"].default_value = (0.50, 0.21, 0.06, 1.0)
    nt.links.new(rust_mask.outputs["Color"], mix_col.inputs["Factor"])
    nt.links.new(mix_col.outputs["Result"], bsdf.inputs["Base Color"])

    _set_bsdf(bsdf, "Metallic", 0.88)
    _set_bsdf(bsdf, "Roughness", 0.34)
    _add_bump(nt, bsdf, wave.outputs["Fac"], strength=0.42, distance=0.028)
    return _register("seng_gelombang", mat)


def buat_material_aspal():
    """11. Aspal jalan: noise kasar hitam-abu, kerikil kecil terang, retakan halus."""
    mat, nt, bsdf = _new_material("Mat_Aspal")
    _, mp = _coord_mapping(nt, (8.0, 8.0, 8.0))

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-520, 140)
    noise.inputs["Scale"].default_value = 18.0
    noise.inputs["Detail"].default_value = 10.0
    noise.inputs["Roughness"].default_value = 0.78
    nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])

    speck = nt.nodes.new("ShaderNodeTexVoronoi")
    speck.location = (-520, -80)
    speck.inputs["Scale"].default_value = 30.0
    nt.links.new(mp.outputs["Vector"], speck.inputs["Vector"])

    crack = nt.nodes.new("ShaderNodeTexVoronoi")
    crack.location = (-520, -280)
    crack.feature = "DISTANCE_TO_EDGE"
    crack.inputs["Scale"].default_value = 0.9
    nt.links.new(mp.outputs["Vector"], crack.inputs["Vector"])

    base_r = _add_ramp(nt, noise.outputs["Fac"], [
        (0.25, (0.025, 0.027, 0.032, 1.0)),
        (0.75, (0.14, 0.145, 0.155, 1.0)),
    ], loc=(-220, 160))

    sp_mask = _add_ramp(nt, speck.outputs["Distance"], [
        (0.0, (0.65, 0.65, 0.65, 1.0)),
        (0.28, (0.0, 0.0, 0.0, 1.0)),
    ], loc=(-220, -80))

    mix_c = nt.nodes.new("ShaderNodeMix")
    mix_c.data_type = "RGBA"
    mix_c.location = (80, 140)
    mix_c.inputs["B"].default_value = (0.55, 0.54, 0.52, 1.0)
    nt.links.new(sp_mask.outputs["Color"], mix_c.inputs["Factor"])
    nt.links.new(base_r.outputs["Color"], mix_c.inputs["A"])
    crack_dark = _add_ramp(nt, crack.outputs["Distance"], [
        (0.0, (0.02, 0.02, 0.02, 1.0)),
        (0.06, (0.02, 0.02, 0.02, 1.0)),
        (0.16, (1.0, 1.0, 1.0, 1.0)),
    ], loc=(80, -80))
    crack_dark.color_ramp.interpolation = "CONSTANT"
    mul = nt.nodes.new("ShaderNodeMix")
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.location = (240, 140)
    mul.inputs["Factor"].default_value = 1.0
    nt.links.new(mix_c.outputs["Result"], mul.inputs["A"])
    nt.links.new(crack_dark.outputs["Color"], mul.inputs["B"])
    nt.links.new(mul.outputs["Result"], bsdf.inputs["Base Color"])

    _set_bsdf(bsdf, "Roughness", 0.92)
    b_mix = nt.nodes.new("ShaderNodeMath")
    b_mix.operation = "MULTIPLY_ADD"
    b_mix.location = (-160, -260)
    b_mix.inputs[1].default_value = 0.35
    nt.links.new(crack.outputs["Distance"], b_mix.inputs[0])
    nt.links.new(noise.outputs["Fac"], b_mix.inputs[2])
    _add_bump(nt, bsdf, b_mix.outputs["Value"], strength=0.35, distance=0.018)
    return _register("aspal", mat)


def buat_material_pasir_pantai():
    """12. Pasir pantai: noise halus krem, kilau butiran sesekali, sisi basah lebih gelap."""
    mat, nt, bsdf = _new_material("Mat_PasirPantai")
    _, mp = _coord_mapping(nt, (5.5, 5.5, 5.5))

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-520, 140)
    noise.inputs["Scale"].default_value = 55.0
    noise.inputs["Detail"].default_value = 9.0
    nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])

    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-520, -100)
    nt.links.new(mp.outputs["Vector"], sep.inputs["Vector"])

    wet_grad = nt.nodes.new("ShaderNodeMapRange")
    wet_grad.location = (-280, -100)
    wet_grad.inputs["From Min"].default_value = -0.8
    wet_grad.inputs["From Max"].default_value = 0.6
    wet_grad.inputs["To Min"].default_value = 1.0
    wet_grad.inputs["To Max"].default_value = 0.0
    nt.links.new(sep.outputs["X"], wet_grad.inputs["Value"])

    sand_dry = _add_ramp(nt, noise.outputs["Fac"], [
        (0.22, (0.62, 0.45, 0.24, 1.0)),
        (0.55, (0.82, 0.64, 0.38, 1.0)),
        (0.85, (0.94, 0.78, 0.52, 1.0)),
    ], loc=(-220, 160))

    mix_wet = nt.nodes.new("ShaderNodeMix")
    mix_wet.data_type = "RGBA"
    mix_wet.location = (80, 160)
    mix_wet.inputs["B"].default_value = (0.30, 0.20, 0.10, 1.0)
    nt.links.new(wet_grad.outputs["Result"], mix_wet.inputs["Factor"])
    nt.links.new(sand_dry.outputs["Color"], mix_wet.inputs["A"])
    nt.links.new(mix_wet.outputs["Result"], bsdf.inputs["Base Color"])

    rgh_map = nt.nodes.new("ShaderNodeMapRange")
    rgh_map.location = (80, -40)
    rgh_map.inputs["To Min"].default_value = 0.78
    rgh_map.inputs["To Max"].default_value = 0.22
    nt.links.new(wet_grad.outputs["Result"], rgh_map.inputs["Value"])
    nt.links.new(rgh_map.outputs["Result"], bsdf.inputs["Roughness"])

    _set_bsdf(bsdf, "Specular IOR Level", 0.62)
    _add_bump(nt, bsdf, noise.outputs["Fac"], strength=0.45, distance=0.015)
    return _register("pasir_pantai", mat)


def buat_material_tanah_rumput():
    """13. Tanah/rumput: hijau jenuh bervariasi noise dengan bercak tanah cokelat."""
    mat, nt, bsdf = _new_material("Mat_TanahRumput")
    _, mp = _coord_mapping(nt, (4.5, 4.5, 4.5))

    patch = nt.nodes.new("ShaderNodeTexNoise")
    patch.location = (-500, 140)
    patch.inputs["Scale"].default_value = 3.2
    patch.inputs["Detail"].default_value = 8.0
    nt.links.new(mp.outputs["Vector"], patch.inputs["Vector"])

    fine = nt.nodes.new("ShaderNodeTexNoise")
    fine.location = (-500, -140)
    fine.inputs["Scale"].default_value = 24.0
    fine.inputs["Detail"].default_value = 8.0
    nt.links.new(mp.outputs["Vector"], fine.inputs["Vector"])

    ramp = _add_ramp(nt, patch.outputs["Fac"], [
        (0.28, (0.28, 0.17, 0.08, 1.0)),  # Bercak tanah cokelat
        (0.46, (0.06, 0.34, 0.05, 1.0)),  # Rumput hijau gelap
        (0.76, (0.16, 0.54, 0.09, 1.0)),  # Rumput hijau cerah
    ], loc=(-160, 140))
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])

    _set_bsdf(bsdf, "Roughness", 0.84)
    _add_bump(nt, bsdf, fine.outputs["Fac"], strength=0.32, distance=0.02)
    return _register("tanah_rumput", mat)


def buat_material_kain_kanopi():
    """14. Kain kanopi garis: garis merah-putih tegas, anyaman halus bump, lipatan lembut."""
    mat, nt, bsdf = _new_material("Mat_KainKanopi")
    _, mp = _coord_mapping(nt, (4.0, 4.0, 4.0))

    stripe = nt.nodes.new("ShaderNodeTexWave")
    stripe.location = (-500, 160)
    stripe.wave_type = "BANDS"
    stripe.bands_direction = "X"
    stripe.inputs["Scale"].default_value = 1.3
    nt.links.new(mp.outputs["Vector"], stripe.inputs["Vector"])

    weave = nt.nodes.new("ShaderNodeTexWave")
    weave.location = (-500, -120)
    weave.wave_type = "BANDS"
    weave.bands_direction = "Y"
    weave.inputs["Scale"].default_value = 48.0
    nt.links.new(mp.outputs["Vector"], weave.inputs["Vector"])

    ramp = _add_ramp(nt, stripe.outputs["Fac"], [
        (0.49, (0.52, 0.012, 0.01, 1.0)),
        (0.51, (0.96, 0.94, 0.90, 1.0)),
    ], loc=(-180, 160))
    ramp.color_ramp.interpolation = "CONSTANT"
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])

    _set_bsdf(bsdf, "Roughness", 0.78)
    _set_bsdf(bsdf, "Sheen Weight", 0.25)
    _add_bump(nt, bsdf, weave.outputs["Fac"], strength=0.14, distance=0.005)
    return _register("kain_kanopi", mat)


def buat_material_plastik_warna():
    """15. Plastik warna: warna jenuh, roughness sedang, highlight lembut, goresan sangat halus."""
    mat, nt, bsdf = _new_material("Mat_PlastikWarna")
    _, mp = _coord_mapping(nt, (8.0, 8.0, 8.0))

    scratch = nt.nodes.new("ShaderNodeTexNoise")
    scratch.location = (-440, -120)
    scratch.inputs["Scale"].default_value = 32.0
    scratch.inputs["Detail"].default_value = 5.0
    nt.links.new(mp.outputs["Vector"], scratch.inputs["Vector"])

    _set_bsdf(bsdf, "Base Color", (0.04, 0.48, 0.88, 1.0))
    _set_bsdf(bsdf, "Roughness", 0.30)
    _set_bsdf(bsdf, "Specular IOR Level", 0.60)
    _set_bsdf(bsdf, "Coat Weight", 0.35)
    _set_bsdf(bsdf, "Coat Roughness", 0.18)
    _add_bump(nt, bsdf, scratch.outputs["Fac"], strength=0.03, distance=0.003)
    return _register("plastik_warna", mat)


def build_all_materials():
    """Membangun dan mendaftarkan seluruh 15 material ke MATERIAL_BANK."""
    MATERIAL_BANK.clear()
    buat_material_kayu_papan()
    buat_material_kayu_lapuk()
    buat_material_batu_alam()
    buat_material_bata_merah()
    buat_material_plester_dinding()
    buat_material_genteng()
    buat_material_kaca_bening()
    buat_material_kaca_buram()
    buat_material_besi_tua()
    buat_material_seng_gelombang()
    buat_material_aspal()
    buat_material_pasir_pantai()
    buat_material_tanah_rumput()
    buat_material_kain_kanopi()
    buat_material_plastik_warna()
    return MATERIAL_BANK


# ==============================================================================
# HELPER GEOMETRI PAPAN CONTOH (MATERIAL BOARD)
# ==============================================================================

def _new_obj(col, name, bm, mat, loc=(0, 0, 0), rot=(0, 0, 0), smooth=True):
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for p in mesh.polygons:
        p.use_smooth = smooth
    obj = bpy.data.objects.new(name, mesh)
    obj.location = loc
    obj.rotation_euler = Euler(rot, "XYZ")
    if mat is not None:
        obj.data.materials.append(mat)
    col.objects.link(obj)
    return obj


def _add_bevel_box(col, name, center, size, mat, bevel=0.03, rot=(0, 0, 0)):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    if bevel > 0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=3, affect="EDGES", clamp_overlap=True)
    return _new_obj(col, name, bm, mat, loc=center, rot=rot, smooth=bevel > 0)


def _add_sphere(col, name, center, radius, mat):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=18, radius=radius)
    return _new_obj(col, name, bm, mat, loc=center, smooth=True)


def _add_corrugated_panel(col, name, center, width, height, mat):
    bm = bmesh.new()
    nx, nz = 40, 12
    amp = 0.045
    verts = []
    for j in range(nz + 1):
        z = -height * 0.5 + height * j / nz
        row = []
        for i in range(nx + 1):
            x = -width * 0.5 + width * i / nx
            y = amp * math.sin(i * 0.85)
            row.append(bm.verts.new((x, y, z)))
        verts.append(row)
    for j in range(nz):
        for i in range(nx):
            bm.faces.new((verts[j][i], verts[j][i + 1], verts[j + 1][i + 1], verts[j + 1][i]))
    return _new_obj(col, name, bm, mat, loc=center, rot=(math.radians(-18), 0, 0), smooth=True)


def _add_label(col, text, loc, mat_text):
    fc = bpy.data.curves.new(f"Lbl_{text}", type="FONT")
    fc.body = text
    fc.align_x = "CENTER"
    fc.align_y = "CENTER"
    fc.size = 0.125
    fc.extrude = 0.008
    obj = bpy.data.objects.new(f"Lbl_{text}", fc)
    obj.location = loc
    obj.rotation_euler = Euler((math.radians(78.0), 0.0, 0.0), "XYZ")
    obj.data.materials.append(mat_text)
    col.objects.link(obj)
    return obj


def _make_simple_mat(name, col, rough=0.6):
    m, _, b = _new_material(name)
    _set_bsdf(b, "Base Color", (*col, 1.0))
    _set_bsdf(b, "Roughness", rough)
    return m


# ==============================================================================
# BANGUN SCENE PAPAN CONTOH MATERIAL (GRID 3x5 VERTIKAL 1080x1920)
# ==============================================================================

def build_material_board():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    build_all_materials()

    col = bpy.data.collections.new("MaterialBoard")
    bpy.context.scene.collection.children.link(col)

    mat_table = _make_simple_mat("Studio_Table", (0.30, 0.15, 0.06), rough=0.58)
    mat_bg = _make_simple_mat("Studio_Backdrop", (0.72, 0.64, 0.52), rough=0.92)
    mat_label = _make_simple_mat("Studio_Label", (0.09, 0.07, 0.06), rough=0.45)
    mat_prop_red = _make_simple_mat("Prop_Red", (0.86, 0.14, 0.08), rough=0.28)
    mat_prop_yel = _make_simple_mat("Prop_Yellow", (0.95, 0.72, 0.08), rough=0.28)

    # Meja kayu berundak miring ringan + latar studio netral hangat
    _add_bevel_box(col, "Backdrop_Floor", (0.0, 1.0, -0.10), (18.0, 18.0, 0.20), mat_bg, bevel=0.0)
    _add_bevel_box(col, "Backdrop_Wall", (0.0, 4.8, 5.5), (18.0, 0.20, 12.0), mat_bg, bevel=0.0)

    # Daftar 15 material berurutan (3 kolom x 5 baris bertingkat)
    items = [
        ("kayu_papan", "1. Kayu Papan", "std"),
        ("kayu_lapuk", "2. Kayu Lapuk", "std"),
        ("batu_alam", "3. Batu Alam", "std"),
        ("bata_merah", "4. Bata Merah", "wall"),
        ("plester_dinding", "5. Plester", "std"),
        ("genteng", "6. Genteng", "slope"),
        ("kaca_bening", "7. Kaca Bening", "glass"),
        ("kaca_buram", "8. Kaca Buram", "glass"),
        ("besi_tua", "9. Besi Tua", "std"),
        ("seng_gelombang", "10. Seng Gelombang", "corr"),
        ("aspal", "11. Aspal", "std"),
        ("pasir_pantai", "12. Pasir Pantai", "std"),
        ("tanah_rumput", "13. Tanah/Rumput", "std"),
        ("kain_kanopi", "14. Kain Kanopi", "std"),
        ("plastik_warna", "15. Plastik Warna", "std"),
    ]

    cols = 3
    col_spacing = 1.48
    row_spacing_y = 0.85
    row_step_z = 0.96

    for idx, (key, label, mode) in enumerate(items):
        r = idx // cols      # 0..4 (depan bawah -> belakang atas)
        c = idx % cols       # 0..2
        cx = (c - 1) * col_spacing
        cy = (r - 2) * row_spacing_y + 0.65
        base_z = r * row_step_z

        # Rak/papan kayu dudukan per baris agar bertingkat rapi
        if c == 1:
            _add_bevel_box(
                col, f"Shelf_{r}", (0.0, cy, base_z - 0.10),
                (col_spacing * 3 + 0.35, 0.95, 0.16), mat_table, bevel=0.015,
            )

        mat = MATERIAL_BANK[key]

        if mode == "wall":
            _add_bevel_box(col, f"Sample_{key}_Wall", (cx, cy, base_z + 0.34), (0.88, 0.18, 0.68), mat, bevel=0.012)
        elif mode == "slope":
            _add_bevel_box(col, f"Sample_{key}_Slope", (cx, cy, base_z + 0.30), (0.88, 0.68, 0.10), mat, bevel=0.012, rot=(math.radians(36), 0, 0))
        elif mode == "glass":
            # Benda berwarna di belakang kaca supaya transparansi & blur terbaca jelas
            prop_m = mat_prop_red if key == "kaca_bening" else mat_prop_yel
            _add_sphere(col, f"BackProp_{key}", (cx, cy + 0.22, base_z + 0.34), 0.22, prop_m)
            _add_bevel_box(col, f"Sample_{key}_Panel", (cx, cy - 0.08, base_z + 0.36), (0.84, 0.05, 0.68), mat, bevel=0.008)
        elif mode == "corr":
            _add_corrugated_panel(col, f"Sample_{key}_Corr", (cx, cy, base_z + 0.36), 0.88, 0.64, mat)
        else:
            # Shader ball + kubus bevel berdampingan
            _add_sphere(col, f"Sample_{key}_Ball", (cx - 0.21, cy, base_z + 0.29), 0.27, mat)
            _add_bevel_box(col, f"Sample_{key}_Cube", (cx + 0.26, cy, base_z + 0.23), (0.38, 0.38, 0.42), mat, bevel=0.032)

        _add_label(col, label, (cx, cy - 0.60, base_z - 0.10), mat_label)

    # Dunia netral terang hangat
    world = bpy.data.worlds.new("Studio_World")
    bpy.context.scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    bg = nt.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.76, 0.84, 0.94, 1.0)
        bg.inputs["Strength"].default_value = 0.75

    # Cahaya matahari samping hangat bayangan lembut
    sun_d = bpy.data.lights.new("Sun_Key", type="SUN")
    sun_d.energy = 3.4
    sun_d.color = (1.0, 0.91, 0.76)
    sun_d.angle = math.radians(4.0)
    sun_o = bpy.data.objects.new("Sun_Key", sun_d)
    sun_o.rotation_euler = Euler((math.radians(52.0), math.radians(10.0), math.radians(38.0)), "XYZ")
    col.objects.link(sun_o)

    # Fill halus dari sisi berlawanan
    fill_d = bpy.data.lights.new("Soft_Fill", type="AREA")
    fill_d.energy = 160.0
    fill_d.color = (0.82, 0.90, 1.0)
    fill_d.size = 6.5
    fill_o = bpy.data.objects.new("Soft_Fill", fill_d)
    fill_o.location = (-4.5, -5.5, 4.2)
    fill_o.rotation_euler = (Vector((0.0, 0.8, 2.0)) - fill_o.location).to_track_quat("-Z", "Y").to_euler()
    col.objects.link(fill_o)

    # Kamera vertikal 1080x1920 menampilkan seluruh grid 3x5 tanpa terpotong
    cam_d = bpy.data.cameras.new("Board_Camera")
    cam_d.lens = 40.0
    cam_o = bpy.data.objects.new("Board_Camera", cam_d)
    cam_o.location = Vector((0.0, -8.7, 3.0))
    cam_o.rotation_euler = (Vector((0.0, 0.75, 2.15)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
    col.objects.link(cam_o)
    bpy.context.scene.camera = cam_o


def parse_args():
    cycles_test = False
    output_path = None
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    i = 0
    while i < len(args):
        if args[i] == "--cycles-test":
            cycles_test = True
            i += 1
        elif args[i] == "--output" and i + 1 < len(args):
            output_path = args[i + 1]
            i += 2
        else:
            i += 1
    if output_path is None:
        tag = "cycles_test" if cycles_test else "eevee"
        output_path = os.path.abspath(f"material_board_{tag}.png")
    return cycles_test, output_path


def configure_render(cycles_test, output_path):
    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = output_path
    scene.render.resolution_percentage = 100
    try:
        scene.view_settings.view_transform = "Standard"
        scene.view_settings.look = "None"
        scene.view_settings.exposure = -0.15
    except Exception:
        pass
    if cycles_test:
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = 64
        scene.cycles.use_denoising = True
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
        if hasattr(scene.eevee, "use_raytracing"):
            scene.eevee.use_raytracing = True


def main():
    cycles_test, output_path = parse_args()
    build_material_board()
    configure_render(cycles_test, output_path)
    print(f"[INFO] Render bank material ({len(MATERIAL_BANK)} material) | engine={bpy.context.scene.render.engine}")
    bpy.ops.render.render(write_still=True)
    print("[SELESAI] Render tersimpan:", output_path)


if __name__ == "__main__":
    main()