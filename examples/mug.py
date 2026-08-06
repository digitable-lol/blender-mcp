# SPDX-FileCopyrightText: 2026 Digitable
# SPDX-License-Identifier: MIT
"""Procedural ceramic mug. Run inside Blender via the MCP execute_blender_code tool."""

import math
import os

import bmesh
import bpy

R = 0.040       # outer radius
H = 0.095       # height
WALL = 0.004    # wall thickness

# Blender's CWD is wherever it was launched from, so this needs an absolute
# path. run.sh exports BLENDER_USER_SCRIPTS as <repo>/blender_scripts.
OUT = os.environ.get("BLENDERMCP_OUTPUT") or os.path.join(
    os.path.dirname(os.environ.get("BLENDER_USER_SCRIPTS", os.getcwd())), "output"
)
os.makedirs(OUT, exist_ok=True)


def clear():
    # Not read_homefile(): reloading the file mid-script invalidates the context
    # this code is still running in, and every later bpy.context lookup fails.
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.curves, bpy.data.materials, bpy.data.lights):
        for d in list(coll):
            if d.users == 0:
                coll.remove(d)


def build_body():
    bpy.ops.mesh.primitive_cylinder_add(vertices=96, radius=R, depth=H,
                                        location=(0, 0, H / 2))
    body = bpy.context.active_object
    body.name = "Mug"

    # Open the top so Solidify walls it instead of filling it.
    me = body.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    top = max(bm.faces, key=lambda f: f.calc_center_median().z)
    bmesh.ops.delete(bm, geom=[top], context='FACES')
    bm.to_mesh(me)
    bm.free()

    sol = body.modifiers.new("Solidify", 'SOLIDIFY')
    sol.thickness = WALL
    sol.offset = -1  # thicken inward, keeping the outer silhouette at R

    bev = body.modifiers.new("Bevel", 'BEVEL')
    bev.width = 0.0012
    bev.segments = 3
    bev.limit_method = 'ANGLE'
    bev.angle_limit = math.radians(35)
    return body


def build_handle():
    cu = bpy.data.curves.new("HandleCurve", 'CURVE')
    cu.dimensions = '3D'
    cu.bevel_depth = 0.0055
    cu.bevel_resolution = 6
    cu.resolution_u = 16

    sp = cu.splines.new('BEZIER')
    # Ends sit inside the wall (R-WALL .. R) so the union has real overlap
    # without poking through into the cavity.
    pts = [(0.0375, 0, 0.072), (0.078, 0, 0.064), (0.081, 0, 0.038), (0.0375, 0, 0.026)]
    sp.bezier_points.add(len(pts) - 1)
    for bp, co in zip(sp.bezier_points, pts):
        bp.co = co
        bp.handle_left_type = bp.handle_right_type = 'AUTO'

    handle = bpy.data.objects.new("Handle", cu)
    bpy.context.collection.objects.link(handle)

    bpy.context.view_layer.objects.active = handle
    handle.select_set(True)
    bpy.ops.object.convert(target='MESH')
    return handle


def merge(body, handle):
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = body
    body.select_set(True)

    boo = body.modifiers.new("Union", 'BOOLEAN')
    boo.operation = 'UNION'
    boo.object = handle
    boo.solver = 'EXACT'

    # Voxel remesh fuses the boolean seam into a real ceramic-like fillet where
    # the handle meets the body. A light Smooth pass afterwards keeps the voxel
    # grid from leaving the thin rim wavy. Order matters: remesh, then smooth.
    rm = body.modifiers.new("Remesh", 'REMESH')
    rm.mode = 'VOXEL'
    rm.voxel_size = 0.0006
    rm.adaptivity = 0.0
    sm = body.modifiers.new("Smooth", 'SMOOTH')
    sm.factor = 0.5
    sm.iterations = 3

    bpy.ops.object.convert(target='MESH')  # applies the whole stack
    body = bpy.context.view_layer.objects.active
    bpy.data.objects.remove(handle, do_unlink=True)

    bpy.ops.object.shade_smooth()
    return body


def ceramic(body):
    mat = bpy.data.materials.new("Ceramic")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.87, 0.85, 0.82, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.25
    bsdf.inputs["Specular IOR Level"].default_value = 0.5
    body.data.materials.append(mat)


def stage():
    bpy.ops.mesh.primitive_plane_add(size=4, location=(0, 0, 0))
    floor = bpy.context.active_object
    floor.name = "Floor"
    m = bpy.data.materials.new("Floor")
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (0.22, 0.23, 0.25, 1.0)
    b.inputs["Roughness"].default_value = 0.6
    floor.data.materials.append(m)

    key = bpy.data.lights.new("Key", 'AREA')
    key.energy = 60
    key.size = 0.6
    ko = bpy.data.objects.new("Key", key)
    ko.location = (0.35, -0.35, 0.5)
    ko.rotation_euler = (math.radians(45), 0, math.radians(45))
    bpy.context.collection.objects.link(ko)

    fill = bpy.data.lights.new("Fill", 'AREA')
    fill.energy = 12
    fill.size = 1.0
    fo = bpy.data.objects.new("Fill", fill)
    fo.location = (-0.45, -0.2, 0.35)
    fo.rotation_euler = (math.radians(60), 0, math.radians(-60))
    bpy.context.collection.objects.link(fo)

    cam = bpy.data.cameras.new("Camera")
    cam.lens = 85
    co = bpy.data.objects.new("Camera", cam)
    co.location = (0.30, -0.34, 0.16)
    co.rotation_euler = (math.radians(76), 0, math.radians(41))
    bpy.context.collection.objects.link(co)
    bpy.context.scene.camera = co

    world = bpy.data.worlds.new("World")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.05, 0.05, 0.06, 1)
    bpy.context.scene.world = world


def render(path, samples=64, res=(800, 600)):
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'          # faster than EEVEE on this llvmpipe box
    sc.cycles.device = 'CPU'
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.film_transparent = False
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)


def main():
    clear()
    body = build_body()
    handle = build_handle()
    body = merge(body, handle)
    ceramic(body)
    stage()
    print("verts:", len(body.data.vertices), "faces:", len(body.data.polygons))
    print("dims (cm):", [round(d * 100, 1) for d in body.dimensions])


main()
