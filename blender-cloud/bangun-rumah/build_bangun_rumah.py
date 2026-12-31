#!/usr/bin/env python3
"""
Episode proof: Bangun Rumah dari Awal sampai Akhir (still per tahap).
Gabungan bank materi @vestmody, modul asli TIDAK diubah:
- Set rumah bertahap 7 tahap : ../geometri-rumah-gemini/Bangun_Rumah_asli.py
- Material PBR fix            : ../material-pbr-gemini/bank_material_fix.py
                                (plester dinding, genteng, kayu papan, aspal,
                                 bata merah, tanah rumput)
- Atmosfer sore               : ../atmosfer-gemini/Atmosfer_tes_cycles.py
                                (langit gradasi sore, matahari oranye,
                                 piringan matahari + god ray; mist pass-nya
                                 diganti compositor grading, jarak rumah
                                 dekat jadi kabut jarak tidak dipakai)
- Grading jenuh kartun        : ../motion-grading-gemini/Motion_asli.py
                                (saturasi/vignette/glare; warna langit sore
                                 dipulihkan sesudah grading supaya tetap sore)

Label papan kayu kecil per tahap di trotoar kanan depan, teks diganti per tahap:
1 Lahan, 2 Fondasi, 3 Lantai Bawah, 4 Lantai Atas, 5 Atap, 6 Detail, 7 Selesai.
Kamera 3/4 posisi SAMA semua tahap biar proses naiknya terbaca.

Jalan:
  blender -b --python build_bangun_rumah.py -- --cycles-test
  blender -b --python build_bangun_rumah.py -- --cycles-test --tahap 5
  blender -b --python build_bangun_rumah.py -- --cycles-test --frame 186 \\
      --output still-transisi-tahap4.png
  blender -b --python build_bangun_rumah.py -- --frame-start 1 \\
      --frame-end 40 --output frames
Tanpa --cycles-test: Eevee 1080x1920 (final via GitHub Actions).

Animasi proses: 24 fps, frame 1..480 (20 detik). Tahap 1 tahan 2 detik;
tahap 2..6 masing-masing tumbuh 1,5 detik lalu tahan 1 detik; tahap 7
tumbuh 1,5 detik lalu tahan 4 detik dengan etalase menyala. Transformasi
dihitung analitik per frame dari posisi/skala asli, jadi chunk mana pun
bisa dirender sendiri tanpa bake dan tanpa crossfade plate.
"""
import importlib.util
import math
import os
import sys

import bpy
from mathutils import Euler, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
BANK = os.path.dirname(HERE)  # your_files/

LABELS = ["1. LAHAN", "2. FONDASI", "3. LANTAI BAWAH", "4. LANTAI ATAS",
          "5. ATAP", "6. DETAIL", "7. SELESAI"]
FILES = ["tahap1-lahan", "tahap2-fondasi", "tahap3-lantai-bawah",
         "tahap4-lantai-atas", "tahap5-atap", "tahap6-detail", "tahap7-selesai"]

FPS = 24
FRAME_FIRST = 1
FRAME_LAST = 480
# (frame mulai tumbuh, frame selesai tumbuh, frame akhir tahan) per tahap.
# Tahap 1 sudah ada sejak awal, jadi mulai=selesai=1.
TIMELINE = [
    (1, 1, 48),        # 1 lahan: tahan 2,0 dtk
    (49, 84, 108),     # 2 fondasi: tumbuh 1,5 dtk, tahan 1,0 dtk
    (109, 144, 168),   # 3 lantai bawah
    (169, 204, 228),   # 4 lantai atas
    (229, 264, 288),   # 5 atap
    (289, 324, 348),   # 6 detail
    (349, 384, 480),   # 7 interior/selesai: tahan akhir 4,0 dtk
]
STAGE_COLLECTIONS = [
    "01_Lahan", "02_Fondasi", "03_LantaiBawah", "04_LantaiAtas",
    "05_Atap", "06_Detail", "07_Interior",
]


def load_module(name, rel_path):
    """Muat modul bank; di paket repo modulnya berdampingan dengan script."""
    candidates = [
        os.path.join(HERE, os.path.basename(rel_path)),
        os.path.join(BANK, rel_path),
    ]
    path = next((p for p in candidates if os.path.isfile(p)), candidates[-1])
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def parse_args():
    opts = {
        "tahap": None,
        "cycles_test": False,
        "output": None,
        "frame": None,
        "frame_start": None,
        "frame_end": None,
    }
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    i = 0
    while i < len(args):
        if args[i] == "--tahap" and i + 1 < len(args):
            opts["tahap"] = max(1, min(7, int(args[i + 1]))); i += 2
        elif args[i] == "--cycles-test":
            opts["cycles_test"] = True; i += 1
        elif args[i] in ("--output", "--output-dir") and i + 1 < len(args):
            opts["output"] = os.path.abspath(args[i + 1]); i += 2
        elif args[i] == "--frame" and i + 1 < len(args):
            opts["frame"] = int(args[i + 1]); i += 2
        elif args[i] == "--frame-start" and i + 1 < len(args):
            opts["frame_start"] = int(args[i + 1]); i += 2
        elif args[i] == "--frame-end" and i + 1 < len(args):
            opts["frame_end"] = int(args[i + 1]); i += 2
        else:
            i += 1
    return opts


def swap_materials(bank):
    """Pasang material PBR bank ke objek rumah menurut nama material aslinya."""
    mapping = {
        "WallCream": "plester_dinding",
        "WallWarm": "plester_dinding",
        "RoofTile": "genteng",
        "RoofRidge": "genteng",
        "WoodDark": "kayu_papan",
        "WoodWarm": "kayu_papan",
        "WoodLight": "kayu_papan",
        "Asphalt": "aspal",
        "BrickAccent": "bata_merah",
        "Grass": "tanah_rumput",
    }
    swapped = 0
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        for slot in obj.material_slots:
            if slot.material and slot.material.name in mapping:
                slot.material = bank[mapping[slot.material.name]]
                swapped += 1
    print(f"[INFO] Slot material diganti ke PBR bank: {swapped}")
    # Jendela/lampu jangan meledak: turunkan emisi bola lampu interior.
    bulb = bpy.data.materials.get("WarmBulb")
    if bulb and bulb.use_nodes:
        for n in bulb.node_tree.nodes:
            if n.type == "BSDF_PRINCIPLED" and "Emission Strength" in n.inputs:
                n.inputs["Emission Strength"].default_value = 3.0
    for obj in bpy.data.objects:
        if obj.type == "LIGHT" and obj.name.startswith("Int_PointLight"):
            obj.data.energy = 90.0
    # Aspal bank retaknya terbaca mozaik batu di jalan lebar: haluskan di
    # salinan material episode (modul bank tidak diubah).
    aspal = bank["aspal"].copy()
    aspal.name = "Mat_Aspal_Episode"
    for n in aspal.node_tree.nodes:
        if n.type == "TEX_VORONOI" and getattr(n, "feature", "") == "DISTANCE_TO_EDGE":
            n.inputs["Scale"].default_value = 2.6
        if n.type == "MIX" and "B" in n.inputs and hasattr(n.inputs["B"], "default_value"):
            try:
                if tuple(n.inputs["B"].default_value)[:3] == (0.55, 0.54, 0.52):
                    n.inputs["B"].default_value = (0.30, 0.30, 0.29, 1.0)
            except Exception:
                pass
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        for slot in obj.material_slots:
            if slot.material is bank["aspal"]:
                slot.material = aspal


def simple_mat(name, color, rough=0.7):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    return mat


def build_label_sign(bank):
    """Papan kayu kecil di trotoar kanan depan + teks yang diganti per tahap."""
    col = bpy.data.collections.new("Label_Tahap")
    bpy.context.scene.collection.children.link(col)
    wood = bank["kayu_papan"]
    cream = simple_mat("Label_Teks", (1.0, 0.96, 0.88), 0.5)

    def box(name, loc, size, mat, yaw):
        bpy.ops.mesh.primitive_cube_add(location=loc)
        o = bpy.context.object
        o.name = name
        o.dimensions = size
        o.rotation_euler = Euler((0, 0, yaw), "XYZ")
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        o.data.materials.append(mat)
        for c in list(o.users_collection):
            c.objects.unlink(o)
        col.objects.link(o)
        return o

    yaw = math.radians(-24)  # menghadap kamera 3/4 dari kiri depan
    cx, cy = 1.80, -2.55     # trotoar kanan depan, utuh di frame
    # dua tiang + papan
    for dx in (-0.72, 0.72):
        px = cx + dx * math.cos(yaw)
        py = cy + dx * math.sin(yaw)
        box(f"Label_Tiang_{dx}", (px, py, 0.55), (0.09, 0.09, 1.1), wood, yaw)
    box("Label_Papan", (cx, cy, 1.28), (1.85, 0.08, 0.62), wood, yaw)

    txt_data = bpy.data.curves.new("Label_Teks_Data", type="FONT")
    txt_data.align_x = "CENTER"
    txt_data.align_y = "CENTER"
    txt_data.size = 0.34
    txt_data.extrude = 0.012
    txt = bpy.data.objects.new("Label_Teks", txt_data)
    # di muka papan sisi kamera (-Y lokal papan)
    off = Vector((math.sin(yaw) * 0.055, -math.cos(yaw) * 0.055, 0))
    txt.location = Vector((cx, cy, 1.28)) + off
    txt.rotation_euler = Euler((math.radians(90), 0, yaw), "XYZ")
    txt.data.materials.append(cream)
    col.objects.link(txt)
    return txt


def aim_camera():
    """Kamera 3/4 rapat, posisi sama semua tahap, rumah utuh tidak kepotong."""
    cam = bpy.context.scene.camera
    cam.data.lens = 34.0
    cam.location = Vector((-6.55, -11.9, 2.7))
    target = Vector((0.55, 0.7, 3.55))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()


def _smoothstep(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def _clamp01(x):
    return max(0.0, min(1.0, x))


def stage_at_frame(frame):
    """Tahap yang labelnya tampil: tahap baru sejak frame mulai tumbuh."""
    for idx, (_start, _grown, hold_end) in enumerate(TIMELINE, start=1):
        if frame <= hold_end:
            return idx
    return 7


def capture_stage_objects():
    """Simpan transformasi asli tiap objek tahap sebelum dianimasikan."""
    bpy.context.view_layer.update()
    captured = []
    for stage_idx, col_name in enumerate(STAGE_COLLECTIONS, start=1):
        col = bpy.data.collections.get(col_name)
        if col is None:
            print(f"[WARN] Koleksi tahap tidak ketemu: {col_name}")
            continue
        col.hide_viewport = False
        col.hide_render = False
        objs = list(col.objects)

        def world_bottom(o):
            # Alas dunia dari bounding box tertransformasi. Dimensi lokal
            # menipu buat objek miring (talang silinder panjang terbaca
            # alasnya rendah lalu turun nyasar ke balkon pas transisi).
            try:
                return min((o.matrix_world @ Vector(c)).z for c in o.bound_box)
            except Exception:
                return o.location.z - o.dimensions.z * 0.5

        # Urutan tumbuh: dari alas rendah ke tinggi, lalu belakang ke depan.
        # Delay berdasarkan ketinggian alas di dalam tahap, bukan sekadar
        # urutan: pelat atas/papan/railing yang alasnya tinggi baru muncul
        # sesudah dinding penopangnya naik, jadi tidak melayang duluan.
        objs.sort(key=lambda o: (world_bottom(o), o.location.y, o.location.x, o.name))
        bottoms = [world_bottom(o) for o in objs]
        lo = min(bottoms) if bottoms else 0.0
        hi = max(bottoms) if bottoms else 0.0
        for rank, obj in enumerate(objs):
            bottom = world_bottom(obj)
            if hi - lo > 0.35:
                delay = 0.62 * (bottom - lo) / (hi - lo)
            else:
                delay = 0.42 * rank / max(1, len(objs) - 1) if len(objs) > 1 else 0.0
            captured.append({
                "stage": stage_idx,
                "obj": obj,
                "loc": obj.location.copy(),
                "scale": obj.scale.copy(),
                "bottom": bottom,
                "tilted": (abs(obj.rotation_euler.x) > 0.01
                           or abs(obj.rotation_euler.y) > 0.01),
                "delay": delay,
            })
    print(f"[INFO] Objek tahap tertangkap buat animasi: {len(captured)}")
    return captured


def apply_animation_frame(frame, captured, label_txt):
    """Terapkan keadaan animasi persis di satu frame (chunk-friendly)."""
    frame = max(FRAME_FIRST, min(FRAME_LAST, int(frame)))
    bpy.context.scene.frame_set(frame)

    for item in captured:
        obj = item["obj"]
        stage = item["stage"]
        start, grown, _hold_end = TIMELINE[stage - 1]
        if stage == 1 or frame >= grown:
            progress = 1.0
        elif frame < start:
            progress = 0.0
        else:
            progress = (frame - start + 1) / max(1, grown - start + 1)

        if progress <= 0.0:
            obj.hide_render = True
            obj.hide_viewport = True
            obj.location = item["loc"]
            obj.scale = item["scale"]
            continue

        local = _clamp01((progress - item["delay"]) / 0.38)
        e = _smoothstep(local)
        if e <= 0.001:
            obj.hide_render = True
            obj.hide_viewport = True
            continue

        # Lampu interior baru menyala menjelang tahapnya selesai tumbuh,
        # biar etalase menyala terasa di tahan akhir, bukan bocor duluan.
        if obj.type == "LIGHT" and local < 0.85:
            obj.hide_render = True
            obj.hide_viewport = True
            continue

        obj.hide_render = False
        obj.hide_viewport = False
        if item["tilted"]:
            # Objek miring (genteng, talang, awning): skala Z lokalnya
            # bukan vertikal dunia. Tapak XY hampir penuh sejak muncul,
            # yang tumbuh ketebalan/panjang lokalnya di posisi final
            # sesudah delay ketinggian alas: barisan genteng muncul
            # berurutan talang->bubungan, bukan serpihan melayang di
            # langit dan bukan talang turun nyasar ke balkon.
            f = 0.88 + 0.12 * e
            obj.scale = Vector((item["scale"].x * f,
                                item["scale"].y * f,
                                item["scale"].z * max(e, 0.001)))
            obj.location = item["loc"]
        else:
            # Tumbuh vertikal dari alas objek sendiri: dinding naik dari
            # tumpuannya, bukan melayang, bukan pop, bukan crossfade.
            obj.scale = Vector((item["scale"].x,
                                item["scale"].y,
                                item["scale"].z * max(e, 0.001)))
            loc = item["loc"].copy()
            loc.z = item["bottom"] + (item["loc"].z - item["bottom"]) * e
            obj.location = loc

    # Label papan mengikuti tahap yang sedang tumbuh/ditahan.
    stage = stage_at_frame(frame)
    label_txt.data.body = LABELS[stage - 1]
    label_txt.data.size = 0.30 if len(LABELS[stage - 1]) <= 10 else 0.205

    # Kamera kontinu: orbit kecil + push-in pelan sepanjang 20 detik,
    # tidak frontal diam total, rumah tetap utuh di frame.
    t = _smoothstep((frame - FRAME_FIRST) / max(1, FRAME_LAST - FRAME_FIRST))
    cam = bpy.context.scene.camera
    cam.data.lens = 34.0
    base = Vector((-6.55, -11.9, 2.7))
    target = Vector((0.55, 0.7, 3.40 + 0.25 * t))
    offset = base - Vector((0.55, 0.7, 3.55))
    angle = -0.055 + 0.110 * t
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    rotated = Vector((offset.x * cos_a - offset.y * sin_a,
                      offset.x * sin_a + offset.y * cos_a,
                      offset.z + 0.25 * t))
    cam.location = target + rotated * (1.035 - 0.090 * t)
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.view_layer.update()
    return stage


def restore_static(captured):
    for item in captured:
        item["obj"].location = item["loc"]
        item["obj"].scale = item["scale"]
        item["obj"].hide_render = False
        item["obj"].hide_viewport = False


def _emission_mat(name, color, strength, alpha=1.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (*color, 1.0)
    emit.inputs["Strength"].default_value = strength
    if alpha < 1.0:
        transp = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix = nt.nodes.new("ShaderNodeMixShader")
        mix.inputs["Fac"].default_value = alpha
        nt.links.new(transp.outputs[0], mix.inputs[1])
        nt.links.new(emit.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
        try:
            mat.surface_render_method = "DITHERED"
        except Exception:
            pass
    else:
        nt.links.new(emit.outputs[0], out.inputs["Surface"])
    return mat


def _halo_mat(name, color, strength):
    """Halo matahari gradasi radial: terang di tengah, hilang di tepi."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (*color, 1.0)
    emit.inputs["Strength"].default_value = strength
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sub = nt.nodes.new("ShaderNodeVectorMath")
    sub.operation = "SUBTRACT"
    sub.inputs[1].default_value = (0.5, 0.5, 0.0)
    length = nt.nodes.new("ShaderNodeVectorMath")
    length.operation = "LENGTH"
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.55, 0.55, 0.55, 1.0)
    ramp.color_ramp.elements[1].position = 0.5
    ramp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.interpolation = "EASE"
    nt.links.new(tc.outputs["UV"], sub.inputs[0])
    nt.links.new(sub.outputs["Vector"], length.inputs[0])
    nt.links.new(length.outputs["Value"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mix.inputs["Fac"])
    nt.links.new(transp.outputs[0], mix.inputs[1])
    nt.links.new(emit.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    try:
        mat.surface_render_method = "DITHERED"
    except Exception:
        pass
    return mat


def build_sky_episode():
    """Langit sore episode: gradasi kaya + awan kartun + matahari kecil utuh.

    Ramp atmosfer bawaan pudar dan pita horizonnya keras, piringan
    mataharinya raksasa kepotong. Di sini ramp diganti banyak stop
    (oranye horizon -> pink -> mauve -> biru-ungu zenit, zenit tercapai
    sebelum tepi atas frame) dan awan/matahari ditaruh jauh di arah
    pandang kamera, utuh di frame, tidak menimpa rumah/label.
    Objek langit camera-only: tidak mengubah cahaya/bayangan scene.
    """
    # --- gradasi langit ---
    world = bpy.context.scene.world
    if world and world.use_nodes:
        ramp = next((n for n in world.node_tree.nodes if n.type == "VALTORGB"), None)
        if ramp:
            stops = [
                (0.00, (1.00, 0.42, 0.10, 1.0)),   # horizon oranye hangat
                (0.035, (1.00, 0.56, 0.24, 1.0)),
                (0.09, (0.98, 0.54, 0.40, 1.0)),   # peach pink
                (0.17, (0.74, 0.44, 0.60, 1.0)),   # mauve
                (0.28, (0.40, 0.36, 0.70, 1.0)),   # biru-ungu
                (0.45, (0.15, 0.22, 0.56, 1.0)),   # zenit
            ]
            cr = ramp.color_ramp
            while len(cr.elements) > 2:
                cr.elements.remove(cr.elements[1])
            cr.elements[0].position, cr.elements[0].color = stops[0]
            cr.elements[1].position, cr.elements[1].color = stops[-1]
            for pos, col in stops[1:-1]:
                el = cr.elements.new(pos)
                el.color = col
            cr.interpolation = "EASE"
        bg = next((n for n in world.node_tree.nodes if n.type == "BACKGROUND"), None)
        if bg:
            bg.inputs["Strength"].default_value = 0.85
    sun = bpy.data.objects.get("Atmosfer_Sun")
    if sun and sun.type == "LIGHT":
        sun.data.color = (1.0, 0.62, 0.30)
        sun.data.energy = 4.4
    # matahari rumah bawaan dimatikan, cukup matahari atmosfer + fill
    key = bpy.data.objects.get("Sun_Key")
    if key and key.type == "LIGHT":
        key.data.energy = 0.0

    # --- awan kartun + matahari kecil ---
    col = bpy.data.collections.new("Langit_Episode")
    bpy.context.scene.collection.children.link(col)
    cam_pos = Vector((-6.55, -11.9, 2.7))          # sama dengan aim_camera
    target = Vector((0.55, 0.7, 3.55))
    fwd = (target - cam_pos).normalized()
    right = fwd.cross(Vector((0, 0, 1))).normalized()
    up = right.cross(fwd).normalized()

    def sky_point(right_off, up_off, dist=46.0):
        return cam_pos + fwd * dist + right * right_off + up * up_off

    def camera_only(obj):
        obj.visible_shadow = False
        obj.visible_diffuse = False
        obj.visible_glossy = False
        obj.visible_transmission = False
        obj.visible_volume_scatter = False
        for c in list(obj.users_collection):
            c.objects.unlink(obj)
        col.objects.link(obj)
        return obj

    # emission datar: siluet gumpalan terbaca, jahitan antar bola hilang
    cloud_top = _emission_mat("Awan_Atas", (1.0, 0.48, 0.40), 1.18)
    cloud_low = _emission_mat("Awan_Bawah", (1.0, 0.44, 0.30), 1.10)

    # (right, up, lebar, material) — jauh dari atap tengah & label kanan bawah
    clouds = [
        (-7.8, 13.2, 6.8, cloud_top),   # kiri atas
        (0.4, 15.6, 7.6, cloud_top),    # tengah atas, di atas atap
        (9.0, 6.4, 5.4, cloud_low),     # kanan tengah, di atas pohon
        (-10.0, 9.0, 4.4, cloud_low),    # kiri tengah kecil
    ]
    puffs = [(-0.34, -0.06, 0.34), (-0.15, 0.08, 0.46), (0.05, 0.14, 0.52),
             (0.24, 0.06, 0.44), (0.40, -0.07, 0.30), (-0.02, -0.12, 0.42)]
    for ci, (ro, uo, width, mat) in enumerate(clouds):
        centre = sky_point(ro, uo)
        for pi, (px, pz, pr) in enumerate(puffs):
            loc = centre + right * (px * width) + up * (pz * width * 0.55)
            bpy.ops.mesh.primitive_uv_sphere_add(
                segments=20, ring_count=12, radius=pr * width * 0.62, location=loc)
            o = bpy.context.object
            o.name = f"Awan_{ci}_{pi}"
            o.scale = (1.0, 1.0, 0.58)
            o.rotation_euler = (cam_pos - loc).to_track_quat("-Z", "Y").to_euler()
            o.data.materials.append(mat)
            for p in o.data.polygons:
                p.use_smooth = True
            camera_only(o)

    # bukit jauh siluet: memecah dinding oranye horizon, subjek tetap rumah
    hill_mat = _emission_mat("Bukit_Jauh", (0.20, 0.25, 0.44), 0.72)
    for hi, (ro, uo, rad) in enumerate([(-13.0, -6.1, 8.0), (-5.0, -6.7, 7.0),
                                        (3.0, -6.3, 8.5), (11.0, -6.9, 7.5),
                                        (17.0, -5.9, 8.0)]):
        loc = sky_point(ro, uo, dist=52.0)
        bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12,
                                             radius=rad, location=loc)
        o = bpy.context.object
        o.name = f"Bukit_Jauh_{hi}"
        o.scale = (1.25, 0.40, 1.0)  # lokal Y = atas sesudah track
        o.rotation_euler = (cam_pos - loc).to_track_quat("-Z", "Y").to_euler()
        o.data.materials.append(hill_mat)
        for p in o.data.polygons:
            p.use_smooth = True
        camera_only(o)

    # matahari sore kecil utuh kanan atas + halo gradasi radial lembut
    sun_pos = sky_point(9.4, 12.0)
    bpy.ops.mesh.primitive_plane_add(size=10.5, location=sun_pos)
    halo = bpy.context.object
    halo.name = "Matahari_Halo"
    halo.rotation_euler = (cam_pos - sun_pos).to_track_quat("Z", "Y").to_euler()
    halo.data.materials.append(_halo_mat("Halo_Sore", (1.0, 0.58, 0.26), 1.1))
    camera_only(halo)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16,
                                         radius=1.35, location=sun_pos)
    disc = bpy.context.object
    disc.name = "Matahari_Piringan"
    disc.rotation_euler = (cam_pos - sun_pos).to_track_quat("Z", "Y").to_euler()
    disc.scale = (1.0, 1.0, 0.12)
    for p in disc.data.polygons:
        p.use_smooth = True
    disc.data.materials.append(_emission_mat("Piringan_Sore", (1.0, 0.56, 0.16), 2.8))
    camera_only(disc)

def configure(cycles_test):
    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.fps = FPS
    scene.frame_start = FRAME_FIRST
    scene.frame_end = FRAME_LAST
    # Transformasi analitik per frame, bukan keyframe: motion blur bawaan
    # tidak punya kecepatan sub-frame yang benar, jadi dimatikan jujur.
    scene.render.use_motion_blur = False
    if cycles_test:
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = 32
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
            # Software GL di Actions lambat; v2 TAA 8 (run #1 chunk 40
            # frame TAA 16 kena cancel timeout 45 menit). Kartun jenuh
            # tetap bersih di 1080x1920, bisa diubah lewat env TAA_SAMPLES.
            scene.eevee.taa_render_samples = int(os.environ.get("TAA_SAMPLES", "8"))


def main():
    opts = parse_args()
    cycles_test = opts["cycles_test"]
    output = opts["output"]

    rumah = load_module("bank_rumah", "geometri-rumah-gemini/Bangun_Rumah_asli.py")
    material = load_module("bank_material", "material-pbr-gemini/bank_material_fix.py")
    atmosfer = load_module("bank_atmosfer", "atmosfer-gemini/Atmosfer_tes_cycles.py")
    grading = load_module("bank_grading", "motion-grading-gemini/Motion_asli.py")

    rumah.build_scene()
    bank = material.build_all_materials()
    swap_materials(bank)
    label_txt = build_label_sign(bank)
    atmosfer.buat_atmosfer("sore")
    # Piringan matahari atmosfer raksasa kepotong tepi frame di kamera rumah:
    # sembunyikan disc/halo/god-ray, langit gradasi + matahari sore tetap.
    for obj in bpy.data.objects:
        if obj.name.startswith(("Sun_Disc", "Sun_Halo", "GodRay")):
            obj.hide_render = True
    grading.atur_grading("jenuh_kartun")
    build_sky_episode()
    aim_camera()
    configure(cycles_test)
    captured = capture_stage_objects()

    print(f"[INFO] Timeline {FRAME_FIRST}..{FRAME_LAST} @ {FPS}fps "
          f"= {(FRAME_LAST - FRAME_FIRST + 1) / FPS:.1f} detik")

    # Mode frame tunggal: still transisi/akhir buat vonis sebelum render penuh.
    if opts["frame"] is not None:
        frame = max(FRAME_FIRST, min(FRAME_LAST, opts["frame"]))
        stage = apply_animation_frame(frame, captured, label_txt)
        out = output or os.path.join(HERE, f"still-frame-{frame:04d}.png")
        if not out.lower().endswith(".png"):
            os.makedirs(out, exist_ok=True)
            out = os.path.join(out, f"frame_{frame:04d}.png")
        else:
            os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
        bpy.context.scene.render.filepath = out
        print(f"[INFO] Render frame {frame} tahap {stage} {LABELS[stage - 1]} -> {out}")
        bpy.ops.render.render(write_still=True)
        print(f"[SELESAI] Still frame {frame} beres.")
        return

    # Mode range: render chunk Eevee Actions (atau range Cycles kalau diminta).
    if opts["frame_start"] is not None or opts["frame_end"] is not None or not cycles_test:
        start = FRAME_FIRST if opts["frame_start"] is None else opts["frame_start"]
        end = FRAME_LAST if opts["frame_end"] is None else opts["frame_end"]
        start = max(FRAME_FIRST, min(FRAME_LAST, start))
        end = max(start, min(FRAME_LAST, end))
        out_dir = output or os.path.join(HERE, "frames")
        if out_dir.lower().endswith(".png"):
            out_dir = os.path.dirname(out_dir)
        os.makedirs(out_dir, exist_ok=True)
        print(f"[INFO] CHUNK RANGE {start}-{end} -> {out_dir}")
        for frame in range(start, end + 1):
            stage = apply_animation_frame(frame, captured, label_txt)
            out = os.path.join(out_dir, f"frame_{frame:04d}.png")
            bpy.context.scene.render.filepath = out
            print(f"[INFO] Render frame {frame}/{FRAME_LAST} tahap {stage} "
                  f"{LABELS[stage - 1]} -> {out}", flush=True)
            bpy.ops.render.render(write_still=True)
        print(f"[SELESAI] CHUNK DONE {start}-{end}")
        return

    # Mode lama: still per tahap utuh (--cycles-test tanpa --frame/--tahap).
    restore_static(captured)
    aim_camera()
    out_dir = output or HERE
    if out_dir.lower().endswith(".png"):
        out_dir = os.path.dirname(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    stages = [opts["tahap"]] if opts["tahap"] else list(range(1, 8))
    for n in stages:
        rumah.atur_tahap(n)
        label_txt.data.body = LABELS[n - 1]
        label_txt.data.size = 0.30 if len(LABELS[n - 1]) <= 10 else 0.205
        out = os.path.join(out_dir, f"still-{FILES[n - 1]}.png")
        bpy.context.scene.render.filepath = out
        print(f"[INFO] Render tahap {n} {LABELS[n - 1]} -> {out}")
        bpy.ops.render.render(write_still=True)
    print("[SELESAI] Still bangun rumah per tahap beres.")


if __name__ == "__main__":
    main()
