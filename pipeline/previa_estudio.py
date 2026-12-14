"""Studio preview renderer shared by the 3D model bot scripts.

Gradient cyclorama backdrop, big soft area lights (key/fill/rim),
contact shadow, model framed to fill the shot. Renders with Cycles
CPU + denoiser; removes every helper object afterwards so the .glb
export only contains the model.
"""
import math
import os

import bpy
from mathutils import Vector


def _bounds():
    pts = []
    verts = []
    for o in bpy.context.scene.objects:
        if o.type == "MESH":
            pts += [o.matrix_world @ Vector(c) for c in o.bound_box]
            # vertices reais amostrados pro enquadramento: os cantos
            # da bound_box sao vazios em modelo diagonal/redondo e
            # encolhiam a previa ~15% (medido na grade antes/depois)
            vs = o.data.vertices
            step = max(1, len(vs) // 1500)
            verts += [o.matrix_world @ vs[i].co
                      for i in range(0, len(vs), step)]
    lo = Vector((min(v.x for v in pts), min(v.y for v in pts),
                 min(v.z for v in pts)))
    hi = Vector((max(v.x for v in pts), max(v.y for v in pts),
                 max(v.z for v in pts)))
    return lo, hi, verts


def _cyclorama(center, radius, floor_z, material):
    """Curved studio backdrop: floor sweeping up into a wall."""
    verts, faces = [], []
    # profile in (distance from center axis, z), revolved only behind
    prof = [(0.0, floor_z), (radius * 0.55, floor_z),
            (radius * 0.85, floor_z + radius * 0.06),
            (radius * 0.98, floor_z + radius * 0.35),
            (radius, floor_z + radius * 0.9),
            (radius, floor_z + radius * 1.8)]
    segs = 12 if os.environ.get("SOL_LIGHT_MODE") == "1" else 24
    for r, z in prof:
        for i in range(segs + 1):
            a = math.radians(-180 + 360 * i / segs)  # full studio sweep
            verts.append((center.x + math.sin(a) * r,
                          center.y + math.cos(a) * r, z))
    ring = segs + 1
    for li in range(len(prof) - 1):
        for i in range(segs):
            a = li * ring + i
            faces.append((a, a + 1, a + ring + 1, a + ring))
    mesh = bpy.data.meshes.new("EstudioFundo")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    o = bpy.data.objects.new("EstudioFundo", mesh)
    bpy.context.collection.objects.link(o)
    mesh.materials.append(material)
    for p in mesh.polygons:
        p.use_smooth = True
    return o


def render_studio(preview, azimuth=38, elevation=0.36, res_x=900, res_y=900,
                  target_frac=0.5, theme=None, zoom=0.92):
    scene = bpy.context.scene
    # Modo leve (MCP/Render free): 384px, 1 sample, sem denoiser.
    # So a copia do MCP usa SOL_LIGHT_MODE; o bot segue cheio.
    # Rodada 175: pipeline atual (101 categorias) estourou o teto
    # de 420MB no pico do Cycles a 512px (434-560MB medidos);
    # 384px + tile pequeno + simplify seguram o pico.
    light = os.environ.get("SOL_LIGHT_MODE") == "1"
    if light:
        res_y = max(192, int(min(res_x, 384) * res_y / res_x))
        res_x = min(res_x, 384)
        scene.cycles.use_persistent_data = False
        try:
            scene.cycles.tile_size = 64
        except Exception:
            pass
        try:
            scene.render.use_simplify = True
            scene.render.simplify_subdivision_render = 0
        except Exception:
            pass
    # rodada 12 (velocidade): knobs por env pra medir antes de mudar
    # o padrao; defaults = comportamento aprovado ate a rodada 11
    scene.render.engine = os.environ.get("PREVIEW_ENGINE", "CYCLES")
    if scene.render.engine != "CYCLES":  # EEVEE: AA temporal basta
        try:
            scene.eevee.taa_render_samples = int(
                os.environ.get("PREVIEW_TAA", "16"))
            scene.eevee.use_raytracing = bool(
                os.environ.get("PREVIEW_EEVEE_RT"))
        except Exception:
            pass
    # Speed (2026-12-12): 12 samples at 840px took ~47s on this CPU.
    # The studio scene is mostly direct light + denoiser, so fewer
    # samples with adaptive sampling, shallower bounces and no light
    # tree (only 3 lights) look the same in Discord at a fraction of
    # the time. PREVIEW_* env vars exist for tuning/retry fallbacks.
    # Rodada 12 (2026-12-13): render was 70-85% of end-to-end time
    # (9-15s of 13-20s). 4 -> 2 samples halved it (carro 11.1 -> 6.2s)
    # with no visible change even at 2x zoom (MAE 2.1/255 vs the
    # 4-sample preview; 1 sample showed fireflies in the shadow and
    # was rejected). Resolution stays 720px.
    # rodada 58: perfil mostrou previa = ~85% do tempo (builder+
    # preparar <1,2s, export ~0,2s). Denoise FAST + bounces 1/1
    # medidos MAE<=1,84/255 (PSNR>=37) vs antes; resolucao da
    # previa de objeto 720->640 em montar_objeto.py.
    scene.cycles.samples = int(os.environ.get("PREVIEW_SAMPLES", "1" if light else "2"))
    scene.cycles.use_adaptive_sampling = not light
    scene.cycles.adaptive_threshold = float(
        os.environ.get("PREVIEW_THRESHOLD", "0.03"))
    scene.cycles.adaptive_min_samples = 1 if light else 2
    scene.cycles.max_bounces = int(os.environ.get("PREVIEW_BOUNCES", "0" if light else "1"))
    scene.cycles.diffuse_bounces = 0 if light else 1
    scene.cycles.glossy_bounces = int(os.environ.get("PREVIEW_GLOSSY_BOUNCES", "0" if light else "1"))
    scene.cycles.transmission_bounces = 0 if light else 1
    scene.cycles.volume_bounces = 0
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.cycles.transparent_max_bounces = 0 if light else 2
    scene.cycles.blur_glossy = 1.0
    scene.cycles.sample_clamp_indirect = 3.0
    try:
        scene.cycles.use_light_tree = False
    except Exception:
        pass
    scene.cycles.device = "CPU"
    if os.environ.get("PREVIEW_THREADS"):
        scene.render.threads_mode = "FIXED"
        scene.render.threads = int(os.environ["PREVIEW_THREADS"])
    scene.cycles.use_denoising = (not light) and os.environ.get("PREVIEW_DENOISE", "1") != "0"
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
        scene.cycles.denoising_prefilter = os.environ.get(
            "PREVIEW_DENOISE_PREFILTER", "FAST")
        scene.cycles.denoising_quality = os.environ.get(
            "PREVIEW_DENOISE_QUALITY", "FAST")
    except Exception:
        pass
    if not light and not os.environ.get("PREVIEW_NO_FAST_GI"):
        try:  # contact occlusion in the joints/crevices
            scene.cycles.use_fast_gi = True
            scene.cycles.ao_factor = 0.55
            scene.cycles.ao_distance = 1.2
        except Exception:
            pass
    simple = bool(os.environ.get("PREVIEW_SIMPLE"))
    if simple:
        res_x, res_y = 640, int(640 * res_y / res_x)
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = int(
        os.environ.get("PREVIEW_RES_PCT", "100"))
    scene.render.film_transparent = False
    # rodada 11: AgX washed saturated sampled colors (orange ->
    # salmon, red 220,10,20 -> 214,67,58). Khronos PBR Neutral at
    # -0.28 EV measured far closer on orange/red/blue/green samples
    # (mean paint error 64 -> ~15) without blowing highlights.
    # The approved dark-blue custom studio keeps AgX Punchy.
    try:
        scene.view_settings.view_transform = os.environ.get(
            "PREVIEW_VIEW", "AgX" if theme == "azul"
            else "Khronos PBR Neutral")
        scene.view_settings.look = os.environ.get(
            "PREVIEW_LOOK", "Punchy" if theme == "azul" else "None")
    except Exception:
        pass
    scene.view_settings.exposure = float(os.environ.get(
        "PREVIEW_EXPOSURE", "0.05" if theme == "azul" else "-0.28"))

    # soft gradient world (light from above, gentle blue-grey below)
    world = bpy.data.worlds.new("EstudioWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    bg = nt.nodes["Background"]
    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "LINEAR"
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.35
    ramp.color_ramp.elements[1].position = 0.75
    if theme == "azul":  # dark blue studio like the site illustration
        ramp.color_ramp.elements[0].color = (0.001, 0.006, 0.035, 1)
        ramp.color_ramp.elements[1].color = (0.002, 0.025, 0.12, 1)
    else:
        ramp.color_ramp.elements[0].color = (0.07, 0.12, 0.24, 1)
        ramp.color_ramp.elements[1].color = (0.42, 0.50, 0.66, 1)
    coord = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(coord.outputs["Generated"], grad.inputs["Vector"])
    nt.links.new(grad.outputs["Color"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs[1].default_value = 0.40 if theme == "azul" else 0.38

    lo, hi, model_pts = _bounds()
    center = (lo + hi) / 2
    dims = hi - lo
    # rodada 36: piso 0.5 esmagava objeto pequeno de verdade
    # (relogio 5cm, bola 22cm) no quadro; 0.15 enquadra sem
    # cortar controle/tenis (conferido na grade da rodada)
    size = max(dims.length, 0.15)

    # backdrop material: pale studio grey-blue, very matte
    bm = bpy.data.materials.new("EstudioMat")
    bm.use_nodes = True
    bsdf = bm.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (
        (0.0, 0.001, 0.006, 1) if theme == "azul" else (0.09, 0.15, 0.27, 1))
    bsdf.inputs["Roughness"].default_value = 0.55 if theme == "azul" else 0.95
    backdrop = _cyclorama(center, size * 2.6, lo.z - 0.002, bm)
    # glossy studio floor disc: soft reflection of the model
    fm = bpy.data.materials.new("EstudioChao")
    fm.use_nodes = True
    fbsdf = fm.node_tree.nodes["Principled BSDF"]
    fbsdf.inputs["Base Color"].default_value = (
        (0.001, 0.004, 0.024, 1) if theme == "azul"
        else (0.09, 0.15, 0.27, 1))
    fbsdf.inputs["Roughness"].default_value = float(
        os.environ.get("PREVIEW_FLOOR_ROUGH",
                       # rodada 12: 0.06 -> 0.15 azul, reflexo levemente mais
        # suave e render mais barato, mesmo visual
        "0.15" if theme == "azul" else "0.48"))
    if theme == "azul":  # mirrored floor like the illustration
        fbsdf.inputs["Metallic"].default_value = 0.85
    try:
        fbsdf.inputs["Coat Weight"].default_value = (
            1.0 if theme == "azul" else 0.22)
        fbsdf.inputs["Coat Roughness"].default_value = (
            0.03 if theme == "azul" else 0.12)
    except Exception:
        pass
    bpy.ops.mesh.primitive_circle_add(
        radius=size * 2.3, vertices=32, fill_type="NGON",
        location=(center.x, center.y, lo.z + 0.001))
    floor = bpy.context.active_object
    floor.name = "EstudioChao"
    floor.data.materials.append(fm)

    # contact shadow: soft dark disc grounding the model
    sm = bpy.data.materials.new("EstudioSombra")
    sm.use_nodes = True
    try:
        sm.surface_render_method = "BLENDED"
    except Exception:
        pass
    sbsdf = sm.node_tree.nodes["Principled BSDF"]
    sbsdf.inputs["Base Color"].default_value = (0.01, 0.015, 0.03, 1)
    sbsdf.inputs["Alpha"].default_value = 0.13
    sbsdf.inputs["Roughness"].default_value = 1.0
    bpy.ops.mesh.primitive_circle_add(
        radius=max(dims.x, dims.y) * 0.52, vertices=40, fill_type="NGON",
        location=(center.x, center.y, lo.z + 0.004))
    shadow = bpy.context.active_object
    shadow.name = "EstudioSombra"
    shadow.scale = (1.0, max(0.45, min(1.0, dims.y / max(dims.x, 0.01))), 1.0)
    shadow.data.materials.append(sm)

    # camera: fit the bounding sphere in frame with a small margin
    az = 35 if simple else azimuth
    elev = 0.40 if simple else elevation
    target = Vector((center.x, center.y,
                     lo.z + dims.z * target_frac))
    radius = size / 2
    fov = math.radians(40)
    dist = radius / math.tan(fov / 2) * zoom
    cam_loc = target + Vector((math.sin(math.radians(az)) * dist,
                               -math.cos(math.radians(az)) * dist,
                               size * elev))
    bpy.ops.object.camera_add(location=cam_loc)
    cam = bpy.context.active_object
    cam.data.lens = 50
    cam.data.dof.use_dof = False
    cam.data.dof.focus_distance = (target - cam_loc).length
    cam.data.dof.aperture_fstop = 8.0  # gentle depth, model stays sharp
    cam.rotation_euler = (target - cam.location).to_track_quat(
        "-Z", "Y").to_euler()
    scene.camera = cam

    # cron 2026-12-13 23h: enquadramento pela silhueta projetada.
    # O zoom por categoria (esfera envolvente) cortava modelo de
    # proporcao extrema (skate longo, garrafa alta -- rodada 48)
    # e deixava modelo achatado pequeno no quadro. Agora os
    # vertices do modelo sao projetados na camera: se a silhueta
    # passar de 46,5% do semi-quadro (margem <3,5% por lado) a
    # camera recua ate 46%; se ocupar menos de 36% ela aproxima
    # ate 43% (teto de 22% mais perto, pra nao mudar o visual
    # aprovado das categorias normais, que ficam na faixa e nao
    # se mexem). PREVIEW_FIT=0 desliga (antes/depois).
    if os.environ.get("PREVIEW_FIT", "1") != "0":
        try:
            def _dev():
                bpy.context.view_layer.update()
                inv = cam.matrix_world.inverted()
                # NDC: offset = (coord/-z) * lente/sensor
                fx = cam.data.lens / cam.data.sensor_width
                fy = fx * res_x / res_y
                dev = 0.0
                for v in model_pts:
                    c = inv @ v
                    if c.z < -0.01:
                        dev = max(dev, abs(c.x / -c.z) * fx,
                                  abs(c.y / -c.z) * fy)
                return dev

            dev0 = dev = _dev()
            for _ in range(3):
                if dev > 0.465:
                    factor = dev / 0.46
                elif dev < 0.36:
                    factor = max(dev / 0.43, 0.78)
                else:
                    break
                cam.location = target + (cam.location - target) * factor
                cam.data.dof.focus_distance = (
                    target - cam.location).length
                dev = _dev()
            print(f"PREVIEW_FIT dev {dev0:.3f} -> {dev:.3f}")
        except Exception as e:  # enquadramento antigo continua valendo
            print("PREVIEW_FIT falhou:", e)

    # three big soft area lights: key, fill, rim
    lights = []
    if theme == "azul":  # dramatic side key + blue rim, weak fill
        specs = [
            (Vector((size * 1.9, -size * 1.3, size * 1.1)), 950,
             size * 1.1, (1.0, 0.97, 0.92)),
            (Vector((-size * 1.8, -size * 1.2, size * 0.5)), 90,
             size * 1.8, (0.55, 0.75, 1.0)),
            (Vector((-size * 0.4, size * 1.9, size * 1.5)), 800,
             size * 1.0, (0.25, 0.55, 1.0)),
        ]
    else:
        specs = [
            (Vector((size * 1.4, -size * 1.6, size * 1.8)), 700,
             size * 1.6, (1.0, 0.96, 0.90)),
            (Vector((-size * 1.7, -size * 1.1, size * 0.8)), 170,
             size * 1.8, (0.90, 0.94, 1.0)),
            (Vector((size * 0.2, size * 1.8, size * 1.6)), 560,
             size * 1.2, (0.90, 0.95, 1.0)),
            (Vector((-size * 1.9, -size * 0.4, size * 0.55)), 150,
             size * 0.9, (1.0, 0.72, 0.42)),
        ]
    for offset, energy, lsize, lcolor in specs:
        bpy.ops.object.light_add(type="AREA", location=center + offset)
        light = bpy.context.active_object
        light.data.energy = energy * (size / 2.2) ** 2
        light.data.color = lcolor
        light.data.shape = "DISK"
        light.data.size = lsize
        light.rotation_euler = (center - light.location).to_track_quat(
            "-Z", "Y").to_euler()
        lights.append(light)

    scene.render.filepath = preview
    bpy.ops.render.render(write_still=True)
    for o in [cam, backdrop, floor, shadow] + lights:
        bpy.data.objects.remove(o, do_unlink=True)
    print("PREVIEW_OK", preview)
