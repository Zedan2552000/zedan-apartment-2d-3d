import json
import math
import os
import bpy

SCRATCH_DIR = r"C:\Users\Habib\.gemini\antigravity\brain\0c17be0c-7ff9-4704-add0-a27824522a55\scratch"
GEOM_JSON = os.path.join(SCRATCH_DIR, "cycles_scene_geom.json")
FLOOR_OUT = os.path.join(SCRATCH_DIR, "cycles_floor_lm.png")
CEIL_OUT = os.path.join(SCRATCH_DIR, "cycles_ceil_lm.png")


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 40
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass
    scene.cycles.max_bounces = 4
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 2
    scene.cycles.transparent_max_bounces = 4
    return scene


def make_diffuse_mat(name, rgba):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        if "Roughness" in bsdf.inputs:
            bsdf.inputs["Roughness"].default_value = 0.78
    return mat


def make_emit_mat(name, rgba, strength):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = rgba
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def add_box(name, x0_cm, y0_cm, x1_cm, y1_cm, z0_cm, z1_cm, mat, apt_h=1180.0):
    cx = ((x0_cm + x1_cm) * 0.5) * 0.01
    # Map HTML Y (0 top -> apt_h bottom) to Blender Y (apt_h*0.01 top -> 0 bottom)
    by0 = (apt_h - y1_cm) * 0.01
    by1 = (apt_h - y0_cm) * 0.01
    cy = (by0 + by1) * 0.5
    cz = ((z0_cm + z1_cm) * 0.5) * 0.01
    sx = max(0.01, abs(x1_cm - x0_cm) * 0.01)
    sy = max(0.01, abs(y1_cm - y0_cm) * 0.01)
    sz = max(0.01, abs(z1_cm - z0_cm) * 0.01)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(cx, cy, cz))
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = (sx, sy, sz)
    obj.data.materials.append(mat)
    return obj


def create_uv_plane(name, apt_w, apt_h, z_m, flip_down=False, mat=None):
    w_m = apt_w * 0.01
    h_m = apt_h * 0.01
    mesh = bpy.data.meshes.new(name + "_Mesh")
    verts = [(0.0, 0.0, z_m), (w_m, 0.0, z_m), (w_m, h_m, z_m), (0.0, h_m, z_m)]
    faces = [(0, 3, 2, 1)] if flip_down else [(0, 1, 2, 3)]
    mesh.from_pydata(verts, [], faces)
    mesh.uv_layers.new(name="UVMap")
    uv_layer = mesh.uv_layers.active.data
    uvs_up = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    uvs_dn = [(0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0)]
    chosen_uvs = uvs_dn if flip_down else uvs_up
    for i, uv in enumerate(chosen_uvs):
        uv_layer[i].uv = uv
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    if mat:
        obj.data.materials.append(mat)
    return obj


def add_area_light(name, x_cm, y_cm, z_cm, energy, size_x_m, size_y_m, rot_euler, color, apt_h=1180.0):
    ld = bpy.data.lights.new(name=name, type="AREA")
    ld.energy = energy
    ld.shape = "RECTANGLE"
    ld.size = size_x_m
    ld.size_y = size_y_m
    ld.color = color
    lo = bpy.data.objects.new(name=name, object_data=ld)
    lo.location = (x_cm * 0.01, (apt_h - y_cm) * 0.01, z_cm * 0.01)
    lo.rotation_euler = rot_euler
    bpy.context.collection.objects.link(lo)
    return lo


def bake_obj_diffuse(scene, obj, out_path, mat_name):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    img = bpy.data.images.new(mat_name + "_Img", width=1024, height=1024, alpha=False)
    mat = obj.data.materials[0]
    nt = mat.node_tree
    tex_node = nt.nodes.new("ShaderNodeTexImage")
    tex_node.image = img
    nt.nodes.active = tex_node

    scene.render.bake.use_pass_direct = True
    scene.render.bake.use_pass_indirect = True
    scene.render.bake.use_pass_color = False
    scene.render.bake.margin = 6
    bpy.ops.object.bake(type="DIFFUSE")

    img.filepath_raw = out_path
    img.file_format = "PNG"
    img.save()
    print("Saved Cycles GI bake:", out_path)


def main():
    with open(GEOM_JSON, "r", encoding="utf-8") as f:
        geom = json.load(f)

    apt_w = float(geom["W"])
    apt_h = float(geom["H"])
    wall_h = 270.0
    scene = reset_scene()

    # Soft twilight ambient world
    world = bpy.data.worlds.new("AptWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.35, 0.42, 0.55, 1.0)
        bg.inputs["Strength"].default_value = 0.25

    mat_floor = make_diffuse_mat("FloorBounce", (0.76, 0.70, 0.61, 1.0))
    mat_ceil = make_diffuse_mat("CeilBounce", (0.92, 0.90, 0.87, 1.0))
    mat_wall = make_diffuse_mat("WallBounce", (0.86, 0.84, 0.80, 1.0))
    mat_cove = make_emit_mat("CoveLED", (1.0, 0.84, 0.60, 1.0), 1.45)

    floor_obj = create_uv_plane("FloorBake", apt_w, apt_h, 0.03, flip_down=False, mat=mat_floor)
    ceil_obj = create_uv_plane("CeilBake", apt_w, apt_h, 2.70, flip_down=True, mat=mat_ceil)

    # Carved Architectural Walls + Fixed Stair Steps
    for idx, w in enumerate(geom["walls"]):
        is_h = abs(w["y2"] - w["y1"]) < 1.0
        bx0 = min(w["x1"], w["x2"]) if is_h else (w["x1"] - w["t"] * 0.5)
        bx1 = max(w["x1"], w["x2"]) if is_h else (w["x1"] + w["t"] * 0.5)
        by0 = (w["y1"] - w["t"] * 0.5) if is_h else min(w["y1"], w["y2"])
        by1 = (w["y1"] + w["t"] * 0.5) if is_h else max(w["y1"], w["y2"])
        if abs(bx1 - bx0) < 1 or abs(by1 - by0) < 1:
            continue
        add_box(f"Wall_{idx}", bx0, by0, bx1, by1, 3.0, 3.0 + wall_h, mat_wall, apt_h)

    for st in range(8):
        sx = 438.0 + st * 26.0
        sh = (st + 1) * 15.0
        add_box(f"Stair_{st}", sx, 406.0, sx + 26.0, 524.0, 3.0, 3.0 + sh, mat_wall, apt_h)

    # Window sills & lintels (preserving clear openings for Area daylight!)
    for idx, win in enumerate(geom["windows"]):
        is_h = abs(win["y2"] - win["y1"]) < 1.0
        bx0 = win["x1"] if is_h else (win["x1"] - 7.5)
        bx1 = win["x2"] if is_h else (win["x1"] + 7.5)
        by0 = (win["y1"] - 7.5) if is_h else win["y1"]
        by1 = (win["y1"] + 7.5) if is_h else win["y2"]
        sill = float(win["sill"])
        wh = float(win["wh"])
        if sill > 4:
            add_box(f"WinSill_{idx}", bx0, by0, bx1, by1, 3.0, 3.0 + sill, mat_wall, apt_h)
        if wall_h > sill + wh + 2:
            add_box(f"WinTop_{idx}", bx0, by0, bx1, by1, 3.0 + sill + wh, 3.0 + wall_h, mat_wall, apt_h)

    # Door lintels above 215cm
    for idx, d in enumerate(geom["doors"]):
        is_h = d["dir"] == "h"
        bx0 = d["hx"] if is_h else (d["hx"] - 7.0)
        bx1 = (d["hx"] + d["w"]) if is_h else (d["hx"] + 7.0)
        by0 = (d["hy"] - 7.0) if is_h else d["hy"]
        by1 = (d["hy"] + 7.0) if is_h else (d["hy"] + d["w"])
        add_box(f"DoorLintel_{idx}", bx0, by0, bx1, by1, 218.0, 273.0, mat_wall, apt_h)

    # Fixed Architectural Kitchen Counters & Wardrobes excluded from floor ghosting; furniture casts dynamic contact shadows!
    # Gypsum Drop-Ceiling Perimeters & Cove LED emitters
    for r in geom["rooms"]:
        if not r.get("gypsum"):
            continue
        rx0, ry0, rw, rh = r["x"], r["y"], r["w"], r["h"]
        # North/South/East/West narrow soffit rims (36cm wide, 250..270cm)
        add_box(f"GypN_{r['id']}", rx0, ry0, rx0 + rw, ry0 + 36, 250, 270, mat_ceil, apt_h)
        add_box(f"GypS_{r['id']}", rx0, ry0 + rh - 36, rx0 + rw, ry0 + rh, 250, 270, mat_ceil, apt_h)
        add_box(f"GypW_{r['id']}", rx0, ry0 + 36, rx0 + 36, ry0 + rh - 36, 250, 270, mat_ceil, apt_h)
        add_box(f"GypE_{r['id']}", rx0 + rw - 36, ry0 + 36, rx0 + rw, ry0 + rh - 36, 250, 270, mat_ceil, apt_h)
        # Warm 3000K Cove Light Ribbon just above inner soffit lip
        add_box(f"Cove_{r['id']}", rx0 + 36, ry0 + 36, rx0 + rw - 36, ry0 + rh - 36, 256, 259, mat_cove, apt_h)

    # Balanced Window Skylight Portals + Warm 3000K Ceiling Area Downlights (prevents 8-bit clipping, preserves gradient)
    add_area_light("Sun_RecBalc", 830, 190, 165, 65.0, 1.6, 1.1, (math.radians(82), 0.0, math.radians(-90)), (0.90, 0.94, 1.0), apt_h)
    add_area_light("Sun_Salon", 210, 1215, 165, 55.0, 1.4, 1.1, (math.radians(82), 0.0, 0.0), (0.92, 0.95, 1.0), apt_h)
    add_area_light("Sun_Kids", 645, 1215, 165, 55.0, 1.6, 1.1, (math.radians(82), 0.0, 0.0), (0.92, 0.95, 1.0), apt_h)
    add_area_light("Sun_Master", 1040, 1215, 165, 50.0, 1.1, 1.1, (math.radians(82), 0.0, 0.0), (0.92, 0.95, 1.0), apt_h)

    room_lights = [
        ("L_Rec", 535, 195, 245, 52.0, 2.2, 1.6),
        ("L_Kit", 122, 175, 252, 26.0, 1.2, 1.2),
        ("L_Bth", 122, 600, 252, 24.0, 1.2, 1.2),
        ("L_Ent", 332, 505, 252, 28.0, 1.0, 1.8),
        ("L_Cor", 555, 710, 252, 32.0, 2.6, 0.7),
        ("L_Sal", 212, 965, 245, 42.0, 1.6, 1.6),
        ("L_Kid", 643, 965, 245, 42.0, 1.6, 1.6),
        ("L_Mst", 1037, 920, 245, 44.0, 1.6, 1.8),
        ("L_Str", 620, 520, 252, 22.0, 1.8, 1.4),
    ]
    for nm, lx, ly, lz, en, sx, sy in room_lights:
        add_area_light(nm, lx, ly, lz, en, sx, sy, (0.0, 0.0, 0.0), (1.0, 0.90, 0.76), apt_h)

    # Floor Bake (hide ceiling emitter plane interference ONLY? No, keep ceiling visible so bounce & cove bake accurately!)
    bake_obj_diffuse(scene, floor_obj, FLOOR_OUT, "FloorBake")
    bake_obj_diffuse(scene, ceil_obj, CEIL_OUT, "CeilBake")
    print("ALL_CYCLES_BAKES_DONE")


if __name__ == "__main__":
    main()
