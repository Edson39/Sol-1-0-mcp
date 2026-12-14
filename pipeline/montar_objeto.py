"""Build a non-human 3D model from scratch with Blender primitives.

Usage: blender -b --python montar_objeto.py -- <colors.json> <out.glb> [preview.png]

Tipo comes from extrair_cores.py: carro, moto, cadeira, animal
(cao/felino/ave/peixe/cavalo), aviao, barco, bicicleta, robo,
dinossauro, casa, arvore, guitarra, objeto, caminhao (bau/onibus),
trem, helicoptero, foguete, sofa or tenis. Per-region colors (regiao_topo/meio/base) from the image
are distributed across parts (roof/walls, tail/fuselage, ...).
Approximates shape + dominant colors of the image. Never a relief
plate / inflated silhouette (Edson rejected those, 2026-12-12).
Front of the model faces -Y, matching the human path.
"""
import json
import math
import time as _time
_T0=_time.time()
_TEMPOS={}
def _marca(nome):
    _TEMPOS[nome]=round(_time.time()-_T0,2)
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from texturas import mat_textured
from primitivas import (apply_pending, bevel as _bevel, box, cone, cyl,
                        ensure_outward, finish as _finish, joint, mesh_obj,
                        raw_box, scale_about, soft_box, sphere, torus, tube)

args = sys.argv[sys.argv.index("--") + 1:]
COLORS = json.load(open(args[0]))
out = args[1]
preview = args[2] if len(args) > 2 else None
tipo = COLORS.get("tipo", "objeto")


def col(key, fallback):
    return tuple(COLORS.get(key, fallback))


bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()


def mat(name, rgb, rough=0.6, metallic=0.0, kind="plastic", repeat=2.0):
    # real baked procedural texture per material (wood grain, brushed
    # metal, tire tread, glass streaks...), embedded in the .glb
    return mat_textured(name, rgb, kind, rough=rough, metallic=metallic,
                        repeat=repeat)


_material = COLORS.get("material", "plastico")
# rodada 103: material/acabamento da IA de visao
_rough, _metal = {"madeira": (0.8, 0.0), "metal": (0.3, 0.85),
                  "plastico": (0.45, 0.0), "tecido": (0.92, 0.0),
                  "couro": (0.62, 0.0), "borracha": (0.92, 0.0),
                  "vidro": (0.10, 0.0),
                  "ceramica": (0.22, 0.0)}.get(_material, (0.5, 0.0))
_kind_mat = {"madeira": "wood", "metal": "metal",
             "plastico": "plastic", "tecido": "fabric",
             "couro": "leather", "borracha": "rubber",
             "vidro": "glass",
             "ceramica": "plastic"}.get(_material, "plastic")
_acab = COLORS.get("acabamento")
if _acab == "fosco":
    _rough, _metal = max(_rough, 0.78), 0.0
elif _acab == "brilhante":
    _rough = min(_rough, 0.16)
elif _acab == "metalico":
    _rough, _metal = min(_rough, 0.28), max(_metal, 0.85)
elif _acab == "transparente":
    _rough = min(_rough, 0.10)

# texture kind per role, by model type
if tipo in ("carro", "moto", "bicicleta", "aviao", "caminhao", "trem", "helicoptero", "foguete", "drone", "navio", "controle", "celular",
            # rodada 131
            "trator", "empilhadeira",
            "escavadeira", "guindaste",
            "tanque_guerra", "canhao",
            "dragao", "unicornio",
            "balao", "paraquedas",
            "prancha_surf", "caiaque", "jetski",
            "espada", "escudo", "machado", "picareta",
            "satelite", "telescopio", "globo"):
    _kinds = {"principal": "paint", "secundaria": "plastic",
              "detalhe": "metal", "extra": "plastic",
              "topo": "paint", "meio": "paint", "base": "plastic"}
elif tipo in ("animal", "unicornio"):
    _kinds = {"principal": "fur", "secundaria": "fur", "detalhe": "fur",
              "extra": "fur", "topo": "fur", "meio": "fur", "base": "fur"}
elif tipo in ("dinossauro", "dragao"):
    _kinds = {"principal": "scales", "secundaria": "scales",
              "detalhe": "scales", "extra": "scales",
              "topo": "scales", "meio": "scales", "base": "scales"}
elif tipo == "arvore":
    _kinds = {"principal": "leaf", "secundaria": "wood",
              "detalhe": "leaf", "extra": "leaf",
              "topo": "leaf", "meio": "leaf", "base": "wood"}
elif tipo == "casa":
    _kinds = {"principal": "plaster", "secundaria": "wood",
              "detalhe": "wood", "extra": "plastic",
              "topo": "roof", "meio": "plaster", "base": "plaster"}
elif tipo == "robo":
    _kinds = {"principal": "metal", "secundaria": "metal",
              "detalhe": "glass", "extra": "plastic",
              "topo": "metal", "meio": "metal", "base": "metal"}
elif tipo in ("sofa", "tenis"):
    _kinds = {"principal": "fabric", "secundaria": "fabric",
              "detalhe": "fabric", "extra": "fabric",
              "topo": "fabric", "meio": "fabric", "base": "rubber"}
elif tipo in ("tv", "notebook", "fone", "geladeira", "teclado"):
    _kinds = {"principal": "paint", "secundaria": "plastic",
              "detalhe": "metal", "extra": "plastic",
              "topo": "paint", "meio": "paint", "base": "plastic"}
elif tipo == "planta":
    _kinds = {"principal": "leaf", "secundaria": "wood",
              "detalhe": "leaf", "extra": "plastic",
              "topo": "leaf", "meio": "leaf", "base": "wood"}
elif tipo == "hamburguer":
    # rodada 25: comida nao e tecido (trama de fabric no pao/carne)
    _kinds = {"principal": "plastic", "secundaria": "plastic",
              "detalhe": "plastic", "extra": "plastic",
              "topo": "plastic", "meio": "plastic", "base": "plastic"}
elif tipo in ("estante", "guarda_roupa"):
    _kinds = {"principal": "wood", "secundaria": "wood",
              "detalhe": "metal", "extra": "plastic",
              "topo": "wood", "meio": "wood", "base": "wood"}
elif tipo == "cama":
    _kinds = {"principal": "wood", "secundaria": "fabric",
              "detalhe": "fabric", "extra": "fabric",
              "topo": "wood", "meio": "fabric", "base": "wood"}
elif tipo == "bateria":
    _kinds = {"principal": "paint", "secundaria": "plastic",
              "detalhe": "metal", "extra": "plastic",
              "topo": "paint", "meio": "paint", "base": "plastic"}
elif tipo in ("fogao", "ventilador", "skate", "relogio"):
    _kinds = {"principal": "paint", "secundaria": "plastic",
              "detalhe": "metal", "extra": "plastic",
              "topo": "paint", "meio": "paint", "base": "plastic"}
elif tipo in ("microondas", "patinete", "capacete"):
    _kinds = {"principal": "paint", "secundaria": "plastic",
              "detalhe": "metal", "extra": "plastic",
              "topo": "paint", "meio": "paint", "base": "plastic"}
elif tipo == "mala":
    _kinds = {"principal": "leather", "secundaria": "fabric",
              "detalhe": "metal", "extra": "fabric",
              "topo": "leather", "meio": "leather", "base": "rubber"}
elif tipo in ("garrafa", "caneca"):
    _kinds = {"principal": "plastic", "secundaria": "plastic",
              "detalhe": "glass", "extra": "plastic",
              "topo": "plastic", "meio": "plastic", "base": "plastic"}
elif tipo in ("quadro", "violino"):
    _kinds = {"principal": "wood", "secundaria": "wood",
              "detalhe": "wood", "extra": "plastic",
              "topo": "wood", "meio": "wood", "base": "wood"}
elif tipo in ("bota",):
    _kinds = {"principal": "leather", "secundaria": "leather",
              "detalhe": "metal", "extra": "plastic",
              "topo": "leather", "meio": "leather", "base": "rubber"}
elif tipo in ("trompete", "halteres"):
    _kinds = {"principal": "metal", "secundaria": "metal",
              "detalhe": "chrome", "extra": "plastic",
              "topo": "metal", "meio": "metal", "base": "metal"}
elif tipo == "cadeira_gamer":
    _kinds = {"principal": "leather", "secundaria": "leather",
              "detalhe": "plastic", "extra": "fabric",
              "topo": "leather", "meio": "leather", "base": "plastic"}
elif tipo in ("camera", "relogio_parede", "panela",
              "ar_condicionado", "maquina_lavar", "aspirador"):
    _kinds = {"principal": "paint", "secundaria": "plastic",
              "detalhe": "metal", "extra": "plastic",
              "topo": "paint", "meio": "paint", "base": "plastic"}
elif tipo in ("barraca", "carrinho_bebe", "patins"):
    _kinds = {"principal": "fabric", "secundaria": "fabric",
              "detalhe": "plastic", "extra": "fabric",
              "topo": "fabric", "meio": "fabric", "base": "rubber"}
elif tipo == "fogueira":
    _kinds = {"principal": "wood", "secundaria": "wood",
              "detalhe": "plastic", "extra": "plastic",
              "topo": "wood", "meio": "wood", "base": "wood"}
elif tipo in ("microfone", "saxofone"):
    _kinds = {"principal": "metal", "secundaria": "plastic",
              "detalhe": "chrome", "extra": "plastic",
              "topo": "metal", "meio": "plastic", "base": "plastic"}
elif tipo in ("bola", "mochila", "guarda_chuva", "chapeu", "livro"):
    _kinds = {"principal": "fabric", "secundaria": "fabric",
              "detalhe": "fabric", "extra": "fabric",
              "topo": "fabric", "meio": "fabric", "base": "rubber"}
elif tipo == "pizza":
    _kinds = {"principal": "plastic", "secundaria": "plastic",
              "detalhe": "plastic", "extra": "plastic",
              "topo": "plastic", "meio": "plastic", "base": "plastic"}
elif tipo == "castelo":
    _kinds = {"principal": "plaster", "secundaria": "glass",
              "detalhe": "wood", "extra": "plastic",
              "topo": "roof", "meio": "plaster", "base": "plaster"}
elif tipo in ("mesa", "luminaria"):
    _kinds = {"principal": "wood", "secundaria": "wood",
              "detalhe": "plastic", "extra": "fabric",
              "topo": "wood", "meio": "wood", "base": "wood"}
elif tipo == "predio":
    _kinds = {"principal": "plaster", "secundaria": "glass",
              "detalhe": "wood", "extra": "plastic",
              "topo": "plaster", "meio": "plaster", "base": "plaster"}
elif tipo in ("cadeira", "guitarra", "barco"):
    _k = "wood" if _material == "madeira" else _kind_mat
    _kinds = {"principal": _k, "secundaria": _k, "detalhe": _k,
              "extra": "plastic", "topo": _k, "meio": _k, "base": _k}
elif tipo in ("bau", "barril"):
    # rodada 194: madeira de verdade na textura, metal no acento
    _kinds = {"principal": "wood", "secundaria": "wood",
              "detalhe": "metal", "extra": "metal",
              "topo": "wood", "meio": "wood", "base": "wood"}
elif tipo in ("semaforo", "hidrante"):
    _kinds = {"principal": "paint", "secundaria": "paint",
              "detalhe": "metal", "extra": "paint",
              "topo": "paint", "meio": "paint", "base": "paint"}
else:  # objeto generico: follow the detected material
    _kinds = {"principal": _kind_mat, "secundaria": _kind_mat,
              "detalhe": _kind_mat, "extra": "plastic",
              "topo": _kind_mat, "meio": _kind_mat, "base": _kind_mat}

PRINCIPAL = mat("Principal", col("principal", (0.5, 0.1, 0.1)),
                (0.28 if tipo == "carro" and not _acab else _rough),
                (0.05 if tipo == "carro" and not _acab else _metal),
                _kinds["principal"], 2.0)
SECUNDARIA = mat("Secundaria", col("secundaria", (0.1, 0.1, 0.12)), 0.5,
                 0.0, _kinds["secundaria"], 2.0)
DETALHE = mat("Detalhe", col("detalhe", (0.8, 0.8, 0.8)), 0.35, 0.3,
              _kinds["detalhe"], 2.0)
EXTRA = mat("Extra", col("extra", (0.6, 0.4, 0.2)), 0.6, 0.0,
            _kinds["extra"], 2.0)
# dark parts are tires/grips: tread texture with grooves
ESCURA = mat("Escura", col("escura", (0.02, 0.02, 0.02)), 0.9, 0.0,
             "tire", 3.0)
VIDRO = mat("Vidro", (0.015, 0.045, 0.085), 0.08, 0.0, "glass", 1.0)  # rodada 48: sem metalico
BRANCO = mat("Branco", (0.9, 0.9, 0.9), 0.35, 0.0, "plastic", 2.0)
CROMO = mat("Cromo", (0.75, 0.78, 0.82), 0.16, 0.95, "chrome", 2.0)
VERMELHO = mat("Vermelho", (0.55, 0.02, 0.02), 0.22, 0.0, "glass", 1.0)
AMBAR = mat("Ambar", (0.85, 0.45, 0.02), 0.25, 0.0, "glass", 1.0)
COLEIRA = mat("Coleira", col("collar_color", (0.6, 0.05, 0.05)), 0.6,
              0.0, "leather", 3.0)
# per-region colors from the image
TOPO = mat("RegiaoTopo", col("regiao_topo", col("principal", (0.5, 0.1, 0.1))),
           _rough, _metal, _kinds["topo"], 2.0)
MEIO = mat("RegiaoMeio", col("regiao_meio", col("principal", (0.5, 0.1, 0.1))),
           _rough, _metal, _kinds["meio"], 2.0)
BASEC = mat("RegiaoBase", col("regiao_base", col("secundaria", (0.1, 0.1, 0.12))),
            _rough, _metal, _kinds["base"], 2.0)
VERDE = mat("Verde", (0.035, 0.30, 0.07), 0.75, 0.0, "leaf", 3.0)
VERDE_CLARO = mat("VerdeClaro", (0.09, 0.45, 0.12), 0.75, 0.0, "leaf", 3.0)
MARROM = mat("Marrom", (0.16, 0.08, 0.03), 0.85, 0.0, "wood", 2.0)

# fidelity data from extrair_cores.measure(): real proportions,
# per-piece colors sampled in each piece's region, detail flags
MED = COLORS.get("medidas", {}) or {}
PEC = COLORS.get("pecas", {}) or {}
DET = COLORS.get("detalhes", {}) or {}
SUB = COLORS.get("subtipo") or DET.get("subtipo") or "padrao"
PADRAO = DET.get("padrao", "liso")
# rodada 176: acabamento da foto quando a IA nao opinou
if not _acab and DET.get("acabamento_foto") in ("brilhante", "fosco"):
    _acab = DET["acabamento_foto"]
    print("MATERIAL176 acabamento_foto", _acab)
# rodada 102: contagens da IA de visao (detalhes.contagens)
CONT = DET.get("contagens") or {}


def _is_blue(rgb):
    r, g, b = (list(rgb) + [0, 0, 0])[:3]
    return b > 0.12 and b > r * 1.8 and b > g * 1.15


def _is_yellow(rgb):
    r, g, b = (list(rgb) + [0, 0, 0])[:3]
    return r > 0.30 and g > 0.16 and b < r * 0.35


# "custom" café-racer style (site illustration): explicit estilo, or a
# blue bike with yellow accents. The approved common moto is untouched.
_custom_props = (not MED or (
    (MED.get("tanque", {}) or {}).get("h", 0) >= 0.34
    and (MED.get("roda_diam_frac") or 0.30) <= 0.29))
CUSTOM = tipo == "moto" and (
    SUB == "custom" or
    COLORS.get("estilo") == "custom" or DET.get("estilo") == "custom" or (
        # blue+yellow alone is not custom: a blue street bike with a
        # yellow stripe/amber indicators must stay street (rodada 8)
        _custom_props
        and (_is_blue(PEC.get("tanque", ())) or _is_blue(col("principal", (0, 0, 0))))
        and any(_is_yellow(c) for c in (
            PEC.get("faixa", ()), col("extra", (0, 0, 0)),
            col("secundaria", (0, 0, 0)), col("detalhe", (0, 0, 0))))))


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


# rodada 103: acabamento da IA vale na peca-corpo (a que a foto
# mostra fosca/brilhante/metalica), nao em vidro/pneu/detalhe
_PECAS_CORPO = {"corpo", "carroceria", "tanque", "carenagem",
                "fuselagem", "casco", "parede", "quadro", "tampa",
                "topo_peca", "acento", "faixa", "cauda", "asa"}


def _acab_ajusta(rough, metallic):
    if _acab == "fosco":
        return max(rough, 0.78), 0.0
    if _acab == "brilhante":
        return min(rough, 0.16), metallic
    if _acab == "metalico":
        return min(rough, 0.28), max(metallic, 0.85)
    if _acab == "transparente":
        return min(rough, 0.10), metallic
    return rough, metallic


def pmat(name, key, kind, fallback_mat, rough=0.45, metallic=0.0):
    """Material from the piece's own sampled color, else fallback."""
    if key in PEC:
        if key in _PECAS_CORPO:
            rough, metallic = _acab_ajusta(rough, metallic)
        return mat(name, tuple(PEC[key]), rough, metallic, kind, 2.0)
    return fallback_mat


def shade_mat(name, key, factor, kind, fallback_rgb, rough=0.5, metallic=0.0):
    """Darker/lighter shade of a sampled piece color (rodada 14:
    cargo ribs, train doors, bus skirt were borrowing SECUNDARIA,
    which sampled as the cab/stripe colour and painted them red)."""
    rgb = tuple(PEC.get(key) or fallback_rgb)
    return mat(name, tuple(min(1.0, c * factor) for c in rgb[:3]),
               rough, metallic, kind, 2.0)


PADRAO_M = (mat("PadraoCor", tuple(PEC.get("grafismo") or PEC.get("padrao") or DET.get("padrao_cor")),
                0.4, 0.0, "paint", 2.0)
            if (PEC.get("grafismo") or PEC.get("padrao") or DET.get("padrao_cor"))
            else EXTRA)



def _tela_foto_mat(emissao=0.35):
    """Rodada 37: textura real da foto na tela; erro -> None."""
    b64 = COLORS.get("tela_foto_b64")
    if not b64:
        return None
    try:
        import base64 as _b64, tempfile as _tf
        fd, path = _tf.mkstemp(suffix=".jpg")
        with os.fdopen(fd, "wb") as fh:
            fh.write(_b64.b64decode(b64))
        img = bpy.data.images.load(path)
        img.pack()
        m = bpy.data.materials.new("TelaFoto")
        m.use_nodes = True
        nt = m.node_tree
        bsdf = nt.nodes["Principled BSDF"]
        bsdf.inputs["Roughness"].default_value = 0.18
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = img
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        try:
            bsdf.inputs["Emission Strength"].default_value = emissao
            nt.links.new(tex.outputs["Color"],
                         bsdf.inputs["Emission Color"])
        except Exception:
            pass
        print("TELA_FOTO_OK", img.size[:])
        return m
    except Exception as e:
        print("TELA_FOTO_ERRO", e)
        return None


def _uv_frontal(obj):
    """UV por projecao XZ: a face frontal da tela recebe a imagem
    inteira (o UV de atlas da caixa distorcia a textura)."""
    if obj is None or obj.type != "MESH":
        return obj
    vs = [v.co for v in obj.data.vertices]
    xs = [v.x for v in vs]; zs = [v.z for v in vs]
    x0, x1 = min(xs), max(xs); z0, z1 = min(zs), max(zs)
    layer = obj.data.uv_layers.active or obj.data.uv_layers.new(name="UVMap")
    for poly in obj.data.polygons:
        for li in poly.loop_indices:
            v = obj.data.vertices[obj.data.loops[li].vertex_index].co
            layer.data[li].uv = ((v.x - x0) / max(x1 - x0, 1e-6),
                                 (v.z - z0) / max(z1 - z0, 1e-6))
    return obj

def padrao_flancos(x0, x1, y, z0, z1):
    """Transfer detected surface pattern onto both flanks: horizontal
    bands, vertical bands, spots, or a two-tone lower band. Thin
    shells hugging the body, never a plate of the photo."""
    if PADRAO == "liso":
        return
    # vertical bands on vehicles are windows/doors, not paint stripes
    if PADRAO == "listras_v" and tipo in ("carro", "moto", "aviao", "barco", "caminhao", "trem", "helicoptero"):
        return
    # spots on a vehicle flank are windows/wheels/shadow, not paint
    # (rodada 10: blue SUV / green pickup got dalmatian spots)
    if PADRAO == "manchas" and tipo in ("carro", "moto", "aviao", "barco", "caminhao", "trem", "helicoptero"):
        return
    if PADRAO == "listras_h" and tipo == "animal":
        return  # belly/leg banding, not coat stripes
    # rodada 14: horizontal bands on vehicles are window/beltline/
    # livery already modelled per piece -- transferring them painted
    # 3 fake stripes over the SUV flank, the truck cargo box and
    # the train wagon (white train built red). Truck/train/bus
    # livery is faixa+windows+doors, never a generic pattern.
    if PADRAO == "listras_h" and tipo in ("carro", "moto", "aviao", "barco",
                                          "caminhao", "trem", "helicoptero"):
        return
    if tipo in ("caminhao", "trem"):
        return
    if PADRAO == "dois_tons" and tipo in ("caminhao", "trem"):
        return  # cargo/cab or stripe split, not a flank band
    if PADRAO == "dois_tons" and tipo == "animal":
        return  # belly ellipsoid already carries the second tone;
        # the flank box read as a wooden plank on the dog (rodada 10)
    if PADRAO.startswith("listras") and DET.get("padrao_intensidade", 1) < 0.6:
        return
    for sy in (y, -y):
        if PADRAO == "listras_h":
            _geo = DET.get("grafismo_geo") or {}
            _cen = 1.0 - _geo.get("cy", 0.5)  # cy da foto: y pra baixo
            _esp = clamp(_geo.get("espessura_faixa", _geo.get("espessura", 0.055)) / 0.055, 0.45, 1.9)
            # rodada 172: numero/posicao das faixas medidos na foto
            # (faixas_y, y pra baixo) em vez de sempre 3 fixas
            _fy = _geo.get("faixas_y") or []
            _pos = [clamp(1.0 - v, 0.06, 0.94) for v in _fy] \
                if 1 <= len(_fy) <= 6 else \
                [clamp(_cen + (i - 1) * 0.25, 0.08, 0.92)
                 for i in range(3)]
            print("GRAFISMO172 listras_h", len(_pos))
            for _fz in _pos:
                z = z0 + (z1 - z0) * _fz
                box("PadraoListra", ((x0 + x1) / 2, sy, z),
                    ((x1 - x0) / 2, 0.012, (z1 - z0) * 0.055 * _esp), PADRAO_M, 0.006)
        elif PADRAO == "listras_v":
            # rodada 178: listras onde estao na foto (faixas_x)
            _fx = (DET.get("padrao_geo") or {}).get("faixas_x") or []
            _pos = [clamp(v, 0.05, 0.95) for v in _fx[:10]] \
                if _fx else [0.12 + 0.19 * i for i in range(5)]
            print("PADRAO178 listras_v", len(_pos), bool(_fx))
            for _fv in _pos:
                x = x0 + (x1 - x0) * _fv
                box("PadraoListraV", (x, sy, (z0 + z1) / 2),
                    ((x1 - x0) * 0.035, 0.012, (z1 - z0) / 2), PADRAO_M, 0.006)
        elif PADRAO == "manchas":
            # rodada 173: manchas onde estao na foto (fy pra baixo)
            _med = (DET.get("padrao_geo") or {}).get("manchas") or []
            spots = [(d["fx"], clamp(1.0 - d["fy"], 0.08, 0.92),
                      d["tam"]) for d in _med[:6]] or \
                [(0.18, 0.72, 0.10), (0.42, 0.38, 0.13), (0.66, 0.68, 0.09),
                 (0.85, 0.42, 0.11), (0.30, 0.55, 0.07)]
            print("PADRAO173 manchas", len(spots), bool(_med))
            for fx, fz, fs in spots:
                sphere("PadraoMancha",
                       (x0 + (x1 - x0) * fx, sy, z0 + (z1 - z0) * fz),
                       ((x1 - x0) * fs, 0.014, (z1 - z0) * fs * 0.8), PADRAO_M)
        elif PADRAO == "dois_tons":
            # rodada 173: altura da faixa de baixo = split medido
            _split = (DET.get("padrao_geo") or {}).get("split_y", 0.78)
            _h = clamp(1.0 - _split, 0.10, 0.65)
            print("PADRAO173 dois_tons h", round(_h, 3))
            box("PadraoDoisTons", ((x0 + x1) / 2, sy, z0 + (z1 - z0) * _h / 2),
                ((x1 - x0) / 2, 0.012, (z1 - z0) * _h / 2), PADRAO_M, 0.006)























def poly_tube(name, points, radius, material):
    """Tube along a polyline: cables, wipers, seat stitching."""
    for i in range(len(points) - 1):
        tube(name, points[i], points[i + 1], radius, material)


def helix(name, p1, p2, coil_r, wire_r, turns, material):
    """Coil spring between two points (rear shocks)."""
    from mathutils import Vector
    a, b = Vector(p1), Vector(p2)
    axis = (b - a).normalized()
    u = axis.cross(Vector((0, 1, 0)))
    if u.length < 0.1:
        u = axis.cross(Vector((1, 0, 0)))
    u.normalize()
    v = axis.cross(u)
    pts = []
    steps = int(turns * 6)
    for i in range(steps + 1):
        t = i / steps
        ang = t * turns * 2 * math.pi
        pts.append(tuple(a + (b - a) * t
                         + (u * math.cos(ang) + v * math.sin(ang)) * coil_r))
    poly_tube(name, pts, wire_r, material)


def tread_blocks(cx, cz, wr, width, material, count=26, depth=0.018, block=0.020):
    """Raised tread blocks around a tire (wheel plane = XZ, axle Y)."""
    for i in range(count):
        a = i * 2 * math.pi / count
        raw_box("SulcoPneu",
                (cx + math.cos(a) * (wr - depth * 0.4), 0,
                 cz + math.sin(a) * (wr - depth * 0.4)),
                (block, width * 0.42, depth * 0.55), material,
                rot=(0, -a + (0.35 if i % 2 else -0.35), 0))


def brake_disc(cx, cy, cz, r, caliper_mat, disc_mat=None):
    """Drilled brake disc + caliper."""
    cyl("DiscoFreio", (cx, cy, cz), r, 0.012, disc_mat or CROMO, (math.radians(90), 0, 0))
    cyl("DiscoCentro", (cx, cy, cz), r * 0.45, 0.02, ESCURA, (math.radians(90), 0, 0))
    for i in range(8):
        a = i * math.radians(45)
        cyl("FuroDisco", (cx + math.cos(a) * r * 0.78, cy, cz + math.sin(a) * r * 0.78),
            r * 0.065, 0.02, ESCURA, (math.radians(90), 0, 0))
    box("PincaFreio", (cx - r * 0.72, cy, cz + r * 0.55),
        (r * 0.34, 0.035, r * 0.42), caliper_mat, 0.012,
        rot=(0, math.radians(35), 0))


def _catmull(points, samples=6, closed=True):
    """Smooth a 2D polygon through its points (profile curves)."""
    pts = list(points)
    n = len(pts)
    out = []
    rng = range(n) if closed else range(n - 1)
    for i in rng:
        p0 = pts[(i - 1) % n] if closed else pts[max(i - 1, 0)]
        p1, p2 = pts[i % n], pts[(i + 1) % n]
        p3 = pts[(i + 2) % n] if closed else pts[min(i + 2, n - 1)]
        for s in range(samples):
            t = s / samples
            t2, t3 = t * t, t * t * t
            out.append(tuple(
                0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t
                       + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2
                       + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3)
                for k in (0, 1)))
    return out


def profile(name, points_xz, half_depth, material, bevel=0.035, taper=0.82):
    """Extrude a smoothed side profile (XZ) across Y with rounded,
    slightly tapered sides — car body, tank, seat, hull, fairing.
    This is a solid part with real thickness, not a relief plate."""
    pts = _catmull(points_xz, samples=4)
    layers = [(-half_depth, taper), (-half_depth * 0.86, 0.94),
              (-half_depth * 0.55, 0.99), (0.0, 1.0),
              (half_depth * 0.55, 0.99), (half_depth * 0.86, 0.94),
              (half_depth, taper)]
    cx = sum(p[0] for p in pts) / len(pts)
    cz = sum(p[1] for p in pts) / len(pts)
    verts, faces = [], []
    for y, f in layers:
        for x, z in pts:
            verts.append((cx + (x - cx) * f, y, cz + (z - cz) * f))
    n = len(pts)
    for li in range(len(layers) - 1):
        for i in range(n):
            a = li * n + i
            b = li * n + (i + 1) % n
            faces.append((a, b, b + n, a + n))
    faces.append(tuple(reversed(range(n))))
    faces.append(tuple(range((len(layers) - 1) * n, len(layers) * n)))
    xs = [v[0] for v in verts]; zs = [v[2] for v in verts]
    sx = max(max(xs) - min(xs), 1e-6); sz = max(max(zs) - min(zs), 1e-6)
    uvs = [((verts[i][0] - min(xs)) / sx, (verts[i][2] - min(zs)) / sz)
           for f in faces for i in f]
    o = ensure_outward(mesh_obj(name, verts, faces, uvs))
    _bevel(o, bevel, segments=3)
    return _finish(o, material, angle=55)



def facet_profile(name, points_xz, half_depth, material, bevel=0.008,
                  taper=0.88):
    """Angular mid-poly panel: straight-edged side polygon extruded
    across Y with tapered flanks (tank shrouds, side covers, tail,
    headlight mask). Unlike profile() it does not Catmull-round the
    corners, so separate panels read as separate pieces."""
    pts = list(points_xz)
    layers = [(-half_depth, taper), (-half_depth * 0.7, 0.97),
              (0.0, 1.0), (half_depth * 0.7, 0.97), (half_depth, taper)]
    cx = sum(q[0] for q in pts) / len(pts)
    cz = sum(q[1] for q in pts) / len(pts)
    verts, faces = [], []
    for y, f in layers:
        for x, z in pts:
            verts.append((cx + (x - cx) * f, y, cz + (z - cz) * f))
    n = len(pts)
    for li in range(len(layers) - 1):
        for i in range(n):
            a = li * n + i
            b = li * n + (i + 1) % n
            faces.append((a, b, b + n, a + n))
    faces.append(tuple(reversed(range(n))))
    faces.append(tuple(range((len(layers) - 1) * n, len(layers) * n)))
    xs = [v[0] for v in verts]; zs = [v[2] for v in verts]
    sx = max(max(xs) - min(xs), 1e-6); sz = max(max(zs) - min(zs), 1e-6)
    uvs = [((verts[i][0] - min(xs)) / sx, (verts[i][2] - min(zs)) / sz)
           for f in faces for i in f]
    o = ensure_outward(mesh_obj(name, verts, faces, uvs))
    _bevel(o, bevel, segments=2)
    return _finish(o, material, angle=38)


# ring template for loft_x: (y_frac, z_frac) around the section, with
# a slightly dished top (centre channel), full shoulder, widest flank
# and a tucked waist below it = sculpted character line, mid-poly.
_LOFT_RING = [(0.0, 0.965), (0.42, 1.0), (0.78, 0.90), (0.97, 0.68),
              (1.0, 0.50), (0.90, 0.32), (0.70, 0.13), (0.38, 0.025),
              (0.0, 0.0), (-0.38, 0.025), (-0.70, 0.13), (-0.90, 0.32),
              (-1.0, 0.50), (-0.97, 0.68), (-0.78, 0.90), (-0.42, 1.0)]


# sharper mid-poly ring (rodada 8): straight facets, hard shoulder
# break and waist crease like the reference, less inflated/round
# rodada 14: harder mid-poly ring -- flatter top deck, straight
# shoulder facet, vertical flank, tucked waist (the street tank
# still read softer/rounder than the reference)
# rodada 15: harder still -- narrow flat deck, straight shoulder
# facet to a vertical flank, sharp waist tuck (reference mid-poly
# breaks; the rodada-14 ring still shaded soft)
_LOFT_RING_FACET = [(0.0, 0.93), (0.50, 1.0), (0.90, 0.84), (1.0, 0.52),
                    (0.98, 0.34), (0.80, 0.14), (0.46, 0.02), (0.0, 0.0),
                    (-0.46, 0.02), (-0.80, 0.14), (-0.98, 0.34),
                    (-1.0, 0.52), (-0.90, 0.84), (-0.50, 1.0)]


def loft_x(name, sections, material, bevel=0.010, angle=40, ring=None):
    """Sculpted bodywork lofted along X. sections = [(x, z_top, z_bot,
    half_width), ...] rear->front (or any order); the surface flows
    continuously through the sections (tank shoulder curving down
    into the side shroud), faceted mid-poly, with real volume.
    This is a solid part, not a relief plate."""
    verts, faces = [], []
    ring = ring or _LOFT_RING
    n = len(ring)
    for x, zt, zb, hw in sections:
        for yf, zf in ring:
            verts.append((x, yf * hw, zb + (zt - zb) * zf))
    for li in range(len(sections) - 1):
        for i in range(n):
            a = li * n + i
            b = li * n + (i + 1) % n
            faces.append((a, b, b + n, a + n))
    # end caps as fans around each end section centre
    for li, flip in ((0, True), (len(sections) - 1, False)):
        x, zt, zb, hw = sections[li]
        c = len(verts)
        verts.append((x, 0.0, (zt + zb) / 2))
        base = li * n
        for i in range(n):
            j = (i + 1) % n
            faces.append((base + j, base + i, c) if flip
                         else (base + i, base + j, c))
    xs = [v[0] for v in verts]; zs = [v[2] for v in verts]
    sx = max(max(xs) - min(xs), 1e-6); sz = max(max(zs) - min(zs), 1e-6)
    uvs = [((verts[i][0] - min(xs)) / sx, (verts[i][2] - min(zs)) / sz)
           for f in faces for i in f]
    o = ensure_outward(mesh_obj(name, verts, faces, uvs))
    _bevel(o, bevel, segments=2)
    return _finish(o, material, angle=angle)


def _geo_points(points, z_range=0.55):
    """Rodada 29: desloca/inclina/escala o ribbon do grafismo pela
    geometria medida na foto (det.grafismo_geo): cy acima do molde
    (0.45) sobe a faixa, inclinacao positiva (faixa desce pra frente
    na foto, y pra baixo) inclina o ribbon, espessura escala a
    largura. Sem medicao, molde original intacto."""
    geo = DET.get("grafismo_geo") or {}
    if not geo:
        return points
    dz = clamp((0.45 - geo.get("cy", 0.45)) * z_range, -0.12, 0.12)
    slope = geo.get("inclinacao", 0.0)
    esp = geo.get("espessura", 0.05)
    w_scale = clamp(esp / 0.05, 0.55, 2.0) if esp else 1.0
    cx = sum(p[0] for p in points) / len(points)
    return [(x, z + dz - slope * (x - cx) * 0.28, w * w_scale)
            for (x, z, w) in points]


def flank_ribbon(name, points, y_at, material, sgn=1, thick=0.009):
    """Curved graphic ribbon hugging a flank: points = [(x, z, width)],
    y_at(x, z) = flank half-width there. Real thin solid following the
    body curve (spark/Y graphic), not a straight stripe plate."""
    # smooth the path a little so the ribbon bends, not kinks
    pts = list(points)
    for _ in range(2):
        pts = [pts[0]] + [tuple((a[k] + 2 * b[k] + c[k]) / 4
                                for k in range(3))
                          for a, b, c in zip(pts, pts[1:], pts[2:])] \
            + [pts[-1]]
    verts, faces = [], []
    for i, (x, z, w) in enumerate(pts):
        x0, z0 = pts[max(i - 1, 0)][:2]
        x1, z1 = pts[min(i + 1, len(pts) - 1)][:2]
        dx, dz = x1 - x0, z1 - z0
        ln = max(math.hypot(dx, dz), 1e-6)
        px, pz = -dz / ln * w / 2, dx / ln * w / 2
        y = (y_at(x, z) + 0.004) * sgn
        verts += [(x + px, y, z + pz), (x - px, y, z - pz),
                  (x + px, y + thick * sgn, z + pz),
                  (x - px, y + thick * sgn, z - pz)]
    for i in range(len(pts) - 1):
        a = i * 4
        faces += [(a + 2, a + 3, a + 7, a + 6),      # outer face
                  (a, a + 4, a + 5, a + 1),          # inner face
                  (a, a + 2, a + 6, a + 4),          # edges
                  (a + 1, a + 5, a + 7, a + 3)]
    faces += [(0, 1, 3, 2)]
    a = (len(pts) - 1) * 4
    faces += [(a, a + 2, a + 3, a + 1)]
    uvs = [(verts[i][0], verts[i][2]) for f in faces for i in f]
    o = ensure_outward(mesh_obj(name, verts, faces, uvs))
    return _finish(o, material, angle=50)


def arc_panel(name, center, radius, width, thick, a0, a1, material):
    """Curved panel with real thickness following a wheel arc
    (fender/mudguard), angles in degrees from +X toward +Z."""
    cx, cy, cz = center
    steps = 18
    verts, faces = [], []
    for r in (radius, radius + thick):
        for y in (cy - width / 2, cy + width / 2):
            for i in range(steps + 1):
                a = math.radians(a0 + (a1 - a0) * i / steps)
                verts.append((cx + math.cos(a) * r, y, cz + math.sin(a) * r))
    ring = steps + 1
    # surfaces: outer(0..), inner, two sides, two end caps via quads
    def quad(a, b, c, d):
        faces.append((a, b, c, d))
    for i in range(steps):
        quad(ring + i, ring + i + 1, i + 1, i)                       # outer? (y- side row order)
        quad(2 * ring + i, 2 * ring + i + 1, 3 * ring + i + 1, 3 * ring + i)
        quad(i, i + 1, 2 * ring + i + 1, 2 * ring + i)
        quad(ring + i, 3 * ring + i, 3 * ring + i + 1, ring + i + 1)
    quad(0, ring, 3 * ring, 2 * ring)
    quad(steps, 2 * ring + steps, 3 * ring + steps, ring + steps)
    uvs = [(i % ring / steps, (verts[i][1] - (cy - width / 2)) / width)
           for f in faces for i in f]
    o = ensure_outward(mesh_obj(name, verts, faces, uvs))
    _bevel(o, min(0.012, thick * 0.4), segments=2)
    return _finish(o, material, angle=60)


def flat_panel(name, points_xy, z, thick, material, bevel=0.015):
    """Extrude a top-view polygon (XY) in Z: swept tapered wing,
    stabilizer, fin lying flat. Real thickness, rounded edges."""
    pts = list(points_xy)
    verts = [(x, y, z - thick / 2) for x, y in pts] + \
            [(x, y, z + thick / 2) for x, y in pts]
    n = len(pts)
    faces = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    sx = max(max(xs) - min(xs), 1e-6); sy = max(max(ys) - min(ys), 1e-6)
    uvs = [((verts[i][0] - min(xs)) / sx, (verts[i][1] - min(ys)) / sy)
           for f in faces for i in f]
    o = ensure_outward(mesh_obj(name, verts, faces, uvs))
    _bevel(o, bevel, segments=2)
    return _finish(o, material, angle=55)


def front_panel(name, points_yz, x, thick, material, bevel=0.008):
    """Angular panel in the YZ plane extruded along X: faceted
    headlight mask/lens as seen from the front, real thickness."""
    pts = list(points_yz)
    verts = [(x - thick / 2, y, z) for y, z in pts] + \
            [(x + thick / 2, y, z) for y, z in pts]
    n = len(pts)
    faces = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
    ys = [q[0] for q in pts]; zs = [q[1] for q in pts]
    sy = max(max(ys) - min(ys), 1e-6); sz = max(max(zs) - min(zs), 1e-6)
    uvs = [((verts[i][1] - min(ys)) / sy, (verts[i][2] - min(zs)) / sz)
           for f in faces for i in f]
    o = ensure_outward(mesh_obj(name, verts, faces, uvs))
    _bevel(o, bevel, segments=2)
    return _finish(o, material, angle=32)


def lathe(name, loc, prof_rz, material, rot=(0, 0, 0), segments=32):
    """Surface of revolution from (radius, z) points: muffler, lamp,
    bottle-like tank ends, vase, helmet dome."""
    verts, faces = [], []
    for r, z in prof_rz:
        for i in range(segments):
            a = 2 * math.pi * i / segments
            verts.append((math.cos(a) * r, math.sin(a) * r, z))
    for li in range(len(prof_rz) - 1):
        for i in range(segments):
            a = li * segments + i
            b = li * segments + (i + 1) % segments
            faces.append((a, b, b + segments, a + segments))
    zmin = min(z for _, z in prof_rz)
    zspan = max(max(z for _, z in prof_rz) - zmin, 1e-6)
    uvs = [((i % segments) / segments, (verts[i][2] - zmin) / zspan)
           for f in faces for i in f]
    o = ensure_outward(mesh_obj(name, verts, faces, uvs))
    from mathutils import Euler, Matrix, Vector
    o.data.transform(Matrix.LocRotScale(
        Vector(loc), Euler(rot).to_quaternion(), Vector((1, 1, 1))))
    o.data.update()
    return _finish(o, material, angle=70)


def roof_prism(name, loc, sx, sy, sz, material):
    """Triangular prism, ridge along X (house roof)."""
    x, y, z = loc
    verts = [(x - sx, y - sy, z), (x + sx, y - sy, z),
             (x + sx, y + sy, z), (x - sx, y + sy, z),
             (x - sx, y, z + sz), (x + sx, y, z + sz)]
    faces = [(0, 1, 5, 4), (1, 2, 5), (3, 4, 5, 2), (0, 4, 3), (0, 3, 2, 1)]
    uvs = [((verts[i][0] - (x - sx)) / (2 * sx),
            (verts[i][2] - z) / max(sz, 1e-6)) for f in faces for i in f]
    return mesh_obj(name, verts, faces, uvs, material)



def build_carro():
    # proportions measured from the photo (wheelbase, wheel size,
    # cabin position/height, hood height); defaults = old fixed sizes
    L = 2.3
    # rodada 11: drawn/3-4 aspects made every car tall and boxy
    # (H up to 1.35 on L=2.3); real L/H is ~2.9 sedan, ~2.4 SUV.
    # Follow the photo aspect but cap height by subtype.
    _hcap = {"esportivo": 0.82, "suv": 0.90, "picape": 1.00,
             "hatch": 0.96, "van": 1.12,
             "ambulancia": 1.12}.get(SUB, 0.92)
    H = clamp(L / max(MED.get("aspect", 2.35), 1.6), 0.80, _hcap) \
        if MED else min(1.02, _hcap)
    X = lambda f: (f - 0.5) * L
    Z = lambda y: (1 - y) * H
    body = pmat("CarroceriaCor", "carroceria", "paint", PRINCIPAL, 0.28, 0.05)
    roof_m = pmat("TetoCor", "teto", "paint", body, 0.28, 0.05)
    glass = pmat("VidroCor", "vidro", "glass", VIDRO, 0.08, 0.6)
    bumper = pmat("ParaChoqueCor", "parachoque", "plastic", SECUNDARIA, 0.6)
    head_m = pmat("FarolCor", "farol", "glass", BRANCO)
    tail_m = pmat("LanternaCor", "lanterna", "glass", VERMELHO, 0.22)
    # rim/grille colors from the photo (black vs silver wheels)
    aro_m = pmat("AroCor", "aro", "metal", CROMO, 0.3, 0.8)
    grade_m = pmat("GradeCor", "grade", "plastic", ESCURA, 0.55)
    # wheel radius per axle from measured diameter (min of the two
    # axes: the dark cluster width inflates with shadow/arch)
    def _wr(key):
        d = MED.get(key, {}) or {}
        if not d:
            return 0.26
        # SUV/pickup wheels read small = van (rodada 14): floor the
        # radius higher for the tall subtypes
        _lo = 0.27 if SUB in ("suv", "picape") else 0.19
        return clamp(min(d.get("diam_w", 0.23) * L,
                         d.get("diam_h", 0.35) * H) / 2, _lo, 0.34)
    wr_f, wr_r = _wr("roda_dir"), _wr("roda_esq")
    wr = (wr_f + wr_r) / 2
    # ground clearance by subtype: SUV/pickup sit higher, sport lower
    gc = {"suv": 0.075, "picape": 0.055, "esportivo": -0.015}.get(SUB, 0.0)
    wx_f = clamp(X(MED.get("roda_dir", {}).get("cx", 0.80)), 0.55, 0.92)
    wx_r = clamp(X(MED.get("roda_esq", {}).get("cx", 0.20)), -0.92, -0.55)
    cab_x0 = X(MED.get("cabine_x0", 0.26))
    cab_x1 = X(MED.get("cabine_x1", 0.74))
    cab_cx = (cab_x0 + cab_x1) / 2
    cab_sx = max(0.30, (cab_x1 - cab_x0) / 2)
    roof_z = Z(MED.get("teto_y", 0.04))
    # sport cabin sits lower than the bbox top suggests (wing/mirror
    # set the top); SUV/pickup keep the tall glasshouse
    if SUB == "esportivo":
        roof_z *= 0.90
    hood_z = Z(MED.get("capo_y", 0.42))
    body_top = max(hood_z, roof_z * 0.62)
    # one flowing side silhouette: nose, hood, beltline, trunk, tail
    # rodada 15: SUV read boxy (vertical tail, slab nose, square
    # shoulders); slope both ends and round the shoulder taper
    _suv = SUB == "suv"
    profile("Carroceria", [
        (-L / 2 + (0.10 if _suv else 0.06), 0.16),
        (-L / 2 + (0.03 if _suv else 0.02), body_top * (0.60 if _suv else 0.70)),
        (-L / 2 + (0.17 if _suv else 0.12), body_top * (0.90 if _suv else 0.94)),
        (cab_x0 - 0.18, body_top),
        (cab_x1 + 0.10, body_top * 0.99), (wx_f + 0.28, hood_z),
        (L / 2 - (0.15 if _suv else 0.10), hood_z * (0.70 if _suv else 0.78)),
        (L / 2 - 0.02, hood_z * (0.44 if _suv else 0.52)),
        (L / 2 - 0.06, 0.18 + gc), (wx_f, 0.10 + gc), (0.0, 0.08 + gc),
        (wx_r, 0.10 + gc),
    ], 0.44, body, bevel=0.062 if _suv else 0.045,
        taper=0.78 if _suv else 0.84)
    # faceted character line + lower door sculpt (mid-poly finish
    # like the moto street, rodada 10): a crease ribbon hugging each
    # flank from headlight to tail light, darker shade of the paint
    _body_rgb = tuple(PEC.get("carroceria") or col("principal", (0.5, 0.1, 0.1)))
    crease_m = mat("VincoCarro", tuple(c * 0.55 for c in _body_rgb),
                   0.35, 0.05, "paint", 2.0)
    for _sgn in (1, -1):
        flank_ribbon("VincoLateral",
                     [(L / 2 - 0.16, hood_z - 0.16, 0.030),
                      (cab_x1 - 0.05, body_top - 0.13, 0.036),
                      (cab_cx, body_top - 0.11, 0.036),
                      (cab_x0 + 0.05, body_top - 0.13, 0.036),
                      (-L / 2 + 0.16, body_top - 0.16, 0.030)],
                     lambda x, z: 0.442, crease_m, sgn=_sgn, thick=0.010)
        flank_ribbon("VincoBaixo",
                     [(wx_f - 0.30, 0.30 + gc, 0.05),
                      (0.0, 0.26 + gc, 0.06),
                      (wx_r + 0.30, 0.30 + gc, 0.05)],
                     lambda x, z: 0.438, crease_m, sgn=_sgn, thick=0.008)
    cab_h = max(0.18, (roof_z - body_top) / 2)
    # glasshouse: sloped windshield + curved roof line + sloped rear
    # SUV glasshouse slopes down to the tail + thick D-pillar in body
    # color: a flat roof to a vertical tail read as a van (rodada 11)
    # SUV glasshouse ends well before the tail with a thick body-
    # colour D-pillar and a sloping roof (rodada 14: glass to the
    # tail + flat roof read as a van)
    _cab_x0_g = cab_x0 + (0.24 if SUB == "suv" else 0.0)
    _rear_top = _cab_x0_g + (0.20 if SUB == "suv" else 0.10)
    _rear_roof_z = roof_z - (0.17 if SUB == "suv" else 0.10)
    profile("Cabine", [
        (_cab_x0_g - 0.06, body_top - 0.04), (_rear_top, _rear_roof_z),
        (cab_cx - cab_sx * 0.35, roof_z), (cab_cx + cab_sx * 0.42, roof_z - 0.02),
        (cab_x1 + 0.02, body_top + cab_h * 0.35), (cab_x1 - 0.08, body_top - 0.04),
        (cab_cx, body_top - 0.10),
    ], 0.36, glass, bevel=0.055 if SUB == "suv" else 0.04,
        taper=0.75 if SUB == "suv" else 0.80)
    _roof_cx = cab_cx + (0.10 if SUB == "suv" else 0.0)
    soft_box("Teto", (_roof_cx, 0, roof_z - 0.035),
             (cab_sx * (0.62 if SUB == "suv" else 0.78), 0.30, 0.026), roof_m,
             rot=(0, math.radians(5.0 if SUB == "suv" else 0), 0))
    if SUB == "suv":
        for sy in (0.365, -0.365):
            box("ColunaD", (cab_x0 + 0.10, sy, body_top + cab_h * 0.72),
                (0.24, 0.018, cab_h * 0.95), body, 0.012,
                rot=(0, math.radians(-22), 0))
    for sy in (0.405, -0.405):
        box("Coluna", (cab_cx, sy, body_top + cab_h * 0.82), (0.035, 0.012, cab_h * 0.72), body, 0.01)
        _door_xs = ((cab_x1 - 0.05, cab_x0 + 0.05) if SUB == "esportivo"
                    else (cab_x1 - 0.05, cab_cx, cab_x0 + 0.05))
        for dx in _door_xs:
            box("LinhaPorta", (dx, sy * 1.14, body_top * 0.62), (0.012, 0.008, body_top * 0.32), ESCURA, 0.004)
        box("LinhaPortaBase", (cab_cx, sy * 1.14, 0.24 + gc), (cab_sx * 0.8, 0.008, 0.012), ESCURA, 0.004)
        _handle_xs = ((cab_cx - cab_sx * 0.45,) if SUB == "esportivo"
                      else (cab_cx + cab_sx * 0.45, cab_cx - cab_sx * 0.55))
        for dx in _handle_xs:
            box("MacanetaBolso", (dx, sy * 1.145, body_top - 0.06), (0.085, 0.01, 0.03), ESCURA, 0.01)
            box("Macaneta", (dx, sy * 1.16, body_top - 0.055), (0.065, 0.014, 0.016), CROMO, 0.008)
        box("FrisoLateral", (0, sy * 1.15, 0.34), (0.85, 0.01, 0.025),
            pmat("GrafismoCarroCor", "grafismo", "paint", CROMO, 0.35, 0.05), 0.008)
    for sx, wr in ((wx_f, wr_f), (wx_r, wr_r)):
        for sy in (0.44, -0.44):
            # wheel-arch lip with thickness, hugging the tire
            arc_panel("ArcoRoda", (sx, sy * 1.06, wr), wr + 0.035, 0.055, 0.03,
                      -12, 192, ESCURA if SUB in ("suv", "picape") else body)
            # low-profile tire: thinner sidewall, wider tread band
            torus("PneuCarro", (sx, sy, wr), wr - 0.045, 0.052, ESCURA,
                  (math.radians(90), 0, 0))
            for i in range(18):
                a = i * 2 * math.pi / 18
                raw_box("SulcoPneuCarro",
                        (sx + math.cos(a) * (wr - 0.014), sy,
                         wr + math.sin(a) * (wr - 0.014)),
                        (0.016, 0.044, 0.005), ESCURA,
                        rot=(0, -a + (0.3 if i % 2 else -0.3), 0))
            cyl("DiscoRoda", (sx, sy, wr), wr * 0.62, 0.10, ESCURA,
                (math.radians(90), 0, 0))
            # rodada 17: brake disc + caliper visible between spokes,
            # sidewall ring separating tire from rim
            cyl("DiscoFreioCarro", (sx, sy * 1.10, wr), wr * 0.40, 0.018,
                CROMO, (math.radians(90), 0, 0), vertices=20)
            raw_box("PincaFreioCarro",
                    (sx - wr * 0.30, sy * 1.13, wr + wr * 0.22),
                    (0.035, 0.020, 0.055), VERMELHO,
                    rot=(0, math.radians(30), 0))
            torus("AnelPneuCarro", (sx, sy * 1.13, wr), wr * 0.80, 0.007,
                  ESCURA, (math.radians(90), 0, 0),
                  major_seg=28, minor_seg=6)
            torus("Aro", (sx, sy * 1.14, wr), wr * 0.58, 0.026, aro_m, (math.radians(90), 0, 0))
            nsp = 5 if DET.get("roda_tipo", "liga") == "liga" else 10
            for i in range(nsp):
                a = i * math.radians(360 / nsp)
                soft_box("Raio", (sx + math.cos(a) * wr * 0.3, sy * 1.14,
                                  wr + math.sin(a) * wr * 0.3),
                         (wr * 0.3, 0.02, 0.03 if nsp == 5 else 0.013), aro_m,
                         rot=(0, -a, 0))
            cyl("Cubo", (sx, sy * 1.14, wr), 0.045, 0.05, ESCURA, (math.radians(90), 0, 0))
            for i in range(5):  # lug nuts + center cap
                a = i * math.radians(72) + 0.3
                cyl("ParafusoRoda", (sx + math.cos(a) * 0.032, sy * 1.17,
                                     wr + math.sin(a) * 0.032),
                    0.011, 0.02, CROMO, (math.radians(90), 0, 0))
            cyl("CalotaCentro", (sx, sy * 1.18, wr), 0.02, 0.018, body,
                (math.radians(90), 0, 0))
    # headlight shape from the photo: elongated slit (sport/modern),
    # round (classic), or trapezoidal housing
    _farol_forma = DET.get("farol_forma", "trapezoidal")
    _lens = {"alongado": (0.022, 0.125, 0.034),
             "redondo": (0.026, 0.062, 0.062)}.get(_farol_forma,
                                                   (0.024, 0.096, 0.056))
    _smoked = mat("FarolFume", (0.05, 0.07, 0.10), 0.12, 0.1, "glass", 2.0)
    for sy in (0.28, -0.28):
        # rodada 15: twin round reflectors on a bright lens read as
        # eyes from the front. Smoked elongated lens sunk into the
        # nose, one projector on the outer third, DRL strip along
        # the top edge running into the grille. Round classic
        # headlights keep a single round lens (that IS the shape).
        soft_box("FarolCaixa", (L / 2 - 0.10, sy, hood_z - 0.105),
                 (0.04, _lens[1] + 0.016, _lens[2] + 0.012), ESCURA)
        if _farol_forma == "redondo":
            sphere("Farol", (L / 2 - 0.075, sy, hood_z - 0.105),
                   _lens, head_m)
            cyl("RefletorFarol", (L / 2 - 0.045, sy, hood_z - 0.10),
                0.030, 0.02, CROMO, (0, math.radians(90), 0))
        else:
            sphere("Farol", (L / 2 - 0.080, sy, hood_z - 0.105),
                   (0.020, _lens[1] + 0.018, _lens[2] * 0.72), _smoked)
            _sgn = 1 if sy > 0 else -1
            cyl("ProjetorFarol", (L / 2 - 0.052, sy + _sgn * 0.055,
                                  hood_z - 0.108),
                0.024, 0.018, CROMO, (0, math.radians(90), 0))
            sphere("LenteProjetor", (L / 2 - 0.042, sy + _sgn * 0.055,
                                     hood_z - 0.108),
                   (0.010, 0.017, 0.017), VIDRO)
            box("LedFarol", (L / 2 - 0.046, sy - _sgn * 0.012,
                             hood_z - 0.058),
                (0.010, _lens[1] + 0.030, 0.011), BRANCO)
        sphere("Seta", (L / 2 - 0.07, sy * 1.42, hood_z - 0.10),
               (0.032, 0.038, 0.042), AMBAR)
        soft_box("Lanterna", (-L / 2 + 0.04, sy, body_top - 0.12), (0.045, 0.13, 0.07), tail_m)
    # grille follows the photo/subtype: tall barred grille on
    # SUV/pickup, low wide intake on sport, slim slot otherwise;
    # skipped when the photo shows no dark grille mass
    if SUB in ("suv", "picape"):
        box("Grade", (L / 2 - 0.05, 0, hood_z - 0.22), (0.05, 0.30, 0.11), grade_m, 0.03)
        for dz in (-0.06, 0.0, 0.06):
            box("GradeFilete", (L / 2 - 0.02, 0, hood_z - 0.22 + dz), (0.02, 0.28, 0.016), aro_m, 0.006)
        box("ProtetorCarter", (L / 2 - 0.10, 0, 0.13 + gc), (0.12, 0.30, 0.03), aro_m, 0.01,
            rot=(0, math.radians(18), 0))
    elif SUB == "esportivo":
        box("Grade", (L / 2 - 0.04, 0, 0.20), (0.05, 0.38, 0.07), grade_m, 0.02)
        for sy in (0.30, -0.30):
            box("EntradaAr", (L / 2 - 0.05, sy, 0.30), (0.04, 0.10, 0.06), grade_m, 0.015)
    elif DET.get("grade_presente", True):
        box("Grade", (L / 2 - 0.05, 0, hood_z - 0.26), (0.05, 0.30, 0.11), grade_m, 0.03)
        for dz in (-0.05, 0.0, 0.05):
            box("GradeFilete", (L / 2 - 0.02, 0, hood_z - 0.26 + dz), (0.02, 0.28, 0.014), aro_m, 0.006)
    soft_box("ParaChoqueDianteiro", (L / 2 - 0.06, 0, 0.20), (0.08, 0.45, 0.075), bumper)
    soft_box("ParaChoqueTraseiro", (-L / 2 + 0.06, 0, 0.22), (0.08, 0.45, 0.075), bumper)
    box("PlacaDianteira", (L / 2 + 0.02, 0, 0.20), (0.012, 0.14, 0.045), BRANCO, 0.005)
    box("PlacaTraseira", (-L / 2 - 0.02, 0, body_top - 0.24), (0.012, 0.14, 0.045), BRANCO, 0.005)
    cyl("LogoGrade", (L / 2 + 0.005, 0, hood_z - 0.26), 0.045, 0.025, CROMO,
        (0, math.radians(90), 0))
    cyl("LogoGradeCentro", (L / 2 + 0.02, 0, hood_z - 0.26), 0.028, 0.012, body,
        (0, math.radians(90), 0))
    # windshield wipers resting at the base of the glass
    for sy in (0.17, -0.17):
        poly_tube("Limpador", [(cab_x1 + 0.03, sy, body_top + 0.02),
                               (cab_x1 - 0.10, sy * 1.25, body_top + cab_h * 0.62)],
                  0.011, ESCURA)
        tube("Palheta", (cab_x1 - 0.10, sy * 1.25, body_top + cab_h * 0.62),
             (cab_x1 - 0.20, sy * 1.45, body_top + cab_h * 0.95), 0.016, ESCURA)
    for sy in (0.455, -0.455):
        box("SaiaLateral", (0, sy, 0.155), (0.62, 0.02, 0.055), ESCURA, 0.015)
    # shark-fin antenna on the roof rear
    soft_box("Antena", (cab_x0 + 0.17, 0, roof_z + 0.012),
             (0.052, 0.012, 0.024), body, rot=(0, math.radians(-16), 0))
    # dual exhaust tips
    for sy in (0.30, -0.30):
        cyl("Escapamento", (-L / 2 + 0.02, sy, 0.14), 0.038, 0.17, CROMO,
            (0, math.radians(90), 0))
        cyl("EscapamentoBoca", (-L / 2 - 0.065, sy, 0.14), 0.030, 0.02, ESCURA,
            (0, math.radians(90), 0))
    for sy in (0.485, -0.485):
        mz = body_top + cab_h * 1.05
        tube("HasteRetrovisorCarro", (cab_x1 - 0.06, sy * 0.68, mz - 0.05),
             (cab_x1 - 0.03, sy * 0.94, mz), 0.027, ESCURA)
        soft_box("Retrovisor", (cab_x1 - 0.03, sy, mz), (0.075, 0.038, 0.055), body)
        box("RetrovisorVidro", (cab_x1 - 0.098, sy, mz), (0.010, 0.032, 0.046), CROMO, 0.005)


    # ---- rodada 17 fine detail: panel gaps, trim, brakes, lamps ----
    # hood + trunk shutlines (dark gap with the panel edge beside it)
    for sy in (0.315, -0.315):
        poly_tube("VaoCapo", [(cab_x1 + 0.06, sy, body_top - 0.015),
                              ((cab_x1 + L / 2) / 2, sy, hood_z + 0.012),
                              (L / 2 - 0.16, sy * 0.92, hood_z - 0.055)],
                  0.006, ESCURA)
        poly_tube("VaoPortaMalas", [(cab_x0 - 0.08, sy, body_top - 0.01),
                                    (-L / 2 + 0.22, sy, body_top - 0.045)],
                  0.006, ESCURA)
        # chrome window beltline + C-pillar in body colour
        box("FrisoVidro", (cab_cx, sy * 1.31, body_top + 0.018),
            (cab_sx * 0.92, 0.009, 0.014), CROMO, 0.004)
        box("ColunaC", (cab_x0 + 0.02, sy * 1.29, body_top + cab_h * 0.78),
            (0.075, 0.012, cab_h * 0.80), body, 0.008,
            rot=(0, math.radians(24), 0))
        # side repeater indicator on the front fender
        box("SetaLateral", (wx_f + 0.34, sy * 1.43, body_top - 0.14),
            (0.045, 0.010, 0.020), AMBAR, 0.006)
        # mirror indicator strip
        box("SetaRetrovisor", (cab_x1 - 0.03, sy * 1.545,
                               body_top + cab_h * 1.05),
            (0.055, 0.008, 0.014), AMBAR, 0.004)
    # fuel flap: ring + lid on the rear flank (one side, like a car)
    cyl("TampaCombustivel", (wx_r - 0.02, -0.452, body_top - 0.10),
        0.048, 0.012, crease_m, (math.radians(90), 0, 0), vertices=20)
    cyl("TampaCombustivelCentro", (wx_r - 0.02, -0.456, body_top - 0.10),
        0.040, 0.012, body, (math.radians(90), 0, 0), vertices=20)
    # grille mesh: vertical bars over the dark grille mass
    if SUB != "esportivo" and DET.get("grade_presente", True):
        _gz = hood_z - (0.22 if SUB in ("suv", "picape") else 0.26)
        for i in range(7):
            raw_box("GradeMalha", (L / 2 + 0.002, -0.24 + i * 0.08, _gz),
                    (0.008, 0.011, 0.085), ESCURA)
    # segmented tail lamp + plate characters (reads as detail, not text)
    for sy in (0.28, -0.28):
        for i in range(3):
            raw_box("LanternaSegmento",
                    (-L / 2 - 0.008, sy - 0.07 + i * 0.07, body_top - 0.12),
                    (0.006, 0.026, 0.045), BRANCO if i == 1 else VERMELHO)
    for px, pz in ((L / 2 + 0.035, 0.20), (-L / 2 - 0.035, body_top - 0.24)):
        for i in range(4):
            raw_box("PlacaCaractere", (px, -0.075 + i * 0.05, pz),
                    (0.004, 0.016, 0.028), ESCURA)
    # detected two-tone/stripes as a curved graphic ribbon on the
    # flank -- only when the accent is chromatic or light (a near-
    # black accent is windows/wheels, rodada 14, never paint)
    _pc = PEC.get("grafismo") or PEC.get("padrao") or DET.get("padrao_cor")
    if ((PADRAO in ("dois_tons", "listras_h")
         and DET.get("padrao_intensidade", 0) >= 0.6)
        or PEC.get("grafismo")) and _pc and \
            (max(_pc) - min(_pc) > 0.12 or sum(_pc) > 0.9):
        for _sgn in (1, -1):
            flank_ribbon("GrafismoCarro", _geo_points([(L / 2 - 0.30, 0.34 + gc, 0.030),
                          (0.25, 0.40 + gc, 0.052), (-0.30, 0.44 + gc, 0.052),
                          (-L / 2 + 0.28, 0.50 + gc, 0.026)]),
                         lambda x, z: 0.450, PADRAO_M, _sgn, thick=0.008)
            flank_ribbon("GrafismoCarroFilete",
                         [(L / 2 - 0.30, 0.28 + gc, 0.012),
                          (0.25, 0.33 + gc, 0.016), (-0.30, 0.37 + gc, 0.016),
                          (-L / 2 + 0.28, 0.43 + gc, 0.010)],
                         lambda x, z: 0.450, PADRAO_M, _sgn, thick=0.008)

    # ---- subtype identity + detected pattern (rodada 4) ----
    padrao_flancos(-L/2 + 0.18, L/2 - 0.18, 0.448, 0.20, body_top - 0.04)
    if SUB == "picape":
        bed_x0, bed_x1 = -L/2 + 0.06, cab_x0 - 0.04
        bed_cx, bed_sx = (bed_x0 + bed_x1) / 2, (bed_x1 - bed_x0) / 2
        box("CacambaFundo", (bed_cx, 0, body_top - 0.015),
            (bed_sx, 0.36, 0.025), ESCURA)
        for i in range(5):
            box("CacambaRipinha", (bed_x0 + 0.08 + i * bed_sx * 0.36, 0,
                                   body_top + 0.012), (0.025, 0.34, 0.012), SECUNDARIA, 0.005)
        for sy in (0.415, -0.415):
            box("CacambaLateral", (bed_cx, sy, body_top + 0.075),
                (bed_sx, 0.035, 0.085), body, 0.02)
            box("CacambaBorda", (bed_cx, sy, body_top + 0.165),
                (bed_sx, 0.045, 0.018), ESCURA, 0.008)
        box("CacambaTampa", (bed_x0 + 0.02, 0, body_top + 0.075),
            (0.03, 0.42, 0.085), body, 0.02)
        box("MacanetaTampa", (bed_x0 - 0.015, 0, body_top + 0.10),
            (0.015, 0.09, 0.025), ESCURA, 0.006)
        box("DegrauTampa", (bed_x0 - 0.05, 0, 0.20), (0.06, 0.30, 0.025), ESCURA, 0.008)
        box("VidroTraseiroCabine", (cab_x0 - 0.015, 0, body_top + cab_h * 0.95),
            (0.02, 0.30, cab_h * 0.62), glass, 0.01)
        for sy in (0.34, -0.34):  # roll bar behind the cab
            tube("SantoAntonio", (cab_x0 - 0.10, sy, body_top),
                 (cab_x0 - 0.10, sy, body_top + cab_h * 1.55), 0.028, ESCURA)
        tube("SantoAntonioTopo", (cab_x0 - 0.10, -0.34, body_top + cab_h * 1.55),
             (cab_x0 - 0.10, 0.34, body_top + cab_h * 1.55), 0.028, ESCURA)
    elif SUB == "suv":
        for sy in (0.24, -0.24):
            tube("RackTeto", (cab_x0 + 0.38, sy, roof_z + 0.022),
                 (cab_x1 - 0.24, sy, roof_z + 0.022), 0.018, ESCURA)
            for dx in (cab_x0 + 0.36, cab_cx + 0.08, cab_x1 - 0.22):
                box("RackPe", (dx, sy, roof_z + 0.012), (0.035, 0.03, 0.022), ESCURA, 0.008)
            box("Estribo", (0, sy * 1.95, 0.17), (0.62, 0.045, 0.028), ESCURA, 0.01)
        # estepe = pneu de verdade (torus + cubo), nao placa/capa
        # redonda chapada (rodada 15: lia placa na traseira)
        torus("EstepeTraseiro", (-L/2 - 0.055, 0, body_top - 0.08),
              0.155, 0.052, ESCURA, (0, math.radians(90), 0))
        cyl("EstepeCubo", (-L/2 - 0.075, 0, body_top - 0.08), 0.085,
            0.05, aro_m, (0, math.radians(90), 0))
        cyl("EstepeCentro", (-L/2 - 0.105, 0, body_top - 0.08), 0.035,
            0.03, ESCURA, (0, math.radians(90), 0))
    elif SUB == "hatch":
        profile("VidroTraseiroHatch", [(cab_x0 + 0.06, roof_z - 0.03),
                (cab_x0 - 0.34, body_top + 0.10), (cab_x0 - 0.42, body_top - 0.02),
                (cab_x0 - 0.02, body_top - 0.06)], 0.34, glass, bevel=0.03, taper=0.85)
        box("SpoilerHatch", (cab_x0 - 0.10, 0, roof_z + 0.045),
            (0.16, 0.34, 0.022), body, 0.01, rot=(0, math.radians(14), 0))
    elif SUB == "esportivo":
        for sy in (0.30, -0.30):
            tube("SuporteAerofolio", (-L/2 + 0.16, sy, body_top),
                 (-L/2 + 0.10, sy, body_top + 0.20), 0.024, ESCURA)
        box("Aerofolio", (-L/2 + 0.08, 0, body_top + 0.23),
            (0.17, 0.46, 0.025), ESCURA, 0.01, rot=(0, math.radians(-10), 0))
        box("Splitter", (L/2 - 0.02, 0, 0.085), (0.14, 0.46, 0.028), ESCURA, 0.01)
        for sy in (0.11, -0.11):  # racing stripes over hood/roof/trunk
            box("ListraCapo", ((cab_x1 + L/2) / 2 + 0.04, sy, hood_z + 0.012),
                ((L/2 - cab_x1) / 2 - 0.02, 0.075, 0.012), PADRAO_M, 0.005,
                rot=(0, math.radians(-6), 0))
            box("ListraTeto", (cab_cx, sy, roof_z + 0.012),
                (cab_sx * 0.72, 0.075, 0.012), PADRAO_M, 0.005)
            box("ListraTraseira", ((cab_x0 - L/2) / 2, sy, body_top + 0.012),
                ((cab_x0 + L/2) / 2 - 0.04, 0.075, 0.012), PADRAO_M, 0.005)
    else:  # seda: trunk lip
        box("SpoilerSeda", (-L/2 + 0.10, 0, body_top + 0.025),
            (0.13, 0.40, 0.02), body, 0.01, rot=(0, math.radians(8), 0))

    # rodada 33: assinatura de cada subtipo de carro
    if SUB == "suv":
        for sy in (0.30, -0.30):
            cyl("FarolNeblinaSuv", (L / 2 - 0.01, sy, 0.24), 0.045, 0.03,
                BRANCO, (0, math.radians(90), 0))
            box("MolduraCaixaRodaSuv", (wx_f, sy * 1.62, wr_f + 0.02),
                (wr_f * 1.15, 0.035, 0.07), ESCURA, 0.015)
        # snorkel fino colado na coluna A (o grosso lia como
        # barra no teto na previa da rodada 33)
        tube("SnorkelSuv", (cab_x1 + 0.04, -0.46, hood_z),
             (cab_x1 - 0.10, -0.44, roof_z - 0.02), 0.022, ESCURA)
    elif SUB == "picape":
        box("CapotaMaritimaPicape", ((cab_x0 - L / 2) / 2 - 0.02, 0,
                                     body_top + 0.035),
            ((cab_x0 + L / 2) / 2 - 0.06, 0.40, 0.028), ESCURA, 0.012)
        for sy in (0.47, -0.47):
            box("EstriboPicape", (0.05, sy, 0.17), (0.55, 0.045, 0.028),
                ESCURA, 0.01)
            box("ParaBarroPicape", (wx_r - wr_r - 0.03, sy * 0.92, 0.20),
                (0.025, 0.11, 0.17), ESCURA, 0.008)
        box("EngateReboquePicape", (-L / 2 - 0.07, 0, 0.22),
            (0.07, 0.05, 0.05), ESCURA, 0.01)
        sphere("BolaEngatePicape", (-L / 2 - 0.13, 0, 0.27),
               (0.035, 0.035, 0.035), CROMO)
    elif SUB == "hatch":
        tube("LimpadorTraseiroHatch", (cab_x0 - 0.30, 0.10, body_top + 0.16),
             (cab_x0 - 0.38, -0.14, body_top + 0.24), 0.011, ESCURA)
        cyl("EscapeCentralHatch", (-L / 2 - 0.03, 0, 0.20), 0.042, 0.10,
            CROMO, (0, math.radians(90), 0))
    elif SUB == "esportivo":
        for i in range(5):
            box("AletaDifusorEsportivo", (-L / 2 + 0.02, -0.24 + i * 0.12,
                                          0.16), (0.10, 0.014, 0.09),
                ESCURA, 0.005, rot=(0, math.radians(12), 0))
        for sy in (0.475, -0.475):
            box("EntradaArLateralEsportivo", (cab_x0 - 0.18, sy,
                                              body_top - 0.12),
                (0.22, 0.014, 0.13), ESCURA, 0.01,
                rot=(0, math.radians(-8), 0))
        for sy in (0.16, -0.16):
            cyl("EscapeDuploEsportivo", (-L / 2 - 0.03, sy, 0.22), 0.040,
                0.10, CROMO, (0, math.radians(90), 0))
    else:  # seda
        for sy in (0.17, -0.17):
            cyl("EscapeDuploSeda", (-L / 2 - 0.02, sy, 0.20), 0.034, 0.09,
                CROMO, (0, math.radians(90), 0))
        for i in range(3):
            box("FileteGradeSeda", (L / 2 - 0.005, 0, hood_z - 0.10 - i * 0.055),
                (0.014, 0.30, 0.014), CROMO, 0.004)
    # antena tubarao comum (menos picape/esportivo com aerofolio)
    if SUB in ("seda", "hatch", "suv"):
        facet_profile("AntenaTubaraoCarro",
                      [(cab_x0 + 0.10, roof_z + 0.005),
                       (cab_x0 + 0.24, roof_z + 0.005),
                       (cab_x0 + 0.13, roof_z + 0.075)],
                      0.018, body, bevel=0.006, taper=0.8)
    # rodada 122: hardware fino comum a todos os subtipos
    # sensores de estacionamento (discos embutidos nos para-choques)
    for _sx, _sz in ((L / 2 + 0.004, 0.30), (-L / 2 - 0.004, 0.32)):
        for _sy in (-0.33, -0.12, 0.12, 0.33):
            cyl("SensorEstacionamento", (_sx, _sy, _sz), 0.020, 0.012,
                ESCURA, (0, math.radians(90), 0), vertices=8)
    # camera de re + luz de placa traseira
    raw_box("CameraReCarro", (-L / 2 - 0.012, 0, body_top - 0.10),
        (0.016, 0.045, 0.030), ESCURA)
    sphere("LenteCameraRe", (-L / 2 - 0.028, 0, body_top - 0.10),
           (0.012, 0.016, 0.016), VIDRO, segments=12, rings=8)
    for _sy in (0.09, -0.09):
        raw_box("LuzPlacaCarro", (-L / 2 - 0.008, _sy, 0.44),
            (0.010, 0.035, 0.016), BRANCO)
    # esguichos do para-brisa no capo
    for _sy in (0.18, -0.18):
        raw_box("EsguichoCarro", (cab_x1 + 0.10, _sy, hood_z + 0.018),
            (0.035, 0.022, 0.014), ESCURA)

    # ---- rodada 137: subtipos de servico (ambulancia/viatura/
    # taxi/van). Equipamento sobre o carro aprovado; van e
    # ambulancia ganham caixa alta atras + fileira de janelas.
    if SUB in ("ambulancia", "viatura", "taxi", "van"):
        _acento_serv = pmat("ServicoAcentoCor", "acento", "paint",
                            EXTRA, 0.4, 0.05)
        _azul_sirene = mat("SireneAzulCor", (0.05, 0.20, 0.85), 0.2,
                           0.0, "glass", 1.0)
        if SUB in ("van", "ambulancia"):
            # caixa alta da traseira ate a cabine
            soft_box("CaixaVan", (-0.42, 0, roof_z - 0.16),
                     (0.72, 0.43, 0.30), body, power=0.68)
            for sy in (0.44, -0.44):
                for i in range(3):
                    box("JanelaVan", (-0.85 + i * 0.42, sy,
                                      roof_z - 0.10),
                        (0.16, 0.012, 0.13), glass, 0.015)
                box("LinhaPortaCorredicaVan", (-0.10, sy * 1.01,
                                               body_top * 0.62),
                    (0.012, 0.008, body_top * 0.34), ESCURA)
            box("PortaTraseiraVan", (-L / 2 - 0.01, 0, roof_z - 0.28),
                (0.02, 0.38, 0.34), body, 0.01)
            box("LinhaPortaTraseiraVan", (-L / 2 - 0.025, 0,
                                          roof_z - 0.28),
                (0.008, 0.012, 0.32), ESCURA, 0.003)
        if SUB in ("ambulancia", "viatura"):
            # barra de sirene vermelho/azul no teto
            box("BaseSirene", (cab_cx, 0, roof_z + 0.035),
                (0.16, 0.34, 0.035), ESCURA, 0.01)
            soft_box("SireneVermelha", (cab_cx, 0.17, roof_z + 0.10),
                     (0.13, 0.15, 0.055), VERMELHO)
            soft_box("SireneAzul", (cab_cx, -0.17, roof_z + 0.10),
                     (0.13, 0.15, 0.055), _azul_sirene)
            for sy in (0.465, -0.465):
                box("FaixaServico", (0, sy, body_top * 0.52),
                    (L / 2 - 0.12, 0.010, 0.075), _acento_serv, 0.006)
        if SUB == "ambulancia":
            for sy in (0.465, -0.465):
                box("CruzAmbulanciaV", (-0.42, sy, roof_z - 0.28),
                    (0.055, 0.010, 0.17), VERMELHO, 0.004)
                box("CruzAmbulanciaH", (-0.42, sy, roof_z - 0.28),
                    (0.17, 0.010, 0.055), VERMELHO, 0.004)
        if SUB == "viatura":
            _ouro = mat("EscudoViaturaCor", (0.85, 0.62, 0.12), 0.3,
                        0.7, "chrome", 2.0)
            for sy in (0.465, -0.465):
                cyl("EscudoViatura", (cab_cx - 0.1, sy, body_top * 0.78),
                    0.085, 0.016, _ouro, (math.radians(90), 0, 0),
                    vertices=20)
        if SUB == "taxi":
            box("LetreiroTaxi", (cab_cx, 0, roof_z + 0.075),
                (0.14, 0.20, 0.06), BRANCO, 0.012)
            box("FaixaLetreiroTaxi", (cab_cx, 0, roof_z + 0.075),
                (0.145, 0.205, 0.018), _acento_serv, 0.004)
            for sy in (0.465, -0.465):
                for i in range(11):
                    if i % 2 == 0:
                        box("XadrezTaxi",
                            (-0.95 + i * 0.19, sy, body_top * 0.50),
                            (0.09, 0.010, 0.055), ESCURA, 0.003)
                    else:
                        box("XadrezTaxi",
                            (-0.95 + i * 0.19, sy, body_top * 0.50 + 0.11),
                            (0.09, 0.010, 0.055), ESCURA, 0.003)
    # rodada 147: detalhe fino dos subtipos de servico
    if SUB in ("ambulancia", "viatura", "taxi", "van"):
        _ac147 = pmat("ServicoAcentoCor", "acento", "paint", EXTRA,
                      0.4, 0.05)
        _az147 = mat("SireneAzulCor", (0.05, 0.20, 0.85), 0.2, 0.0,
                     "glass", 1.0)
        # antena de radio no teto (todos os de servico)
        tube("AntenaServico", (cab_cx - 0.42, -0.30, roof_z + 0.02),
             (cab_cx - 0.50, -0.34, roof_z + 0.42), 0.007, ESCURA)
    if SUB == "ambulancia":
        # cruz vermelha no teto da caixa + luzes de cena laterais
        raw_box("CruzTetoAmbulancia", (-0.42, 0, roof_z + 0.155),
                (0.30, 0.09, 0.012), VERMELHO)
        raw_box("CruzTetoAmbulancia", (-0.42, 0, roof_z + 0.155),
                (0.09, 0.30, 0.012), VERMELHO)
        for sy in (0.45, -0.45):
            for _x in (-0.95, -0.42, 0.10):
                raw_box("LuzCenaAmbulancia", (_x, sy, roof_z + 0.06),
                        (0.09, 0.014, 0.045), BRANCO)
            raw_box("EstriboAmbulancia", (-0.35, sy * 1.06, 0.20),
                    (0.55, 0.07, 0.025), ESCURA)
        # xadrez refletivo traseiro + degrau e corrimao da porta
        for _i in range(6):
            raw_box("XadrezTraseiroAmbulancia",
                    (-L / 2 - 0.045, -0.30 + _i * 0.12, 0.34),
                    (0.012, 0.055, 0.07),
                    VERMELHO if _i % 2 == 0 else BRANCO)
        raw_box("DegrauTraseiroAmbulancia", (-L / 2 - 0.10, 0, 0.16),
                (0.10, 0.34, 0.03), ESCURA)
        tube("CorrimaoTraseiroAmbulancia", (-L / 2 - 0.04, 0.40, 0.45),
             (-L / 2 - 0.04, 0.40, 0.95), 0.014, CROMO)
    if SUB == "viatura":
        # quebra-mato dianteiro + luzes na grade + farol de busca
        for sy in (0.30, -0.30):
            tube("QuebraMatoViatura", (L / 2 + 0.05, sy, 0.16),
                 (L / 2 + 0.09, sy, 0.52), 0.024, ESCURA)
            raw_box("LuzGradeViatura", (L / 2 + 0.02, sy * 0.55, 0.42),
                    (0.02, 0.07, 0.045),
                    VERMELHO if sy > 0 else _az147)
        for _z in (0.24, 0.44):
            tube("QuebraMatoViatura", (L / 2 + 0.08, -0.32, _z),
                 (L / 2 + 0.08, 0.32, _z), 0.022, ESCURA)
        tube("HasteFarolBuscaViatura", (cab_x1 - 0.05, 0.44, 0.72),
             (cab_x1 + 0.06, 0.50, 0.82), 0.014, ESCURA)
        sphere("FarolBuscaViatura", (cab_x1 + 0.08, 0.51, 0.84),
               (0.045, 0.045, 0.05), BRANCO, segments=12, rings=8)
        # faixa no capo seguindo a do flanco
        raw_box("FaixaCapoViatura", (cab_x1 + 0.26, 0, hood_z + 0.012),
                (0.24, 0.11, 0.008), _ac147,
                rot=(0, math.radians(-8), 0))
    if SUB == "taxi":
        # suporte + luz do letreiro, circulo nas portas, faixa do capo
        for sy in (0.14, -0.14):
            tube("SuporteLetreiroTaxi", (cab_cx, sy, roof_z + 0.01),
                 (cab_cx, sy, roof_z + 0.06), 0.012, ESCURA)
            sphere("CirculoPortaTaxi", (cab_cx - 0.05, sy * 3.35,
                                         body_top * 0.72),
                   (0.10, 0.014, 0.10), BRANCO, segments=16, rings=10)
            sphere("CirculoPortaTaxi", (cab_cx - 0.05, sy * 3.38,
                                         body_top * 0.72),
                   (0.05, 0.012, 0.05), _ac147, segments=14, rings=8)
        raw_box("LuzLetreiroTaxi", (cab_cx, 0, roof_z + 0.145),
                (0.10, 0.16, 0.018), AMBAR)
        raw_box("FaixaCapoTaxi", (cab_x1 + 0.26, 0, hood_z + 0.012),
                (0.24, 0.12, 0.008), ESCURA,
                rot=(0, math.radians(-8), 0))
    if SUB == "van":
        # trilho da porta corredica + macanetas + janelas traseiras
        for sy in (0.45, -0.45):
            raw_box("TrilhoPortaVan", (-0.35, sy, body_top * 0.86),
                    (0.62, 0.012, 0.022), ESCURA)
            raw_box("MacanetaVan", (0.02, sy * 1.01, body_top * 0.68),
                    (0.10, 0.016, 0.025), ESCURA)
            raw_box("JanelaTraseiraVan", (-L / 2 - 0.045, sy * 0.45,
                                           roof_z - 0.12),
                    (0.014, 0.15, 0.16), glass)
            raw_box("DegrauLateralVan", (0.05, sy * 1.06, 0.18),
                    (0.30, 0.07, 0.025), ESCURA)
        # ventilacao do teto + gancho de reboque
        raw_box("VentilacaoTetoVan", (-0.55, 0, roof_z + 0.16),
                (0.24, 0.24, 0.035), BRANCO)
        torus("GanchoReboqueVan", (-L / 2 - 0.06, 0, 0.24), 0.045,
              0.014, ESCURA, (0, math.radians(90), 0),
              major_seg=14, minor_seg=6)
    # friso cromado do para-choque dianteiro + refletores traseiros
    raw_box("FrisoParaChoqueCarro", (L / 2 + 0.006, 0, 0.20),
        (0.012, 0.40, 0.020), CROMO)
    for _sy in (0.36, -0.36):
        raw_box("RefletorTraseiroCarro", (-L / 2 - 0.006, _sy, 0.26),
            (0.010, 0.070, 0.028), VERMELHO)


def build_cadeira():
    # rounded-rect seat on a frame, curved slatted back; seat/back/
    # leg colors sampled per piece, back height from aspect (rodada 11)
    assento_m = pmat("AssentoCor", "assento", "wood", PRINCIPAL, 0.65)
    _foto_cad = _tela_foto_mat(0.0)  # rodada 174
    if _foto_cad:
        assento_m = _foto_cad
        print("TEXTURA174 cadeira assento")
    encosto_m = pmat("EncostoCor", "encosto", "wood", PRINCIPAL, 0.65)
    pernas_m = pmat("PernasCadeiraCor", "pernas", "wood", SECUNDARIA, 0.7)
    _back_f = clamp(0.62 / max(MED.get("aspect", 0.62), 0.3), 0.85, 1.18)
    soft_box("AssentoBase", (0, 0, 0.58), (0.45, 0.43, 0.055), pernas_m, power=0.55)
    soft_box("Assento", (0, -0.01, 0.65), (0.43, 0.41, 0.065), assento_m, power=0.6)
    # back posts curving back + three horizontal slats + top rail
    for sx in (0.38, -0.38):
        tube("MontanteEncosto", (sx, 0.36, 0.58), (sx, 0.44, 0.58 + 0.47 * _back_f), 0.038, pernas_m, r2=0.032)
        tube("MontanteEncostoTopo", (sx, 0.44, 0.58 + 0.47 * _back_f), (sx, 0.47, 0.58 + 0.94 * _back_f), 0.032, pernas_m, r2=0.027)
        sphere("TopoMontante", (sx, 0.47, 0.60 + 0.94 * _back_f), (0.04, 0.04, 0.04), DETALHE)
    for i, (zz, yy) in enumerate(((0.58 + 0.34 * _back_f, 0.415), (0.58 + 0.56 * _back_f, 0.445), (0.58 + 0.78 * _back_f, 0.465))):
        soft_box("RipinhaEncosto", (0, yy, zz), (0.39, 0.032, 0.085),
                 encosto_m if i != 1 else assento_m, rot=(math.radians(-7), 0, 0), power=0.6)
    soft_box("TraveTopo", (0, 0.475, 0.58 + 0.94 * _back_f), (0.41, 0.04, 0.055), pernas_m, power=0.6)
    # splayed tapered legs + stretchers on all four sides + feet
    for sx in (1, -1):
        for sy in (1, -1):
            tube("Perna", (sx * 0.37, sy * 0.35, 0.58), (sx * 0.42, sy * 0.40, 0.03),
                 0.042, pernas_m, r2=0.027)
            cyl("Pezinho", (sx * 0.42, sy * 0.40, 0.018), 0.045, 0.035, ESCURA)
    for sx in (0.40, -0.40):
        cyl("TravaLateral", (sx, 0, 0.22), 0.023, 0.74, DETALHE, (math.radians(90), 0, 0))
    cyl("TravaFrente", (0, -0.385, 0.26), 0.023, 0.78, DETALHE, (0, math.radians(90), 0))
    cyl("TravaTras", (0, 0.385, 0.18), 0.023, 0.78, DETALHE, (0, math.radians(90), 0))
    # seat stitching line
    for i in range(7):
        box("CosturaAssento", (-0.30 + i * 0.10, -0.36, 0.705),
            (0.03, 0.008, 0.008), encosto_m, 0.003)
    # rodada 22 cadeira: seat piping, slat screws, leg ferrules
    for sy in (0.40, -0.42):
        tube("FileteAssento", (-0.40, sy, 0.66), (0.40, sy, 0.66),
             0.012, encosto_m)
    for sx in (0.40, -0.40):
        tube("FileteAssentoLado", (sx, -0.42, 0.66), (sx, 0.40, 0.66),
             0.012, encosto_m)
        for zz, yy in ((0.58 + 0.34 * _back_f, 0.415),
                       (0.58 + 0.78 * _back_f, 0.465)):
            cyl("ParafusoRipinha", (sx * 0.92, yy - 0.035, zz), 0.016,
                0.014, CROMO, (math.radians(90), 0, 0))
    for sx in (1, -1):
        for sy in (1, -1):
            cyl("PonteiraPernaCadeira", (sx * 0.418, sy * 0.398, 0.075),
                0.034, 0.07, CROMO)

def build_animal():
    if SUB == "peixe":
        build_peixe()
        return
    if SUB == "cavalo":
        build_cavalo()
        return
    if SUB == "ave":
        corpo_m = pmat("CorpoCor", "corpo", "fur", PRINCIPAL, 0.8)
        barriga_m = pmat("BarrigaCor", "barriga", "fur", SECUNDARIA, 0.8)
        cabeca_m = pmat("CabecaCor", "cabeca", "fur", corpo_m, 0.8)
        bico_m = pmat("BicoCor", "bico", "plastic",
                      mat("BicoPadrao", col("detalhe", (0.85, 0.35, 0.02)),
                          0.45, 0.0, "plastic", 2.0), 0.45)
        asa_m = pmat("AsaCor", "orelha", "fur", EXTRA, 0.8)
        # egg body tilted up, breast forward, head high
        sphere("CorpoAve", (0, 0, 0.78), (0.46, 0.36, 0.58), corpo_m)
        sphere("PeitoAve", (0.20, 0, 0.72), (0.34, 0.30, 0.46), barriga_m)
        sphere("CabecaAve", (0.28, 0, 1.42), (0.27, 0.25, 0.26), cabeca_m)
        sphere("BochechaAve", (0.42, 0, 1.34), (0.16, 0.20, 0.17), barriga_m)
        cone("Bico", (0.62, 0, 1.40), 0.11, 0.34, bico_m,
             (0, math.radians(96), 0))
        cone("BicoBaixo", (0.56, 0, 1.31), 0.075, 0.24, bico_m,
             (0, math.radians(102), 0))
        for i in range(3):  # crest feathers
            cone("CristaAve", (0.16 - i * 0.07, 0, 1.72 + (0.05 if i == 1 else 0)),
                 0.045, 0.30, cabeca_m, (0, math.radians(-28 - i * 14), 0))
        for sy in (0.20, -0.20):
            sphere("OlhoAveBranco", (0.44, sy, 1.50), (0.055, 0.04, 0.055), BRANCO)
            sphere("OlhoAve", (0.48, sy * 1.05, 1.50), (0.032, 0.026, 0.032), ESCURA)
            # folded wing: flattened teardrop + feather grooves
            w = profile("AsaAve", [(0.28, 1.08), (-0.05, 1.14), (-0.42, 0.72),
                                   (-0.50, 0.42), (-0.12, 0.48), (0.24, 0.66)],
                        0.035, asa_m, bevel=0.02, taper=0.9)
            w.location.y = sy * 1.72
            for i in range(3):
                tube("PenaAsa", (0.16 - i * 0.13, sy * 1.86, 0.98 - i * 0.10),
                     (-0.34 - i * 0.05, sy * 1.86, 0.52 - i * 0.03),
                     0.014, corpo_m)
        for i in range(5):  # tail feather fan
            a = math.radians(-32 + i * 16)
            f = flat_panel("PenaRabo", [(-0.30, -0.045), (-0.95, -0.075),
                                        (-1.02, 0.0), (-0.95, 0.075),
                                        (-0.30, 0.045)], 0.52, 0.022,
                           asa_m if i % 2 else corpo_m, bevel=0.008)
            f.rotation_euler = (a, math.radians(-16), 0)
        for sy in (0.15, -0.15):  # thin legs + toes
            cyl("PernaAve", (0.05, sy, 0.16), 0.028, 0.34, bico_m)
            for i in range(3):
                tube("DedoAve", (0.05, sy, 0.025),
                     (0.24, sy + (i - 1) * 0.09, 0.015), 0.016, bico_m, r2=0.008)
            tube("DedoAveTras", (0.05, sy, 0.025), (-0.10, sy, 0.015),
                 0.014, bico_m, r2=0.008)
        # rodada 23 ave: eye rings, beak ridge, breast scallops,
        # leg scale rings, tail feather shafts
        for sy in (0.20, -0.20):
            torus("AnelOlhoAve", (0.46, sy * 1.08, 1.50), 0.045, 0.010,
                  bico_m, (math.radians(90), 0, 0))
            for i in range(3):
                torus("EscamaPernaAve", (0.05, sy * 0.75, 0.08 + i * 0.09),
                      0.030, 0.007, bico_m)
        tube("CristaBicoAve", (0.50, 0, 1.47), (0.76, 0, 1.40), 0.012,
             barriga_m)
        for i in range(6):
            sphere("EscamaPeitoAve",
                   (0.42 - (i % 3) * 0.05, -0.14 + (i // 3) * 0.28
                    + (i % 2) * 0.07, 0.92 - (i % 3) * 0.16),
                   (0.030, 0.075, 0.075), barriga_m, segments=14, rings=10)

        # rodada 35 ave: fileiras de penas escamadas na asa e
        # peito manchado quando o padrao da foto e manchas
        for sy in (0.372, -0.372):
            for _row in range(3):
                for _col in range(4):
                    sphere("PenaEscamaAve",
                           (0.10 - _col * 0.13 - _row * 0.04, sy,
                            0.92 - _row * 0.16 - _col * 0.03),
                           (0.055, 0.012, 0.045),
                           asa_m if (_row + _col) % 2 else corpo_m,
                           segments=12, rings=8)
        if PADRAO == "manchas":
            for i in range(8):
                sphere("ManchaPeitoAve",
                       (0.40 - (i % 4) * 0.045, -0.15 + (i // 4) * 0.30
                        + (i % 2) * 0.06, 0.98 - (i % 4) * 0.13),
                       (0.028, 0.045, 0.045), asa_m, segments=12, rings=8)
        padrao_flancos(-0.38, 0.34, 0.365, 0.45, 1.12)
        return
    # proportions + coat colors measured from the photo (rodada 10):
    # leg length, body length, head size/height, ear size, tail reach
    # rodada 14: head blob includes ears/neck, so hs inflated the
    # skull (big head + short legs read puppy/bear); cap it lower
    # and let the legs carry more of the height
    hs = clamp(MED.get("cabeca", {}).get("w", 0.34) / 0.36, 0.72, 1.12)
    leg = clamp(MED.get("perna_frac", 0.30) / 0.28, 0.72, 1.50)
    lx = clamp(MED.get("aspect", 1.45) / 1.45, 0.82, 1.22)
    # rodada 167: raca/porte do animal (detalhes da foto/texto/IA;
    # antes todo cao/felino saia no mesmo molde)
    _porte = DET.get("porte_animal")
    if _porte == "pequeno":
        leg *= 0.78; hs *= 1.12; lx *= 0.92
    elif _porte == "grande":
        leg *= 1.15; hs *= 0.92; lx *= 1.08
    _focinho_est = DET.get("focinho")
    _orelha_est = DET.get("orelha_estilo")
    _cauda_est = DET.get("cauda_estilo")
    if _porte or _focinho_est or _orelha_est or _cauda_est:
        print("ANIMAL161 porte", _porte, "focinho", _focinho_est,
              "orelha", _orelha_est, "cauda", _cauda_est)
    corpo_m = pmat("CorpoCor", "corpo", "fur", PRINCIPAL, 0.8)
    barriga_m = pmat("BarrigaCor", "barriga", "fur", SECUNDARIA, 0.8)
    cabeca_m = pmat("CabecaCor", "cabeca", "fur", corpo_m, 0.8)
    orelha_m = pmat("OrelhaCor", "orelha", "fur", EXTRA, 0.8)
    focinho_m = pmat("FocinhoCor", "focinho", "fur", barriga_m, 0.8)
    pata_m = pmat("PataCor", "pata", "fur", barriga_m, 0.8)
    rabo_m = pmat("RaboCor", "rabo", "fur", corpo_m, 0.8)
    bz = 0.82 * leg            # body center height follows leg length
    head_cy = MED.get("cabeca", {}).get("cy", 0.32)
    hz = bz + clamp((0.40 - head_cy), -0.12, 0.30) * 0.9 + 0.24
    hx = 0.72 * lx
    # rodada 11: slimmer body/neck and a longer muzzle -- the round
    # head + short snout + ears inside the head silhouette read bear
    _fel = SUB == "felino"
    sphere("Corpo", (0, 0, bz), (0.62 * lx, 0.27, 0.28), corpo_m)
    sphere("Peito", (0.42 * lx, 0, bz + 0.02), (0.31, 0.24, 0.27), corpo_m)
    tube("PescocoAnimal", (0.40 * lx, 0, bz + 0.08), (hx - 0.10, 0, hz - 0.06),
         0.17, corpo_m, r2=0.145)
    sphere("Barriga", (0.02, 0, bz - 0.12), (0.52 * lx, 0.235, 0.21), barriga_m)
    # coat spots ONLY when the photo pattern is spots (rodada 10: a
    # solid brown dog was getting fixed EXTRA-colored spots)
    if PADRAO == "manchas":
        # rodada 17: spots hug the coat (flatter, sunk in) in the
        # darker sampled coat tone -- the light accent sample made
        # raised pink blobs on a brown dog. More, smaller, irregular.
        for (px, py, pz, ps) in ((-0.25, 0.255, bz + 0.10, 0.15),
                                 (0.18, -0.26, bz + 0.06, 0.12),
                                 (-0.05, 0.245, bz - 0.10, 0.10),
                                 (0.30, 0.255, bz + 0.18, 0.09),
                                 (-0.38, -0.24, bz - 0.02, 0.11),
                                 (0.02, -0.255, bz + 0.16, 0.07),
                                 (-0.18, 0.25, bz - 0.16, 0.06),
                                 (0.42, -0.23, bz - 0.04, 0.06)):
            # rodada 124: mancha embutida e irregular (principal +
            # satelite menor deslocado) -- disco unico lia como
            # placa colada no flanco na previa
            sphere("Mancha", (px * lx, py * 0.90, pz),
                   (ps, ps * 0.16, ps * 0.78), orelha_m,
                   segments=14, rings=8)
            sphere("ManchaSatelite",
                   (px * lx + ps * 0.55, py * 0.915, pz + ps * 0.38),
                   (ps * 0.52, ps * 0.13, ps * 0.44), orelha_m,
                   segments=12, rings=7)
    sphere("Cabeca", (hx, 0, hz),
           ((0.26 if _fel else 0.29) * hs, (0.26 if _fel else 0.21) * hs,
            0.24 * hs), cabeca_m)
    if _fel:  # wide cheeks, short face
        for sy in (0.17, -0.17):
            sphere("BochechaFelino", (hx + 0.10, sy, hz - 0.10),
                   (0.15 * hs, 0.10 * hs, 0.13 * hs), cabeca_m)
    if PADRAO == "manchas":
        sphere("ManchaOlho", (hx + 0.12, 0.155, hz + 0.10),
               (0.11, 0.055, 0.11), orelha_m, segments=14, rings=8)
    _mz = 0.20 if _fel else 0.30   # dog muzzle reaches further out
    if _focinho_est == "curto":
        _mz *= 0.60
    elif _focinho_est == "longo":
        _mz *= 1.32
    sphere("Focinho", (hx + _mz * hs, 0, hz - 0.10),
           ((0.13 if _fel else 0.19) * hs, (0.16 if _fel else 0.12) * hs,
            0.12 * hs), focinho_m)
    if not _fel:  # tapered bridge from forehead to nose
        tube("PonteFocinho", (hx + 0.16 * hs, 0, hz + 0.02),
             (hx + 0.42 * hs, 0, hz - 0.05), 0.085 * hs, cabeca_m,
             r2=0.062 * hs)
        sphere("MandibulaCao", (hx + 0.30 * hs, 0, hz - 0.20),
               (0.16 * hs, 0.10 * hs, 0.07 * hs), focinho_m)
    sphere("Nariz", (hx + (_mz + 0.16) * hs, 0, hz - 0.06),
           (0.05, 0.055, 0.045), ESCURA)
    box("Boca", (hx + (_mz + 0.12) * hs, 0, hz - 0.18),
        (0.03, 0.06, 0.012), ESCURA)
    if SUB != "felino":
        sphere("Lingua", (hx + 0.40 * hs, 0, hz - 0.25), (0.055, 0.035, 0.02),
               mat("Rosa", (0.75, 0.25, 0.35), 0.4))
    ear_s = clamp(0.7 + DET.get("orelha_frac", 0.25), 0.75, 1.35)
    if SUB == "felino":
        ear_s = max(ear_s, 1.05)  # pointy ears are the signature
    for sy in (0.13, -0.13):
        sphere("OlhoBranco", (hx + 0.21, sy, hz + 0.08), (0.055, 0.05, 0.055), BRANCO)
        sphere("Olho", (hx + 0.25, sy, hz + 0.08), (0.032, 0.032, 0.032), ESCURA)
        if SUB == "felino" and _orelha_est != "caida" or \
                _orelha_est == "ereta":
            ear = cone("Orelha", (hx - 0.10, sy * 1.2, hz + 0.30 * ear_s),
                       0.095 * ear_s, 0.24 * ear_s, orelha_m,
                       (math.radians(14 if sy > 0 else -14), math.radians(-8), 0))
            scale_about(ear, (hx - 0.10, sy * 1.2, hz + 0.30 * ear_s), (1.0, 0.55, 1.0))
            inner = cone("OrelhaInterna", (hx - 0.07, sy * 1.2, hz + 0.28 * ear_s),
                         0.05 * ear_s, 0.15 * ear_s,
                         mat("RosaClaro", (0.85, 0.55, 0.6), 0.6),
                         (math.radians(14 if sy > 0 else -14), math.radians(-8), 0))
            scale_about(inner, (hx - 0.07, sy * 1.2, hz + 0.28 * ear_s), (1.0, 0.4, 1.0))
        else:  # cao: floppy ears OUTSIDE the head silhouette, hanging
            # low beside the cheeks (were embedded = bear, rodada 11)
            sphere("OrelhaCaida", (hx - 0.13, sy * 1.85, hz - 0.04),
                   (0.10, 0.042, 0.30 * ear_s), orelha_m)
            sphere("OrelhaCaidaPonta", (hx - 0.12, sy * 1.88, hz - 0.30 * ear_s),
                   (0.085, 0.04, 0.11), orelha_m)
    # collar only when detected in the photo (was default-on)
    if COLORS.get("collar", False):
        torus("Coleira", (hx - 0.22, 0, hz - 0.04), 0.24, 0.035, COLEIRA,
              (0, math.radians(90), 0))
        sphere("Plaquinha", (hx - 0.20, 0, hz - 0.30), (0.03, 0.05, 0.06), CROMO)
        # rodada 95: fivela e sininho da coleira
        box("FivelaColeira", (hx - 0.22, 0.24, hz - 0.04),
            (0.035, 0.02, 0.055), CROMO, 0.006)
        sphere("SininhoColeira", (hx - 0.16, 0.10, hz - 0.27),
               (0.035, 0.035, 0.035),
               mat("SininhoCor", (0.80, 0.62, 0.15), 0.25, 0.9,
                   "chrome", 1.5), segments=14, rings=10)
    for sx in (0.38 * lx, -0.38 * lx):
        for sy in (0.20, -0.20):
            sphere("Coxa", (sx - (0.03 if sx < 0 else 0.0), sy, 0.58 * leg),
                   (0.12, 0.085, 0.20 * leg), corpo_m)
            cyl("Perna", (sx, sy, 0.30 * leg), 0.055, 0.60 * leg, corpo_m, r2=0.042)
            sphere("Pata", (sx + 0.05, sy, 0.04), (0.11, 0.065, 0.04), pata_m)
            for i in range(3):
                cone("Garra", (sx + 0.15, sy + (i - 1) * 0.045, 0.035), 0.014, 0.05,
                     BRANCO, (0, math.radians(100), 0))
    # tail reach/height from the photo (rabo_topo_y: 0 = tip at top)
    tail_h = clamp(1.15 - MED.get("rabo_topo_y", 0.25), 0.55, 1.25)
    if SUB != "felino":
        if _cauda_est == "curta":
            tube("Rabo", (-0.52 * lx, 0, bz + 0.10),
                 (-0.68 * lx, 0, bz + 0.20 * tail_h), 0.060, rabo_m,
                 r2=0.045)
            sphere("PontaRabo", (-0.69 * lx, 0, bz + 0.21 * tail_h),
                   (0.05, 0.05, 0.05), pata_m)
        elif _cauda_est == "enrolada":
            poly_tube("Rabo", [(-0.52 * lx, 0, bz + 0.12),
                               (-0.78 * lx, 0, bz + 0.34),
                               (-0.72 * lx, 0, bz + 0.52),
                               (-0.50 * lx, 0, bz + 0.50)], 0.052, rabo_m)
            sphere("PontaRabo", (-0.48 * lx, 0, bz + 0.50),
                   (0.055, 0.055, 0.055), pata_m)
        else:
            _alcance = 1.18 if _cauda_est == "longa" else 1.0
            tube("Rabo", (-0.52 * lx, 0, bz + 0.10),
                 (-0.88 * lx * _alcance, 0, bz + 0.32 * tail_h),
                 0.062, rabo_m, r2=0.038)
            sphere("PontaRabo",
                   (-0.90 * lx * _alcance, 0, bz + 0.33 * tail_h),
                   (0.055, 0.055, 0.055), pata_m)
    # ---- rodada 17 fine detail: muzzle, paws, ears, tail, coat ----
    # nostrils + philtrum + chin groove on the muzzle
    for sy in (0.030, -0.030):
        sphere("Narina", (hx + (_mz + 0.205) * hs, sy, hz - 0.055),
               (0.016, 0.014, 0.014), ESCURA, segments=12, rings=8)
    raw_box("FiltroNariz", (hx + (_mz + 0.19) * hs, 0, hz - 0.115),
            (0.010, 0.006, 0.035), ESCURA)
    # brow ridge + cheek ruff: sculpted head, not a smooth ball
    for sy in (0.13, -0.13):
        sphere("SobrolhoAnimal", (hx + 0.20, sy, hz + 0.17),
               (0.075, 0.055, 0.040), cabeca_m, segments=16, rings=10)
        sphere("RufeBochecha", (hx - 0.16, sy * 1.45, hz - 0.16),
               (0.13, 0.045, 0.16), barriga_m, segments=16, rings=10)
        if not _fel:  # inner ear, lighter, inside the floppy ear
            sphere("OrelhaInternaCao", (hx - 0.10, sy * 2.02, hz - 0.08),
                   (0.055, 0.014, 0.12 * ear_s), focinho_m,
                   segments=16, rings=10)
    # chest mane + back saddle in the darker coat tone
    sphere("JubaPeito", (0.44 * lx, 0, bz - 0.10), (0.20, 0.20, 0.24),
           barriga_m, segments=20, rings=12)
    sphere("SelaCostas", (-0.06, 0, bz + 0.20), (0.46 * lx, 0.22, 0.13),
           orelha_m, segments=20, rings=12)
    # coat tufts only at the neck ruff, lying flat with the fur
    # (a row along the back read as dinosaur spikes in preview)
    for i in range(3):
        _tx = (0.40 - i * 0.10) * lx
        _tc = cone("TufoPelagem", (_tx, 0, bz + 0.24), 0.045, 0.11,
                   corpo_m, (0, math.radians(122), 0), vertices=10)
        scale_about(_tc, (_tx, 0, bz + 0.24), (1.0, 0.5, 1.0))
    # paw toe separation + pastern joint on every leg
    for sx in (0.38 * lx, -0.38 * lx):
        for sy in (0.20, -0.20):
            sphere("Boleto", (sx + 0.01, sy, 0.10 * leg),
                   (0.055, 0.050, 0.055), corpo_m, segments=14, rings=10)
            for dy in (-0.028, 0.028):
                raw_box("SulcoDedoPata", (sx + 0.135, sy + dy, 0.045),
                        (0.035, 0.007, 0.030), ESCURA)
            sphere("AlmofadaPata", (sx + 0.06, sy, 0.012),
                   (0.070, 0.045, 0.014), ESCURA, segments=14, rings=8)
    if not _fel:  # tail base tuft + banded tail shading
        sphere("TufoRabo", (-0.55 * lx, 0, bz + 0.13), (0.10, 0.075, 0.10),
               rabo_m, segments=16, rings=10)
        if _cauda_est not in ("curta", "enrolada"):
            sphere("FaixaRabo", (-0.74 * lx, 0, bz + 0.24 * tail_h),
                   (0.075, 0.052, 0.075), orelha_m, segments=14,
                   rings=10)
    # manchas already modelled as coat spots above; the generic
    # flank spots in the light accent colour read as pink blobs.
    # rodada 178: listras_v tambem (dorso ja desenha; flanco
    # duplicava como barras penduradas abaixo da barriga)
    if PADRAO not in ("manchas", "listras_v"):
        padrao_flancos(-0.52 * lx, 0.48 * lx, 0.278, bz - 0.22, bz + 0.24)
    if SUB == "felino":
        for sy in (0.16, -0.16):  # whiskers
            for dz in (-0.035, 0.0, 0.035):
                tube("Bigode", (hx + 0.30, sy * 0.55, hz - 0.08 + dz),
                     (hx + 0.50, sy * 1.9, hz - 0.10 + dz * 1.8), 0.005, BRANCO)
        # long tail curving up, height from the photo, striped tip
        pts = [(-0.58 * lx, 0, bz + 0.14), (-0.92 * lx, 0, bz + 0.26),
               (-1.12 * lx, 0, bz + 0.52 * tail_h),
               (-1.16 * lx, 0, bz + 0.80 * tail_h)]
        for i in range(len(pts) - 1):
            tube("RaboFelino", pts[i], pts[i + 1], 0.045 - i * 0.007,
                 rabo_m, r2=0.038 - i * 0.007)
        sphere("PontaRaboFelino", pts[-1], (0.05, 0.05, 0.07),
               PADRAO_M if PADRAO == "listras_v" else rabo_m)

    # rodada 23 cao/felino: nose shine, dewclaws, ear tufts and
    # forehead stripes (felino), small teeth under the lip (cao)
    sphere("BrilhoNarizAnimal", (hx + (_mz + 0.20) * hs, -0.02, hz - 0.02),
           (0.014, 0.014, 0.014), BRANCO, segments=10, rings=6)
    for sx in (0.38 * lx, -0.38 * lx):
        for sy in (0.20, -0.20):
            cone("GarraExtraAnimal", (sx - 0.02, sy * 1.18, 0.14 * leg),
                 0.011, 0.04, BRANCO, (0, math.radians(115), 0), vertices=10)
    if _fel:
        for sy in (0.13, -0.13):
            _tu = cone("TufoOrelhaFelino",
                       (hx - 0.10, sy * 1.2, hz + 0.46 * ear_s),
                       0.028, 0.13, orelha_m,
                       (math.radians(14 if sy > 0 else -14),
                        math.radians(-8), 0), vertices=10)
            scale_about(_tu, (hx - 0.10, sy * 1.2, hz + 0.46 * ear_s),
                        (1.0, 0.5, 1.0))
            for i in range(3):
                tube("ListraTestaFelino",
                     (hx + 0.16 - i * 0.05, sy * 0.55, hz + 0.20),
                     (hx + 0.20 - i * 0.05, sy * 0.75, hz + 0.13),
                     0.009, orelha_m)
    else:
        for dy in (-0.035, 0.035):
            cone("DenteCao", (hx + 0.44 * hs, dy, hz - 0.20), 0.012, 0.045,
                 BRANCO, (0, math.radians(180), 0), vertices=10)


    # rodada 35: padrao de pelagem por foto no corpo inteiro --
    # listras atravessam o dorso, manchas descem pras pernas,
    # meia clara nas patas quando a barriga amostrada e clara
    _pad_int = DET.get("padrao_intensidade", 0.5)
    if PADRAO == "listras_v":
        # rodada 85: numero de listras segue a intensidade medida
        _n_listras = 4 + int(round(_pad_int * 4))
        # rodada 178: posicoes medidas (faixas_x do flanco)
        _fx = (DET.get("padrao_geo") or {}).get("faixas_x") or []
        _sxs = [(-0.46 + clamp(v, 0.03, 0.97) * 0.92) * lx
                for v in _fx[:10]] if _fx else \
            [(-0.42 + i * (0.85 / max(1, _n_listras - 1))) * lx
             for i in range(_n_listras)]
        print("PADRAO178 animal listras_v", len(_sxs), bool(_fx))
        for _sx in _sxs:
            # fina e afundada: grossa lia como arreio na previa
            poly_tube("ListraDorsoAnimal",
                      [(_sx, -0.262, bz + 0.01), (_sx - 0.03, -0.15, bz + 0.22),
                       (_sx - 0.04, 0, bz + 0.265), (_sx - 0.03, 0.15, bz + 0.22),
                       (_sx, 0.262, bz + 0.01)], 0.014 + 0.008 * _pad_int,
                      PADRAO_M)
        for sx in (0.38 * lx, -0.38 * lx):
            for sy in (0.20, -0.20):
                torus("ListraPernaAnimal", (sx, sy, 0.34 * leg), 0.058,
                      0.012, PADRAO_M, major_seg=16, minor_seg=6)
    elif PADRAO == "manchas":
        for sx in (0.38 * lx, -0.38 * lx):
            for sy in (0.245, -0.245):
                sphere("ManchaPernaAnimal", (sx - 0.02, sy * 0.94, 0.42 * leg),
                       (0.07, 0.030, 0.10), orelha_m, segments=12, rings=7)
        sphere("ManchaTestaAnimal", (hx + 0.05, 0.10, hz + 0.18),
               (0.08, 0.05, 0.07), orelha_m, segments=14, rings=8)
        # rodada 85: manchas extras no dorso/rabo com intensidade
        _n_manchas = int(round(_pad_int * 6))
        print("PADRAO_ANIMAL manchas extras", _n_manchas,
              "intensidade", _pad_int)
        for i in range(_n_manchas):
            _mx = (-0.40 + (i % 3) * 0.34) * lx
            _my = 0.222 if i % 2 == 0 else -0.222
            sphere("ManchaExtraAnimal",
                   (_mx, _my, bz + 0.16 - (i // 3) * 0.20),
                   (0.09, 0.032, 0.08), orelha_m, segments=12, rings=7)
    # meia clara: barriga amostrada bem mais clara que o corpo
    _bc = PEC.get("barriga") or ()
    _cc = PEC.get("corpo") or ()
    if _bc and _cc and sum(_bc) > sum(_cc) + 0.55:
        for sx in (0.38 * lx, -0.38 * lx):
            for sy in (0.20, -0.20):
                cyl("MeiaPataAnimal", (sx, sy, 0.13 * leg), 0.052,
                    0.20 * leg, barriga_m, r2=0.046)

    # rodada 168: pelagem dois-tons/listras_h no corpo inteiro +
    # acessorios pet (peitoral, bandana, roupa) -- antes flags
    # ignoradas e dois_tons era so a barriga elipsoide
    if PADRAO == "dois_tons":
        sphere("MascaraFocinhoAnimal", (hx + _mz * hs * 0.85, 0,
                                        hz - 0.08),
               (0.14 * hs, 0.13 * hs, 0.11 * hs), orelha_m,
               segments=16, rings=10)
        sphere("FaixaPeitoAnimal", (0.48 * lx, 0, bz - 0.08),
               (0.16, 0.20, 0.24), barriga_m, segments=16, rings=10)
        for sx in (0.38 * lx, -0.38 * lx):
            for sy in (0.20, -0.20):
                cyl("MeiaDoisTonsAnimal", (sx, sy, 0.11 * leg), 0.053,
                    0.18 * leg, barriga_m, r2=0.047)
        print("ANIMAL161 dois_tons mascara/peito/meias")
    if PADRAO == "listras_h":
        # rodada 178: aneis pelo numero de faixas da foto
        _n_aneis = int((DET.get("grafismo_geo") or {}).get(
            "n_faixas") or 3)
        _n_aneis = max(1, min(6, _n_aneis))
        _pos_aneis = [(-0.36 + 0.72 * i / max(1, _n_aneis - 1))
                      if _n_aneis > 1 else 0.0
                      for i in range(_n_aneis)]
        for _sx in _pos_aneis:
            _anel = torus("ListraCorpoAnimal", (_sx * lx, 0, bz),
                          0.285, 0.013, PADRAO_M,
                          (0, math.radians(90), 0), major_seg=24,
                          minor_seg=6)
        print("PADRAO178 animal listras_h aneis", _n_aneis)
    if COLORS.get("roupa_pet"):
        _roupa_m = mat("RoupaPetCor",
                       tuple(COLORS.get("roupa_pet_cor")
                             or (0.05, 0.55, 0.25)), 0.85, 0.0,
                       "fabric", 5.0)
        sphere("RoupaPet", (0.02, 0, bz + 0.03),
               (0.56 * lx, 0.295, 0.30), _roupa_m,
               segments=24, rings=14)
        torus("GolaRoupaPet", (0.50 * lx, 0, bz + 0.08), 0.24, 0.030,
              _roupa_m, (0, math.radians(90), 0), major_seg=24,
              minor_seg=8)
    if COLORS.get("peitoral"):
        _peit_m = mat("PeitoralCor",
                      tuple(COLORS.get("peitoral_cor")
                            or (0.05, 0.20, 0.70)), 0.7, 0.0,
                      "fabric", 4.0)
        torus("Peitoral", (0.36 * lx, 0, bz), 0.305, 0.036, _peit_m,
              (0, math.radians(90), 0), major_seg=28, minor_seg=8)
        tube("AlcaPeitoral", (0.36 * lx, 0, bz + 0.30),
             (-0.05 * lx, 0, bz + 0.31), 0.032, _peit_m)
        torus("ArgolaPeitoral", (0.12 * lx, 0, bz + 0.37), 0.045,
              0.012, CROMO, (math.radians(90), 0, 0), major_seg=16,
              minor_seg=6)
    if COLORS.get("bandana"):
        _band_m = mat("BandanaCor",
                      tuple(COLORS.get("bandana_cor")
                            or (0.80, 0.05, 0.20)), 0.85, 0.0,
                      "fabric", 5.0)
        torus("BandanaVolta", (hx - 0.24, 0, hz - 0.06), 0.235, 0.032,
              _band_m, (0, math.radians(90), 0), major_seg=24,
              minor_seg=8)
        _ponta = cone("BandanaPonta", (hx - 0.10, 0, hz - 0.34),
                      0.13, 0.30, _band_m, (math.radians(180), 0, 0),
                      vertices=16)
        scale_about(_ponta, (hx - 0.10, 0, hz - 0.34), (0.45, 1.0, 1.0))
    if COLORS.get("roupa_pet") or COLORS.get("peitoral") or \
            COLORS.get("bandana"):
        print("ANIMAL161 acessorios roupa", bool(COLORS.get("roupa_pet")),
              "peitoral", bool(COLORS.get("peitoral")),
              "bandana", bool(COLORS.get("bandana")))

def build_objeto():
    # generic object: stacked rounded forms following the image aspect
    # and region colors (top/middle/base), with panel details so it
    # reads as a designed object, not a plain ball
    aspect = COLORS.get("aspect", 1.0)
    corpo_m = pmat("CorpoObjetoCor", "corpo", "plastic", MEIO, 0.45)
    topo_m = pmat("TopoObjetoCor", "topo_peca", "plastic", TOPO, 0.45)
    base_m = pmat("BaseObjetoCor", "base_peca", "metal", BASEC, 0.4, 0.4)
    # a round body with a cap is tall in bbox but wide in the middle
    # rows: profile width decides round vs column (rodada 11)
    _prof = MED.get("perfil_largura") or []
    _round = len(_prof) == 10 and max(_prof[3:7]) > 0.82 and _prof[0] < 0.62
    if aspect > 1.15:      # wide: low rounded body + lid
        soft_box("Corpo", (0, 0, 0.52), (0.78, 0.52, 0.46), corpo_m, power=0.62)
        soft_box("Tampa", (0, 0, 0.98), (0.62, 0.42, 0.16), TOPO, power=0.6)
        cyl("Base", (0, 0, 0.07), 0.52, 0.14, base_m)
        torus("AnelBase", (0, 0, 0.15), 0.50, 0.028, DETALHE)
        for sx in (0.42, -0.42):
            sphere("PeObjeto", (sx, 0.30, 0.05), (0.09, 0.09, 0.05), ESCURA)
            sphere("PeObjeto", (sx, -0.30, 0.05), (0.09, 0.09, 0.05), ESCURA)
        front_y, front_z = -0.52, 0.55
    elif aspect < 0.75 and not _round:  # tall: column + cap/collar
        soft_box("Corpo", (0, 0, 0.78), (0.42, 0.42, 0.72), corpo_m, power=0.58)
        sphere("Topo", (0, 0, 1.52), (0.34, 0.34, 0.24), topo_m)
        torus("Colar", (0, 0, 1.34), 0.40, 0.045, DETALHE)
        cyl("Base", (0, 0, 0.08), 0.50, 0.16, base_m)
        torus("AnelBase", (0, 0, 0.17), 0.48, 0.03, DETALHE)
        front_y, front_z = -0.43, 0.85
    else:                  # roundish: sphere body, cap, equator band
        sphere("Corpo", (0, 0, 0.66), (0.60, 0.57, 0.60), MEIO)
        sphere("Topo", (0, 0, 1.24), (0.38, 0.38, 0.26), topo_m)
        torus("FaixaMeio", (0, 0, 0.66), 0.585, 0.035, SECUNDARIA)
        cyl("Base", (0, 0, 0.07), 0.48, 0.14, base_m)
        torus("AnelBase", (0, 0, 0.15), 0.46, 0.028, DETALHE)
        front_y, front_z = -0.57, 0.72
    # front panel: recessed plate, button, indicator lights, slot
    soft_box("PainelFrente", (0, front_y, front_z), (0.24, 0.045, 0.20),
             SECUNDARIA, power=0.6)
    cyl("BotaoFrente", (0, front_y - 0.045, front_z + 0.04), 0.085, 0.04,
        DETALHE, (math.radians(90), 0, 0))
    cyl("BotaoCentro", (0, front_y - 0.065, front_z + 0.04), 0.045, 0.03,
        EXTRA, (math.radians(90), 0, 0))
    for i, lm in enumerate((VERMELHO, AMBAR, mat("LuzVerdeObj", (0.05, 0.65, 0.12), 0.25))):
        sphere("LuzIndicadora", (-0.12 + i * 0.12, front_y - 0.04, front_z - 0.12),
               (0.032, 0.025, 0.032), lm)
    if PADRAO == "listras_h":
        for i in range(3):
            torus("PadraoObjeto", (0, 0, front_z - 0.28 + i * 0.28),
                  0.60 if aspect <= 1.15 else 0.72, 0.022, PADRAO_M)
    elif PADRAO == "dois_tons":
        # rodada 173: dois-tons era 3 aneis (igual listras); agora
        # banda inferior ate o split medido na foto
        _split = (DET.get("padrao_geo") or {}).get("split_y", 0.78)
        _ztopo = front_z + 0.62
        _zbanda = clamp((1.0 - _split) * _ztopo, 0.18, _ztopo - 0.15)
        print("PADRAO173 objeto dois_tons zbanda", round(_zbanda, 3))
        cyl("PadraoDoisTonsObjeto", (0, 0, _zbanda / 2 + 0.06),
            0.585 if aspect <= 1.15 else 0.70, _zbanda, PADRAO_M)
    elif PADRAO == "manchas":
        padrao_flancos(-0.45, 0.45, 0.54, 0.30, 1.05)
    for i in range(6):
        a = i * math.radians(60)
        cyl("ParafusoBase", (math.cos(a) * 0.40, math.sin(a) * 0.40, 0.145),
            0.02, 0.02, CROMO)
    # rodada 24 objeto: top handle, side vents, cable with plug,
    # rubber feet ring, label plate under the panel
    torus("AlcaObjeto", (0, 0, front_z + 0.80), 0.18, 0.026, DETALHE,
          (0, math.radians(90), 0))
    for sx in (1, -1):
        for i in range(4):
            raw_box("RespiroObjeto", (sx * 0.60, -0.10 + i * 0.07,
                                      front_z - 0.05),
                    (0.008, 0.045, 0.016), ESCURA)
    poly_tube("CaboObjeto", [(0.30, 0.42, 0.30), (0.62, 0.62, 0.08),
                             (0.92, 0.55, 0.04)], 0.016, ESCURA)
    box("PlugueObjeto", (1.00, 0.54, 0.045), (0.06, 0.045, 0.04), ESCURA,
        0.01, rot=(0, 0, math.radians(-18)))
    box("EtiquetaObjeto", (0, front_y - 0.048, front_z - 0.30),
        (0.16, 0.008, 0.07), BRANCO)
    for i in range(3):
        raw_box("LinhaEtiquetaObjeto", (0, front_y - 0.054,
                                        front_z - 0.275 - i * 0.025),
                (0.12, 0.003, 0.008), DETALHE)

def build_moto():
    # Fidelity first (Edson, rodada 7): build THIS photo's motorcycle,
    # not a fixed mold. Subtype (street/naked, esportiva, trail, cross,
    # scooter; custom has its own builder), measured proportions
    # (wheel size/wheelbase, seat/bar heights, tank position/length),
    # per-piece sampled colors, wheel type, headlight shape, exhaust
    # height and graphic presence all drive the build. The Titan 160
    # reference is only the finish-quality bar: sculpted continuous
    # bodywork (loft_x), curved graphic ribbons, separated materials.
    style = SUB if SUB in ("esportiva", "trail", "cross", "scooter") \
        else "naked"
    L = 2.25
    H = clamp(L / MED.get("aspect", 1.62), 1.05, 1.52) if MED else 1.39
    X = lambda f: (f - 0.5) * L
    Z = lambda y: (1 - y) * H

    def _matte(m, rough, coat=0.15):
        try:
            b = m.node_tree.nodes["Principled BSDF"]
            b.inputs["Roughness"].default_value = rough
            if "Coat Weight" in b.inputs:
                b.inputs["Coat Weight"].default_value = coat
            if "Coat Roughness" in b.inputs:
                b.inputs["Coat Roughness"].default_value = 0.30
        except Exception:
            pass
        return m

    def _vivid(c):
        """Saturated sampled paint stays vivid (reference red is alive,
        not washed pink): lift the dominant channel, compress the
        minors. Grays/blacks/whites pass through untouched."""
        if not c:
            return None
        c = [float(v) for v in c[:3]]
        mx, mn = max(c), min(c)
        if mx - mn > 0.10 and mx > 0.04:
            # hue-preserving scale (orange must not turn red, purple
            # must not turn blue); dark shaded paint sampled from a
            # photo needs a bigger lift to read vivid in the studio
            target = min(0.88, mx * 1.42 + 0.05
                         + max(0.0, 0.30 - mx) * 0.9)
            f = target / mx
            c = [min(1.0, v * f) for v in c]
        return tuple(c)

    def _paint(name, key, fallback):
        c = _vivid(PEC.get(key)) or fallback
        return _matte(mat(name, c, 0.30, 0.05, "paint", 2.0), 0.30, 0.55)

    tank_c = _vivid(PEC.get("tanque")) or _vivid(col("principal", (0.45, 0.01, 0.01)))
    tank_m = _paint("TanqueCor", "tanque", tank_c)
    caren_m = _paint("CarenagemCor", "carenagem", tank_c)
    fender_m = _paint("ParalamaCor", "paralama", tank_c)
    _seat_c = PEC.get("banco")
    if _seat_c and max(_seat_c) - min(_seat_c) > 0.18 and style != "scooter":
        seat_m = _matte(mat("BancoCor", tuple(v * 0.22 for v in _seat_c),
                            0.85, 0.0, "leather", 2.0), 0.85, 0.0)
    else:
        seat_m = _matte(pmat("BancoCor", "banco", "leather", ESCURA),
                        0.85, 0.0)
    _tc = PEC.get("tampa")
    tampa_m = (_paint("TampaCor", "tampa", tuple(_tc))
               if _tc and max(_tc) - min(_tc) > 0.10 else None)
    _ec = PEC.get("escapamento")
    exhaust_m = (mat("EscapamentoCor", tuple(v * 0.85 for v in _ec),
                     0.34, 0.7, "metal", 2.0) if _ec else CROMO)
    _eng_c = PEC.get("motor")
    if _eng_c and max(_eng_c) - min(_eng_c) > 0.12:
        # sampled "engine" is often bodywork in 3/4; engines are
        # metal-grey with at most a tint of the sampled color
        _g = sum(_eng_c) / 3
        _eng_c = [0.72 * _g + 0.28 * v for v in _eng_c]
        engine_m = mat("MotorCor", tuple(_eng_c), 0.36, 0.65,
                       "metal", 2.0)
    else:
        engine_m = pmat("MotorCor", "motor", "metal",
                        mat("MotorPrata", (0.42, 0.44, 0.47), 0.36, 0.65,
                            "metal", 2.0), 0.36, 0.65)
    _hc = PEC.get("farol")
    head_m = (mat("FarolCor", tuple(min(0.95, v * 1.05) for v in _hc),
                  0.16, 0.1, "glass", 1.0) if _hc else BRANCO)
    # graphic paint: sampled light graphic, else sampled accent stripe
    # unlike the tank, else silver. Presence follows the photo when
    # the analysis measured it (old JSONs keep the street graphic).
    grafismo = DET.get("grafismo_presente", True)
    _gc = PEC.get("grafismo")
    _faixa = PEC.get("faixa")
    # rodada 17: a chromatic accent stripe sampled from the photo
    # (e.g. orange faixa on a blue street bike) IS the graphic colour;
    # the light "grafismo" sample is usually silver trim/reflection
    # and washed the graphic out to grey. Chromatic faixa wins.
    if _faixa and max(_faixa) - min(_faixa) > 0.14 and \
            abs(_faixa[0] - tank_c[0]) + abs(_faixa[2] - tank_c[2]) > 0.25:
        stripe_m = _paint("FaixaCor", "faixa", _vivid(_faixa))
    elif _gc and sum(_gc) > 0.45:
        stripe_m = _matte(mat("GrafismoCor", tuple(v * 0.82 for v in _gc),
                              0.38, 0.5, "metal", 2.0), 0.38)
    elif _faixa and sum(_faixa) > 0.55:
        stripe_m = _matte(mat("FaixaCor", tuple(v * 0.60 for v in _faixa),
                              0.38, 0.45, "metal", 2.0), 0.38)
    elif _faixa and max(_faixa) - min(_faixa) > 0.14 and \
            abs(_faixa[0] - tank_c[0]) + abs(_faixa[2] - tank_c[2]) > 0.25:
        stripe_m = _paint("FaixaCor", "faixa", _vivid(_faixa))
    else:
        stripe_m = mat("FaixaPrata", (0.40, 0.42, 0.45), 0.38, 0.55,
                       "metal", 2.0)
    grip_m = _matte(pmat("GuidaoCor", "guidao", "rubber", ESCURA, 0.9),
                    0.9, 0.0)
    PRETO = _matte(mat("PretoFosco", (0.010, 0.010, 0.012), 0.76, 0.0,
                       "plastic", 2.0), 0.76, 0.08)
    if tampa_m is None:
        tampa_m = PRETO
    GRAFITE = _matte(mat("GrafiteMetal", (0.035, 0.037, 0.042), 0.52,
                         0.45, "metal", 2.0), 0.52, 0.1)
    PRATA = mat("PrataFosca", (0.52, 0.54, 0.57), 0.34, 0.65, "metal", 2.0)
    DISCO = mat("DiscoFreioMat", (0.46, 0.48, 0.50), 0.38, 0.65,
                "metal", 2.0)
    BORRACHA = _matte(mat("BorrachaMoto", (0.006, 0.006, 0.007), 0.95,
                          0.0, "rubber", 2.0), 0.95, 0.0)
    vinco_m = _matte(mat("VincoCor", tuple(v * 0.30 for v in tank_c),
                         0.4, 0.0, "paint", 2.0), 0.4, 0.3)

    # ---- measured proportions, clamped per subtype ----
    _wr_clamp = {"scooter": (0.225, 0.300), "cross": (0.330, 0.405),
                 "trail": (0.320, 0.400), "esportiva": (0.300, 0.365),
                 "naked": (0.315, 0.370)}[style]
    _wr_r_clamp = {"scooter": (0.215, 0.295), "cross": (0.310, 0.380),
                   "trail": (0.305, 0.370), "esportiva": (0.300, 0.365),
                   "naked": (0.315, 0.370)}[style]
    wr_f = clamp(MED.get("roda_dir", {}).get("diam_w", 0.30) * L / 2,
                 *_wr_clamp)
    wr_r = clamp(MED.get("roda_esq", {}).get("diam_w", 0.30) * L / 2,
                 *_wr_r_clamp)
    wx_f = clamp(X(MED.get("roda_dir", {}).get("cx", 0.85)), 0.66, 0.87)
    wx_r = clamp(X(MED.get("roda_esq", {}).get("cx", 0.15)), -0.87, -0.66)
    _seat_clamp = {"scooter": (0.72, 0.85), "cross": (0.90, 1.03),
                   "trail": (0.85, 0.99), "esportiva": (0.72, 0.86),
                   "naked": (0.76, 0.88)}[style]
    seat_z = clamp(Z(MED.get("banco_y", 0.42)), *_seat_clamp)
    _bar_clamp = {"scooter": (0.92, 1.06), "cross": (1.00, 1.14),
                  "trail": (0.98, 1.12), "esportiva": (0.84, 0.99),
                  "naked": (0.96, 1.09)}[style]
    bar_z = clamp(Z(MED.get("guidao_y", 0.24)), *_bar_clamp)
    if style == "esportiva":
        bar_z = min(bar_z, seat_z + 0.16)
    mirror_z = bar_z + 0.175
    tank = MED.get("tanque", {})
    tank_x = clamp(X(tank.get("cx", 0.60)), 0.06, 0.32)
    tank_sx = clamp(tank.get("w", 0.28) * L / 2, 0.22, 0.33)
    half_w = clamp((MED.get("largura_frontal_frac") or 0.32) * L / 2,
                   0.29, 0.38)
    liga = DET.get("roda_tipo", "liga") == "liga"
    if "roda_tipo" not in DET and style in ("trail", "cross"):
        liga = False
    if MED.get("aspect") and MED["aspect"] < 1.05 and style != "scooter":
        seat_z = (seat_z + clamp(0.82, *_seat_clamp)) / 2
        bar_z = (bar_z + clamp(1.02, *_bar_clamp)) / 2
        _wr = (wr_f + wr_r) / 2
        wr_f = wr_r = clamp(_wr, 0.315, 0.365)
        wx_f, wx_r = 0.78, -0.78
        tank_x = (tank_x + 0.18) / 2
    sz = seat_z
    tx = tank_x
    tl = clamp(tank_sx / 0.34, 0.78, 0.98)  # tank length scale
    # cropped/short-wheelbase photo: tank tip must not swallow the
    # front wheel/fork
    tl = min(tl, max(0.62, (wx_f - 0.10 - tx) / 0.50))
    esc_alto = bool(DET.get("escapamento_alto",
                            style in ("trail", "cross")))
    if style == "scooter":
        esc_alto = False
    if style == "naked" and MED.get("aspect", 9) < 1.05:
        esc_alto = False  # front/3-4 cannot show muffler height
    if style in ("trail", "cross") and \
            MED.get("escapamento", {}).get("cy", 0.5) < 0.80:
        esc_alto = True  # high muffler is the type's signature
    farol_redondo = DET.get("farol_forma") == "redondo"
    fx = clamp(wx_f - 0.175, 0.50, 0.72)
    fz = clamp(sz + 0.105, 0.80, 1.00)
    if style == "scooter":
        fz = clamp(bar_z - 0.06, 0.84, 1.02)
    eng_z = {"cross": 0.375, "trail": 0.355}.get(style, 0.315)
    bar_x = wx_f - {"scooter": 0.23, "cross": 0.35, "trail": 0.34,
                    "esportiva": 0.28}.get(style, 0.305)

    def flank_y(sections, ring_pts=None):
        """Half-width of a loft flank at (x, z), for graphic ribbons."""
        if ring_pts:
            _d = {}
            for yf, zf in ring_pts:
                _d[zf] = max(_d.get(zf, 0.0), abs(yf))
            ring = sorted(_d.items())
        else:
            ring = [(0.025, 0.38), (0.13, 0.70), (0.32, 0.90), (0.50, 1.0),
                    (0.68, 0.97), (0.90, 0.78), (1.0, 0.42)]
        def y_at(x, z):
            secs = sections
            if x <= secs[0][0]:
                _, zt, zb, hw = secs[0]
            elif x >= secs[-1][0]:
                _, zt, zb, hw = secs[-1]
            else:
                for a, b in zip(secs, secs[1:]):
                    if a[0] <= x <= b[0]:
                        t = (x - a[0]) / max(b[0] - a[0], 1e-6)
                        zt = a[1] + (b[1] - a[1]) * t
                        zb = a[2] + (b[2] - a[2]) * t
                        hw = a[3] + (b[3] - a[3]) * t
                        break
            zf = clamp((z - zb) / max(zt - zb, 1e-6), 0.0, 1.0)
            f = ring[-1][1]
            for (z0, f0), (z1, f1) in zip(ring, ring[1:]):
                if z0 <= zf <= z1:
                    f = f0 + (f1 - f0) * (zf - z0) / max(z1 - z0, 1e-6)
                    break
            return hw * f
        return y_at

    # ---- wheels: size/type/tire from the photo + subtype ----
    _aro_c = PEC.get("aro")
    # sampled light rim only trusted for spoked wheels or colored rims
    # (on mag wheels the light sample is usually disc/background)
    aro_m = (mat("AroCor", tuple(v * 0.8 for v in _aro_c), 0.36, 0.6,
                 "metal", 2.0)
             if _aro_c and (sum(_aro_c) > 0.45 and not liga
                            or max(_aro_c) - min(_aro_c) > 0.18)
             else (PRETO if liga else PRATA))
    knobs = {"cross": (24, 0.020, 0.024), "trail": (28, 0.011, 0.016),
             "scooter": (0, 0, 0), "esportiva": (0, 0, 0),
             "naked": (40, 0.0016, 0.006)}[style]
    for sx, wr, front in ((wx_f, wr_f, True), (wx_r, wr_r, False)):
        minor = {"scooter": 0.052, "cross": 0.040, "trail": 0.042,
                 "esportiva": 0.048}.get(style, 0.037 if front else 0.043)
        torus("Pneu", (sx, 0, wr), wr - minor, minor, BORRACHA,
              (math.radians(90), 0, 0))
        if knobs[0]:
            tread_blocks(sx, wr, wr - 0.003, minor * 1.5, BORRACHA,
                         count=knobs[0], depth=knobs[1], block=knobs[2])
        else:  # street/sport/scooter tire: smooth with fine grooves
            for gy in (-minor * 0.45, minor * 0.45):
                torus("SulcoPneu", (sx, gy, wr), wr - 0.004, 0.0035,
                      PRETO, (math.radians(90), 0, 0))
        torus("AroMoto", (sx, 0, wr), wr * 0.80, 0.015, aro_m,
              (math.radians(90), 0, 0))
        cyl("CuboMoto", (sx, 0, wr), 0.042, 0.085, GRAFITE,
            (math.radians(90), 0, 0))
        cyl("EixoRoda", (sx, 0, wr), 0.016, 0.17, PRATA,
            (math.radians(90), 0, 0))
        if liga:
            for i in range(5):
                for da in (-0.145, 0.145):
                    a = i * math.radians(72) + 0.5 + da
                    box("RaioLiga",
                        (sx + math.cos(a) * wr * 0.43, 0,
                         wr + math.sin(a) * wr * 0.43),
                        (wr * 0.38, 0.015, 0.019), aro_m, 0.007,
                        rot=(0, -a, 0))
        else:
            for i in range(16):
                a = i * math.radians(22.5)
                cyl("RaioMoto",
                    (sx + math.cos(a) * wr * 0.40, 0,
                     wr + math.sin(a) * wr * 0.40),
                    0.006, wr * 0.78, aro_m, (0, math.radians(90) - a, 0))
        if front:  # drilled disc + caliper on the visible side
            brake_disc(sx, -0.052, wr, wr * 0.42, GRAFITE, disc_mat=DISCO)
    # fenders: hugger (street/sport/scooter) vs high beak (trail/cross)
    if style in ("trail", "cross"):
        if style == "cross":
            arc_panel("ParalamaAlto", (wx_f, 0, wr_f), wr_f + 0.105,
                      0.105, 0.014, 28, 138, fender_m)
        if style == "trail":
            facet_profile("BicoTrail", [
                (wx_f - 0.26, wr_f + 0.32), (wx_f + 0.06, wr_f + 0.35),
                (wx_f + 0.30, wr_f + 0.25), (wx_f + 0.08, wr_f + 0.20),
                (wx_f - 0.18, wr_f + 0.21)], 0.046, fender_m, bevel=0.010,
                taper=0.78)
    else:
        arc_panel("Paralama", (wx_f, 0, wr_f), wr_f + 0.018,
                  0.105 if style == "scooter" else 0.092, 0.013,
                  18, 150, fender_m)
    arc_panel("ParalamaTras", (wx_r, 0, wr_r), wr_r + 0.020, 0.085, 0.012,
              55, 165, PRETO)

    # ---- frame visible in the gaps ----
    if style != "scooter":
        tube("QuadroEspinha", (bar_x + 0.05, 0, bar_z - 0.09),
             (-0.18, 0, sz - 0.03), 0.030, PRETO)
        tube("QuadroDescida", (bar_x + 0.05, 0, bar_z - 0.10),
             (0.26, 0, eng_z + 0.10), 0.028, PRETO)
        tube("QuadroBerco", (0.26, 0, eng_z + 0.10), (0.10, 0, eng_z - 0.13),
             0.024, PRETO)
        tube("QuadroBerco2", (0.10, 0, eng_z - 0.13), (-0.16, 0, eng_z - 0.10),
             0.024, PRETO)
        for sy in (0.085, -0.085):
            tube("QuadroBanco", (-0.06, sy, sz - 0.05),
                 (wx_r + 0.06, sy, sz - 0.07), 0.020, PRETO)
            tube("QuadroSub", (-0.10, sy, eng_z + 0.03),
                 (wx_r + 0.10, sy, sz - 0.08), 0.018, PRETO)

    # ---- engine: big silver crankcase + inclined finned cylinder ----
    if style != "scooter":
        soft_box("Motor", (0.0, 0, eng_z), (0.240, 0.150, 0.165), engine_m)
        soft_box("MotorBaixo", (0.02, 0, eng_z - 0.125),
                 (0.205, 0.128, 0.055), GRAFITE)
        cyl_a = (0.085, 0, eng_z + 0.11)
        cyl_b = (0.215, 0, eng_z + 0.325)
        tube("Cilindro", cyl_a, cyl_b, 0.076, GRAFITE)
        _lean = math.atan2(cyl_b[0] - cyl_a[0], cyl_b[2] - cyl_a[2])
        for i in range(8):  # silver fins, visible under the shroud
            t = i / 7
            box("AletaCilindro",
                (cyl_a[0] + (cyl_b[0] - cyl_a[0]) * t, 0,
                 cyl_a[2] + (cyl_b[2] - cyl_a[2]) * t),
                (0.128, 0.112, 0.011), engine_m, 0.006, rot=(0, -_lean, 0))
        box("Cabecote", (0.238, 0, eng_z + 0.352), (0.112, 0.100, 0.050),
            engine_m, 0.016, rot=(0, -_lean, 0))
        box("TampaValvulas", (0.250, 0, eng_z + 0.392),
            (0.090, 0.084, 0.027), PRATA, 0.012, rot=(0, -_lean, 0))
        for sy in (0.158, -0.158):  # big round covers + centre + bolts
            cyl("TampaMotor", (-0.01, sy, eng_z), 0.128, 0.032, engine_m,
                (math.radians(90), 0, 0))
            cyl("TampaMotorCentro", (-0.01, sy * 1.06, eng_z + 0.005),
                0.056, 0.022, GRAFITE, (math.radians(90), 0, 0))
            for i in range(6):
                a = i * math.radians(60) + 0.3
                cyl("ParafusoTampa",
                    (-0.01 + math.cos(a) * 0.108, sy * 1.05,
                     eng_z + 0.005 + math.sin(a) * 0.108),
                    0.011, 0.015, GRAFITE, (math.radians(90), 0, 0))
        if style in ("trail", "cross"):  # skid plate under the engine
            facet_profile("ProtetorCarter", [
                (0.30, eng_z - 0.10), (0.24, eng_z - 0.20),
                (-0.22, eng_z - 0.20), (-0.28, eng_z - 0.08)],
                0.125, PRATA, bevel=0.012, taper=0.85)

    # ---- bodywork per subtype ----
    if style == "scooter":
        # leg shield (curved, painted), dark inner shield, floorboard,
        # enclosed rear body covering the engine, long stepped seat
        shx = wx_f - 0.24
        profile("EscudoScooter", [
            (shx + 0.16, 0.30), (shx + 0.24, 0.55), (shx + 0.21, 0.84),
            (shx + 0.08, bar_z - 0.02), (shx - 0.06, bar_z - 0.05),
            (shx - 0.02, 0.60), (shx - 0.04, 0.32)], 0.135, caren_m,
            bevel=0.030, taper=0.80)
        p = profile("EscudoInterno", [
            (shx + 0.02, 0.36), (shx + 0.06, 0.62), (shx + 0.02, 0.88),
            (shx - 0.08, 0.86), (shx - 0.08, 0.40)], 0.118, PRETO,
            bevel=0.020, taper=0.85)
        box("Assoalho", (shx - 0.24, 0, 0.305), (0.27, 0.150, 0.028),
            PRETO, 0.012)
        for sgn in (1, -1):
            sk = facet_profile("SaiaAssoalho", [
                (shx + 0.02, 0.34), (shx - 0.42, 0.34),
                (shx - 0.48, 0.26), (shx - 0.02, 0.24)], 0.014, caren_m,
                bevel=0.008, taper=0.92)
            sk.location.y = 0.148 * sgn
        rear_secs = [(wx_r - 0.04, sz + 0.01, 0.36, 0.075),
                     (-0.55, sz + 0.045, 0.285, 0.140),
                     (-0.18, sz + 0.035, 0.295, 0.148),
                     (0.10, sz - 0.04, 0.335, 0.105),
                     (0.22, sz - 0.16, 0.36, 0.060)]
        loft_x("CorpoTrasScooter", rear_secs, caren_m, bevel=0.016)
        if grafismo:
            for sgn in (1, -1):
                flank_ribbon("GrafismoScooter", [
                    (-0.62, sz - 0.10, 0.016), (-0.40, sz - 0.055, 0.045),
                    (-0.12, sz - 0.045, 0.045), (0.08, sz - 0.11, 0.016)],
                    flank_y(rear_secs), stripe_m, sgn)
        # CVT case + swingarm cover on the visible side, rear shock
        soft_box("CapaCVT", (-0.28, -0.135, 0.33), (0.30, 0.045, 0.095),
                 engine_m)
        cyl("CapaCVTCentro", (-0.52, -0.175, 0.33), 0.062, 0.030, GRAFITE,
            (math.radians(90), 0, 0))
        tube("AmortecedorScooter", (wx_r + 0.10, -0.10, wr_r + 0.05),
             (-0.52, -0.11, sz - 0.06), 0.026, GRAFITE)
        helix("MolaScooter", (wx_r + 0.13, -0.10, wr_r + 0.10),
              (-0.54, -0.11, sz - 0.11), 0.038, 0.009, 6, PRETO)
    elif style == "esportiva":
        # tank loft + full fairing loft flowing to the belly pan
        tank_secs = [(tx - 0.30 * tl, sz + 0.03, sz - 0.10, 0.064),
                     (tx - 0.20 * tl, sz + 0.130, sz - 0.16, 0.118),
                     (tx - 0.02 * tl, sz + 0.165, sz - 0.20, 0.132),
                     (tx + 0.16 * tl, sz + 0.150, sz - 0.24, 0.128),
                     (tx + 0.30 * tl, sz + 0.095, sz - 0.28, 0.108),
                     (tx + 0.40 * tl, sz + 0.02, sz - 0.30, 0.080)]
        loft_x("Tanque", tank_secs, tank_m, bevel=0.008, angle=30,
               ring=_LOFT_RING_FACET)
        # sculpted fairing: narrower, waist cut away over the engine,
        # nose tapering to a point (not a wide slab, rodada 8)
        fair_secs = [(tx - 0.28, sz - 0.02, 0.34, 0.112),
                     (tx - 0.02, sz + 0.02, 0.26, 0.140),
                     (tx + 0.24, sz - 0.01, 0.21, 0.140),
                     (fx - 0.06, fz - 0.03, 0.22, 0.124),
                     (fx + 0.06, fz - 0.06, 0.34, 0.088),
                     (fx + 0.13, fz - 0.14, 0.44, 0.048)]
        loft_x("CarenagemIntegral", fair_secs, caren_m, bevel=0.008,
               angle=30, ring=_LOFT_RING_FACET)
        for sgn in (1, -1):  # dark intake + crease on each flank
            ip = facet_profile("EntradaArEsportiva", [
                (tx + 0.36, sz - 0.10), (tx + 0.12, sz - 0.17),
                (tx + 0.18, sz - 0.32), (tx + 0.38, sz - 0.28)],
                0.012, PRETO, bevel=0.008, taper=0.94)
            ip.location.y = 0.128 * sgn
            flank_ribbon("VincoEsportiva", [
                (tx - 0.20, sz - 0.06, 0.014), (tx + 0.08, sz - 0.10, 0.014),
                (tx + 0.32, sz - 0.16, 0.012), (fx + 0.02, fz - 0.22, 0.010)],
                flank_y(fair_secs, _LOFT_RING_FACET), vinco_m, sgn,
                thick=0.007)
        if grafismo:
            for sgn in (1, -1):
                flank_ribbon("GrafismoEsportiva", [
                    (fx + 0.02, fz - 0.20, 0.024), (tx + 0.28, sz - 0.22, 0.092),
                    (tx + 0.02, sz - 0.13, 0.088), (tx - 0.20, sz - 0.10, 0.022)],
                    flank_y(fair_secs, _LOFT_RING_FACET), stripe_m, sgn)
                flank_ribbon("GrafismoTanqueEsp", [
                    (tx + 0.26, sz + 0.045, 0.016), (tx + 0.08, sz - 0.03, 0.042),
                    (tx - 0.12, sz - 0.06, 0.016)],
                    flank_y(tank_secs, _LOFT_RING_FACET), stripe_m, sgn)
        facet_profile("Quilha", [(0.42, 0.15), (-0.26, 0.13),
                       (-0.38, 0.30), (0.26, 0.32)], 0.130, PRETO,
                      bevel=0.018, taper=0.82)
        cyl("TampaTanque", (tx + 0.05, 0, sz + 0.152), 0.034, 0.018, GRAFITE)
    elif style in ("trail", "cross"):
        # slim high tank flowing into pointed shrouds; cross is more
        # minimal, trail fuller with a taller screen (front section)
        full = 1.0 if style == "trail" else 0.82
        tank_secs = [(tx - 0.32 * tl, sz + 0.015, sz - 0.09, 0.062),
                     (tx - 0.22 * tl, sz + 0.105, sz - 0.17, 0.118 * full),
                     (tx - 0.04 * tl, sz + 0.140, sz - 0.24, 0.132 * full),
                     (tx + 0.14 * tl, sz + 0.125, sz - 0.32, 0.126 * full),
                     (tx + 0.28 * tl, sz + 0.060, sz - 0.40, 0.104 * full),
                     (tx + 0.40 * tl, sz - 0.06, sz - 0.44, 0.072 * full),
                     (tx + 0.48 * tl, sz - 0.24, sz - 0.40, 0.034)]
        loft_x("TanqueCarenagem", tank_secs, caren_m, bevel=0.008,
               angle=30, ring=_LOFT_RING_FACET)
        if grafismo:
            for sgn in (1, -1):
                flank_ribbon("GrafismoTrail", [
                    (tx + 0.42, sz - 0.34, 0.018), (tx + 0.24, sz - 0.24, 0.058),
                    (tx + 0.04, sz - 0.13, 0.052), (tx - 0.16, sz - 0.09, 0.016)],
                    flank_y(tank_secs, _LOFT_RING_FACET), stripe_m, sgn)
        # slim airbox under the seat with open frame below it (the old
        # wide black loft read as a solid block, rodada 8); the side
        # cover plate in body color / number plate carries the flank
        loft_x("CorpoCentral", [
            (wx_r + 0.18, sz - 0.04, sz - 0.22, 0.058),
            (-0.36, sz - 0.03, sz - 0.27, 0.074),
            (-0.08, sz - 0.05, eng_z + 0.14, 0.078),
            (tx - 0.04, sz - 0.09, eng_z + 0.16, 0.072)], PRETO,
            bevel=0.010, angle=32, ring=_LOFT_RING_FACET)
        if style == "trail":
            for sgn in (1, -1):
                sp = facet_profile("TampaLateralTrail", [
                    (-0.16, sz - 0.07), (-0.50, sz - 0.05),
                    (wx_r + 0.12, sz - 0.13), (-0.46, sz - 0.31),
                    (-0.22, sz - 0.29)], 0.014, caren_m, bevel=0.008,
                    taper=0.94)
                sp.location.y = 0.080 * sgn
        cyl("TampaTanque", (tx + 0.04, 0, sz + 0.132), 0.032, 0.018, GRAFITE)
        if style == "cross":  # white side number plates
            for sgn in (1, -1):
                np_ = facet_profile("PlacaLateral", [
                    (-0.30, sz - 0.05), (-0.60, sz - 0.03),
                    (wx_r + 0.04, sz - 0.12), (-0.50, sz - 0.34),
                    (-0.32, sz - 0.28)], 0.012, BRANCO, bevel=0.008,
                    taper=0.94)
                np_.location.y = 0.084 * sgn
    else:  # street / naked: ONE sculpted mass, tank -> shroud
        tank_secs = [(tx - 0.34 * tl, sz + 0.030, sz - 0.070, 0.054),
                     (tx - 0.27 * tl, sz + 0.122, sz - 0.135, 0.118),
                     (tx - 0.13 * tl, sz + 0.162, sz - 0.195, 0.134),
                     (tx + 0.02 * tl, sz + 0.174, sz - 0.240, 0.146),
                     (tx + 0.16 * tl, sz + 0.154, sz - 0.300, 0.142),
                     (tx + 0.21 * tl, sz + 0.138, sz - 0.330, 0.130),
                     (tx + 0.28 * tl, sz + 0.112, sz - 0.360, 0.124),
                     (tx + 0.37 * tl, sz + 0.048, sz - 0.385, 0.096),
                     (tx + 0.445 * tl, sz - 0.048, sz - 0.378, 0.062),
                     (tx + 0.50 * tl, sz - 0.190, sz - 0.300, 0.024)]
        loft_x("TanqueCarenagem", tank_secs, tank_m, bevel=0.002,
               angle=12, ring=_LOFT_RING_FACET)
        fy = flank_y(tank_secs, _LOFT_RING_FACET)
        for sgn in (1, -1):
            # character crease (vinco) along the waist of the loft
            flank_ribbon("VincoTanque", [
                (tx - 0.25, sz - 0.038, 0.020), (tx - 0.05, sz - 0.075, 0.021),
                (tx + 0.16, sz - 0.128, 0.020), (tx + 0.34, sz - 0.200, 0.017),
                (tx + 0.43, sz - 0.242, 0.012)], fy, vinco_m, sgn,
                thick=0.010)
            # integrated knee pad on the rear lower flank
            flank_ribbon("Joelheira", [
                (tx - 0.27, sz - 0.105, 0.026), (tx - 0.15, sz - 0.145, 0.096),
                (tx - 0.01, sz - 0.172, 0.090), (tx + 0.09, sz - 0.196, 0.024)],
                fy, PRETO, sgn, thick=0.009)
            if grafismo:
                # curved spark/Y graphic following the body form
                flank_ribbon("GrafismoPrincipal", _geo_points([
                    (tx + 0.425, sz - 0.305, 0.016), (tx + 0.355, sz - 0.245, 0.052),
                    (tx + 0.270, sz - 0.182, 0.064), (tx + 0.175, sz - 0.112, 0.058),
                    (tx + 0.105, sz - 0.058, 0.044)]), fy, stripe_m, sgn)
                flank_ribbon("GrafismoRamoTras", [
                    (tx + 0.105, sz - 0.058, 0.044), (tx - 0.01, sz - 0.072, 0.040),
                    (tx - 0.13, sz - 0.105, 0.034), (tx - 0.235, sz - 0.132, 0.012)],
                    fy, stripe_m, sgn)
                flank_ribbon("GrafismoRamoCima", [
                    (tx + 0.105, sz - 0.058, 0.040), (tx + 0.175, sz + 0.012, 0.038),
                    (tx + 0.240, sz + 0.072, 0.013)], fy, stripe_m, sgn)
        cyl("TampaTanque", (tx + 0.06, 0, sz + 0.158), 0.034, 0.018, GRAFITE)
        torus("AnelTampaTanque", (tx + 0.06, 0, sz + 0.152), 0.050, 0.008,
              PRETO)
        # sculpted black underbody (not a slab) + side cover
        loft_x("CorpoCentral", [
            (wx_r + 0.18, sz - 0.035, sz - 0.28, 0.080),
            (-0.38, sz - 0.020, 0.425, 0.104),
            (-0.10, sz - 0.030, 0.405, 0.110),
            (tx - 0.02, sz - 0.070, 0.445, 0.104),
            (tx + 0.20, sz - 0.140, 0.485, 0.086)], PRETO, bevel=0.009,
            angle=32, ring=_LOFT_RING_FACET)
        for sgn in (1, -1):
            c = facet_profile("TampaLateral", [
                (tx - 0.20, sz - 0.105), (-0.30, sz - 0.095),
                (-0.375, sz - 0.185), (-0.315, sz - 0.295),
                (tx - 0.24, sz - 0.270), (tx - 0.21, sz - 0.180)],
                0.015, tampa_m, bevel=0.010, taper=0.92)
            c.location.y = 0.110 * sgn
            v = facet_profile("RespiroLateral", [
                (-0.265, sz - 0.145), (-0.345, sz - 0.180),
                (-0.330, sz - 0.212), (-0.250, sz - 0.178)],
                0.006, GRAFITE, bevel=0.003, taper=0.96)
            v.location.y = 0.126 * sgn

    # ---- seat + tail per subtype ----
    if style == "esportiva":
        loft_x("Assento", [
            (tx - 0.24, sz + 0.045, sz - 0.035, 0.085),
            (-0.28, sz + 0.055, sz - 0.040, 0.102),
            (-0.42, sz + 0.085, sz - 0.030, 0.100)], seat_m, bevel=0.014)
        loft_x("RabetaEsportiva", [
            (-0.40, sz + 0.095, sz - 0.040, 0.105),
            (-0.62, sz + 0.150, sz - 0.020, 0.092),
            (wx_r - 0.02, sz + 0.145, sz + 0.010, 0.058),
            (wx_r - 0.12, sz + 0.085, sz + 0.030, 0.026)], caren_m,
            bevel=0.014)
    elif style in ("trail", "cross"):
        # long flat seat running up to the tank, narrow tail
        loft_x("Assento", [
            (tx - 0.26, sz + 0.045, sz - 0.045, 0.082),
            (-0.20, sz + 0.055, sz - 0.050, 0.100),
            (-0.48, sz + 0.070, sz - 0.040, 0.098),
            (wx_r + 0.04, sz + 0.075, sz - 0.020, 0.080),
            (wx_r - 0.05, sz + 0.045, sz - 0.005, 0.048)], seat_m,
            bevel=0.014)
        facet_profile("Rabeta", [
            (wx_r + 0.16, sz - 0.01), (wx_r - 0.06, sz + 0.02),
            (wx_r - 0.16, sz - 0.07), (wx_r - 0.02, sz - 0.13),
            (wx_r + 0.14, sz - 0.10)], 0.070, caren_m, bevel=0.012,
            taper=0.80)
        if style == "trail" and DET.get("bau"):
            box("Bau", (wx_r - 0.08, 0, sz + 0.20), (0.23, 0.19, 0.17),
                PRETO, 0.05)
    elif style == "scooter":
        loft_x("Assento", [
            (0.16, sz + 0.055, sz - 0.030, 0.095),
            (-0.12, sz + 0.070, sz - 0.040, 0.128),
            (-0.38, sz + 0.085, sz - 0.035, 0.132),
            (-0.44, sz + 0.135, sz - 0.020, 0.126),
            (-0.66, sz + 0.140, sz - 0.010, 0.112),
            (wx_r - 0.02, sz + 0.095, sz + 0.010, 0.070)], seat_m,
            bevel=0.016)
        poly_tube("AlcaGarupa", [(-0.58, -0.10, sz + 0.06),
                                 (wx_r - 0.06, -0.09, sz + 0.10),
                                 (wx_r - 0.08, 0, sz + 0.11),
                                 (wx_r - 0.06, 0.09, sz + 0.10),
                                 (-0.58, 0.10, sz + 0.06)], 0.016, GRAFITE)
    else:  # street: stepped seat with marked step + full tail panel
        loft_x("Assento", [
            (tx - 0.22, sz + 0.048, sz - 0.038, 0.086),
            (-0.16, sz + 0.058, sz - 0.045, 0.108),
            (-0.325, sz + 0.066, sz - 0.045, 0.112),
            (-0.385, sz + 0.128, sz - 0.032, 0.110),
            (-0.57, sz + 0.138, sz - 0.018, 0.104),
            (wx_r + 0.03, sz + 0.118, sz - 0.008, 0.086),
            (wx_r - 0.055, sz + 0.078, sz + 0.006, 0.052)], seat_m,
            bevel=0.003, angle=14, ring=_LOFT_RING_FACET)
        for sgn in (1, -1):
            tp = facet_profile("PainelRabeta", [
                (-0.375, sz + 0.015), (-0.60, sz + 0.035),
                (wx_r - 0.03, sz + 0.025), (wx_r - 0.105, sz - 0.045),
                (-0.56, sz - 0.090), (-0.40, sz - 0.055)],
                0.016, stripe_m if grafismo else tampa_m, bevel=0.004,
                taper=0.92)
            tp.location.y = 0.100 * sgn
            poly_tube("CosturaBanco",
                      [(tx - 0.24, 0.092 * sgn, sz + 0.048),
                       (-0.30, 0.100 * sgn, sz + 0.058),
                       (-0.40, 0.098 * sgn, sz + 0.112),
                       (wx_r + 0.02, 0.082 * sgn, sz + 0.104)],
                      0.005, GRAFITE)
        facet_profile("Rabeta", [
            (wx_r + 0.10, sz - 0.010), (wx_r - 0.075, sz + 0.020),
            (wx_r - 0.145, sz - 0.060), (wx_r - 0.020, sz - 0.115),
            (wx_r + 0.09, sz - 0.095)], 0.082, PRETO, bevel=0.005,
            taper=0.80)
    if style != "cross":
        box("LanternaMoto", (wx_r - 0.125, 0, sz - 0.030),
            (0.026, 0.062, 0.040), VERMELHO, 0.010)
        tube("SuportePlaca", (wx_r - 0.08, 0, sz - 0.085),
             (wx_r - 0.20, 0, sz - 0.20), 0.019, PRETO, r2=0.025)
        box("PlacaMoto", (wx_r - 0.21, 0, sz - 0.25), (0.011, 0.085, 0.066),
            BRANCO, 0.006, rot=(0, math.radians(14), 0))
        if DET.get("bau") and style == "naked":
            box("Bau", (wx_r - 0.10, 0, sz + 0.22), (0.24, 0.20, 0.18),
                PRETO, 0.05)
            box("BauTampa", (wx_r - 0.10, 0, sz + 0.42), (0.25, 0.21, 0.04),
                GRAFITE, 0.02)

    # ---- front: fork, clamps, bar, mirrors, mask/screen ----
    for sy in (0.065, -0.065):
        top = (bar_x + 0.015, sy, bar_z - 0.035)
        mid = (wx_f + (top[0] - wx_f) * 0.44, sy,
               wr_f + (top[2] - wr_f) * 0.44)
        tube("BengalaBaixo", (wx_f, sy, wr_f), mid, 0.031, PRETO, r2=0.027)
        tube("BengalaCromo", mid, top, 0.020, PRATA)
        cyl("RetentorBengala", mid, 0.030, 0.035, GRAFITE,
            (0, math.atan2(top[0] - wx_f, top[2] - wr_f), 0))
        if style in ("trail", "cross"):  # fork guards
            g1 = (wx_f + (top[0] - wx_f) * 0.10, sy * 1.25,
                  wr_f + (top[2] - wr_f) * 0.10)
            g2 = (wx_f + (top[0] - wx_f) * 0.52, sy * 1.25,
                  wr_f + (top[2] - wr_f) * 0.52)
            tube("ProtetorBengala", g1, g2, 0.040, caren_m, r2=0.034)
        if style != "scooter":  # twin rear shocks with coil springs
            p1 = (wx_r + 0.115, sy * 1.85, wr_r + 0.045)
            p2 = (-0.505, sy * 1.95, sz - 0.055)
            if style in ("trail", "cross", "esportiva"):
                p1 = (wx_r + 0.16, sy * 1.55, wr_r + 0.10)
                p2 = (-0.30, sy * 1.35, sz - 0.10)
            tube("Amortecedor", p1, p2, 0.024, GRAFITE)
            helix("MolaAmortecedor",
                  (p1[0] + (p2[0] - p1[0]) * 0.14, p1[1],
                   p1[2] + (p2[2] - p1[2]) * 0.14),
                  (p1[0] + (p2[0] - p1[0]) * 0.86, p1[1],
                   p1[2] + (p2[2] - p1[2]) * 0.86),
                  0.037, 0.0085, 7, PRETO)
            joint("OlhalAmortecedor", p1, 0.028, PRETO)
            joint("OlhalAmortecedor", p2, 0.028, PRETO)
    box("MesaInferior", (bar_x + 0.055, 0, bar_z - 0.185),
        (0.045, 0.105, 0.028), GRAFITE, 0.010)
    box("MesaSuperior", (bar_x + 0.015, 0, bar_z - 0.035),
        (0.042, 0.100, 0.026), GRAFITE, 0.010)
    tube("ColunaDirecao", (bar_x + 0.055, 0, bar_z - 0.20),
         (bar_x + 0.015, 0, bar_z - 0.02), 0.026, GRAFITE)
    grip_y = half_w - 0.015
    if style == "esportiva":  # clip-ons: low, forward, narrow
        poly_tube("Guidao", [(bar_x + 0.06, -grip_y * 0.82, bar_z - 0.01),
                             (bar_x + 0.02, -0.13, bar_z + 0.01),
                             (bar_x, 0, bar_z + 0.02),
                             (bar_x + 0.02, 0.13, bar_z + 0.01),
                             (bar_x + 0.06, grip_y * 0.82, bar_z - 0.01)],
                  0.015, GRAFITE)
    else:  # handlebar bent back toward the rider
        poly_tube("Guidao", [(bar_x - 0.075, -grip_y, bar_z + 0.018),
                             (bar_x - 0.020, -0.170, bar_z + 0.028),
                             (bar_x, 0, bar_z + 0.012),
                             (bar_x - 0.020, 0.170, bar_z + 0.028),
                             (bar_x - 0.075, grip_y, bar_z + 0.018)],
                  0.016, GRAFITE)
    box("Painel", (bar_x + 0.030, 0, bar_z + 0.022), (0.034, 0.066, 0.024),
        PRETO, 0.012, rot=(0, math.radians(-18), 0))
    box("PainelTela", (bar_x + 0.015, 0, bar_z + 0.040),
        (0.022, 0.054, 0.009), VIDRO, 0.005, rot=(0, math.radians(-18), 0))
    for sgn in (1, -1):
        gy = grip_y * sgn
        if style == "esportiva":
            cyl("Manopla", (bar_x + 0.055, gy * 0.82 - 0.04 * sgn,
                            bar_z - 0.01), 0.024, 0.105, grip_m,
                (math.radians(90), 0, 0))
        else:
            cyl("Manopla", (bar_x - 0.075, gy - 0.045 * sgn, bar_z + 0.018),
                0.026, 0.115, grip_m, (math.radians(90), 0, 0))
            box("Manicoto", (bar_x - 0.045, (grip_y - 0.115) * sgn,
                             bar_z + 0.022), (0.032, 0.034, 0.034), PRETO,
                0.009)
        poly_tube("Manete", [(bar_x - 0.020, (grip_y - 0.115) * sgn,
                              bar_z + 0.015),
                             (bar_x + 0.075, (grip_y - 0.085) * sgn,
                              bar_z - 0.005),
                             (bar_x + 0.135, (grip_y - 0.070) * sgn,
                              bar_z - 0.038)], 0.008, PRATA)
        poly_tube("CaboGuidao",
                  [(bar_x - 0.03, 0.14 * sgn, bar_z),
                   (bar_x + 0.06, 0.10 * sgn, bar_z - 0.24),
                   (0.20, 0.06 * sgn, eng_z + 0.22)], 0.006, PRETO)
        if style in ("trail", "cross"):  # hand guards
            hg = facet_profile("ProtetorMao", [
                (bar_x - 0.07, bar_z + 0.045), (bar_x + 0.08, bar_z + 0.038),
                (bar_x + 0.11, bar_z - 0.015), (bar_x + 0.02, bar_z - 0.038),
                (bar_x - 0.05, bar_z - 0.020)],
                0.010, caren_m, bevel=0.007, taper=0.92)
            hg.location.y = (grip_y - 0.015) * sgn
            tube("SuporteProtetorMao",
                 (bar_x - 0.02, (grip_y - 0.10) * sgn, bar_z + 0.01),
                 (bar_x + 0.01, (grip_y - 0.02) * sgn, bar_z + 0.005),
                 0.009, PRETO)
        if style != "cross":  # angular oval mirrors on bent stalks
            poly_tube("HasteRetrovisor",
                      [(bar_x - 0.03, 0.185 * sgn, bar_z + 0.025),
                       (bar_x - 0.055, 0.235 * sgn, bar_z + 0.110),
                       (bar_x - 0.045, 0.255 * sgn, mirror_z - 0.045)],
                      0.009, PRETO)
            mir = facet_profile("RetrovisorMoto", [
                (bar_x - 0.075, mirror_z - 0.030),
                (bar_x - 0.055, mirror_z + 0.038),
                (bar_x - 0.018, mirror_z + 0.048),
                (bar_x - 0.008, mirror_z - 0.012),
                (bar_x - 0.038, mirror_z - 0.046)], 0.052, PRETO,
                bevel=0.010, taper=0.86)
            mir.location.y = 0.258 * sgn
            mg = facet_profile("RetrovisorVidroMoto", [
                (bar_x - 0.080, mirror_z - 0.024),
                (bar_x - 0.062, mirror_z + 0.032),
                (bar_x - 0.030, mirror_z + 0.040),
                (bar_x - 0.022, mirror_z - 0.010),
                (bar_x - 0.044, mirror_z - 0.038)], 0.044, VIDRO,
                bevel=0.008, taper=0.88)
            mg.location.y = 0.258 * sgn
    box("ReservatorioFreio", (bar_x - 0.015, -(grip_y - 0.150),
                              bar_z + 0.055), (0.036, 0.040, 0.030), PRETO,
        0.009)

    # headlight mask / screen / number plate per subtype
    if style == "cross":
        plate = facet_profile("PlacaFrontal", [
            (fx + 0.02, fz + 0.17), (fx - 0.10, fz + 0.15),
            (fx - 0.12, fz - 0.10), (fx - 0.02, fz - 0.16),
            (fx + 0.05, fz - 0.06)], 0.085, BRANCO, bevel=0.012,
            taper=0.86)
        soft_box("FarolMoto", (fx + 0.045, 0, fz - 0.02),
                 (0.030, 0.055, 0.060), head_m,
                 rot=(0, math.radians(-12), 0))
    elif style == "scooter":
        # handlebar cowl in body color + light, small screen if tall
        loft_x("CarenagemGuidao", [
            (bar_x - 0.09, bar_z + 0.075, bar_z - 0.055, 0.062),
            (bar_x + 0.03, bar_z + 0.095, bar_z - 0.075, 0.082),
            (bar_x + 0.13, bar_z + 0.045, bar_z - 0.085, 0.066)],
            caren_m, bevel=0.014)
        if farol_redondo:
            sphere("FarolMoto", (bar_x + 0.145, 0, bar_z + 0.005),
                   (0.040, 0.068, 0.068), head_m)
            torus("AroFarol", (bar_x + 0.165, 0, bar_z + 0.005), 0.066,
                  0.012, PRATA, (0, math.radians(90), 0))
        else:
            soft_box("FarolMoto", (bar_x + 0.150, 0, bar_z - 0.005),
                     (0.034, 0.072, 0.062), head_m,
                     rot=(0, math.radians(-14), 0))
    elif style == "esportiva":
        # tinted bubble screen + twin angled lenses in the fairing
        facet_profile("Bolha", [(fx + 0.02, fz + 0.08),
                       (fx - 0.18, fz + 0.36), (fx - 0.34, fz + 0.33),
                       (fx - 0.22, fz + 0.06)], 0.092,
                      _matte(mat("BolhaEscura", (0.012, 0.02, 0.035),
                                 0.18, 0.2, "plastic", 1.0), 0.18, 0.6),
                      bevel=0.014, taper=0.85)
        for sgn in (1, -1):  # angled slit lenses, faceted from front
            front_panel("FarolMoto", [
                (0.012 * sgn, fz - 0.010), (0.096 * sgn, fz + 0.018),
                (0.104 * sgn, fz - 0.062), (0.030 * sgn, fz - 0.105)],
                fx + 0.095, 0.030, head_m, bevel=0.006)
    else:
        # faceted mask lofted to a forward point, black visor on top,
        # silver insert + V lens (street) / tall screen (trail)
        loft_x("CarenagemFarol", [
            (fx - 0.115, fz + 0.095, fz - 0.135, 0.066),
            (fx - 0.02, fz + 0.122, fz - 0.152, 0.086),
            (fx + 0.055, fz + 0.075, fz - 0.128, 0.074),
            (fx + 0.105, fz - 0.012, fz - 0.088, 0.038)], caren_m,
            bevel=0.007, angle=28, ring=_LOFT_RING_FACET)
        loft_x("ViseiraFarol", [
            (fx - 0.10, fz + 0.155, fz + 0.050, 0.058),
            (fx - 0.01, fz + 0.172, fz + 0.055, 0.074),
            (fx + 0.06, fz + 0.118, fz + 0.032, 0.054)], PRETO,
            bevel=0.007, angle=28, ring=_LOFT_RING_FACET)
        if not farol_redondo:
            # faceted front face: wide brow, cheeks tapering to a
            # center point below the lens (reads angular from front)
            front_panel("FrenteMascara", [
                (-0.082, fz + 0.062), (0.082, fz + 0.062),
                (0.088, fz - 0.030), (0.046, fz - 0.128),
                (0.0, fz - 0.152), (-0.046, fz - 0.128),
                (-0.088, fz - 0.030)], fx + 0.082, 0.028, caren_m,
                bevel=0.006)
        if style == "trail":
            facet_profile("BolhaTrail", [(fx - 0.06, fz + 0.12),
                           (fx - 0.17, fz + 0.36), (fx - 0.27, fz + 0.34),
                           (fx - 0.18, fz + 0.10)], 0.092,
                          _matte(mat("BolhaTrailMat", (0.03, 0.05, 0.08),
                                     0.2, 0.2, "plastic", 1.0), 0.2, 0.6),
                          bevel=0.014, taper=0.85)
        if farol_redondo:
            sphere("FarolMoto", (fx + 0.075, 0, fz - 0.040),
                   (0.048, 0.072, 0.076), head_m)
            torus("AroFarol", (fx + 0.105, 0, fz - 0.040), 0.074, 0.013,
                  PRATA, (0, math.radians(90), 0))
        else:
            front_panel("MolduraFarol", [
                (-0.066, fz + 0.040), (0.066, fz + 0.040),
                (0.072, fz - 0.052), (0.0, fz - 0.112),
                (-0.072, fz - 0.052)], fx + 0.098, 0.020, stripe_m,
                bevel=0.005)
            for sgn in (1, -1):  # V-shaped lens halves, center notch
                front_panel("FarolMoto", [
                    (0.004 * sgn, fz + 0.026), (0.056 * sgn, fz + 0.030),
                    (0.060 * sgn, fz - 0.044), (0.008 * sgn, fz - 0.092)],
                    fx + 0.110, 0.018, head_m, bevel=0.004)
    for sgn in (1, -1):
        tube("HasteSeta", (fx - 0.05, 0.085 * sgn, fz - 0.085),
             (fx - 0.03, 0.165 * sgn, fz - 0.085), 0.010, PRETO)
        sphere("SetaMoto", (fx - 0.025, 0.180 * sgn, fz - 0.085),
               (0.036, 0.030, 0.030), AMBAR)
        tube("HasteSetaTras", (wx_r - 0.10, 0.07 * sgn, sz - 0.055),
             (wx_r - 0.145, 0.155 * sgn, sz - 0.055), 0.009, PRETO)
        sphere("SetaTras", (wx_r - 0.150, 0.168 * sgn, sz - 0.055),
               (0.032, 0.027, 0.027), AMBAR)

    # ---- exhaust: high or low, following the photo ----
    esc = MED.get("escapamento", {})
    esc_z = clamp(Z(esc.get("cy", 0.80)), 0.19, 0.30)
    if esc_alto:
        poly_tube("ColetorEscape",
                  [(0.27, -0.06, eng_z + 0.26), (0.31, -0.12, eng_z + 0.05),
                   (0.16, -0.16, eng_z - 0.06), (-0.10, -0.175, eng_z + 0.02),
                   (-0.30, -0.180, sz - 0.22)], 0.027, GRAFITE)
        muf = (-0.28, -0.198, sz - 0.205)
        ang = 9
        lathe("Ponteira", muf, [
            (0.001, 0.0), (0.046, 0.03), (0.064, 0.14), (0.070, 0.30),
            (0.063, 0.44), (0.052, 0.52), (0.001, 0.545)], PRETO,
            rot=(0, math.radians(-(90 - ang)), 0))
        tip = (muf[0] - 0.53 * math.cos(math.radians(ang)), -0.198,
               muf[2] + 0.53 * math.sin(math.radians(ang)))
        cyl("PonteiraPrata", (tip[0] + 0.02, -0.198, tip[2]), 0.052, 0.05,
            exhaust_m, (0, math.radians(90 - ang), 0))
        cyl("PonteiraBoca", (tip[0] - 0.008, -0.198, tip[2] + 0.004),
            0.034, 0.02, BORRACHA, (0, math.radians(90 - ang), 0))
        sh = facet_profile("ProtetorEscapeAlto", [
            (-0.34, sz - 0.135), (-0.62, sz - 0.095),
            (-0.72, sz - 0.125), (-0.64, sz - 0.175),
            (-0.38, sz - 0.195)], 0.008, exhaust_m, bevel=0.005,
            taper=0.95)
        sh.location.y = -0.262
    else:
        poly_tube("ColetorEscape",
                  [(0.275, -0.055, eng_z + 0.26), (0.315, -0.115, eng_z + 0.06),
                   (0.24, -0.155, esc_z + 0.03), (0.06, -0.180, esc_z)],
                  0.027, GRAFITE)
        ang = 5 if style != "esportiva" else 13
        muf = (0.045, -0.185, esc_z)
        lathe("Ponteira", muf, [
            (0.001, 0.0), (0.040, 0.03), (0.056, 0.14), (0.061, 0.30),
            (0.056, 0.46), (0.046, 0.55), (0.042, 0.575), (0.001, 0.58)],
            PRETO, rot=(0, math.radians(-(90 - ang)), 0))
        tip = (muf[0] - 0.565 * math.cos(math.radians(ang)), -0.185,
               muf[2] + 0.565 * math.sin(math.radians(ang)))
        cyl("PonteiraPrata", (tip[0] + 0.018, -0.185, tip[2]), 0.046,
            0.045, exhaust_m, (0, math.radians(90 - ang), 0))
        cyl("PonteiraBoca", (tip[0] - 0.006, -0.185, tip[2] + 0.002),
            0.030, 0.020, BORRACHA, (0, math.radians(90 - ang), 0))
        sh = facet_profile("ProtetorEscape", [
            (-0.06, esc_z + 0.045), (-0.34, esc_z + 0.075),
            (-0.44, esc_z + 0.045), (-0.40, esc_z + 0.005),
            (-0.12, esc_z - 0.005)], 0.008, exhaust_m, bevel=0.005,
            taper=0.95)
        sh.location.y = -0.242

    # ---- swingarm, chain, pegs, stand ----
    for sy in (0.088, -0.088):
        tube("Balanca", (wx_r, sy, wr_r), (-0.07, sy, eng_z + 0.02), 0.027,
             GRAFITE, r2=0.032)
    if style != "scooter":
        cyl("Coroa", (wx_r, 0.100, wr_r), wr_r * 0.38, 0.013, GRAFITE,
            (math.radians(90), 0, 0))
        for i in range(16):
            a = i * math.radians(22.5)
            raw_box("DenteCoroa",
                    (wx_r + math.cos(a) * wr_r * 0.405, 0.100,
                     wr_r + math.sin(a) * wr_r * 0.405),
                    (0.014, 0.007, 0.018), GRAFITE, rot=(0, -a, 0))
        cyl("Pinhao", (-0.075, 0.100, eng_z + 0.03), 0.050, 0.015, GRAFITE,
            (math.radians(90), 0, 0))
        for (z0, z1) in ((wr_r + wr_r * 0.38, eng_z + 0.08),
                         (wr_r - wr_r * 0.38, eng_z - 0.015)):
            nlinks = 18
            for i in range(nlinks):
                t = i / (nlinks - 1)
                x = wx_r + (-0.075 - wx_r) * t
                z = z0 + (z1 - z0) * t - (0.010 if z0 < wr_r else 0) * \
                    math.sin(t * math.pi)
                raw_box("EloCorrente", (x, 0.100, z), (0.019, 0.010, 0.012),
                        PRETO if i % 2 else GRAFITE,
                        rot=(0, -math.atan2(z1 - z0, -0.075 - wx_r), 0))
        cg = facet_profile("CapaCorrente", [
            (wx_r + 0.06, wr_r + wr_r * 0.42), (-0.16, eng_z + 0.12),
            (-0.13, eng_z + 0.08), (wx_r + 0.10, wr_r + wr_r * 0.33)],
            0.008, PRETO, bevel=0.004, taper=0.95)
        cg.location.y = 0.122
        for sgn in (1, -1):
            tube("SuportePedaleira", (-0.04, 0.10 * sgn, eng_z),
                 (-0.04, 0.195 * sgn, eng_z - 0.02), 0.016, GRAFITE)
            cyl("Pedaleira", (-0.04, 0.215 * sgn, eng_z - 0.023), 0.023,
                0.105, grip_m, (math.radians(90), 0, 0))
            tube("SuportePedaleiraTras", (-0.34, 0.10 * sgn, eng_z + 0.05),
                 (-0.47, 0.175 * sgn, eng_z + 0.13), 0.014, GRAFITE)
            cyl("PedaleiraTras", (-0.475, 0.195 * sgn, eng_z + 0.133),
                0.019, 0.090, grip_m, (math.radians(90), 0, 0))
        poly_tube("PedalCambio", [(-0.08, 0.145, eng_z - 0.015),
                                  (0.06, 0.205, eng_z - 0.04),
                                  (0.145, 0.215, eng_z - 0.02)], 0.010, PRATA)
        poly_tube("PedalFreio", [(-0.08, -0.145, eng_z - 0.015),
                                 (0.08, -0.210, eng_z - 0.04),
                                 (0.155, -0.220, eng_z - 0.02)], 0.010, PRATA)
    tube("Descanso", (-0.13, -0.13, eng_z - 0.04), (-0.30, -0.255, 0.025),
         0.015, GRAFITE, r2=0.012)
    box("PeDescanso", (-0.305, -0.260, 0.018), (0.045, 0.035, 0.010),
        GRAFITE, 0.005)

    # ---- rodada 17 fine detail: graphic per piece + hardware ----
    if grafismo:
        # graphic colour carried to rim, front fender and tail panel
        # (was tank/shroud only, so the colour story stopped mid-bike)
        for sx, wr in ((wx_f, wr_f), (wx_r, wr_r)):
            for sy in (0.030, -0.030):
                torus("GrafismoAro", (sx, sy, wr), wr * 0.80, 0.006,
                      stripe_m, (math.radians(90), 0, 0),
                      major_seg=32, minor_seg=6)
        _rf = wr_f + (0.118 if style in ("trail", "cross") else 0.032)
        arc_panel("GrafismoParalama", (wx_f, 0, wr_f), _rf, 0.034, 0.006,
                  58, 122, stripe_m)
        _yt = {"naked": 0.118, "esportiva": 0.100, "scooter": 0.150}.get(style)
        if _yt:
            for sgn in (1, -1):
                flank_ribbon("GrafismoRabeta",
                             [(-0.38, sz - 0.035, 0.016),
                              (-0.56, sz - 0.020, 0.034),
                              (wx_r + 0.04, sz - 0.045, 0.014)],
                             lambda x, z, _y=_yt: _y, stripe_m, sgn,
                             thick=0.007)
        if style == "naked":  # thin pinstripe echo under the main graphic
            for sgn in (1, -1):
                flank_ribbon("GrafismoFilete", _geo_points([(tx + 0.40, sz - 0.335, 0.010),
                              (tx + 0.26, sz - 0.240, 0.013),
                              (tx + 0.12, sz - 0.150, 0.013),
                              (tx - 0.04, sz - 0.125, 0.010)]),
                             fy, stripe_m, sgn, thick=0.007)
    # seat transverse ribs following the step (texture you can see)
    for _rx, _rz in ((-0.20, 0.064), (-0.30, 0.072), (-0.44, 0.138),
                     (-0.56, 0.144), (wx_r + 0.10, 0.124)):
        poly_tube("NervoBanco", [(_rx, -0.092, sz + _rz),
                                 (_rx, 0.0, sz + _rz + 0.008),
                                 (_rx, 0.092, sz + _rz)], 0.0045, GRAFITE)
    # rear brake disc + front brake hose to the caliper
    if style != "scooter":
        brake_disc(wx_r, -0.055, wr_r, wr_r * 0.34, GRAFITE, disc_mat=DISCO)
    poly_tube("MangueiraFreio",
              [(bar_x - 0.02, -0.16, bar_z), (bar_x + 0.10, -0.10, bar_z - 0.30),
               (wx_f - 0.06, -0.075, wr_f + 0.42),
               (wx_f - 0.10, -0.060, wr_f + 0.16)], 0.006, PRETO)
    # engine case ring + oil filler cap + side-cover bolts
    if style != "scooter":
        for sy in (0.176, -0.176):
            torus("AnelTampaMotor", (-0.01, sy, eng_z), 0.096, 0.008,
                  GRAFITE, (math.radians(90), 0, 0),
                  major_seg=24, minor_seg=6)
            for _bx, _bz in ((-0.26, sz - 0.15), (-0.34, sz - 0.24),
                             (tx - 0.24, sz - 0.25)):
                raw_box("ParafusoTampaLateral", (_bx, sy * 0.73, _bz),
                        (0.013, 0.008, 0.013), PRATA,
                        rot=(0, 0, math.radians(45)))
        cyl("TampaOleo", (0.07, -0.165, eng_z + 0.10), 0.024, 0.025,
            PRETO, (math.radians(90), 0, 0), vertices=12)
        # swingarm pivot + axle nuts + chain adjuster marks
        for sy in (0.115, -0.115):
            cyl("PivoBalanca", (-0.07, sy, eng_z + 0.02), 0.030, 0.025,
                PRATA, (math.radians(90), 0, 0), vertices=12)
            cyl("PorcaEixoTras", (wx_r, sy * 0.85, wr_r), 0.028, 0.030,
                PRATA, (math.radians(90), 0, 0), vertices=6)
            cyl("PorcaEixoFrente", (wx_f, sy * 0.85, wr_f), 0.026, 0.030,
                PRATA, (math.radians(90), 0, 0), vertices=6)
    # grip ribs + instrument tell-tales + tank pad + DRL strip
    if style != "esportiva":
        for sgn in (1, -1):
            for i in range(3):
                torus("NervoManopla",
                      (bar_x - 0.075, sgn * (grip_y - 0.085 + i * 0.038),
                       bar_z + 0.018), 0.027, 0.004, PRETO,
                      (math.radians(90), 0, 0), major_seg=16, minor_seg=6)
    for i, _tm in enumerate((VERMELHO, AMBAR, BRANCO)):
        raw_box("LuzPainel", (bar_x + 0.048, -0.030 + i * 0.030,
                              bar_z + 0.045), (0.008, 0.010, 0.008), _tm)
    if style in ("naked", "esportiva", "trail"):
        box("ProtetorTanque", (tx - 0.17, 0, sz + 0.148),
            (0.085, 0.042, 0.010), PRETO, 0.006,
            rot=(0, math.radians(-14), 0))
    if style in ("naked", "trail") and not farol_redondo:
        box("LedFarolMoto", (fx + 0.118, 0, fz + 0.048),
            (0.010, 0.052, 0.011), BRANCO)
    # exhaust heat-shield holes
    for i in range(4):
        if esc_alto:
            raw_box("FuroProtetorEscape", (-0.42 - i * 0.07, -0.272,
                                           sz - 0.145),
                    (0.016, 0.006, 0.016), PRETO)
        else:
            raw_box("FuroProtetorEscape", (-0.14 - i * 0.08, -0.252,
                                           esc_z + 0.040),
                    (0.016, 0.006, 0.016), PRETO)

    # ---- rodada 121: hardware fino que faltava (cabos, chave,
    # pedal de partida, mola do descanso, refletor, cabo de vela)
    if style != "scooter":
        poly_tube("CaboEmbreagem",
                  [(bar_x - 0.06, grip_y - 0.06, bar_z + 0.01),
                   (bar_x + 0.06, 0.10, bar_z - 0.22),
                   (0.10, 0.13, eng_z + 0.28),
                   (0.02, 0.16, eng_z + 0.10)], 0.005, PRETO)
        poly_tube("CaboAcelerador",
                  [(bar_x - 0.06, -(grip_y - 0.06), bar_z + 0.01),
                   (bar_x + 0.04, -0.09, bar_z - 0.24),
                   (0.06, -0.11, eng_z + 0.30),
                   (-0.02, -0.13, eng_z + 0.16)], 0.005, PRETO)
        poly_tube("CaboVela",
                  [(0.16, -0.05, eng_z + 0.34),
                   (0.10, -0.13, eng_z + 0.30),
                   (0.05, -0.155, eng_z + 0.24)], 0.006, PRETO)
        cyl("CachimboVela", (0.045, -0.16, eng_z + 0.225), 0.013,
            0.045, PRETO, (math.radians(55), 0, 0), vertices=10)
        # chave na ignicao com chaveiro (perto do painel)
        cyl("ChaveIgnicao", (bar_x + 0.015, 0.045, bar_z - 0.015),
            0.011, 0.030, PRATA, (math.radians(90), 0, 0), vertices=10)
        box("ChaveiroMoto", (bar_x + 0.015, 0.075, bar_z - 0.055),
            (0.006, 0.016, 0.030), VERMELHO, 0.003,
            rot=(math.radians(12), 0, 0))
        # pedal de partida dobrado (lado do escape)
        poly_tube("PedalPartida",
                  [(-0.10, -0.175, eng_z + 0.03),
                   (-0.24, -0.225, eng_z + 0.06),
                   (-0.30, -0.235, eng_z + 0.13)], 0.009, PRATA)
        cyl("PontaPedalPartida", (-0.305, -0.245, eng_z + 0.145),
            0.016, 0.075, PRETO, (math.radians(90), 0, 0), vertices=10)
        # mola do descanso lateral (zigue-zague curto)
        poly_tube("MolaDescanso",
                  [(-0.16, -0.165, eng_z - 0.10),
                   (-0.185, -0.185, eng_z - 0.16),
                   (-0.165, -0.200, eng_z - 0.22),
                   (-0.195, -0.215, eng_z - 0.28)], 0.004, PRATA)
        for sgn in (1, -1):
            box("RefletorLateralMoto", (wx_f - 0.03, sgn * 0.078,
                                        wr_f + 0.20),
                (0.030, 0.006, 0.016), AMBAR, 0.003)

    # ---- rodada 32: peca-assinatura de cada subtipo ----
    # (o que separa uma trail/cross/scooter/esportiva de relance;
    # antes os subtipos diferiam so por proporcao/carenagem)
    if style == "trail":
        for sgn in (1, -1):
            box("ProtetorMao", (bar_x - 0.02, sgn * (grip_y + 0.015),
                                bar_z + 0.035), (0.085, 0.012, 0.055),
                caren_m, 0.010, rot=(0, math.radians(-8), 0))
            tube("SuporteProtetorMao",
                 (bar_x - 0.10, sgn * (grip_y - 0.10), bar_z + 0.02),
                 (bar_x - 0.05, sgn * (grip_y + 0.01), bar_z + 0.035),
                 0.009, GRAFITE)
            cyl("FarolAuxiliarTrail", (fx + 0.055, sgn * 0.145,
                                       fz - 0.10), 0.032, 0.045, GRAFITE,
                (0, math.radians(90), 0))
            cyl("LenteAuxiliarTrail", (fx + 0.080, sgn * 0.145,
                                       fz - 0.10), 0.026, 0.010, BRANCO,
                (0, math.radians(90), 0))
        box("BolhaAltaTrail", (fx - 0.015, 0, fz + 0.165),
            (0.014, 0.105, 0.125), VIDRO, 0.008,
            rot=(0, math.radians(18), 0))
        box("ProtetorCarterTrail", (0.03, 0, eng_z - 0.185),
            (0.210, 0.120, 0.022), PRATA, 0.008,
            rot=(0, math.radians(6), 0))
        for _bx in (-0.62, -0.74, -0.86):
            tube("BagageiroTrail", (_bx, -0.115, sz + 0.175),
                 (_bx, 0.115, sz + 0.175), 0.011, GRAFITE)
        for sgn in (1, -1):
            tube("BagageiroTrailLateral", (-0.58, sgn * 0.115, sz + 0.175),
                 (-0.90, sgn * 0.115, sz + 0.175), 0.011, GRAFITE)
    elif style == "cross":
        box("PlacaNumeroFrontal", (fx + 0.045, 0, fz + 0.075),
            (0.016, 0.115, 0.135), BRANCO, 0.010,
            rot=(0, math.radians(16), 0))
        box("NumeroFrontal", (fx + 0.056, 0, fz + 0.075),
            (0.006, 0.045, 0.085), PRETO, 0.004,
            rot=(0, math.radians(16), 0))
        for sgn in (1, -1):
            box("PlacaNumeroLateral", (-0.52, sgn * 0.148, sz - 0.045),
                (0.150, 0.010, 0.105), BRANCO, 0.008,
                rot=(0, math.radians(-6), 0))
            # sanfona da bengala: aneis empilhados no garfo
            for i in range(4):
                cyl("SanfonaBengalaCross",
                    (wx_f - 0.085 - i * 0.022, sgn * 0.062,
                     wr_f + 0.30 + i * 0.055), 0.040, 0.030, PRETO,
                    (0, math.radians(22), 0), vertices=14)
        box("ProtetorCarterCross", (0.02, 0, eng_z - 0.180),
            (0.190, 0.110, 0.020), GRAFITE, 0.008,
            rot=(0, math.radians(6), 0))
    elif style == "scooter":
        box("SuporteBauScooter", (wx_r + 0.02, 0, sz + 0.135),
            (0.150, 0.110, 0.018), GRAFITE, 0.006)
        box("BauTraseiroScooter", (wx_r + 0.02, 0, sz + 0.245),
            (0.175, 0.160, 0.105), caren_m, 0.035)
        box("TampaBauScooter", (wx_r + 0.02, 0, sz + 0.330),
            (0.182, 0.166, 0.026), PRETO, 0.012)
        box("RefletorBauScooter", (wx_r - 0.175, 0, sz + 0.235),
            (0.012, 0.070, 0.030), VERMELHO)
        box("TapeteAssoalhoScooter", (0.16, 0, eng_z - 0.055),
            (0.230, 0.145, 0.016), PRETO, 0.006)
        for i in range(4):
            box("NervoAssoalhoScooter", (0.02 + i * 0.09, 0,
                                         eng_z - 0.044),
                (0.014, 0.130, 0.006), GRAFITE, 0.003)
        tube("GanchoSacolaScooter", (0.34, 0, sz - 0.02),
             (0.40, 0, sz - 0.10), 0.011, GRAFITE)
        box("ProtetorEscapeScooter", (-0.38, -0.165, esc_z + 0.01),
            (0.200, 0.018, 0.075), PRATA, 0.010,
            rot=(0, math.radians(4), 0))
    elif style == "esportiva":
        for sgn in (1, -1):
            box("WingletEsportiva", (fx + 0.045, sgn * 0.175, fz - 0.16),
                (0.130, 0.085, 0.012), PRETO, 0.006,
                rot=(math.radians(sgn * -18), math.radians(-10), 0))
            tube("ProtetorManeteEsportiva",
                 (bar_x - 0.06, sgn * (grip_y - 0.06), bar_z + 0.01),
                 (bar_x + 0.03, sgn * (grip_y + 0.02), bar_z + 0.03),
                 0.008, GRAFITE)
            box("AletaRabetaEsportiva", (-0.66, sgn * 0.105, sz + 0.055),
                (0.130, 0.010, 0.045), caren_m, 0.006,
                rot=(0, math.radians(14), 0))
        box("BolhaEsportiva", (fx - 0.03, 0, fz + 0.115),
            (0.014, 0.095, 0.095), VIDRO, 0.008,
            rot=(0, math.radians(30), 0))

    # surface pattern on a moto is the graphic ribbon's job; the
    # generic flank pattern reads as a slab in 3/4 (rodada 8)
    if style in ("naked", "trail") and PADRAO == "listras_h" \
            and DET.get("padrao_intensidade", 0) >= 0.6 \
            and MED.get("aspect", 0) > 1.3:
        padrao_flancos(tx - 0.30, tx + 0.28, 0.155, sz - 0.30, sz + 0.08)



def build_moto_custom():
    """Café-racer custom in the site illustration's proportions: small
    wheels with very wide tires, big high teardrop tank with a curved
    yellow stripe, low short seat, big low chrome V-twin, wide bar.
    Colors follow the photo (sampled tank/accent/seat, kept vivid);
    the approved blue+yellow scheme is just what that photo sampled."""
    def _viv(c, fallback):
        if not c:
            return fallback
        c = [float(v) for v in c[:3]]
        mx, mn = max(c), min(c)
        if mx - mn > 0.14 and mx > 0.09:
            target = min(0.98, mx * 1.55 + 0.06)
            f = target / mx
            c = [min(1.0, v * f * (1.0 if v == mx else 0.92)) for v in c]
        return tuple(c)
    _tank_c = _viv(PEC.get("tanque") or col("principal", None),
                   (0.0, 0.26, 1.0))
    _acc_c = _viv(PEC.get("faixa"), (1.0, 0.74, 0.0))
    if sum(abs(a - b) for a, b in zip(_acc_c, _tank_c)) < 0.35:
        _acc_c = (1.0, 0.74, 0.0)  # no accent sampled: classic stripe
    AZUL = mat("CustomPrincipal", _tank_c, 0.10, 0.15, "paint", 2.0)
    AMARELO = mat("CustomDestaque", _acc_c, 0.16, 0.0, "paint", 2.0)
    _bsdf = AMARELO.node_tree.nodes["Principled BSDF"]
    if "Emission Color" in _bsdf.inputs:  # keep accent vivid under AgX
        _bsdf.inputs["Emission Color"].default_value = (*_acc_c, 1)
        _bsdf.inputs["Emission Strength"].default_value = 0.22
    CROMO2 = mat("CustomCromo", (0.82, 0.85, 0.90), 0.14, 0.55, "chrome", 2.0)
    MOTOR = mat("CustomMotor", (0.52, 0.55, 0.60), 0.30, 0.45, "metal", 2.0)
    MOTOR_ESC = mat("CustomMotorEscuro", (0.10, 0.10, 0.12), 0.45, 0.4,
                    "metal", 2.0)
    _seat_c = PEC.get("banco")
    BANCO = mat("CustomBanco",
                _viv(_seat_c, (0.0, 0.22, 0.90))
                if _seat_c and max(_seat_c) - min(_seat_c) > 0.10
                else tuple(v * 0.85 for v in _tank_c),
                0.32, 0.0, "leather", 2.0)
    LENTE = mat("CustomLente", (0.85, 0.90, 0.95), 0.06, 0.2, "glass", 1.0)

    # proportions follow THIS photo too (rodada 8), blended with the
    # approved café defaults so a noisy measure cannot break the
    # silhouette: seat height, bar height/width, tank size/position,
    # wheel sizes and wheelbase all move with the measured photo
    _L = 2.25
    _asp = MED.get("aspect", 1.5) or 1.5
    _H = clamp(_L / _asp, 1.15, 1.55) if MED else 1.42
    def _sane(v, lo, hi, default):
        return v if v is not None and lo <= v <= hi else default
    _seat_y = _sane(MED.get("banco_y"), 0.18, 0.55, 0.34)
    seat_top = clamp(0.5 * (1 - _seat_y) * _H + 0.5 * 0.94, 0.80, 0.99)
    dz_seat = seat_top - 0.94
    _bar_y = _sane(MED.get("guidao_y"), 0.08, 0.40, 0.20)
    bar_z = clamp(0.55 * (1 - _bar_y) * _H + 0.45 * 1.13, 1.02, 1.20)
    _tank = MED.get("tanque", {}) or {}
    tank_sx = clamp((_tank.get("w") or 0.333) / 0.333, 0.84, 1.10)
    tank_sz = clamp((_tank.get("h") or 0.367) / 0.367, 0.86, 1.08)
    tank_dx = clamp(((_tank.get("cx") or 0.54) - 0.5) * _L - 0.12,
                    -0.08, 0.08) * 0.6
    def _wheel(key):
        d = (MED.get(key, {}) or {}).get("diam_w")
        return clamp(0.5 * clamp((d or 0.307) * _L / 2, 0.28, 0.40)
                     + 0.5 * 0.345, 0.30, 0.38)
    wr_f, wr_r = _wheel("roda_dir"), _wheel("roda_esq")
    if _asp < 1.10:
        wr_f = wr_r = (wr_f + wr_r) / 2
    def _wx(key, default):
        cx = (MED.get(key, {}) or {}).get("cx")
        if cx is None or not 0.05 <= cx <= 0.95:
            return default
        return clamp(0.5 * (cx - 0.5) * _L + 0.5 * default,
                     -0.90, -0.72) if default < 0 else \
            clamp(0.5 * (cx - 0.5) * _L + 0.5 * default, 0.72, 0.90)
    wx_f, wx_r = _wx("roda_dir", 0.84), _wx("roda_esq", -0.84)
    grip_y = clamp((MED.get("largura_frontal_frac") or 0.34) * _L / 2,
                   0.29, 0.38)
    bar_x = clamp(wx_f - 0.34, 0.42, 0.56)
    # ---- wheels: small, very wide tires, yellow rim + yellow spokes
    for sx, wr in ((wx_f, wr_f), (wx_r, wr_r)):
        minor = clamp(wr * 0.26, 0.072, 0.096)
        torus("PneuCustom", (sx, 0, wr), wr - minor, minor, ESCURA,
              (math.radians(90), 0, 0))
        torus("AroCustom", (sx, 0, wr), wr * 0.51, 0.030, AMARELO,
              (math.radians(90), 0, 0))
        cyl("CuboCustom", (sx, 0, wr), 0.055, 0.13, CROMO2,
            (math.radians(90), 0, 0))
        for i in range(14):
            a = i * math.radians(360 / 14) + 0.2
            cyl("RaioCustom",
                (sx + math.cos(a) * wr * 0.275, 0,
                 wr + math.sin(a) * wr * 0.275),
                0.012, wr * 0.55, AMARELO, (0, math.radians(90) - a, 0))
        brake_disc(sx, -0.085, wr, wr * 0.246, AZUL)
    # short hugger fenders, not full rings
    arc_panel("ParalamaCustomF", (wx_f, 0, wr_f), wr_f + 0.02, 0.19,
              0.022, 28, 152, AZUL)
    arc_panel("ParalamaCustomT", (wx_r, 0, wr_r), wr_r + 0.02, 0.19,
              0.022, 42, 158, AZUL)

    # ---- frame (blue tubes)
    tube("QuadroCustom", (bar_x + 0.06, 0, bar_z - 0.15),
         (-0.30, 0, 0.84 + dz_seat), 0.040, AZUL)
    tube("QuadroCustomBaixo", (bar_x + 0.04, 0, bar_z - 0.19),
         (0.30, 0, 0.30), 0.038, AZUL)
    tube("QuadroCustomBerco", (0.30, 0, 0.28), (-0.28, 0, 0.28), 0.034, AZUL)
    for sy in (0.09, -0.09):
        tube("BalancaCustom", (wx_r, sy, wr_r), (-0.10, sy, 0.36), 0.034, AZUL)
        tube("QuadroCustomTras", (-0.28, sy, 0.82 + dz_seat),
             (-0.10, sy, 0.36),
             0.026, AZUL)

    # ---- big low chrome V-twin engine
    soft_box("MotorCustom", (0.02, 0, 0.40), (0.34, 0.20, 0.23), MOTOR)
    for dz in (-0.16, -0.11, -0.06, -0.01, 0.04, 0.09, 0.14):
        soft_box("AletaMotorCustom", (0.02, 0, 0.40 + dz),
                 (0.345, 0.205, 0.014), MOTOR)
    for bx, lean in ((0.20, -24), (-0.04, 14)):  # two finned barrels
        top = (bx + math.sin(math.radians(-lean)) * 0.30, 0,
               0.52 + math.cos(math.radians(lean)) * 0.30)
        tube("CilindroCustom", (bx, 0, 0.50), top, 0.088, MOTOR)
        for i in range(5):
            t = i / 4
            cyl("AletaCilindroCustom",
                (bx + (top[0] - bx) * t, 0, 0.54 + (top[2] - 0.54) * t),
                0.102, 0.015, MOTOR, (0, math.radians(lean), 0))
        soft_box("CabecoteCustom", (top[0], 0, top[2] + 0.02),
                 (0.115, 0.105, 0.05), CROMO2, rot=(0, math.radians(lean), 0))
    for sy in (0.205, -0.205):  # round chrome side covers + bolts
        cyl("TampaMotorCustom", (0.04, sy, 0.38), 0.135, 0.035, CROMO2,
            (math.radians(90), 0, 0))
        cyl("TampaMotorCentro", (0.04, sy * 1.06, 0.38), 0.055, 0.03,
            MOTOR, (math.radians(90), 0, 0))
        for i in range(6):
            a = i * math.radians(60)
            cyl("ParafusoCustom",
                (0.04 + math.cos(a) * 0.10, sy * 1.07,
                 0.38 + math.sin(a) * 0.10),
                0.013, 0.018, AMARELO, (math.radians(90), 0, 0))

    # ---- big high teardrop tank + curved yellow stripe on both flanks
    def _tank_pts(pts):
        return [(0.12 + (x - 0.12) * tank_sx + tank_dx,
                 0.97 + (z - 0.97) * tank_sz) for x, z in pts]
    profile("TanqueCustom", _tank_pts([
        (0.60, 0.88), (0.52, 1.06), (0.24, 1.17), (-0.14, 1.13),
        (-0.36, 0.97), (-0.24, 0.80), (0.22, 0.77), (0.52, 0.80),
    ]), 0.205, AZUL, bevel=0.06, taper=0.66)
    for sy in (0.192, -0.192):
        s = profile("FaixaTanqueCustom", _tank_pts([
            (0.55, 0.97), (0.46, 1.09), (0.16, 1.16), (-0.18, 1.09),
            (-0.28, 1.02), (-0.10, 1.03), (0.18, 1.09), (0.46, 0.95),
        ]), 0.014, AMARELO, bevel=0.008, taper=0.9)
        s.location.y = sy
    cyl("TampaTanqueCustom",
        (0.30 + tank_dx, 0, 0.97 + (1.155 - 0.97) * tank_sz),
        0.042, 0.028, CROMO2)

    # ---- low short seat with yellow stripe, short tail
    profile("BancoCustom", [
        (-0.26, 0.92 + dz_seat), (-0.52, 0.94 + dz_seat),
        (-0.74, 0.89 + dz_seat), (-0.78, 0.81 + dz_seat),
        (-0.52, 0.76 + dz_seat), (-0.28, 0.78 + dz_seat),
    ], 0.165, BANCO, bevel=0.045, taper=0.74)
    for sy in (0.158, -0.158):
        poly_tube("FaixaBancoCustom",
                  [(-0.74, sy * 0.92, 0.845 + dz_seat),
                   (-0.52, sy, 0.835 + dz_seat),
                   (-0.30, sy, 0.845 + dz_seat)], 0.016, AMARELO)
    profile("RabetaCustom", [
        (-0.55, 0.80 + dz_seat * 0.8), (-0.82, 0.80 + dz_seat * 0.8),
        (-0.90, 0.72 + dz_seat * 0.8), (-0.70, 0.64 + dz_seat * 0.8),
        (-0.52, 0.68 + dz_seat * 0.8),
    ], 0.13, AZUL, bevel=0.03, taper=0.74)
    box("LanternaCustom", (-0.885, 0, 0.74 + dz_seat * 0.8),
        (0.028, 0.065, 0.04), VERMELHO, 0.012)
    # blue side covers under seat/tank
    for sy in (0.15, -0.15):
        p = profile("LateralCustom", [
            (-0.06, 0.77 + dz_seat * 0.6), (-0.34, 0.77 + dz_seat * 0.6),
            (-0.40, 0.68 + dz_seat * 0.6), (-0.26, 0.62 + dz_seat * 0.6),
            (-0.06, 0.65 + dz_seat * 0.6),
        ], 0.026, AZUL, bevel=0.018, taper=0.9)
        p.location.y = sy

    # ---- front fork: blue legs, yellow gaiters, chrome stanchions
    _fork_top = bar_z - 0.07
    for sy in (0.085, -0.085):
        mid = (wx_f + (bar_x - wx_f) * 0.45, sy,
               wr_f + (_fork_top - wr_f) * 0.45)
        tube("BengalaCustom", (wx_f, sy, wr_f), mid, 0.042, AZUL)
        tube("BengalaCromoCustom", mid, (bar_x, sy, _fork_top), 0.027,
             CROMO2)
        for i in range(6):  # yellow rubber gaiter bellows
            t = 0.46 + i * 0.065
            gx = wx_f + (bar_x - wx_f) * t
            gz = wr_f + (_fork_top - wr_f) * t
            torus("SanfonaCustom", (gx, sy, gz), 0.042 - i * 0.002, 0.014,
                  AMARELO,
                  (0, math.radians(90)
                   - math.atan2(_fork_top - wr_f, bar_x - wx_f), 0))
        # rear shocks with big yellow springs
        p1 = (wx_r + 0.10, sy * 1.55, wr_r + 0.04)
        p2 = (-0.46, sy * 1.55, 0.78 + dz_seat)
        tube("AmortecedorCustom", p1, p2, 0.028, CROMO2)
        helix("MolaCustom",
              (p1[0] + (p2[0] - p1[0]) * 0.10, p1[1],
               p1[2] + (p2[2] - p1[2]) * 0.10),
              (p1[0] + (p2[0] - p1[0]) * 0.90, p1[1],
               p1[2] + (p2[2] - p1[2]) * 0.90),
              0.052, 0.013, 7, AMARELO)

    # ---- wide blue handlebar, yellow grips, small blue mirrors
    poly_tube("GuidaoCustom",
              [(bar_x - 0.06, -grip_y, bar_z),
               (bar_x + 0.02, -0.16, bar_z + 0.02),
               (bar_x + 0.02, 0.16, bar_z + 0.02),
               (bar_x - 0.06, grip_y, bar_z)], 0.026, AZUL)
    box("PainelCustom", (bar_x + 0.02, 0, bar_z + 0.05),
        (0.045, 0.08, 0.035), MOTOR_ESC, 0.015)
    for sy in (0.34, -0.34):
        cyl("ManoplaCustom", (bar_x - 0.07, sy, bar_z), 0.036, 0.14,
            AMARELO, (math.radians(90), 0, 0))
        poly_tube("ManeteCustom",
                  [(bar_x + 0.02, sy * 0.82, bar_z),
                   (bar_x + 0.14, sy * 0.9, bar_z - 0.03)], 0.010, CROMO2)
        tube("HasteRetrovisorCustom", (bar_x, sy * 0.72, bar_z),
             (bar_x - 0.02, sy * 0.92, bar_z + 0.16), 0.011, AZUL)
        sphere("RetrovisorCustom", (bar_x - 0.02, sy * 0.95, bar_z + 0.19),
               (0.028, 0.062, 0.062), AZUL)
        sphere("RetrovisorVidroCustom", (bar_x - 0.045, sy * 0.95, bar_z + 0.19),
               (0.012, 0.05, 0.05), LENTE)

    # ---- small round headlight, chrome bucket (no big cowl)
    _hl_x, _hl_z = wx_f - 0.18, bar_z - 0.23
    cyl("FarolBaldeCustom", (_hl_x, 0, _hl_z), 0.105, 0.13, CROMO2,
        (0, math.radians(90), 0))
    sphere("FarolLenteCustom", (_hl_x + 0.065, 0, _hl_z),
           (0.035, 0.092, 0.092), LENTE)
    torus("AroFarolCustom", (_hl_x + 0.06, 0, _hl_z), 0.098, 0.016, AZUL,
          (0, math.radians(90), 0))
    for sy in (0.19, -0.19):
        sphere("SetaCustom", (_hl_x - 0.04, sy, _hl_z - 0.08),
               (0.04, 0.034, 0.034), AMARELO)
        sphere("SetaTrasCustom", (wx_r - 0.02, sy * 0.85,
                                  0.72 + dz_seat * 0.8),
               (0.036, 0.03, 0.03), AMARELO)

    # ---- low chrome exhaust + chain drive on the camera side (-Y)
    poly_tube("ColetorCustom",
              [(0.30, -0.14, 0.52), (0.34, -0.19, 0.34), (0.16, -0.21, 0.27),
               (-0.08, -0.21, 0.27)], 0.036, CROMO2)
    lathe("PonteiraCustom", (-0.06, -0.21, 0.27), [
        (0.001, 0.0), (0.05, 0.03), (0.072, 0.14), (0.075, 0.30),
        (0.066, 0.46), (0.052, 0.56), (0.045, 0.58), (0.001, 0.585),
    ], CROMO2, rot=(0, math.radians(-92), 0))
    cyl("PonteiraBocaCustom", (-0.645, -0.21, 0.29), 0.038, 0.03,
        MOTOR_ESC, (0, math.radians(92), 0))
    cyl("CoroaCustom", (wx_r, -0.125, wr_r), 0.11, 0.016, MOTOR,
        (math.radians(90), 0, 0))
    for i in range(18):
        a = i * math.radians(20)
        raw_box("DenteCoroaCustom",
                (wx_r + math.cos(a) * 0.117, -0.125,
                 wr_r + math.sin(a) * 0.117),
                (0.018, 0.009, 0.022), MOTOR, rot=(0, -a, 0))
    cyl("PinhaoCustom", (-0.08, -0.125, 0.38), 0.06, 0.018, MOTOR,
        (math.radians(90), 0, 0))
    for z0, z1 in ((wr_r + 0.11, 0.44), (wr_r - 0.11, 0.32)):
        for i in range(22):
            t = i / 21
            raw_box("EloCorrenteCustom",
                    (wx_r + (-0.08 - wx_r) * t, -0.125,
                     z0 + (z1 - z0) * t - 0.01 * math.sin(t * math.pi)),
                    (0.022, 0.012, 0.014), MOTOR_ESC if i % 2 else MOTOR,
                    rot=(0, -math.atan2(z1 - z0, -0.08 - wx_r), 0))
    for sy in (0.23, -0.23):  # pegs with yellow rubber rings
        cyl("PedaleiraCustom", (-0.02, sy, 0.30), 0.027, 0.15, MOTOR_ESC,
            (math.radians(90), 0, 0))
        for dy in (-0.045, 0.0, 0.045):
            torus("AnelPedaleiraCustom", (-0.02, sy + dy, 0.30), 0.028,
                  0.007, AMARELO, (math.radians(90), 0, 0))



def build_aviao():
    if SUB == "caca":
        # sleek fighter: pointed nose, bubble canopy, delta wings,
        # twin canted tails, side intakes, single exhaust nozzle
        cyl("FuselagemCaca", (-0.15, 0, 0.82), 0.27, 2.5, PRINCIPAL,
            (0, math.radians(90), 0))
        cone("NarizCaca", (1.42, 0, 0.82), 0.26, 0.95, PRINCIPAL,
             (0, math.radians(90), 0))
        sphere("DorsoCaca", (-0.25, 0, 0.96), (1.05, 0.23, 0.18), SECUNDARIA)
        sphere("Canopy", (0.72, 0, 1.04), (0.52, 0.21, 0.20), VIDRO)
        sphere("CanopyMoldura", (0.30, 0, 0.98), (0.16, 0.23, 0.17), PRINCIPAL)
        cyl("TuboPitot", (1.98, 0, 0.82), 0.012, 0.30, CROMO,
            (0, math.radians(90), 0))
        for s in (1, -1):
            flat_panel("AsaDelta", [(0.55, s * 0.20), (-0.85, s * 0.22),
                                    (-1.05, s * 1.35), (-0.55, s * 1.42)],
                       0.68, 0.045, MEIO)
            flat_panel("Canard", [(0.95, s * 0.18), (0.55, s * 0.18),
                                  (0.42, s * 0.72), (0.72, s * 0.74)],
                       0.86, 0.035, MEIO)
            tail = profile("LemeCaca", [(-0.78, 0.92), (-1.30, 0.94),
                                        (-1.42, 1.52), (-1.05, 1.54)],
                           0.028, TOPO, bevel=0.012, taper=0.88)
            tail.location.y = s * 0.30
            tail.rotation_euler = (math.radians(s * 14), 0, 0)
            box("EntradaAr", (0.18, s * 0.34, 0.72), (0.42, 0.13, 0.20),
                SECUNDARIA, 0.04)
            box("EntradaArBoca", (0.58, s * 0.34, 0.72), (0.03, 0.10, 0.16),
                ESCURA)
            sphere("LuzAsaCaca", (-0.72, s * 1.40, 0.70), (0.04, 0.04, 0.04),
                   VERMELHO if s > 0 else mat("VerdeLuzCaca", (0.02, 0.5, 0.05), 0.3))
        cyl("BocalEscape", (-1.48, 0, 0.82), 0.19, 0.28, ESCURA,
            (0, math.radians(90), 0), r2=0.15)
        cyl("BocalInterno", (-1.63, 0, 0.82), 0.12, 0.03,
            mat("EscapeQuente", (0.45, 0.12, 0.02), 0.4, 0.6, "metal", 1.0),
            (0, math.radians(90), 0))
        sphere("TanqueExterno", (-0.15, 0, 0.42), (0.55, 0.14, 0.14), SECUNDARIA)
        cone("TanquePonta", (0.48, 0, 0.42), 0.13, 0.30, SECUNDARIA,
             (0, math.radians(90), 0))
        for (gx, gy) in ((0.85, 0), (-0.45, 0.38), (-0.45, -0.38)):
            cyl("TremCaca", (gx, gy, 0.30), 0.028, 0.44, CROMO)
            cyl("RodaCaca", (gx, gy, 0.10), 0.10, 0.06, ESCURA,
                (math.radians(90), 0, 0))
        # rodada 21: canopy frame, panel seams, underwing missiles,
        # formation strips, exhaust petals (inside the silhouette)
        torus("ArcoCanopy", (0.48, 0, 1.02), 0.20, 0.018, ESCURA,
              (0, math.radians(90), 0))
        for _px in (0.95, 0.05, -0.85):
            torus("VincoPainelCaca", (_px, 0, 0.82), 0.272, 0.008, ESCURA,
                  (0, math.radians(90), 0))
        for s in (1, -1):
            box("FaixaFormacao", (-0.55, s * 0.285, 0.92),
                (0.34, 0.008, 0.035), DETALHE, 0.004)
            cyl("Missil", (-0.35, s * 0.85, 0.52), 0.055, 0.85, BRANCO,
                (0, math.radians(90), 0))
            cone("MissilPonta", (0.16, s * 0.85, 0.52), 0.055, 0.22,
                 SECUNDARIA, (0, math.radians(90), 0))
            for _a in (0, 90):
                box("MissilAleta", (-0.72, s * 0.85, 0.52),
                    (0.10, 0.012, 0.11) if _a == 0 else (0.10, 0.11, 0.012),
                    SECUNDARIA, 0.004)
            box("TrilhoMissil", (-0.35, s * 0.85, 0.62),
                (0.40, 0.03, 0.05), ESCURA, 0.008)
            tube("PitotLateral", (1.05, s * 0.20, 0.78),
                 (1.32, s * 0.24, 0.78), 0.010, CROMO)
        for i in range(8):
            _a = i * math.radians(45)
            box("PetalaEscape", (-1.58, math.cos(_a) * 0.16,
                                 0.82 + math.sin(_a) * 0.16),
                (0.09, 0.035, 0.035), DETALHE, 0.006, rot=(_a, 0, 0))
        padrao_flancos(-0.9, 0.7, 0.278, 0.66, 0.98)
        return
    # fuselage along X, nose at +X, elevated on landing gear.
    # rodada 11: per-piece colors (white fuselage + blue cheatline
    # was building a blue plane) + wing span from the photo aspect
    fus_m = pmat("FuselagemCor", "fuselagem", "paint", PRINCIPAL, 0.32, 0.05)
    faixa_m = pmat("FaixaAviaoCor", "faixa", "paint", SECUNDARIA, 0.32, 0.05)
    cauda_m = pmat("CaudaCor", "cauda", "paint", TOPO, 0.32, 0.05)
    asa_m = pmat("AsaCor", "asa", "paint", MEIO, 0.35, 0.05)
    _span = clamp(MED.get("aspect", 1.95) / 1.95, 0.82, 1.18)
    cyl("Fuselagem", (0, 0, 0.85), 0.34, 2.7, fus_m, (0, math.radians(90), 0))
    sphere("Nariz", (1.38, 0, 0.85), (0.42, 0.33, 0.33), fus_m)
    cone("CaudaCone", (-1.55, 0, 0.95), 0.29, 0.75, fus_m, (0, math.radians(-78), 0))
    # belly + cheatline in the stripe color, fuselage color above
    sphere("BarrigaAviao", (0.05, 0, 0.66), (1.30, 0.325, 0.20), faixa_m)
    cyl("FaixaFuselagem", (0.05, 0, 0.79), 0.343, 2.15, faixa_m, (0, math.radians(90), 0))
    cyl("FuselagemTopo", (0.05, 0, 0.90), 0.338, 2.15, fus_m, (0, math.radians(90), 0))
    # cockpit glass wrapping the nose + windows + flush doors
    sphere("CabinePiloto", (1.42, 0, 1.00), (0.30, 0.27, 0.17), VIDRO)
    sphere("CabineMascara", (1.30, 0, 0.92), (0.34, 0.30, 0.20), fus_m)
    sphere("CabineVidro", (1.48, 0, 1.02), (0.24, 0.24, 0.13), VIDRO)
    for sy in (0.332, -0.332):
        for i in range(9):
            sphere("Janela", (0.88 - i * 0.23, sy, 0.99), (0.052, 0.02, 0.052), VIDRO)
        box("Porta", (1.08, sy * 0.99, 0.86), (0.085, 0.012, 0.19), fus_m, 0.01)
        box("PortaContorno", (1.08, sy * 1.005, 0.86), (0.095, 0.006, 0.20), DETALHE, 0.01)
        box("PortaTras", (-1.02, sy * 0.99, 0.88), (0.085, 0.012, 0.19), fus_m, 0.01)
    # swept, tapered wings (top-view polygon) with dihedral via two panels
    for s in (1, -1):
        flat_panel("Asa", [(0.42, s * 0.18), (-0.38, s * 0.18),
                           (-0.62, s * 1.78 * _span), (-0.28, s * 1.82 * _span)],
                   0.66, 0.055, asa_m)
        flat_panel("AsaPonta", [(-0.28, s * 1.78 * _span),
                                (-0.62, s * 1.78 * _span),
                                (-0.70, s * 1.92 * _span),
                                (-0.42, s * 1.94 * _span)],
                   0.72, 0.04, cauda_m)
        # small swept winglet, not a slab
        wl = profile("Winglet", [(-0.30, 0.70), (-0.62, 0.70), (-0.72, 0.98),
                                 (-0.52, 0.98)], 0.018, TOPO, bevel=0.008,
                     taper=0.9)
        wl.location.y = s * 1.86 * _span
        # engine(s) on pylons; rodada 102: 4 motores contados
        # pela IA = 2 por asa (747/A380), padrao 2 identico
        _eng_y = (0.62, 1.28) if CONT.get("motores") == 4 else (0.88,)
        for _ey in _eng_y:
            _er = 0.145 if len(_eng_y) > 1 else 0.175
            box("Pilone", (0.02, s * _ey * _span, 0.60), (0.20, 0.035, 0.14), asa_m, 0.015)
            cyl("Motor", (0.05, s * _ey * _span, 0.44), _er, 0.58, faixa_m, (0, math.radians(90), 0))
            torus("AnelMotor", (0.34, s * _ey * _span, 0.44), _er * 0.89, 0.028, CROMO, (0, math.radians(90), 0))
            cyl("EntradaMotor", (0.33, s * _ey * _span, 0.44), _er * 0.83, 0.03, ESCURA, (0, math.radians(90), 0))
            sphere("ConeMotor", (0.36, s * _ey * _span, 0.44), (0.05, 0.05, 0.05), DETALHE)
        sphere("LuzAsa", (-0.48, s * 1.90 * _span, 0.74), (0.045, 0.045, 0.045),
               VERMELHO if s > 0 else mat("VerdeLuz", (0.02, 0.5, 0.05), 0.3))
    # tail: swept fin (side profile) + logo disc + tapered stabilizers
    profile("Leme", [(-1.28, 1.05), (-1.86, 1.08), (-1.92, 1.78),
                     (-1.58, 1.80)], 0.035, cauda_m, bevel=0.015, taper=0.85)
    for sy in (0.045, -0.045):
        cyl("LogoCauda", (-1.70, sy, 1.50), 0.14, 0.015, DETALHE, (math.radians(90), 0, 0))
    for s in (1, -1):
        flat_panel("Estabilizador", [(-1.42, s * 0.08), (-1.86, s * 0.08),
                                     (-1.98, s * 0.78 * _span),
                                     (-1.72, s * 0.80 * _span)],
                   1.04, 0.04, asa_m)
    # landing gear with struts + twin wheels
    for (gx, gy) in ((1.02, 0), (-0.22, 0.40), (-0.22, -0.40)):
        cyl("TremPouso", (gx, gy, 0.30), 0.032, 0.42, CROMO)
        for dy in (0.055, -0.055):
            cyl("RodaAviao", (gx, gy + dy, 0.11), 0.11, 0.07, ESCURA, (math.radians(90), 0, 0))
            cyl("CuboAviao", (gx, gy + dy * 1.35, 0.11), 0.045, 0.02, CROMO, (math.radians(90), 0, 0))
    sphere("Antena", (0.25, 0, 1.22), (0.10, 0.028, 0.065), faixa_m)
    # rodada 21: fuselage panel rings, cargo door, flap/aileron
    # seams, fan blades, gear doors, beacons, APU exhaust
    for _px in (1.02, 0.35, -0.38, -1.05):
        torus("VincoFuselagem", (_px, 0, 0.85), 0.342, 0.007, ESCURA,
              (0, math.radians(90), 0))
    for sy in (0.335, -0.335):
        box("PortaCarga", (-0.55, sy, 0.68), (0.30, 0.008, 0.16),
            fus_m, 0.008)
        box("PortaCargaLinha", (-0.55, sy * 1.008, 0.68),
            (0.315, 0.005, 0.175), ESCURA, 0.006)
        tube("PitotAviao", (1.55, sy * 0.75, 0.78),
             (1.72, sy * 0.82, 0.78), 0.009, CROMO)
    for s in (1, -1):
        for _fy in (0.55, 1.05, 1.55):
            box("VincoFlap", (-0.48, s * _fy * _span, 0.695),
                (0.012, 0.20 * _span, 0.006), DETALHE, 0.003,
                rot=(0, 0, s * math.radians(9)))
        for i in range(6):
            _a = i * math.radians(60)
            box("PaVentoinha", (0.345, s * 0.88 * _span
                                + math.cos(_a) * 0.075,
                                0.44 + math.sin(_a) * 0.075),
                (0.012, 0.030, 0.085), DETALHE, 0.003, rot=(_a, 0, 0))
        box("PortaTremPouso", (-0.22, s * 0.40, 0.34),
            (0.16, 0.012, 0.20), asa_m, 0.006)
    sphere("BeaconTopo", (-0.10, 0, 1.21), (0.035, 0.035, 0.030), VERMELHO)
    sphere("BeaconBase", (-0.10, 0, 0.50), (0.035, 0.035, 0.030), VERMELHO)
    cyl("EscapeAPU", (-1.90, 0.10, 1.02), 0.035, 0.14, ESCURA,
        (0, math.radians(90), 0))
    sphere("Antena2", (-0.55, 0, 1.20), (0.08, 0.025, 0.055), faixa_m)


    # rodada 33: porta de passageiros com janela + luz
    # de navegacao na ponta da asa (comercial)
    for s in (1, -1):
        # winglet/luz de ponta ja existiam; aqui so as portas
        for _dx in (1.05, -1.02):
            box("PortaPassageiroAviao", (_dx, s * 0.338, 0.88),
                (0.11, 0.010, 0.24), fus_m, 0.008)
            box("JanelaPortaAviao", (_dx, s * 0.345, 0.97),
                (0.055, 0.008, 0.07), VIDRO, 0.005)

    # rodada 127: hardware fino -- carenagens do trilho do flap
    # (canoas sob a asa), luz de pouso na raiz, antena ventral,
    # sensor AOA no nariz
    for s in (1, -1):
        for _fy in (0.62, 1.12, 1.55):
            sphere("CarenagemFlapAviao",
                   (-0.58, s * _fy * _span, 0.605),
                   (0.17, 0.038, 0.040), asa_m, segments=10, rings=6)
        sphere("LuzPousoAviao", (0.34, s * 0.40, 0.63),
               (0.045, 0.055, 0.045), BRANCO, segments=10, rings=6)
        raw_box("SensorAOAAviao", (1.52, s * 0.265, 0.92),
                (0.050, 0.010, 0.016), CROMO,
                rot=(0, 0, s * math.radians(12)))
    _antv = profile("AntenaVentralAviao",
                    [(0.55, 0.52), (0.78, 0.52), (0.72, 0.40),
                     (0.60, 0.40)], 0.016, faixa_m, bevel=0.002,
                    taper=0.9)


def build_barco():
    if SUB == "lancha":
        # speedboat: sleek hull, open cockpit, windshield, outboard
        profile("CascoLancha", [(-1.35, 0.58), (0.55, 0.60), (1.42, 0.38),
                (1.05, 0.12), (0.1, 0.0), (-1.05, 0.03), (-1.38, 0.30)],
                0.44, BASEC, bevel=0.05, taper=0.70)
        box("FaixaLancha", (-0.05, 0, 0.52), (1.25, 0.45, 0.055), SECUNDARIA, 0.025)
        profile("ConvesLancha", [(-1.30, 0.60), (0.62, 0.62), (1.30, 0.44),
                (0.70, 0.58), (-1.25, 0.56)], 0.40, MEIO, bevel=0.03, taper=0.85)
        # open cockpit tub + seats + console
        box("Cockpit", (-0.42, 0, 0.63), (0.72, 0.34, 0.07), ESCURA)
        for sy in (0.17, -0.17):
            soft_box("BancoLancha", (-0.18, sy, 0.74), (0.20, 0.14, 0.10), BRANCO)
            soft_box("EncostoLancha", (-0.38, sy, 0.88), (0.07, 0.14, 0.20), BRANCO,
                     rot=(0, math.radians(-12), 0))
            soft_box("BancoTrasLancha", (-0.92, sy, 0.72), (0.24, 0.15, 0.09), BRANCO)
        box("ConsoleLancha", (0.28, -0.17, 0.80), (0.16, 0.16, 0.18), MEIO, 0.03)
        torus("VolanteLancha", (0.16, -0.17, 0.92), 0.09, 0.016, ESCURA,
              (0, math.radians(65), 0))
        # sloped tinted windshield with frame
        ws = box("ParaBrisaLancha", (0.52, 0, 0.94), (0.025, 0.38, 0.24), VIDRO,
                 0.01, rot=(0, math.radians(-32), 0))
        box("MolduraParaBrisa", (0.63, 0, 1.10), (0.03, 0.40, 0.03), ESCURA,
            0.01, rot=(0, math.radians(-32), 0))
        for sy in (0.40, -0.40):
            tube("GuardaLancha", (0.75, sy, 0.66), (1.28, sy * 0.55, 0.55),
                 0.016, CROMO)
            cyl("VigiaLancha", (-0.55, sy * 1.06, 0.36), 0.045, 0.025, VIDRO,
                (math.radians(90), 0, 0))
        # outboard motor on the transom
        soft_box("MotorPopa", (-1.48, 0, 0.72), (0.14, 0.16, 0.26), ESCURA)
        box("MotorPopaFaixa", (-1.48, 0, 0.82), (0.145, 0.165, 0.05), SECUNDARIA, 0.02)
        box("RabetaMotor", (-1.50, 0, 0.34), (0.05, 0.045, 0.30), ESCURA, 0.015)
        for i in range(3):
            a = i * math.radians(120)
            sphere("Helice", (-1.58, math.cos(a) * 0.09, 0.16 + math.sin(a) * 0.09),
                   (0.018, 0.075, 0.045), CROMO)
        sphere("LuzProa", (1.34, 0, 0.50), (0.045, 0.045, 0.045), BRANCO)
        # rodada 21: swim platform, cleats, gauges, throttle, seat
        # piping, nav lights, fuel cap, hull chine lines
        box("PlataformaPopa", (-1.52, 0, 0.40), (0.16, 0.38, 0.035),
            MEIO, 0.012)
        for sy in (0.36, -0.36):
            box("CunhoLancha", (1.02, sy * 0.82, 0.58),
                (0.09, 0.025, 0.025), CROMO, 0.008)
            box("CunhoLanchaTras", (-1.18, sy, 0.62),
                (0.09, 0.025, 0.025), CROMO, 0.008)
            tube("QuinaCasco", (-1.25, sy * 1.13, 0.30),
                 (0.95, sy * 1.05, 0.28), 0.012, SECUNDARIA)
            sphere("LuzNavegacaoLancha", (1.18, sy * 0.72, 0.54),
                   (0.032, 0.032, 0.032),
                   VERMELHO if sy > 0 else VERDE_CLARO)
            box("FileteBancoLancha", (-0.18, sy * 0.47, 0.83),
                (0.19, 0.13, 0.018), SECUNDARIA, 0.006)
        for i in range(3):
            cyl("RelogioPainel", (0.13, -0.26 + i * 0.09, 0.93), 0.032,
                0.015, BRANCO, (0, math.radians(90), 0))
        tube("ManeteAcelerador", (0.05, -0.34, 0.78), (-0.02, -0.36, 0.92),
             0.014, ESCURA)
        sphere("BotaoAcelerador", (-0.02, -0.36, 0.93),
               (0.028, 0.028, 0.028), VERMELHO)
        cyl("TampaCombustivelLancha", (-1.05, 0.30, 0.64), 0.045, 0.02,
            CROMO)
        padrao_flancos(-1.15, 0.95, 0.452, 0.18, 0.50)
        return
    # hull along X, bow at +X; per-piece colors + mast height from
    # the photo aspect (tall narrow photo = taller rig, rodada 11)
    casco_m = pmat("CascoCor", "casco", "paint", BASEC, 0.4, 0.05)
    vela_m = pmat("VelaCor", "vela", "fabric", BRANCO, 0.85)
    cabine_m = pmat("CabineBarcoCor", "cabine", "wood", MEIO, 0.7)
    mastro_m = pmat("MastroCor", "mastro", "wood", MARROM, 0.8)
    _rig = clamp(1.05 / max(MED.get("aspect", 1.05), 0.45), 0.82, 1.22)
    profile("Casco", [(-1.20, 0.62), (0.75, 0.62), (1.38, 0.42), (1.05, 0.14), (0.2, 0.02), (-0.85, 0.04), (-1.22, 0.30)], 0.42, casco_m, bevel=0.05, taper=0.72)
    box("FaixaCasco", (-0.05, 0, 0.56), (1.18, 0.435, 0.07), SECUNDARIA, 0.03)
    box("Conves", (-0.05, 0, 0.66), (1.15, 0.40, 0.05), DETALHE, 0.02)
    for sy in (0.43, -0.43):
        for i in range(4):
            cyl("Vigia", (-0.75 + i * 0.42, sy, 0.38), 0.055, 0.03, BRANCO,
                (math.radians(90), 0, 0))
            cyl("VigiaVidro", (-0.75 + i * 0.42, sy * 1.02, 0.38), 0.04, 0.03, VIDRO,
                (math.radians(90), 0, 0))
    # cabin with windows + roof
    box("Cabine", (-0.55, 0, 0.92), (0.48, 0.32, 0.24), cabine_m, 0.05)
    soft_box("TetoCabine", (-0.55, 0, 1.19), (0.52, 0.36, 0.05), TOPO, power=0.55)
    box("JanelaFrenteCabine", (-0.06, 0, 0.98), (0.015, 0.20, 0.11), VIDRO, 0.008)
    for sy in (0.325, -0.325):
        for i in range(3):
            box("JanelaCabine", (-0.82 + i * 0.28, sy, 0.96), (0.09, 0.015, 0.10), VIDRO, 0.01)
    box("PortaCabine", (-0.05, 0, 0.92), (0.02, 0.13, 0.22), ESCURA, 0.01)
    cyl("Chamine", (-0.95, 0.15, 1.32), 0.07, 0.30, SECUNDARIA)
    torus("Boia", (-0.55, -0.36, 0.95), 0.13, 0.045, VERMELHO, (math.radians(90), 0, 0))
    # mast + sail + boom + flag
    _mast_top = 0.62 + 1.90 * _rig
    cyl("Mastro", (0.45, 0, (0.62 + _mast_top) / 2), 0.035,
        _mast_top - 0.62, mastro_m)
    sphere("TopoMastro", (0.45, 0, _mast_top + 0.02), (0.045, 0.045, 0.045), DETALHE)
    # curved sails: side profile with belly, thin across Y
    profile("Vela", [(0.44, _mast_top - 0.10), (0.30, 0.86 + 0.99 * _rig),
                     (0.06, 0.86 + 0.39 * _rig), (-0.30, 0.88), (0.44, 0.86)],
            0.022, vela_m, bevel=0.008, taper=0.92)
    profile("VelaFaixa", [(0.40, 1.62), (0.18, 1.30), (-0.10, 1.02),
                          (0.40, 1.02)], 0.026, TOPO, bevel=0.006, taper=0.92)
    profile("VelaFrente", [(0.46, _mast_top - 0.22), (0.78, 0.90 + 0.80 * _rig),
                           (1.06, 0.92), (0.52, 0.90)], 0.020, vela_m,
            bevel=0.008, taper=0.92)
    tube("Retranca", (0.45, 0, 0.82), (-0.35, 0, 0.86), 0.025, mastro_m)
    tube("Estai", (0.45, 0, _mast_top - 0.07), (1.25, 0, 0.70), 0.012, ESCURA)
    tube("EstaiTras", (0.45, 0, _mast_top - 0.07), (-1.15, 0, 0.70), 0.012, ESCURA)
    box("Bandeira", (0.58, 0, _mast_top - 0.10), (0.16, 0.012, 0.09), TOPO, 0.01)
    # railing posts + anchor
    for sx in (-1.05, -0.4, 0.3, 0.95):
        for sy in (0.38, -0.38):
            cyl("GuardaMancebo", (sx, sy, 0.80), 0.018, 0.26, CROMO)
    for sy in (0.38, -0.38):
        tube("GuardaCorpo", (-1.05, sy, 0.93), (0.95, sy, 0.93), 0.015, CROMO)
    torus("Ancora", (1.18, -0.30, 0.42), 0.09, 0.025, CROMO, (math.radians(90), 0, 0))
    # bow sprit + deck crates + coiled rope
    tube("Gurupes", (1.15, 0, 0.66), (1.62, 0, 0.82), 0.028, MARROM, r2=0.018)
    box("CaixoteConves", (0.78, 0.18, 0.80), (0.14, 0.14, 0.12), DETALHE, 0.015)
    box("CaixoteConves2", (0.80, -0.16, 0.78), (0.11, 0.11, 0.10), MARROM, 0.015,
        rot=(0, 0, math.radians(18)))
    torus("CordaEnrolada", (-1.02, 0.16, 0.72), 0.11, 0.032, EXTRA)
    # rodada 21: sail seams, deck winches/cleats, stern ladder,
    # waterline stripe, keel + rudder
    for _t in (0.30, 0.55, 0.80):
        tube("CosturaVela", (0.43, 0.028, 0.88 + 1.55 * _rig * _t),
             (-0.28 + 0.55 * _t, 0.028, 0.90 + 0.35 * _t), 0.006, DETALHE)
    for sy in (0.30, -0.30):
        cyl("GuinchoConves", (-0.05, sy, 0.76), 0.055, 0.09, CROMO)
        box("CunhoBarco", (0.95, sy, 0.72), (0.10, 0.028, 0.028),
            CROMO, 0.008)
        tube("LinhaAgua", (-1.15, sy * 1.42, 0.16), (1.05, sy * 1.30, 0.18),
             0.014, VERMELHO)
    for i in range(3):
        tube("DegrauPopa", (-1.24, -0.14, 0.28 + i * 0.16),
             (-1.24, 0.14, 0.28 + i * 0.16), 0.014, CROMO)
    box("Quilha", (0.05, 0, -0.10), (0.55, 0.035, 0.16), ESCURA, 0.02)
    box("LemeBarco", (-1.08, 0, 0.02), (0.10, 0.030, 0.26), casco_m, 0.015)
    torus("CordaEnrolada2", (-1.02, 0.16, 0.76), 0.085, 0.028, EXTRA)



    # rodada 128: aparelho fino -- talas da vela grande, escota
    # da retranca com moitao, manivelas dos guinchos, adrica
    for _t in (0.35, 0.60, 0.85):
        _lx = -0.30 + 0.70 * _t
        _lz = 0.90 + (_mast_top - 1.05) * _t
        raw_box("TalaVelaBarco", (_lx + 0.11, 0.030, _lz),
                (0.055, 0.008, 0.016), DETALHE,
                rot=(0, math.radians(25), 0))
    raw_box("MoitaoRetranca", (-0.33, 0, 0.78),
            (0.035, 0.028, 0.070), ESCURA)
    poly_tube("EscotaRetranca",
              [(-0.33, 0, 0.76), (-0.55, 0.10, 0.68),
               (-0.85, 0.16, 0.70)], 0.009, EXTRA)
    poly_tube("AdricaVela",
              [(0.45, 0.05, _mast_top - 0.12), (0.48, 0.10, 1.30),
               (0.42, 0.14, 0.74)], 0.007, ESCURA)
    for sy in (0.30, -0.30):
        tube("ManivelaGuincho", (-0.05, sy, 0.82),
             (0.06, sy + (0.05 if sy > 0 else -0.05), 0.86),
             0.011, CROMO)
        sphere("PunhoManivelaGuincho",
               (0.07, sy + (0.055 if sy > 0 else -0.055), 0.865),
               (0.022, 0.022, 0.022), ESCURA, segments=10, rings=6)


def build_bicicleta():
    # thin wheels along X; frame/saddle/basket colors sampled per
    # piece (lilac basket was painting the frame, rodada 11)
    quadro_m = pmat("QuadroCor", "quadro", "paint", PRINCIPAL, 0.32, 0.05)
    selim_m = pmat("SelimCor", "selim", "leather", ESCURA)
    cesta_m = pmat("CestaCor", "cesta", "plastic", DETALHE, 0.6)
    paralama_m = pmat("ParalamaBikeCor", "paralama", "paint", SECUNDARIA,
                      0.4, 0.05)
    _wr = clamp(MED.get("roda_dir", {}).get("diam_w", 0.30) * 1.35, 0.34, 0.46)
    for sx in (0.82, -0.82):
        torus("PneuBike", (sx, 0, _wr), _wr - 0.02, 0.034, ESCURA, (math.radians(90), 0, 0))
        torus("AroBike", (sx, 0, _wr), _wr - 0.055, 0.015, CROMO, (math.radians(90), 0, 0))
        cyl("CuboBike", (sx, 0, _wr), 0.035, 0.08, DETALHE, (math.radians(90), 0, 0))
        for i in range(12):
            a = i * math.radians(30)
            tube("RaioBike", (sx, 0.012 if i % 2 else -0.012, _wr),
                 (sx + math.cos(a) * (_wr - 0.06), 0, _wr + math.sin(a) * (_wr - 0.06)), 0.005, CROMO)
        # partial fender arc over the top of the wheel (not a full ring)
        arc_panel("ParalamaBike", (sx, 0, _wr), _wr + 0.025, 0.075, 0.014,
                  18, 162, paralama_m)
    bb = (-0.08, 0, 0.42)      # bottom bracket
    seat_t = (-0.38, 0, 1.02)
    head_t = (0.58, 0, 1.00)
    tube("QuadroSuperior", seat_t, head_t, 0.032, quadro_m)
    tube("QuadroDiagonal", bb, head_t, 0.034, quadro_m)
    tube("QuadroSelim", bb, seat_t, 0.030, quadro_m)
    for sy in (0.035, -0.035):
        tube("GarfoBike", (head_t[0], sy, head_t[2]), (0.82, sy, 0.42), 0.018, SECUNDARIA)
        tube("TraseiraSup", (seat_t[0], sy, seat_t[2]), (-0.82, sy, 0.42), 0.014, quadro_m)
        tube("TraseiraInf", (bb[0], sy, bb[2]), (-0.82, sy, 0.42), 0.014, quadro_m)
    tube("Corrente", (bb[0], 0.05, bb[2] + 0.09), (-0.82, 0.05, 0.48), 0.011, ESCURA)
    tube("CorrenteBaixo", (bb[0], 0.05, bb[2] - 0.09), (-0.82, 0.05, 0.36), 0.011, ESCURA)
    cyl("Coroa", (bb[0], 0.045, bb[2]), 0.11, 0.02, DETALHE, (math.radians(90), 0, 0))
    torus("GuardaCorrente", (bb[0], 0.055, bb[2]), 0.125, 0.016, SECUNDARIA, (math.radians(90), 0, 0))
    for s in (1, -1):
        tube("Pedivela", bb, (bb[0] + 0.14 * s, 0.10 * s, bb[2] - 0.14 * s), 0.018, CROMO)
        box("Pedal", (bb[0] + 0.16 * s, 0.16 * s, bb[2] - 0.16 * s),
            (0.09, 0.07, 0.02), ESCURA, 0.008)
    cyl("Canote", (-0.40, 0, 1.08), 0.022, 0.18, CROMO, (0, math.radians(12), 0))
    # saddle: wide back, narrow nose pointing forward
    sphere("SelimTras", (-0.50, 0, 1.20), (0.11, 0.095, 0.04), selim_m)
    sphere("SelimBico", (-0.34, 0, 1.19), (0.13, 0.04, 0.03), selim_m)
    tube("Avanco", head_t, (0.55, 0, 1.14), 0.024, CROMO)
    cyl("GuidaoBike", (0.55, 0, 1.16), 0.021, 0.58, CROMO, (math.radians(90), 0, 0))
    for sy in (0.26, -0.26):
        cyl("ManoplaBike", (0.55, sy, 1.16), 0.032, 0.13, ESCURA, (math.radians(90), 0, 0))
        box("ManeteFreio", (0.62, sy * 0.8, 1.08), (0.10, 0.015, 0.02), DETALHE, 0.006,
            rot=(0, math.radians(-30), 0))
    sphere("Campainha", (0.55, 0.14, 1.20), (0.04, 0.04, 0.03), DETALHE)
    sphere("FarolBike", (0.72, 0, 0.98), (0.055, 0.055, 0.055), CROMO)
    sphere("FarolVidro", (0.77, 0, 0.98), (0.03, 0.04, 0.04), AMBAR)
    # woven front basket: slatted, tapered, smaller than the wheel
    for i in range(5):
        yy = -0.16 + i * 0.08
        box("CestaRipinha", (0.93, yy, 0.86), (0.012, 0.018, 0.13), cesta_m, 0.005)
    for zz in (0.76, 0.86, 0.96):
        box("CestaFaixa", (0.93, 0, zz), (0.012, 0.19, 0.022), cesta_m, 0.005)
        for sy in (0.19, -0.19):
            box("CestaLateral", (0.85, sy, zz), (0.09, 0.012, 0.022), cesta_m, 0.005)
    box("CestaFundo", (0.85, 0, 0.74), (0.09, 0.18, 0.015), cesta_m, 0.005)
    box("CestaBorda", (0.85, 0, 0.99), (0.10, 0.20, 0.02), SECUNDARIA, 0.008)
    tube("SuporteCesta", (0.78, 0.10, 0.78), (0.82, 0.03, 0.45), 0.012, CROMO)
    tube("SuporteCesta", (0.78, -0.10, 0.78), (0.82, -0.03, 0.45), 0.012, CROMO)
    # rear rack + reflector + kickstand
    box("Bagageiro", (-0.72, 0, 0.92), (0.24, 0.13, 0.015), CROMO, 0.006)
    for sx in (-0.88, -0.58):
        tube("SuporteBagageiro", (sx, 0.08, 0.91), (-0.82, 0.03, 0.45), 0.011, CROMO)
        tube("SuporteBagageiro", (sx, -0.08, 0.91), (-0.82, -0.03, 0.45), 0.011, CROMO)
    box("RefletorTras", (-0.97, 0, 0.88), (0.015, 0.05, 0.04), VERMELHO, 0.006)
    tube("DescansoBike", (-0.15, 0.10, 0.40), (-0.30, 0.34, 0.02), 0.016, CROMO)
    # rodada 24 bicicleta: brake cables, rear cassette (Pinhao
    # joins the wheel pivot), chainring teeth (DenteCoroa joins
    # Pedais), valve stems, spoke reflectors, bottle + cage,
    # saddle springs, grip ribs
    poly_tube("CaboFreioBike", [(0.58, 0.16, 1.12), (0.66, 0.08, 0.92),
                                (0.78, 0.04, 0.62)], 0.008, ESCURA)
    poly_tube("CaboFreioTrasBike", [(0.58, -0.16, 1.12), (0.10, -0.05, 1.04),
                                    (-0.55, -0.04, 0.80), (-0.80, -0.03, 0.55)],
              0.008, ESCURA)
    for i, rr in enumerate((0.085, 0.068, 0.052)):
        cyl("Pinhao", (-0.82, 0.035 + i * 0.016, _wr), rr, 0.010, CROMO,
            (math.radians(90), 0, 0), vertices=20)
    for i in range(12):
        a = i * math.radians(30)
        raw_box("DenteCoroa", (bb[0] + math.cos(a) * 0.115, 0.045,
                               bb[2] + math.sin(a) * 0.115),
                (0.016, 0.008, 0.016), DETALHE)
    for sx in (0.82, -0.82):
        cyl("ValvulaBike", (sx + 0.10, 0, _wr + _wr * 0.72), 0.009, 0.05,
            CROMO, (0, math.radians(-35), 0), vertices=10)
        box("RefletorRaioBike", (sx - 0.16, 0.02, _wr + 0.18),
            (0.07, 0.012, 0.035), AMBAR, 0.005, rot=(0, math.radians(40), 0))
    tube("SuporteGarrafaBike", (0.08, 0.07, 0.52), (0.30, 0.07, 0.80),
         0.010, CROMO)
    cyl("GarrafaBike", (0.20, 0.085, 0.68), 0.045, 0.24, SECUNDARIA,
        (0, math.radians(-52), 0), vertices=16)
    cyl("TampaGarrafaBike", (0.30, 0.085, 0.80), 0.028, 0.05, ESCURA,
        (0, math.radians(-52), 0), vertices=12)
    for sy in (0.06, -0.06):
        torus("MolaSelimBike", (-0.50, sy, 1.10), 0.035, 0.010, CROMO)
    for sy in (0.26, -0.26):
        for i in range(3):
            torus("NervoManoplaBike", (0.55, sy - 0.04 + i * 0.04, 1.16),
                  0.033, 0.007, SECUNDARIA, (math.radians(90), 0, 0))

    # rodada 126: transmissao/freio que faltava -- cambio
    # traseiro com roldanas, cambio dianteiro, freios V-brake
    # com sapatas, passadores no guidao
    raw_box("CambioTraseiroBike", (-0.84, 0.065, _wr - 0.03),
            (0.045, 0.030, 0.060), ESCURA)
    poly_tube("GaiolaCambioBike",
              [(-0.84, 0.070, _wr - 0.06), (-0.88, 0.070, _wr - 0.16),
               (-0.84, 0.070, _wr - 0.24)], 0.011, DETALHE)
    for _pz in (_wr - 0.13, _wr - 0.23):
        cyl("RoldanaCambioBike", (-0.865, 0.072, _pz), 0.028, 0.014,
            ESCURA, (math.radians(90), 0, 0), vertices=8)
    raw_box("CambioDianteiroBike", (bb[0] - 0.02, 0.055, bb[2] + 0.13),
            (0.070, 0.018, 0.045), DETALHE)
    tube("AbracadeiraCambioBike", (bb[0] - 0.06, 0, bb[2] + 0.20),
         (bb[0] - 0.02, 0.04, bb[2] + 0.14), 0.012, CROMO)
    for _bx, _bz in ((0.76, 0.64), (-0.60, 0.80)):
        for sy in (0.075, -0.075):
            tube("BracoFreioBike", (_bx, sy, _bz - 0.09),
                 (_bx - 0.02, sy * 0.55, _bz + 0.05), 0.011, DETALHE)
            raw_box("SapataFreioBike", (_bx + 0.01, sy * 0.62, _bz - 0.02),
                    (0.055, 0.016, 0.022), ESCURA)
    for sy in (0.19, -0.19):
        raw_box("PassadorBike", (0.55, sy, 1.19),
                (0.045, 0.035, 0.028), ESCURA)
        cyl("MostradorPassadorBike", (0.55, sy, 1.21), 0.016, 0.008,
            BRANCO, vertices=8)


def build_robo():
    # parametric robot facing -Y (rodada 10): head/torso/leg
    # proportions, per-piece colors, antenna and eye shape measured
    # from the photo; defaults reproduce the old fixed robot
    aspect = MED.get("aspect", 0.55)
    H = 2.16
    head_frac = clamp(MED.get("cabeca_frac", 0.30), 0.20, 0.42)
    head_h = head_frac * H * 0.62
    head_hw = clamp(MED.get("cabeca_largura_frac", 0.62) * aspect * 0.62,
                    0.20, 0.48)
    leg_frac = clamp(1.0 - MED.get("perna_inicio_frac", 0.72), 0.16, 0.42)
    leg_h = leg_frac * H * 0.72
    torso_h = max(0.34, H - head_h - leg_h - 0.30)
    torso_hw = clamp(MED.get("ombro_largura_frac", 0.75) * aspect * 0.55,
                     0.30, 0.52)
    head_m = pmat("CabecaRoboCor", "cabeca", "metal", TOPO, 0.35, 0.6)
    torso_m = pmat("TorsoRoboCor", "torso", "metal", MEIO, 0.35, 0.6)
    arm_m = pmat("BracoRoboCor", "braco", "metal", MEIO, 0.4, 0.6)
    leg_m = pmat("PernaRoboCor", "perna", "metal", BASEC, 0.4, 0.6)
    eye_m = pmat("OlhoRoboCor", "olho", "glass",
                 mat("OlhoBrilhaPadrao", col("detalhe", (0.1, 0.8, 0.9)), 0.15),
                 0.15)
    ant_m = pmat("AntenaPontaCor", "antena_ponta", "plastic", VERMELHO)
    z_leg_top = leg_h + 0.10
    z_torso = z_leg_top + torso_h / 2 + 0.05
    z_head = z_leg_top + torso_h + 0.16 + head_h / 2
    # head: faceted rounded box, width/height from the photo
    box("CabecaRobo", (0, 0, z_head), (head_hw, head_hw * 0.88, head_h / 2),
        head_m, min(0.10, head_h * 0.22))
    # face: visor band with bright slits, or round eyes on dark panel
    visor = DET.get("olho_forma") == "visor"
    face_y = -head_hw * 0.88
    if visor:
        box("Visor", (0, face_y - 0.01, z_head + head_h * 0.08),
            (head_hw * 0.78, 0.03, head_h * 0.20), ESCURA, 0.04)
        for sx in (head_hw * 0.38, -head_hw * 0.38):
            box("OlhoVisor", (sx, face_y - 0.045, z_head + head_h * 0.08),
                (head_hw * 0.22, 0.012, head_h * 0.07), eye_m, 0.02)
    else:
        box("Visor", (0, face_y - 0.01, z_head + head_h * 0.10),
            (head_hw * 0.74, 0.03, head_h * 0.24), ESCURA, 0.05)
        for sx in (head_hw * 0.38, -head_hw * 0.38):
            sphere("OlhoRobo", (sx, face_y - 0.035, z_head + head_h * 0.12),
                   (head_hw * 0.16, 0.028, head_h * 0.13), eye_m)
            sphere("BrilhoOlho", (sx + 0.018, face_y - 0.06,
                                  z_head + head_h * 0.17),
                   (0.014, 0.008, 0.014), BRANCO)
    for i in range(4):  # mouth grille
        box("BocaGrade", (-0.09 + i * 0.06, face_y - 0.015,
                          z_head - head_h * 0.30),
            (0.016, 0.012, head_h * 0.10), CROMO, 0.004)
    for sx in (head_hw + 0.03, -head_hw - 0.03):  # ear discs
        cyl("OrelhaRobo", (sx, 0, z_head), head_h * 0.20, 0.09,
            SECUNDARIA, (0, math.radians(90), 0))
        cyl("OrelhaCentro", (sx * 1.06, 0, z_head), head_h * 0.10, 0.05,
            DETALHE, (0, math.radians(90), 0))
    # antenna only when detected (default on for old JSONs)
    if DET.get("antena", True):
        cyl("AntenaRobo", (0, 0, z_head + head_h / 2 + 0.10), 0.018, 0.22, CROMO)
        sphere("AntenaBola", (0, 0, z_head + head_h / 2 + 0.24),
               (0.055, 0.055, 0.055), ant_m)
    cyl("PescocoRobo", (0, 0, z_head - head_h / 2 - 0.05), 0.11, 0.14, DETALHE)
    torus("AnelPescoco", (0, 0, z_head - head_h / 2 - 0.02), 0.12, 0.022, SECUNDARIA)
    # torso with chest panel, buttons, vents, belt
    box("TorsoRobo", (0, 0, z_torso), (torso_hw, torso_hw * 0.76, torso_h / 2),
        torso_m, 0.09)
    chest_y = -torso_hw * 0.76
    for vx in (-torso_hw * 0.72, torso_hw * 0.72):
        for vz in (z_torso - torso_h * 0.22, z_torso, z_torso + torso_h * 0.22):
            box("RespiroRobo", (vx, chest_y - 0.005, vz),
                (0.05, 0.012, 0.018), ESCURA, 0.005)
    box("PainelPeito", (0, chest_y - 0.01, z_torso + torso_h * 0.08),
        (torso_hw * 0.62, 0.025, torso_h * 0.30), ESCURA, 0.02)
    for i, bm in enumerate((VERMELHO, AMBAR,
                            mat("BotaoVerde", (0.05, 0.6, 0.1), 0.3))):
        cyl("Botao", (-0.13 + i * 0.13, chest_y - 0.04,
                      z_torso + torso_h * 0.20), 0.04, 0.03, bm,
            (math.radians(90), 0, 0))
    box("TelaPeito", (0, chest_y - 0.04, z_torso - torso_h * 0.08),
        (torso_hw * 0.38, 0.015, torso_h * 0.10), eye_m, 0.008)
    box("CintoRobo", (0, 0, z_leg_top + 0.02),
        (torso_hw * 0.92, torso_hw * 0.70, 0.06), SECUNDARIA, 0.02)
    cyl("Fivela", (0, chest_y + 0.01, z_leg_top + 0.02), 0.055, 0.03,
        DETALHE, (math.radians(90), 0, 0))
    # arms: length/thickness follow torso+leg proportions (tall-thin
    # robot gets long thin arms, short-wide gets short thick arms)
    arm_len = clamp(torso_h + leg_h * 0.55, 0.55, 1.15)
    arm_r = clamp(torso_hw * 0.20, 0.055, 0.105)
    sh_z = z_torso + torso_h * 0.34
    for s in (1, -1):
        sh_x = s * (torso_hw + arm_r * 0.9)
        sphere("Ombro", (sh_x, 0, sh_z), (arm_r * 1.65,) * 3, SECUNDARIA)
        torus("AnelOmbro", (sh_x + s * 0.04, 0, sh_z - arm_len * 0.16),
              arm_r * 1.1, 0.024, DETALHE)
        cyl("BracoSup", (sh_x + s * 0.05, 0, sh_z - arm_len * 0.26),
            arm_r, arm_len * 0.48, arm_m, (0, 0, math.radians(6 * s)))
        sphere("Cotovelo", (sh_x + s * 0.08, 0, sh_z - arm_len * 0.52),
               (arm_r * 1.05,) * 3, DETALHE)
        cyl("BracoInf", (sh_x + s * 0.10, 0, sh_z - arm_len * 0.76),
            arm_r * 0.88, arm_len * 0.44, head_m, (0, 0, math.radians(4 * s)))
        for a in (-25, 0, 25):
            cone("GarraRobo",
                 (sh_x + s * 0.11 + math.sin(math.radians(a)) * 0.07, 0,
                  sh_z - arm_len - 0.02),
                 0.028, 0.16, CROMO, (0, math.radians(180 + a * 0.4), 0))
        # legs + feet sized by measured leg fraction
        leg_x = s * torso_hw * 0.48
        cyl("PernaRobo", (leg_x, 0, leg_h / 2 + 0.08),
            clamp(torso_hw * 0.26, 0.07, 0.13), leg_h, leg_m)
        torus("AnelTornozelo", (leg_x, 0, 0.16),
              clamp(torso_hw * 0.27, 0.075, 0.135), 0.024, DETALHE)
        sphere("Joelho", (leg_x, -torso_hw * 0.22, leg_h * 0.55 + 0.06),
               (0.09, 0.055, 0.09), DETALHE)
        box("PeRobo", (leg_x, -0.06, 0.06),
            (torso_hw * 0.38, 0.24, 0.06), SECUNDARIA, 0.03)
        box("SolaRobo", (leg_x, -0.06, 0.015),
            (torso_hw * 0.39, 0.245, 0.018), ESCURA, 0.008)
    box("MochilaRobo", (0, torso_hw * 0.88, z_torso + 0.04),
        (torso_hw * 0.72, 0.10, torso_h * 0.46), SECUNDARIA, 0.04)
    for sx in (torso_hw * 0.38, -torso_hw * 0.38):
        cyl("TanqueCostas", (sx, torso_hw * 1.02, z_torso + 0.08),
            0.07, torso_h * 0.62, DETALHE)
    # ---- rodada 17 fine detail: panel seams, bolts, joints, dial ----
    # detected horizontal stripes transferred per piece (torso band,
    # arm/leg rings) in the sampled pattern colour -- the robot
    # builder never called padrao_flancos, so listras_h was lost
    _listras = PADRAO == "listras_h" and \
        DET.get("padrao_intensidade", 0) >= 0.5
    if _listras:
        _geo = DET.get("grafismo_geo") or {}
        _cen = clamp((0.45 - _geo.get("cy", 0.45)), -0.25, 0.25) * torso_h
        _esp = clamp(_geo.get("espessura_faixa",
                              _geo.get("espessura", 0.05)) / 0.05, 0.45, 1.9)
        # rodada 172: faixas medidas na foto (numero+posicao) no
        # torso; sem medicao, as 2 classicas identicas
        _fy = _geo.get("faixas_y") or []
        _dzs = [clamp((0.45 - v) * 1.6, -0.48, 0.48) * torso_h
                for v in _fy[:6]] if _fy else \
            [_cen - torso_h * 0.38, _cen + torso_h * 0.40]
        print("GRAFISMO172 robo faixas", len(_dzs))
        for dz in _dzs:
            box("ListraTorsoRobo", (0, 0, z_torso + dz),
                (torso_hw * 1.005, torso_hw * 0.765, 0.022 * _esp), PADRAO_M, 0.01)
    # chest panel seam frame + corner bolts + gauge dial with needle
    for sx in (torso_hw * 0.66, -torso_hw * 0.66):
        raw_box("CosturaPainelRobo", (sx, chest_y - 0.012, z_torso + torso_h * 0.08),
                (0.008, 0.008, torso_h * 0.32), ESCURA)
        for dz in (-torso_h * 0.22, torso_h * 0.38):
            raw_box("ParafusoPainelRobo", (sx, chest_y - 0.020, z_torso + dz),
                    (0.016, 0.008, 0.016), CROMO, rot=(0, 0, math.radians(45)))
    cyl("MostradorRobo", (torso_hw * 0.42, chest_y - 0.045,
                          z_torso - torso_h * 0.32), 0.052, 0.020, BRANCO,
        (math.radians(90), 0, 0), vertices=20)
    raw_box("PonteiroRobo", (torso_hw * 0.42 + 0.018, chest_y - 0.058,
                             z_torso - torso_h * 0.32 + 0.016),
            (0.030, 0.005, 0.007), VERMELHO, rot=(0, 0, math.radians(-35)))
    # head panel seam + ear dial ticks + neck bellows
    raw_box("CosturaCabecaRobo", (0, face_y - 0.006, z_head - head_h * 0.02),
            (head_hw * 0.92, 0.006, 0.008), ESCURA)
    for sx in (head_hw + 0.085, -head_hw - 0.085):
        for i in range(4):
            a = i * math.radians(90) + 0.4
            raw_box("MarcaOrelhaRobo",
                    (sx, math.cos(a) * head_h * 0.13,
                     z_head + math.sin(a) * head_h * 0.13),
                    (0.008, 0.010, 0.010), ESCURA)
    for i in range(3):
        torus("FolePescocoRobo", (0, 0, z_head - head_h / 2 - 0.015 - i * 0.035),
              0.105, 0.016, ESCURA, major_seg=20, minor_seg=6)
    # limb segment rings, elbow/knee caps, finger joints, toe caps
    for s in (1, -1):
        sh_x = s * (torso_hw + arm_r * 0.9)
        for f in (0.30, 0.62, 0.86):
            torus("AnelBracoRobo",
                  (sh_x + s * (0.05 + f * 0.07), 0, sh_z - arm_len * f),
                  arm_r * 1.02, 0.014,
                  PADRAO_M if _listras and f == 0.62 else DETALHE,
                  major_seg=18, minor_seg=6)
        sphere("CotoveloTampa", (sh_x + s * 0.08, -arm_r * 0.8,
                                 sh_z - arm_len * 0.52),
               (arm_r * 0.72, arm_r * 0.45, arm_r * 0.72), SECUNDARIA,
               segments=16, rings=10)
        for a in (-25, 0, 25):  # finger knuckle joints
            sphere("JuntaDedoRobo",
                   (sh_x + s * 0.11 + math.sin(math.radians(a)) * 0.045, 0,
                    sh_z - arm_len + 0.035),
                   (0.020, 0.020, 0.020), DETALHE, segments=12, rings=8)
        leg_x = s * torso_hw * 0.48
        for f in (0.30, 0.72):
            torus("AnelPernaRobo", (leg_x, 0, leg_h * f + 0.08),
                  clamp(torso_hw * 0.27, 0.075, 0.135), 0.015,
                  PADRAO_M if _listras and f == 0.30 else DETALHE,
                  major_seg=18, minor_seg=6)
        box("CaneleiraRobo", (leg_x, -torso_hw * 0.30, leg_h * 0.34 + 0.06),
            (torso_hw * 0.20, 0.018, leg_h * 0.20), arm_m, 0.012)
        box("BiqueiraRobo", (leg_x, -0.27, 0.055),
            (torso_hw * 0.36, 0.045, 0.050), DETALHE, 0.015)
        for i in range(3):  # foot tread grooves
            raw_box("SulcoPeRobo", (leg_x, -0.16 + i * 0.10, 0.004),
                    (torso_hw * 0.34, 0.014, 0.006), ESCURA)
    # backpack vents + tank caps/valves
    for i in range(4):
        raw_box("RespiroMochilaRobo",
                (-torso_hw * 0.45 + i * torso_hw * 0.30,
                 torso_hw * 0.88 + 0.105, z_torso - torso_h * 0.30),
                (0.045, 0.008, 0.016), ESCURA)
    for sx in (torso_hw * 0.38, -torso_hw * 0.38):
        cyl("ValvulaTanqueRobo", (sx, torso_hw * 1.02,
                                  z_torso + 0.08 + torso_h * 0.35),
            0.028, 0.05, CROMO, vertices=12)


    # rodada 125: hardware fino -- grade de alto-falante (furos),
    # cabo pescoco-torso, interruptor lateral, LED de status,
    # parafusos do ombro
    for _gx in range(4):
        for _gz in range(3):
            raw_box("FuroAltoFalanteRobo",
                    (-torso_hw * 0.42 + _gx * 0.045, chest_y - 0.018,
                     z_torso - torso_h * 0.40 + _gz * 0.040),
                    (0.011, 0.008, 0.011), ESCURA)
    poly_tube("CaboPescocoRobo",
              [(head_hw * 0.55, torso_hw * 0.30,
                z_head - head_h * 0.42),
               (torso_hw * 0.78, torso_hw * 0.42,
                z_torso + torso_h * 0.42),
               (torso_hw * 0.70, torso_hw * 0.38,
                z_torso + torso_h * 0.18)], 0.013, ESCURA)
    raw_box("InterruptorRobo", (torso_hw + 0.006, -torso_hw * 0.30,
                                z_torso - torso_h * 0.10),
            (0.012, 0.045, 0.070), ESCURA)
    raw_box("AlavancaInterruptorRobo",
            (torso_hw + 0.020, -torso_hw * 0.30,
             z_torso - torso_h * 0.10 + 0.018),
            (0.014, 0.016, 0.030), VERMELHO,
            rot=(math.radians(18), 0, 0))
    _led_m = bpy.data.materials.get("BotaoVerde") or eye_m  # reusa material (sem textura nova no .glb)
    for s in (1, -1):
        sh_x = s * (torso_hw + arm_r * 0.9)
        sphere("LedStatusRobo", (sh_x, -arm_r * 1.35,
                                 sh_z + arm_r * 0.55),
               (0.020, 0.014, 0.020), _led_m,
               segments=12, rings=8)
        for _a in (45, 135, 225, 315):
            raw_box("ParafusoOmbroRobo",
                    (sh_x + s * arm_r * 1.45,
                     math.cos(math.radians(_a)) * arm_r * 1.05,
                     sh_z + math.sin(math.radians(_a)) * arm_r * 1.05),
                    (0.010, 0.014, 0.014), CROMO,
                    rot=(0, 0, math.radians(45)))


def build_dinossauro():
    # T-rex-ish profile along X, head at +X; per-piece colors and
    # spots only when the photo pattern is spots (rodada 11)
    corpo_m = pmat("CorpoDinoCor", "corpo", "scales", PRINCIPAL, 0.55)
    barriga_m = pmat("BarrigaDinoCor", "barriga", "scales", SECUNDARIA, 0.55)
    placa_m = pmat("PlacaDinoCor", "placa", "scales", DETALHE, 0.5)
    sphere("CorpoDino", (-0.05, 0, 0.88), (0.72, 0.38, 0.44), corpo_m)
    sphere("PeitoDino", (0.42, 0, 0.92), (0.40, 0.32, 0.38), corpo_m)
    sphere("BarrigaDino", (0.05, 0, 0.64), (0.56, 0.31, 0.30), barriga_m)
    if PADRAO == "manchas":
        for (px, py, pz, ps) in ((-0.35, 0.35, 1.02, 0.15), (0.22, -0.36, 0.94, 0.12),
                                 (-0.05, 0.37, 0.74, 0.10), (-0.55, -0.32, 0.90, 0.11)):
            sphere("ManchaDino", (px, py, pz), (ps, ps * 0.28, ps * 0.8), PADRAO_M)
    # back plates in detail color, bigger over the hips
    for i in range(7):
        px = 0.58 - i * 0.23
        pz = 1.30 - abs(i - 3) * 0.06
        scale_about(cone("PlacaCostas", (px, 0, pz), 0.115,
                         0.34 - abs(i - 3) * 0.035, placa_m,
                         (0, math.radians(-14), 0)),
                    (px, 0, pz), (1.0, 0.32, 1.0))
    # neck + tapered head (profile) + jaw + teeth
    tube("PescocoDino", (0.42, 0, 0.95), (0.82, 0, 1.28), 0.24, corpo_m, r2=0.20)
    profile("CabecaDino", [(0.72, 1.22), (0.78, 1.58), (1.05, 1.70),
                           (1.42, 1.58), (1.62, 1.40), (1.58, 1.26),
                           (1.20, 1.20)], 0.23, corpo_m, bevel=0.05, taper=0.78)
    profile("Mandibula", [(0.86, 1.20), (1.52, 1.18), (1.58, 1.08),
                          (1.05, 1.04)], 0.19, barriga_m, bevel=0.035, taper=0.8)
    sphere("LinguaDino", (1.38, 0, 1.16), (0.14, 0.09, 0.035),
           mat("RosaDino", (0.72, 0.22, 0.32), 0.45))
    for i in range(7):
        for sy in (0.15, -0.15):
            cone("Dente", (1.08 + i * 0.075, sy, 1.20), 0.020, 0.085, BRANCO,
                 (0, math.radians(180), 0))
        cone("DenteBaixo", (1.12 + i * 0.075, 0.12, 1.17), 0.016, 0.06, BRANCO)
        cone("DenteBaixo", (1.12 + i * 0.075, -0.12, 1.17), 0.016, 0.06, BRANCO)
    for sy in (0.21, -0.21):
        sphere("CristaOlho", (1.02, sy, 1.62), (0.13, 0.06, 0.07), placa_m)
        sphere("OlhoDinoBranco", (1.04, sy, 1.55), (0.068, 0.045, 0.068), BRANCO)
        sphere("OlhoDino", (1.08, sy * 1.06, 1.55), (0.036, 0.028, 0.036), ESCURA)
        sphere("BrilhoOlhoDino", (1.10, sy * 1.10, 1.58), (0.013, 0.01, 0.013), BRANCO)
        sphere("Narina", (1.54, sy * 0.42, 1.46), (0.028, 0.028, 0.028), ESCURA)
        sphere("BochechaDino", (0.92, sy * 1.05, 1.34), (0.10, 0.04, 0.09), barriga_m)
    # smooth tapering tail: overlapping segments, no steps
    tail = [((-0.60, 0, 0.90), 0.30), ((-0.95, 0, 0.82), 0.24),
            ((-1.30, 0, 0.73), 0.185), ((-1.62, 0, 0.65), 0.135),
            ((-1.90, 0, 0.58), 0.09)]
    for (loc, r) in tail:
        sphere("RaboDino", loc, (r * 1.5, r, r), corpo_m)
    cone("PontaRaboDino", (-2.12, 0, 0.55), 0.075, 0.34, corpo_m,
         (0, math.radians(100), 0))
    # big hind legs: thigh + shin + foot + claws, tiny arms
    for sy in (0.27, -0.27):
        sphere("CoxaDino", (-0.22, sy, 0.52), (0.26, 0.17, 0.34), corpo_m)
        cyl("CanelaDino", (-0.10, sy, 0.18), 0.11, 0.36, corpo_m, r2=0.085)
        sphere("PeDino", (0.03, sy, 0.055), (0.21, 0.13, 0.06), barriga_m)
        for i in range(3):
            cone("GarraDino", (0.26, sy + (i - 1) * 0.085, 0.04), 0.028, 0.13, BRANCO,
                 (0, math.radians(100), 0))
        tube("Bracinho", (0.50, sy * 0.82, 0.80), (0.68, sy * 0.88, 0.60), 0.052, corpo_m, r2=0.04)
        for i in range(2):
            cone("GarraBracinho", (0.72, sy * 0.88 + (i - 0.5) * 0.05, 0.54), 0.015, 0.07,
                 BRANCO, (0, math.radians(150), 0))
    # rodada 23 dino: belly segment lines, smaller plate row,
    # brow horns, tail underside bands in the belly tone
    for i in range(5):
        tube("SegmentoBarrigaDino", (-0.35 + i * 0.22, -0.30, 0.58),
             (-0.35 + i * 0.22, 0.30, 0.58), 0.014, placa_m)
    for i in range(6):
        px = 0.46 - i * 0.23
        scale_about(cone("PlacaCostasMenor", (px, 0, 1.24 - abs(i - 2.5) * 0.05),
                         0.07, 0.20, placa_m, (0, math.radians(-14), 0)),
                    (px, 0, 1.24 - abs(i - 2.5) * 0.05), (1.0, 0.32, 1.0))
    for sy in (0.20, -0.20):
        cone("ChifreSobrolhoDino", (0.98, sy, 1.70), 0.035, 0.14, placa_m,
             (0, math.radians(-30), 0), vertices=12)
    for (px, pz, pr) in ((-0.95, 0.66, 0.20), (-1.30, 0.58, 0.15),
                         (-1.62, 0.52, 0.11)):
        sphere("FaixaRaboDino", (px, 0, pz), (pr * 0.5, pr * 0.92, pr * 0.7),
               barriga_m, segments=16, rings=10)

def build_casa():
    # walls = base/middle region, roof = top region, front faces -Y
    sobrado = SUB == "sobrado"
    wh = 0.94 if sobrado else 0.62       # wall half-height
    rz = 2 * wh - 0.02                   # roof base height
    parede_m = pmat("ParedeCor", "parede", "plaster", MEIO, 0.85)
    telhado_m = pmat("TelhadoCor", "telhado", "roof", TOPO, 0.8)
    porta_m = pmat("PortaCor", "porta", "wood", DETALHE, 0.65)
    box("Paredes", (0, 0, wh), (0.85, 0.68, wh), parede_m, 0.03)
    for _sz in (0.30, 0.58, 0.86):  # siding lines, faceted finish
        if _sz < 2 * wh - 0.15:
            box("RevestimentoParede", (0, -0.685, _sz), (0.85, 0.012, 0.014),
                parede_m, 0.004)
    if sobrado:  # floor band between storeys
        box("LajeEntreAndares", (0, 0, 0.94), (0.88, 0.71, 0.045), BRANCO)
    fund_m = shade_mat("FundacaoCor", "parede", 0.52, "plaster",
                       col("regiao_base", (0.4, 0.4, 0.4)), 0.85)
    box("Fundacao", (0, 0, 0.07), (0.90, 0.73, 0.08), fund_m, 0.02)
    roof_prism("Telhado", (0, 0, rz), 1.02, 0.86, 0.62, telhado_m)
    telha_m = mat("TelhaLinhaCor",
                  tuple(c * 0.55 for c in col("regiao_topo", (0.5, 0.15, 0.08))),
                  0.8, 0.0, "roof", 2.0)
    cyl("Cumeeira", (0, 0, rz + 0.64), 0.055, 2.06, telha_m, (0, math.radians(90), 0))
    for i in range(5):  # roof tile lines front slope
        t = i / 4
        box("TelhaLinha", (0, -0.80 + t * 0.72, rz + 0.08 + t * 0.52),
            (1.0, 0.03, 0.018), telha_m, 0.006, rot=(math.radians(-36), 0, 0))
    for sy in (0.88, -0.88):  # gutters + downspouts
        cyl("Calha", (0, sy, rz + 0.02), 0.035, 2.05, BRANCO, (0, math.radians(90), 0))
        cyl("Condutor", (0.92, sy, rz / 2), 0.026, rz, BRANCO)
    box("Chamine", (0.55, 0.18, rz + 0.56), (0.13, 0.13, 0.34), BASEC, 0.02)
    box("ChamineTopo", (0.55, 0.18, rz + 0.76), (0.16, 0.16, 0.05), ESCURA, 0.015)
    # door + frame + knob + steps + porch roof
    box("MolduraPorta", (0, -0.685, 0.52), (0.24, 0.03, 0.52), BRANCO, 0.015)
    box("Porta", (0, -0.70, 0.50), (0.19, 0.025, 0.47), porta_m, 0.012)
    box("JanelaPorta", (0, -0.72, 0.78), (0.11, 0.015, 0.14), VIDRO, 0.008)
    sphere("MacanetaCasa", (0.13, -0.74, 0.50), (0.035, 0.035, 0.035), DETALHE)
    box("Marquise", (0, -0.82, 1.10), (0.38, 0.20, 0.035), telhado_m, 0.015,
        rot=(math.radians(14), 0, 0))
    box("Degrau1", (0, -0.84, 0.10), (0.34, 0.18, 0.10), fund_m, 0.02)
    box("Degrau2", (0, -0.98, 0.04), (0.38, 0.16, 0.045), fund_m, 0.015)
    # windows front + sides with frames, cross bars, shutters, sills
    def janela(x, y, z, ry=0):
        box("MolduraJanela", (x, y, z), (0.20, 0.03, 0.24), BRANCO, 0.012,
            rot=(0, 0, ry))
        box("VidroJanela", (x, y - 0.012 if ry == 0 else y, z),
            (0.16, 0.035, 0.20), VIDRO, 0.008, rot=(0, 0, ry))
        box("CruzV", (x, y - 0.03 if ry == 0 else y, z), (0.018, 0.02, 0.20), BRANCO, 0.005,
            rot=(0, 0, ry))
        box("CruzH", (x, y - 0.03 if ry == 0 else y, z), (0.16, 0.02, 0.018), BRANCO, 0.005,
            rot=(0, 0, ry))
    janela(-0.52, -0.685, 0.78)
    janela(0.52, -0.685, 0.78)
    if sobrado:  # second-storey windows + balcony over the door
        janela(-0.52, -0.685, 1.42)
        janela(0.52, -0.685, 1.42)
        janela(0.0, -0.685, 1.42)
        box("Sacada", (0, -0.82, 1.16), (0.34, 0.16, 0.035), BASEC, 0.012)
        for bx in (-0.30, -0.15, 0.0, 0.15, 0.30):
            cyl("GradeSacada", (bx, -0.96, 1.32), 0.014, 0.30, ESCURA)
        tube("CorrimaoSacada", (-0.32, -0.96, 1.48), (0.32, -0.96, 1.48),
             0.018, ESCURA)
    for wx in (-0.52, 0.52):
        box("Floreira", (wx, -0.76, 0.50), (0.22, 0.07, 0.06), telhado_m, 0.015)
        for fx in (-0.13, 0.0, 0.13):
            sphere("FlorJanela", (wx + fx, -0.78, 0.58), (0.055, 0.05, 0.05),
                   VERDE_CLARO if fx else VERMELHO)
    for sx in (-0.78, -0.26, 0.26, 0.78):
        box("Persiana", (sx, -0.69, 0.78), (0.09, 0.02, 0.24), SECUNDARIA, 0.01)
    for sx in (0.855, -0.855):
        for wz in ((0.78, 1.42) if sobrado else (0.78,)):
            box("JanelaLateral", (sx, 0, wz), (0.025, 0.20, 0.24), VIDRO, 0.01)
            box("MolduraLateral", (sx, 0, wz), (0.02, 0.24, 0.28), BRANCO, 0.01)
    cyl("JanelaSotao", (0, -0.60, rz + 0.20), 0.13, 0.05, VIDRO, (math.radians(90), 0, 0))
    torus("MolduraSotao", (0, -0.62, rz + 0.20), 0.13, 0.025, BRANCO, (math.radians(90), 0, 0))
    # stepping-stone path + railed fence + clustered bushes
    for i in range(4):
        cyl("PedraCaminho", ((0.05 if i % 2 else -0.05), -1.08 - i * 0.30, 0.018),
            0.20, 0.026, fund_m)
    for sx in (-0.95, -0.70, 0.70, 0.95):
        box("Cerca", (sx, -1.05, 0.22), (0.035, 0.02, 0.24), BRANCO, 0.008)
        sphere("CercaTopo", (sx, -1.05, 0.47), (0.045, 0.035, 0.045), BRANCO)
    for cx in (-0.825, 0.825):
        for dz in (0.16, 0.34):
            box("CercaTrilho", (cx, -1.05, dz), (0.15, 0.018, 0.035), BRANCO, 0.008)
    for sx in (-0.68, 0.68):
        sphere("Arbusto", (sx, -0.80, 0.24), (0.25, 0.21, 0.23), VERDE)
        sphere("Arbusto", (sx + 0.16, -0.86, 0.17), (0.17, 0.15, 0.16), VERDE_CLARO)
        sphere("Arbusto", (sx - 0.15, -0.84, 0.18), (0.16, 0.14, 0.15), VERDE_CLARO)
        for (fx, fz) in ((0.10, 0.38), (-0.12, 0.32), (0.02, 0.24)):
            sphere("FlorArbusto", (sx + fx, -0.98, fz), (0.042, 0.042, 0.042), VERMELHO)



    # rodada 129: hardware da fachada -- caixa de correio com
    # bandeirinha, luminaria da porta, placa de numero,
    # campainha, dobradicas e soleira
    cyl("PosteCorreioCasa", (0.58, -1.28, 0.26), 0.028, 0.52, MARROM,
        vertices=10)
    raw_box("CaixaCorreioCasa", (0.58, -1.28, 0.60), (0.13, 0.17, 0.11),
        SECUNDARIA)
    raw_box("TampaCorreioCasa", (0.58, -1.45, 0.60), (0.12, 0.015, 0.10),
        DETALHE)
    raw_box("BandeiraCorreioCasa", (0.72, -1.28, 0.72),
            (0.012, 0.05, 0.035), VERMELHO)
    raw_box("HasteBandeiraCorreio", (0.72, -1.28, 0.64),
            (0.008, 0.008, 0.06), ESCURA)
    raw_box("SuporteLuminariaCasa", (0.33, -0.71, 1.00),
            (0.025, 0.05, 0.025), ESCURA)
    raw_box("LuminariaCasa", (0.33, -0.76, 0.90), (0.055, 0.055, 0.085),
        AMBAR)  # reusa material
    cyl("ChapeuLuminariaCasa", (0.33, -0.76, 1.01), 0.085, 0.07,
        ESCURA, r2=0.02, vertices=10)
    raw_box("PlacaNumeroCasa", (-0.33, -0.70, 0.95),
            (0.09, 0.012, 0.065), ESCURA)
    for _nx in (-0.055, -0.005):
        raw_box("DigitoNumeroCasa", (_nx - 0.28, -0.715, 0.95),
                (0.016, 0.006, 0.042), BRANCO)
    raw_box("CampainhaCasa", (0.27, -0.71, 0.62),
            (0.028, 0.014, 0.045), BRANCO)
    sphere("BotaoCampainhaCasa", (0.27, -0.725, 0.62),
           (0.014, 0.008, 0.014), VERMELHO, segments=10, rings=6)
    for _dz in (0.25, 0.55, 0.85):
        raw_box("DobradicaPortaCasa", (-0.20, -0.715, _dz),
                (0.025, 0.012, 0.055), DETALHE)
    raw_box("SoleiraCasa", (0, -0.74, 0.035), (0.26, 0.09, 0.025),
            fund_m)


def build_arvore():
    # tapered trunk + branches; trunk/canopy/fruit colors sampled
    # per piece (grey region was painting the trunk, rodada 11) and
    # canopy-vs-trunk balance from the photo aspect
    tronco_m = pmat("TroncoCor", "tronco", "wood", BASEC, 0.85)
    copa_m = pmat("CopaCor", "copa", "leaf", PRINCIPAL, 0.8)
    fruta_m = pmat("FrutaCor", "fruta", "plastic", DETALHE, 0.45)
    _copa_f = clamp(0.80 / max(MED.get("aspect", 0.80), 0.35), 0.85, 1.25)
    # rodada 45: copa mais alta/baixa conforme o verde da foto
    _copa_z = clamp(MED.get("copa_ate_frac", 0.62) / 0.62, 0.82, 1.22)
    cyl("Tronco", (0, 0, 0.62), 0.19, 1.25, tronco_m, r2=0.105)
    cone("BaseTronco", (0, 0, 0.14), 0.29, 0.30, tronco_m)
    for i in range(5):  # roots hugging the ground
        a = i * math.radians(72) + 0.4
        tube("Raiz", (math.cos(a) * 0.10, math.sin(a) * 0.10, 0.20),
             (math.cos(a) * 0.46, math.sin(a) * 0.46, 0.03), 0.055, tronco_m, r2=0.025)
    branches = [((0.55, 0.15, 1.80), 0.06), ((-0.55, -0.10, 1.90), 0.055),
                ((0.15, -0.50, 2.0), 0.05), ((-0.20, 0.45, 2.10), 0.045),
                ((0.0, 0.0, 2.30), 0.05), ((0.42, -0.35, 1.70), 0.04),
                ((-0.45, 0.32, 1.68), 0.04)]
    for (p2, r) in branches:
        tube("Galho", (0, 0, 1.18), p2, r + 0.02, tronco_m, r2=r * 0.6)
    # canopy: many overlapping clusters, varied size/tone, less lollipop
    import random
    rng = random.Random(7)
    _copa_rgb = tuple(PEC.get("copa") or col("principal", (0.05, 0.3, 0.07)))
    greens = [copa_m,
              mat("CopaEscura", tuple(c * 0.62 for c in _copa_rgb), 0.8, 0.0, "leaf", 2.0),
              mat("CopaClara", tuple(min(1.0, c * 1.35 + 0.02) for c in _copa_rgb), 0.8, 0.0, "leaf", 2.0),
              copa_m, TOPO]
    canopy = [(0, 0, 2.18, 0.72), (0.58, 0.16, 1.90, 0.48),
              (-0.58, -0.10, 1.98, 0.50), (0.16, -0.52, 2.02, 0.46),
              (-0.24, 0.48, 2.28, 0.44), (0.34, 0.42, 2.46, 0.40),
              (-0.38, -0.40, 2.36, 0.38), (0, 0, 2.68, 0.48),
              (0.72, -0.28, 2.18, 0.34), (-0.74, 0.24, 2.22, 0.34),
              (0.10, 0.62, 2.05, 0.33), (-0.08, -0.66, 2.28, 0.33)]
    for i, (x, y, z, sc) in enumerate(canopy):
        sphere("Copa", (x * _copa_f, y * _copa_f, 1.18 + (z - 1.18) * _copa_z),
               (sc * _copa_f, sc * 0.92 * _copa_f, sc * 0.86 * _copa_z),
               greens[i % len(greens)])
    for i in range(26):  # small leaf tufts breaking the smooth outline
        a = rng.uniform(0, 6.28); b = rng.uniform(-0.9, 1.2)
        r = rng.uniform(0.62, 0.92)
        sc = rng.uniform(0.13, 0.22)
        sphere("TufoFolha", (math.cos(a) * r, math.sin(a) * r * 0.9,
                             2.22 + math.sin(b) * 0.62),
               (sc, sc * 0.9, sc * 0.85), greens[rng.randrange(len(greens))])
    # fruits tucked on the canopy surface, with tiny stems
    for i in range(14):
        a = rng.uniform(0, 6.28); b = rng.uniform(-0.6, 0.9)
        r = rng.uniform(0.70, 0.88)
        fx, fy = math.cos(a) * r, math.sin(a) * r * 0.9 - 0.10
        fz = 2.18 + math.sin(b) * 0.58
        sphere("Fruta", (fx, fy, fz), (0.06, 0.06, 0.06), fruta_m)
        cyl("CabinhoFruta", (fx, fy, fz + 0.07), 0.012, 0.05, tronco_m)
    # grass mound with tufts + flowers + stones
    cyl("Grama", (0, 0, 0.03), 0.85, 0.06, greens[1])
    for i in range(14):
        a = rng.uniform(0, 6.28); r = rng.uniform(0.35, 0.78)
        cone("TufoGrama", (math.cos(a) * r, math.sin(a) * r, 0.11),
             0.05, 0.14, greens[2] if i % 2 else greens[1])
    for i in range(8):
        a = i * math.radians(45) + 0.3
        sphere("Florzinha", (math.cos(a) * 0.68, math.sin(a) * 0.68, 0.10),
               (0.045, 0.045, 0.045), EXTRA if i % 2 else BRANCO)
    sphere("Pedra", (0.55, -0.45, 0.08), (0.16, 0.13, 0.09), DETALHE)
    sphere("Pedra2", (-0.62, 0.30, 0.06), (0.11, 0.09, 0.07), DETALHE)
    # rodada 23 arvore: bark grooves + knot, bird nest with eggs,
    # fallen leaves in the canopy tone, mushrooms at the base
    for i in range(6):
        a = i * math.radians(60) + 0.3
        tube("SulcoCasca", (math.cos(a) * 0.185, math.sin(a) * 0.185, 0.18),
             (math.cos(a) * 0.115, math.sin(a) * 0.115, 1.18), 0.014,
             shade_mat("CascaEscuraCor", "tronco", 0.55, "wood",
                       col("regiao_base", (0.16, 0.08, 0.03)), 0.9))
    torus("NoTronco", (0.10, -0.15, 0.78), 0.045, 0.018, tronco_m,
          (math.radians(65), 0, math.radians(-30)))
    torus("NinhoPassaro", (0.48, -0.30, 1.86), 0.13, 0.045, MARROM)
    for dx, dy in ((-0.04, 0.0), (0.05, -0.03), (0.0, 0.05)):
        sphere("OvoNinho", (0.48 + dx, -0.30 + dy, 1.90),
               (0.038, 0.032, 0.045), BRANCO, segments=14, rings=10)
    for i in range(10):
        a = rng.uniform(0, 6.28); r = rng.uniform(0.30, 0.80)
        cyl("FolhaCaida", (math.cos(a) * r, math.sin(a) * r, 0.075),
            rng.uniform(0.05, 0.085), 0.012,
            greens[i % len(greens)], vertices=10)
    for (mx, my) in ((0.34, 0.28), (0.44, 0.20)):
        cyl("PeCogumelo", (mx, my, 0.10), 0.028, 0.09, BRANCO, vertices=12)
        cone("ChapeuCogumelo", (mx, my, 0.17), 0.075, 0.07, VERMELHO,
             vertices=16)

def build_guitarra():
    # acoustic guitar standing, front faces -Y; body/neck/fretboard
    # colors sampled per piece (rodada 11)
    corpo_m = pmat("CorpoGuitarraCor", "corpo", "wood", BASEC, 0.55)
    if SUB == "eletrica":
        # rodada 14: solid offset body with cutaway horn, pickups,
        # tremolo bridge, knobs -- no soundhole/rosette (that is
        # the violao below). Colors sampled per piece.
        braco_e = pmat("BracoEletricaCor", "braco", "wood", TOPO, 0.6)
        escala_e = pmat("EscalaEletricaCor", "escala", "wood", ESCURA)
        corpo_e = pmat("CorpoEletricaCor", "corpo", "paint", corpo_m, 0.3, 0.05)
        profile("CorpoEletrica", [
            (-0.30, 0.06), (0.28, 0.04), (0.50, 0.22), (0.52, 0.52),
            (0.40, 0.82), (0.30, 1.06), (0.10, 1.02), (0.02, 0.80),
            (-0.16, 0.92), (-0.34, 1.18), (-0.30, 1.34), (-0.12, 1.30),
            (-0.10, 1.02), (-0.38, 0.86), (-0.52, 0.55), (-0.48, 0.24)],
            0.085, corpo_e, bevel=0.03, taper=0.9)
        esc = facet_profile("EscudoEletrica", [
            (-0.28, 0.30), (0.30, 0.28), (0.42, 0.55), (0.30, 0.95),
            (0.02, 0.92), (-0.20, 0.70), (-0.36, 0.50)],
            0.012, BRANCO, bevel=0.008, taper=0.96)
        esc.location.y = -0.092
        for i, zz in enumerate((0.92, 0.74, 0.56)):  # 3 single-coil pickups
            box("CaptadorEletrica", (0, -0.115, zz), (0.17, 0.02, 0.045),
                BRANCO if i % 2 == 0 else ESCURA, 0.008,
                rot=(0, math.radians(-6 if i == 2 else 0), 0))
            for k in range(6):
                sphere("PoloCaptador", (-0.125 + k * 0.05, -0.128, zz),
                       (0.011, 0.008, 0.011), CROMO)
        box("PonteEletrica", (0, -0.115, 0.38), (0.19, 0.025, 0.07), CROMO, 0.01)
        tube("AlavancaEletrica", (0.16, -0.13, 0.38), (0.34, -0.20, 0.52),
             0.014, CROMO)
        sphere("PontaAlavanca", (0.35, -0.205, 0.54), (0.025, 0.025, 0.025), BRANCO)
        for i, (kx, kz) in enumerate(((0.34, 0.30), (0.42, 0.44), (0.30, 0.16))):
            cyl("BotaoEletrica", (kx, -0.11, kz), 0.045, 0.04, BRANCO,
                (math.radians(90), 0, 0))
        box("ChaveEletrica", (0.36, -0.11, 0.62), (0.09, 0.015, 0.02), ESCURA,
            0.006, rot=(0, 0, math.radians(-24)))
        # neck + fretboard + 6-in-line headstock
        box("BracoEletrica", (0, -0.01, 1.86), (0.075, 0.055, 0.62), braco_e, 0.018)
        box("EscalaEletrica", (0, -0.075, 1.84), (0.068, 0.02, 0.66), escala_e, 0.008)
        for i in range(10):
            box("TrasteEletrica", (0, -0.098, 1.30 + i * 0.115),
                (0.068, 0.007, 0.010), CROMO, 0.003)
        for i in range(4):
            sphere("MarcadorEletrica", (0, -0.10, 1.48 + i * 0.24),
                   (0.015, 0.007, 0.015), BRANCO)
        box("MaoEletrica", (0.05, -0.01, 2.62), (0.13, 0.045, 0.20), corpo_e,
            0.018, rot=(0, math.radians(-8), 0))
        for i in range(6):
            cyl("TarraxaEletrica", (-0.06 + i * 0.008, 0.02, 2.48 + i * 0.055),
                0.018, 0.06, CROMO, (0, 0, math.radians(90)))
            sphere("BotaoTarraxaEletrica", (-0.11 + i * 0.008, 0.02, 2.48 + i * 0.055),
                   (0.028, 0.02, 0.036), BRANCO)
        for i in range(6):
            x = -0.05 + i * 0.02
            tube("CordaEletrica", (x * 1.7, -0.145, 0.38), (x, -0.105, 2.44),
                 0.0038, CROMO)
        # rodada 24 eletrica: back plate, knob markers, string
        # trees, strap buttons, pickguard screws
        box("TampaTraseiraEletrica", (0.02, 0.092, 0.55), (0.24, 0.010, 0.30),
            BRANCO, 0.01)
        for kx, kz in ((0.34, 0.30), (0.42, 0.44), (0.30, 0.16)):
            raw_box("MarcaBotaoEletrica", (kx, -0.135, kz),
                    (0.008, 0.005, 0.030), ESCURA)
        for i in range(2):
            cyl("GuiaCordaEletrica", (-0.03 + i * 0.06, -0.075, 2.40),
                0.014, 0.03, CROMO, (math.radians(90), 0, 0), vertices=10)
        cyl("BotaoAlcaEletrica", (0.48, 0, 0.30), 0.022, 0.05, CROMO,
            (0, 0, math.radians(90)), vertices=12)
        for px, pz in ((-0.30, 0.38), (0.34, 0.42), (0.24, 0.88),
                       (-0.28, 0.72)):
            cyl("ParafusoEscudoEletrica", (px, -0.108, pz), 0.012, 0.010,
                CROMO, (math.radians(90), 0, 0), vertices=10)
        cyl("JackEletrica", (0.44, -0.06, 0.18), 0.035, 0.03, CROMO,
            (math.radians(90), 0, 0))
        return
    braco_m = pmat("BracoGuitarraCor", "braco", "wood", TOPO, 0.6)
    escala_m = pmat("EscalaCor", "escala", "wood", ESCURA)
    # figure-8 body: wide lower bout, pinched waist, smaller upper bout
    sphere("CorpoBaixo", (0, 0, 0.50), (0.52, 0.17, 0.50), corpo_m)
    sphere("CorpoAlto", (0, 0, 1.14), (0.39, 0.16, 0.38), corpo_m)
    sphere("Cintura", (0, 0, 0.84), (0.40, 0.165, 0.30), corpo_m)
    sphere("TampoBaixo", (0, -0.09, 0.50), (0.48, 0.10, 0.46), corpo_m)
    sphere("TampoAlto", (0, -0.09, 1.14), (0.35, 0.095, 0.34), corpo_m)
    sphere("TampoCintura", (0, -0.09, 0.84), (0.36, 0.10, 0.27), corpo_m)
    cyl("BocaViolao", (0, -0.185, 1.10), 0.155, 0.05, ESCURA, (math.radians(90), 0, 0))
    torus("Roseta", (0, -0.20, 1.10), 0.185, 0.026, DETALHE, (math.radians(90), 0, 0))
    torus("RosetaInterna", (0, -0.20, 1.10), 0.155, 0.012, EXTRA, (math.radians(90), 0, 0))
    sphere("Escudo", (0.22, -0.175, 0.86), (0.15, 0.025, 0.20), SECUNDARIA)
    box("Cavalete", (0, -0.20, 0.52), (0.20, 0.03, 0.055), ESCURA, 0.01)
    box("Rastilho", (0, -0.215, 0.545), (0.16, 0.012, 0.014), BRANCO, 0.004)
    for i in range(6):
        sphere("PinoCorda", (-0.10 + i * 0.04, -0.225, 0.50), (0.014, 0.014, 0.014), BRANCO)
    # neck heel joining body + neck + fretboard + frets + headstock
    sphere("SaltoBraco", (0, 0.02, 1.42), (0.10, 0.10, 0.14), braco_m)
    box("BracoViolao", (0, -0.02, 1.92), (0.082, 0.065, 0.56), braco_m, 0.02)
    box("Escala", (0, -0.095, 1.90), (0.072, 0.022, 0.60), escala_m, 0.01)
    box("EscalaCorpo", (0, -0.16, 1.36), (0.072, 0.02, 0.10), escala_m, 0.008)
    for i in range(9):
        box("Traste", (0, -0.118, 1.44 + i * 0.11), (0.072, 0.008, 0.011), CROMO, 0.003)
    for i in range(4):
        sphere("Marcador", (0, -0.12, 1.58 + i * 0.22), (0.017, 0.008, 0.017), BRANCO)
    box("Pestana", (0, -0.10, 2.46), (0.075, 0.02, 0.016), BRANCO, 0.004)
    box("MaoViolao", (0, 0.0, 2.66), (0.105, 0.055, 0.19), braco_m, 0.02,
        rot=(math.radians(-10), 0, 0))
    box("MaoFrente", (0, -0.055, 2.66), (0.09, 0.015, 0.17), SECUNDARIA, 0.008,
        rot=(math.radians(-10), 0, 0))
    for i in range(3):
        for sg in (1, -1):
            cyl("Tarraxa", (sg * 0.13, 0.0, 2.54 + i * 0.12), 0.02, 0.07, CROMO,
                (0, 0, math.radians(90)))
            sphere("BotaoTarraxa", (sg * 0.185, 0.0, 2.54 + i * 0.12),
                   (0.032, 0.024, 0.042), BRANCO)
    for i in range(6):
        x = -0.055 + i * 0.022
        tube("Corda", (x * 1.6, -0.23, 0.52), (x, -0.13, 2.46), 0.0042, CROMO)
    # rodada 24 violao: binding lines on the body edge, side fret
    # markers, pickguard screws, endpin jack
    for sy in (0.175, -0.175):
        tube("FileteCorpoViolao", (-0.42, sy, 0.30), (0.42, sy, 0.30),
             0.010, DETALHE)
        tube("FileteCorpoViolaoAlto", (-0.30, sy * 0.92, 1.34),
             (0.30, sy * 0.92, 1.34), 0.010, DETALHE)
    for i in range(4):
        sphere("MarcadorLateralViolao", (0.082, -0.05, 1.58 + i * 0.22),
               (0.010, 0.014, 0.014), BRANCO, segments=10, rings=6)
    for px, pz in ((0.12, 0.98), (0.32, 0.78), (0.16, 0.72)):
        cyl("ParafusoEscudoViolao", (px, -0.198, pz), 0.011, 0.010, CROMO,
            (math.radians(90), 0, 0), vertices=10)
    cyl("JackViolao", (0, 0, -0.02), 0.030, 0.06, CROMO, vertices=12)
    cyl("BotaoAlca", (0, 0, 0.02), 0.028, 0.05, DETALHE)

# ---- rodada 5: new categories (caminhao/onibus, trem, helicoptero,
# foguete, sofa, tenis) + animal peixe/cavalo branches ----
def _wheel_v(x, y, z, r, width=0.09):
    torus("PneuVeiculo", (x, y, z), r - 0.04, 0.05, ESCURA,
          (math.radians(90), 0, 0))
    cyl("DiscoVeiculo", (x, y, z), r * 0.62, width, ESCURA,
        (math.radians(90), 0, 0))
    torus("AroVeiculo", (x, y + (0.045 if y > 0 else -0.045), z),
          r * 0.55, 0.024, CROMO, (math.radians(90), 0, 0))
    cyl("CuboVeiculo", (x, y + (0.05 if y > 0 else -0.05), z), 0.045,
        0.05, CROMO, (math.radians(90), 0, 0))
    for i in range(6):
        a = i * math.radians(60)
        cyl("ParafusoVeiculo",
            (x + math.cos(a) * r * 0.34,
             y + (0.055 if y > 0 else -0.055), z + math.sin(a) * r * 0.34),
            0.014, 0.02, ESCURA, (math.radians(90), 0, 0))


def build_caminhao():
    body = pmat("CarroceriaCor", "carroceria", "paint", PRINCIPAL, 0.3, 0.05)
    glass = pmat("VidroCor", "vidro", "glass", VIDRO, 0.08, 0.6)
    head_m = pmat("FarolCor", "farol", "glass", BRANCO, 0.2)
    faixa_m = pmat("FaixaCaminhaoCor", "faixa", "paint", EXTRA, 0.35, 0.05)
    bau_m = pmat("BauCor", "bau", "paint",
                 mat("BauRegiao", col("regiao_esquerda",
                     col("principal", (0.8, 0.8, 0.8))), 0.4, 0.05, "paint", 2.0),
                 0.4, 0.05)
    cabine_m = pmat("CabineCaminhaoCor", "cabine", "paint", body, 0.3, 0.05)
    L = 2.7
    wr = clamp(MED.get("roda_dir", {}).get("diam_w", 0.17) * L / 2, 0.19, 0.30)
    wx_f = clamp((MED.get("roda_dir", {}).get("cx", 0.82) - 0.5) * L, 0.75, 1.12)
    wx_r = clamp((MED.get("roda_esq", {}).get("cx", 0.18) - 0.5) * L, -1.12, -0.70)
    if SUB == "onibus":
        # one tall rounded box, window row, windshield, door, stripe
        # rodada 14: fuller body (less van-round) and paint lightened
        # -- the flank away from the key light rendered a stop dark
        # rodada 15 measured: 1.45 over-lit the lit face
        # (74,148,239 vs entrada 30,110,190) while the shaded
        # flank stayed dark -- 1.22 lands both closer
        body = shade_mat("OnibusCor", "carroceria", 1.22, "paint",
                         col("principal", (0.05, 0.2, 0.6)), 0.32, 0.05)
        soft_box("OnibusCorpo", (0, 0, 0.86), (L / 2, 0.47, 0.58), body, power=0.74)
        soft_box("OnibusTeto", (0, 0, 1.42), (L / 2 - 0.08, 0.42, 0.06), body, power=0.7)
        box("OnibusSaia", (0, 0, 0.30), (L / 2 - 0.04, 0.475, 0.10),
            shade_mat("OnibusSaiaCor", "carroceria", 0.62, "paint",
                      col("principal", (0.05, 0.2, 0.6)), 0.5), 0.03)
        for sy in (0.478, -0.478):
            for i in range(6):
                box("JanelaOnibus", (-1.02 + i * 0.40, sy, 1.10),
                    (0.16, 0.012, 0.22), glass, 0.02)
            box("FaixaOnibus", (0, sy, 0.66), (L / 2 - 0.10, 0.012, 0.06), faixa_m, 0.01)
            box("PortaOnibus", (1.02, sy, 0.72), (0.17, 0.014, 0.42), glass, 0.015)
        box("ParaBrisaOnibus", (L / 2 - 0.015, 0, 1.10), (0.03, 0.40, 0.30), glass, 0.02)
        box("GradeOnibus", (L / 2 - 0.01, 0, 0.52), (0.035, 0.30, 0.16), ESCURA, 0.02)
        for sy in (0.33, -0.33):
            soft_box("FarolOnibus", (L / 2 - 0.01, sy, 0.52), (0.035, 0.10, 0.075), head_m)
            soft_box("LanternaOnibus", (-L / 2 + 0.01, sy, 0.62), (0.035, 0.09, 0.16), VERMELHO)
            tube("HasteRetrovisorOnibus", (L / 2 - 0.12, sy * 1.25, 1.28),
                 (L / 2 + 0.02, sy * 1.45, 1.22), 0.02, ESCURA)
            soft_box("RetrovisorOnibus", (L / 2 + 0.03, sy * 1.48, 1.14),
                     (0.035, 0.03, 0.11), ESCURA)
        box("PlacaOnibus", (L / 2 + 0.01, 0, 0.30), (0.015, 0.15, 0.05), BRANCO, 0.005)
        for sx in (wx_f, wx_r):
            for sy in (0.46, -0.46):
                arc_panel("ArcoRodaOnibus", (sx, sy * 1.03, wr), wr + 0.04,
                          0.06, 0.03, -10, 190, body)
                _wheel_v(sx, sy, wr, wr)
        # rodada 21 onibus: destination display, wipers, luggage
        # doors, side markers, roof AC pod, exhaust
        box("LetreiroOnibus", (L / 2 - 0.01, 0, 1.40), (0.025, 0.34, 0.07),
            ESCURA, 0.008)
        for i in range(7):
            sphere("PontoLetreiro", (L / 2 + 0.008, -0.24 + i * 0.08, 1.40),
                   (0.012, 0.022, 0.022), AMBAR, segments=10, rings=6)
        for sy in (0.20, -0.20):
            tube("LimpadorOnibus", (L / 2 + 0.02, sy, 0.84),
                 (L / 2 + 0.02, sy * 0.35, 1.18), 0.010, ESCURA)
        _bag_m = shade_mat("BagagemCor", "carroceria", 0.88, "paint",
                           col("principal", (0.05, 0.2, 0.6)), 0.45)
        for sy in (0.482, -0.482):
            for _lx in (-0.72, 0.05):
                box("PortaBagagem", (_lx, sy, 0.42), (0.34, 0.008, 0.16),
                    _bag_m, 0.01)
                box("PuxadorBagagem", (_lx, sy * 1.012, 0.50),
                    (0.07, 0.010, 0.018), ESCURA, 0.005)
            for _mx in (-1.22, 0.0, 1.22):
                sphere("LuzLateralOnibus", (_mx, sy, 0.58),
                       (0.028, 0.014, 0.028), AMBAR, segments=10, rings=6)
        box("ArCondicionadoOnibus", (-0.25, 0, 1.49), (0.70, 0.26, 0.035),
            shade_mat("ArCondOnibusCor", "carroceria", 0.82, "paint",
                      col("principal", (0.05, 0.2, 0.6)), 0.5), 0.02)
        cyl("EscapeOnibus", (-L / 2 - 0.04, -0.30, 0.28), 0.035, 0.16,
            ESCURA, (0, math.radians(90), 0))
    else:  # bau: cargo box + separate lower cab
        box("BauCarga", (-0.42, 0, 0.98), (0.92, 0.48, 0.60), bau_m, 0.035)
        # rodada 14: ribs/roof/rear door in shades of the cargo box
        # itself -- SECUNDARIA sampled as the cab colour painted
        # red stripes + red roof on a plain white box
        bau_shade = shade_mat("BauSombraCor", "bau", 0.80, "paint",
                              col("principal", (0.8, 0.8, 0.8)), 0.45, 0.05)
        box("BauTeto", (-0.42, 0, 1.60), (0.94, 0.50, 0.035), bau_shade, 0.015)
        for sy in (0.487, -0.487):
            for i in range(7):  # cargo panel ribs
                box("NervoBau", (-1.22 + i * 0.27, sy, 0.98),
                    (0.018, 0.010, 0.54), bau_shade, 0.006)
        box("PortaBau", (-1.36, 0, 0.98), (0.03, 0.44, 0.56), bau_shade, 0.02)
        box("PortaBauLinha", (-1.385, 0, 0.98), (0.012, 0.012, 0.52), ESCURA, 0.004)
        # cab: profile with sloped windshield + hood step
        profile("CabineCaminhao", [
            (0.52, 0.30), (0.52, 1.28), (0.72, 1.36), (1.02, 1.34),
            (1.22, 0.92), (1.34, 0.88), (1.36, 0.34), (1.10, 0.26),
            (0.72, 0.26)], 0.44, cabine_m,
            bevel=0.04, taper=0.88)
        for sy in (0.45, -0.45):
            box("JanelaCabine", (0.86, sy, 1.12), (0.24, 0.012, 0.17), glass, 0.02)
            box("LinhaPortaCaminhao", (0.62, sy * 1.01, 0.72),
                (0.012, 0.008, 0.40), ESCURA, 0.004)
            box("MacanetaCaminhao", (0.70, sy * 1.02, 0.92),
                (0.06, 0.012, 0.018), CROMO, 0.006)
            tube("HasteRetrovisorCaminhao", (1.10, sy * 0.95, 1.22),
                 (1.22, sy * 1.18, 1.18), 0.018, ESCURA)
            soft_box("RetrovisorCaminhao", (1.23, sy * 1.20, 1.10),
                     (0.035, 0.028, 0.10), ESCURA)
            box("EstriboCaminhao", (0.82, sy * 1.06, 0.34),
                (0.26, 0.05, 0.025), ESCURA, 0.01)
        box("ParaBrisaCaminhao", (1.14, 0, 1.13), (0.035, 0.38, 0.22), glass,
            0.015, rot=(0, math.radians(-24), 0))
        box("GradeCaminhao", (1.36, 0, 0.58), (0.04, 0.32, 0.20), ESCURA, 0.02)
        for dz in (-0.06, 0.0, 0.06):
            box("GradeFileteCaminhao", (1.39, 0, 0.58 + dz),
                (0.015, 0.29, 0.016), CROMO, 0.005)
        for sy in (0.34, -0.34):
            soft_box("FarolCaminhao", (1.36, sy, 0.62), (0.04, 0.09, 0.07), head_m)
            soft_box("LanternaCaminhao", (-1.37, sy, 0.48), (0.03, 0.08, 0.10), VERMELHO)
        box("ParaChoqueCaminhao", (1.34, 0, 0.30), (0.07, 0.46, 0.08), SECUNDARIA, 0.02)
        box("PlacaCaminhao", (1.42, 0, 0.30), (0.012, 0.15, 0.05), BRANCO, 0.005)
        box("ChassiCaminhao", (0, 0, 0.34), (1.30, 0.36, 0.07), ESCURA, 0.02)
        cyl("TanqueCombustivel", (0.30, 0.42, 0.42), 0.14, 0.55, CROMO,
            (0, math.radians(90), 0))
        for sx in (wx_f, wx_r, wx_r + 0.52):
            for sy in (0.46, -0.46):
                _wheel_v(sx, sy, wr, wr)
        for sy in (0.46, -0.46):
            box("ParaBarro", (wx_r - wr - 0.06, sy, 0.28),
                (0.025, 0.10, 0.24), ESCURA, 0.01)
        # rodada 21 bau: rear hinges/handles, reflective strips in
        # the sampled faixa colour, sun visor, wipers, air horns,
        # exhaust stack, tank straps (onibus branch untouched)
        for sy in (0.38, -0.38):
            for _hz in (0.62, 0.98, 1.34):
                box("DobradiçaBau".replace("ç", "c"), (-1.40, sy, _hz),
                    (0.025, 0.05, 0.09), CROMO, 0.008)
            tube("TrincoBau", (-1.41, sy * 0.35, 0.60),
                 (-1.41, sy * 0.35, 1.36), 0.016, CROMO)
        for sy in (0.492, -0.492):
            box("FaixaRefletivaBau", (-0.42, sy, 0.50), (0.88, 0.008, 0.045),
                faixa_m, 0.006)
            box("FaixaBauAlta", (-0.42, sy, 1.18), (0.88, 0.008, 0.07),
                faixa_m, 0.006)
            box("LogoBau", (-0.42, sy * 1.01, 0.88), (0.30, 0.006, 0.16),
                faixa_m, 0.006)
            box("FaixaRefletivaCabine", (0.92, sy * 0.93, 0.48),
                (0.40, 0.008, 0.04), faixa_m, 0.006)
        box("QuebraSolCaminhao", (1.20, 0, 1.36), (0.09, 0.38, 0.018),
            cabine_m, 0.01, rot=(0, math.radians(-14), 0))
        for sy in (0.19, -0.19):
            tube("LimpadorCaminhao", (1.30, sy, 0.94),
                 (1.22, sy * 0.4, 1.24), 0.010, ESCURA)
            cyl("BuzinaAr", (0.78, sy, 1.42), 0.035, 0.30, CROMO,
                (0, math.radians(90), 0), r2=0.055)
        cyl("EscapamentoVertical", (0.46, -0.50, 0.95), 0.045, 1.15, CROMO)
        for _tx in (0.12, 0.48):
            torus("CintaTanque", (_tx, 0.42, 0.42), 0.145, 0.016, ESCURA,
                  (0, math.radians(90), 0))

    if SUB != "onibus":
        # rodada 33: bau de verdade -- porta traseira bipartida com
        # dobradicas/trancas, para-barro, tanque lateral, escada
        for sy in (0.24, -0.24):
            box("PortaTraseiraBau", (-L / 2 - 0.012, sy, 0.92),
                (0.018, 0.23, 0.52), bau_m, 0.01)
            for _hz in (0.55, 0.92, 1.29):
                box("DobradicaBau", (-L / 2 - 0.028, sy * 1.92, _hz),
                    (0.02, 0.035, 0.07), ESCURA, 0.006)
            tube("TrancaBau", (-L / 2 - 0.035, sy * 0.18, 0.55),
                 (-L / 2 - 0.035, sy * 0.18, 1.30), 0.014, CROMO)
            box("ParaBarroCaminhao", (wx_r - wr - 0.04, sy * 1.85, 0.22),
                (0.025, 0.13, 0.20), ESCURA, 0.008)
            sphere("LuzTraseiraCaminhao", (-L / 2 - 0.03, sy * 1.80, 0.42),
                   (0.025, 0.045, 0.045), VERMELHO, segments=10, rings=6)
        cyl("TanqueLateralCaminhao", (0.30, 0.42, 0.42), 0.145, 0.62,
            CROMO, (0, math.radians(90), 0))
        for i in range(3):
            box("DegrauEscadaCaminhao", (0.62, 0.50, 0.18 + i * 0.17),
                (0.16, 0.03, 0.025), ESCURA, 0.006)
    padrao_flancos(-L / 2 + 0.15, L / 2 - 0.15, 0.492, 0.45, 1.25)


def build_trem():
    body = pmat("VagaoCor", "carroceria", "paint",
                mat("VagaoPrincipal", col("principal", (0.8, 0.8, 0.8)),
                    0.3, 0.05, "paint", 2.0), 0.3, 0.05)
    # white wagon + red stripe: carroceria sampled the stripe, so
    # body follows principal when it is bright and faixa the stripe
    _pr = col("principal", (0.8, 0.8, 0.8))
    if sum(_pr) > 1.5:
        body = mat("VagaoCorClara", _pr, 0.3, 0.05, "paint", 2.0)
    glass = pmat("VidroCor", "vidro", "glass", VIDRO, 0.08, 0.6)
    head_m = pmat("FarolCor", "farol", "glass", BRANCO, 0.2)
    faixa_m = pmat("FaixaTremCor", "faixa", "paint", SECUNDARIA, 0.32, 0.05)
    _nwin = int(clamp(round(DET.get("janelas_fileira", 14) / 2), 5, 9))
    L = 3.0
    soft_box("Vagao", (0, 0, 0.88), (L / 2, 0.46, 0.52), body, power=0.66)
    soft_box("TetoTrem", (0, 0, 1.40), (L / 2 - 0.10, 0.40, 0.07), mat("TetoTremCor", (0.45,0.47,0.5), 0.5, 0.2, "metal", 1.0), power=0.6)
    box("SaiaTrem", (0, 0, 0.40), (L / 2 - 0.05, 0.47, 0.10), ESCURA, 0.03)
    for sy in (0.468, -0.468):
        for i in range(_nwin):
            box("JanelaTrem", (-1.20 + i * (2.40 / max(1, _nwin - 1)), sy, 1.05),
                (0.145, 0.012, 0.19), glass, 0.025)
        box("FaixaTrem", (0, sy, 0.68), (L / 2 - 0.08, 0.012, 0.09), faixa_m, 0.01)
        box("FaixaTremTopo", (0, sy, 1.32), (L / 2 - 0.08, 0.012, 0.055), faixa_m, 0.01)
        for dx in (-0.62, 0.62):  # sliding doors with windows
            # door leaf = wagon shade (SECUNDARIA was the stripe
            # colour: white doors on red / red doors on white)
            box("PortaTrem", (dx, sy, 0.82), (0.19, 0.014, 0.44),
                shade_mat("PortaTremCor", "carroceria", 0.88, "paint",
                          col("principal", (0.8, 0.8, 0.8)), 0.35, 0.05), 0.015)
            box("PortaTremJanela", (dx, sy * 1.005, 1.02),
                (0.13, 0.010, 0.16), glass, 0.02)
            box("PortaTremLinha", (dx, sy * 1.01, 0.82),
                (0.010, 0.008, 0.42), ESCURA, 0.004)
    box("ParaBrisaTrem", (L / 2 - 0.02, 0, 1.08), (0.035, 0.36, 0.26), glass, 0.02)
    box("FrenteTrem", (L / 2 - 0.01, 0, 0.62), (0.04, 0.42, 0.30), faixa_m, 0.02)
    for sy in (0.28, -0.28):
        cyl("FarolTrem", (L / 2 + 0.02, sy, 0.72), 0.065, 0.04, head_m,
            (0, math.radians(90), 0))
        cyl("LanternaTrem", (-L / 2 - 0.01, sy, 0.72), 0.05, 0.04, VERMELHO,
            (0, math.radians(90), 0))
    box("EngateTrem", (L / 2 + 0.10, 0, 0.38), (0.12, 0.07, 0.07), ESCURA, 0.02)
    # pantograph on the roof
    for sx in (-0.28, 0.28):
        tube("Pantografo", (sx, -0.20, 1.46), (0, 0, 1.72), 0.018, ESCURA)
        tube("Pantografo", (sx, 0.20, 1.46), (0, 0, 1.72), 0.018, ESCURA)
    tube("PantografoTopo", (0, -0.34, 1.74), (0, 0.34, 1.74), 0.02, ESCURA)
    for i in range(3):
        box("ArCondicionadoTrem", (-0.9 + i * 0.9, 0, 1.49),
            (0.26, 0.22, 0.035),
            mat("ArCondTremCor", (0.42, 0.44, 0.47), 0.55, 0.2, "metal", 1.0), 0.02)
    # bogies: frame + 2 axles each, steel wheels
    for bx in (0.95, -0.95):
        box("TruqueTrem", (bx, 0, 0.30), (0.42, 0.40, 0.09), ESCURA, 0.02)
        for dx in (-0.26, 0.26):
            cyl("EixoTrem", (bx + dx, 0, 0.19), 0.035, 0.86, CROMO,
                (math.radians(90), 0, 0))
            for sy in (0.42, -0.42):
                cyl("RodaTrem", (bx + dx, sy, 0.19), 0.19, 0.07, ESCURA,
                    (math.radians(90), 0, 0))
                torus("AroRodaTrem", (bx + dx, sy * 1.09, 0.19), 0.12, 0.02,
                      CROMO, (math.radians(90), 0, 0))

    # rodada 21 trem: destination display, wipers, door buttons,
    # pantograph insulators, coupler hoses, bogie springs, vents
    box("LetreiroTrem", (L / 2 + 0.01, 0, 1.36), (0.025, 0.30, 0.065),
        ESCURA, 0.008)
    for i in range(6):
        sphere("PontoLetreiroTrem", (L / 2 + 0.028, -0.20 + i * 0.08, 1.36),
               (0.012, 0.022, 0.022), AMBAR, segments=10, rings=6)
    for sy in (0.18, -0.18):
        tube("LimpadorTrem", (L / 2 + 0.03, sy, 0.86),
             (L / 2 + 0.03, sy * 0.3, 1.22), 0.010, ESCURA)
        torus("AroFarolTrem", (L / 2 + 0.045, sy * 1.55, 0.72), 0.068,
              0.014, CROMO, (0, math.radians(90), 0))
    for sy in (0.478, -0.478):
        for dx in (-0.62, 0.62):
            sphere("BotaoPortaTrem", (dx + 0.24, sy, 0.92),
                   (0.026, 0.012, 0.026), VERDE_CLARO, segments=10, rings=6)
        for _vx in (-1.25, 1.25):
            for i in range(3):
                box("RespiroSaiaTrem", (_vx, sy, 0.36 + i * 0.055),
                    (0.14, 0.008, 0.018), ESCURA, 0.004)
    for sx in (-0.28, 0.28):
        for sy in (0.20, -0.20):
            cyl("IsoladorPantografo", (sx, sy, 1.48), 0.030, 0.07, VERMELHO)
    for sy in (0.16, -0.16):
        tube("MangueiraEngate", (L / 2 + 0.06, sy, 0.52),
             (L / 2 + 0.16, sy * 0.5, 0.30), 0.020, ESCURA)
    for bx in (0.95, -0.95):
        for dx in (-0.26, 0.26):
            for sy in (0.44, -0.44):
                cyl("MolaTruque", (bx + dx, sy, 0.34), 0.045, 0.12, DETALHE)


    # rodada 33: metro x trem -- faixa de seguranca, farol e
    # letreiro de destino na frente, faixa de seguranca na porta
    if SUB == "metro":
        # pantografo ja existe no builder; metro ganha faixa de
        # seguranca amarela na base das portas
        for sy in (0.482, -0.482):
            box("FaixaSegurancaMetro", (0, sy, 0.50), (1.05, 0.008, 0.045),
                AMBAR, 0.005)
    else:
        cyl("FarolTrem", (L / 2 + 0.03, 0, 1.18), 0.075, 0.06, BRANCO,
            (0, math.radians(90), 0))
        box("GradeFarolTrem", (L / 2 + 0.065, 0, 1.18), (0.012, 0.09, 0.09),
            ESCURA, 0.006)
    box("LetreiroDestinoTrem", (L / 2 + 0.015, 0, 1.38),
        (0.025, 0.30, 0.07), ESCURA, 0.008)
    for i in range(6):
        sphere("PontoLetreiroTrem", (L / 2 + 0.032, -0.20 + i * 0.08, 1.38),
               (0.012, 0.022, 0.022), AMBAR, segments=10, rings=6)


def build_helicoptero():
    cabin_m = pmat("CabineCor", "cabine", "paint", PRINCIPAL, 0.28, 0.05)
    glass = pmat("VidroCor", "vidro", "glass", VIDRO, 0.08, 0.6)
    # cabin: egg profile, glass nose, engine deck
    profile("CabineHelicoptero", [
        (-0.72, 0.58), (-0.78, 1.02), (-0.48, 1.40), (0.22, 1.50),
        (0.68, 1.28), (0.84, 0.92), (0.72, 0.56), (0.20, 0.42),
        (-0.42, 0.44)], 0.40, cabin_m, bevel=0.05, taper=0.86)
    profile("VidroHelicoptero", [
        (0.18, 0.78), (0.30, 1.38), (0.62, 1.26), (0.80, 0.94),
        (0.66, 0.66), (0.34, 0.62)], 0.345, glass, bevel=0.04, taper=0.84)
    soft_box("MotorHelicoptero", (-0.18, 0, 1.52), (0.42, 0.30, 0.12),
             SECUNDARIA, power=0.6)
    for sy in (0.20, -0.20):
        cyl("EscapamentoHelicoptero", (-0.58, sy, 1.50), 0.065, 0.22, ESCURA,
            (0, math.radians(90), 0))
        box("PortaHelicoptero", (-0.12, sy * 2.02, 0.98),
            (0.30, 0.010, 0.42), cabin_m, 0.02)
        box("PortaHelicopteroLinha", (-0.42, sy * 2.04, 0.98),
            (0.012, 0.008, 0.40), ESCURA, 0.004)
        box("JanelaHelicoptero", (-0.05, sy * 2.04, 1.16),
            (0.22, 0.010, 0.17), glass, 0.02)
        box("FaixaHelicoptero", (0.02, sy * 2.03, 0.66),
            (0.52, 0.012, 0.07), SECUNDARIA, 0.01)
    # tail boom + fin + tail rotor + stabilizer
    tube("CaudaHelicoptero", (-0.50, 0, 1.02), (-1.72, 0, 1.18), 0.13,
         cabin_m, r2=0.055)
    profile("LemeHelicoptero", [
        (-1.86, 0.82), (-1.80, 1.52), (-1.62, 1.56), (-1.58, 1.16),
        (-1.64, 0.84)], 0.035, SECUNDARIA, bevel=0.02, taper=0.9)
    flat_panel("EstabilizadorHelicoptero",
               [(-1.55, -0.42), (-1.28, -0.40), (-1.30, 0.40), (-1.55, 0.42)],
               1.06, 0.035, cabin_m, bevel=0.012)
    cyl("EixoRotorCauda", (-1.72, 0.07, 1.20), 0.045, 0.12, ESCURA,
        (math.radians(90), 0, 0))
    for i in range(2):
        box("PaRotorCauda", (-1.72, 0.14, 1.20), (0.045, 0.012, 0.30),
            ESCURA, 0.008, rot=(math.radians(90 * i + 25), 0, 0))
    # main rotor: mast, hub, 4 long blades with colored tips
    cyl("MastroRotor", (-0.05, 0, 1.68), 0.045, 0.22, ESCURA)
    sphere("CuboRotor", (-0.05, 0, 1.80), (0.11, 0.11, 0.07), SECUNDARIA)
    for i in range(4):
        a = math.radians(22 + i * 90)
        dx, dy = math.cos(a), math.sin(a)
        box("PaRotor", (-0.05 + dx * 0.95, dy * 0.95, 1.82),
            (0.95, 0.065, 0.014), ESCURA, 0.008, rot=(0, 0, a))
        box("PontaPaRotor", (-0.05 + dx * 1.82, dy * 1.82, 1.82),
            (0.10, 0.068, 0.016), cabin_m, 0.008, rot=(0, 0, a))
    # skids with struts
    for sy in (0.42, -0.42):
        tube("PatimHelicoptero", (-0.72, sy, 0.10), (0.72, sy, 0.10),
             0.032, ESCURA)
        tube("PatimPonta", (0.72, sy, 0.10), (0.92, sy, 0.24), 0.030, ESCURA)
        for sx in (-0.42, 0.42):
            tube("SuportePatim", (sx, sy * 0.55, 0.48), (sx, sy, 0.12),
                 0.028, SECUNDARIA)
    cyl("FarolHelicoptero", (0.80, 0, 0.72), 0.06, 0.05, BRANCO,
        (0, math.radians(90), 0))
    # rodada 21 heli: wire cutters, pitot, wipers, handles, steps,
    # intake slats, hoist arm, rotor pitch links, beacon
    box("CortaFioTopo", (0.52, 0, 1.52), (0.16, 0.018, 0.10), ESCURA,
        0.006, rot=(0, math.radians(-28), 0))
    box("CortaFioBase", (0.62, 0, 0.44), (0.14, 0.018, 0.09), ESCURA,
        0.006, rot=(0, math.radians(28), 0))
    tube("PitotHeli", (0.82, 0.18, 0.88), (1.05, 0.22, 0.88), 0.010, CROMO)
    for sy in (0.41, -0.41):
        tube("LimpadorHeli", (0.74, sy * 0.55, 0.80),
             (0.58, sy * 0.30, 1.20), 0.009, ESCURA)
        box("MacanetaHeli", (0.12, sy, 0.98), (0.09, 0.012, 0.022),
            CROMO, 0.006)
        box("DegrauHeli", (-0.05, sy * 1.12, 0.40), (0.24, 0.07, 0.025),
            ESCURA, 0.008)
        for i in range(4):
            box("GradeAdmissaoHeli", (-0.30 + i * 0.11, sy * 0.78, 1.54),
                (0.035, 0.010, 0.07), ESCURA, 0.004)
    tube("GuinchoResgate", (-0.05, 0.40, 1.42), (-0.05, 0.72, 1.46),
         0.022, SECUNDARIA)
    tube("CaboGuincho", (-0.05, 0.72, 1.46), (-0.05, 0.72, 1.10),
         0.008, ESCURA)
    sphere("GanchoGuincho", (-0.05, 0.72, 1.08), (0.030, 0.030, 0.040),
           AMBAR)
    for i in range(4):
        _a = math.radians(22 + i * 90)
        tube("HastePasso", (-0.05 + math.cos(_a) * 0.16,
                            math.sin(_a) * 0.16, 1.66),
             (-0.05 + math.cos(_a) * 0.30, math.sin(_a) * 0.30, 1.80),
             0.010, CROMO)
    sphere("BeaconHeli", (-1.70, 0, 1.58), (0.035, 0.035, 0.035), VERMELHO)
    padrao_flancos(-0.55, 0.62, 0.412, 0.55, 1.35)


def build_foguete():
    body_m = pmat("CorpoCor", "corpo", "paint", BRANCO, 0.3, 0.05)
    fin_m = pmat("AletaCor", "aleta", "paint", EXTRA, 0.35, 0.05)
    win_m = pmat("JanelaCor", "janela", "glass", VIDRO, 0.1, 0.5)
    # lathed body: rounded base, straight tube, ogive nose
    lathe("CorpoFoguete", (0, 0, 0), [
        (0.001, 0.42), (0.30, 0.42), (0.38, 0.55), (0.40, 0.90),
        (0.40, 1.85), (0.37, 2.20), (0.28, 2.52), (0.15, 2.78),
        (0.001, 2.95)], body_m, segments=36)
    lathe("BicoFoguete", (0, 0, 0), [
        (0.365, 2.18), (0.285, 2.52), (0.155, 2.78), (0.001, 2.95)],
        fin_m, segments=36)
    torus("AnelFoguete", (0, 0, 1.02), 0.405, 0.035, fin_m)
    torus("AnelFogueteTopo", (0, 0, 2.02), 0.40, 0.028, SECUNDARIA)
    # porthole with rim + bolts, front (-Y)
    torus("AroJanelaFoguete", (0, -0.385, 1.72), 0.165, 0.035, CROMO,
          (math.radians(90), 0, 0))
    cyl("JanelaFoguete", (0, -0.39, 1.72), 0.15, 0.05, win_m,
        (math.radians(90), 0, 0))
    sphere("BrilhoJanelaFoguete", (-0.05, -0.425, 1.79),
           (0.045, 0.015, 0.045), BRANCO)
    for i in range(8):
        a = i * math.radians(45)
        sphere("ParafusoJanela", (math.cos(a) * 0.205, -0.40,
                                  1.72 + math.sin(a) * 0.205),
               (0.018, 0.018, 0.018), ESCURA)
    # fins: 3 swept panels with rounded tips
    for i in range(3):
        a = math.radians(90 + i * 120)
        dx, dy = math.cos(a), math.sin(a)
        fin = profile("AletaFoguete", [
            (0.30, 1.18), (0.72, 0.62), (0.78, 0.40), (0.34, 0.42)],
            0.035, fin_m, bevel=0.02, taper=0.9)
        fin.rotation_euler = (0, 0, a)
        sphere("PontaAleta", (dx * 0.74, dy * 0.74, 0.48),
               (0.07, 0.07, 0.10), SECUNDARIA)
    # engine nozzle + flame
    lathe("BocalFoguete", (0, 0, 0), [
        (0.16, 0.46), (0.20, 0.34), (0.27, 0.20), (0.29, 0.14)],
        ESCURA, segments=28)
    cone("ChamaFoguete", (0, 0, -0.08), 0.20, 0.52,
         mat("ChamaLaranja", (0.95, 0.38, 0.03), 0.5, 0.0, "plastic", 1.0),
         (math.radians(180), 0, 0))
    cone("ChamaFogueteCentro", (0, 0, -0.02), 0.11, 0.40,
         mat("ChamaAmarela", (0.98, 0.72, 0.08), 0.5, 0.0, "plastic", 1.0),
         (math.radians(180), 0, 0))
    for i in range(6):  # rivet ring
        a = i * math.radians(60)
        sphere("RebiteFoguete", (math.cos(a) * 0.405, math.sin(a) * 0.405, 1.30),
               (0.02, 0.02, 0.02), CROMO)
    # rodada 21 foguete: panel rings, hatch, ladder, cable raceway,
    # RCS thrusters, vents, flag stripe in the sampled fin colour
    for _rz in (0.72, 1.62, 1.92):
        torus("VincoPainelFoguete", (0, 0, _rz), 0.402, 0.010, DETALHE)
    box("EscotilhaFoguete", (0, -0.395, 1.28), (0.17, 0.018, 0.24),
        shade_mat("EscotilhaCor", "corpo", 0.82, "paint",
                  (0.85, 0.85, 0.85), 0.4, 0.05), 0.02)
    torus("VolanteEscotilha", (0, -0.42, 1.28), 0.055, 0.012, CROMO,
          (math.radians(90), 0, 0))
    for i in range(5):
        tube("DegrauFoguete", (-0.09, -0.41, 0.62 + i * 0.13),
             (0.09, -0.41, 0.62 + i * 0.13), 0.011, CROMO)
    tube("CalhaCaboFoguete", (0.30, -0.27, 0.55), (0.24, -0.22, 2.05),
         0.028, SECUNDARIA)
    for i in range(4):
        _a = math.radians(45 + i * 90)
        cone("PropulsorRCS", (math.cos(_a) * 0.36, math.sin(_a) * 0.36,
                              2.28), 0.045, 0.10, ESCURA,
             (math.radians(90), 0, -_a))
    for i in range(4):
        box("RespiroFoguete", (-0.28 + i * 0.0, -0.30, 0.86 + i * 0.07),
            (0.07, 0.04, 0.018), DETALHE, 0.006)
    box("FaixaBandeiraFoguete", (-0.22, -0.335, 1.86), (0.11, 0.015, 0.08),
        fin_m, 0.005)
    if PADRAO in ("listras_h", "dois_tons"):
        torus("PadraoFoguete", (0, 0, 1.45), 0.405, 0.045, PADRAO_M)


def build_sofa():
    # rodada 14: sampled colour was right but matte fabric under
    # studio light rendered ~1 stop lighter (medium blue -> light
    # cyan); darken the fabric materials to land on the photo tone
    # rodada 15 measured: lit face (94,144,173) vs entrada
    # (85,148,185) -- close but greyer/less saturated, not lighter;
    # a touch more factor + less rough sheen wash
    fabric = shade_mat("TecidoCor", "tecido", 0.50, "fabric",
                       col("principal", (0.1, 0.3, 0.5)), 0.85)
    cushion = shade_mat("AlmofadaCor", "almofada", 0.58, "fabric",
                        col("principal", (0.1, 0.3, 0.5)), 0.85)
    _foto_sofa = _tela_foto_mat(0.0)  # rodada 174: estampa da foto
    if _foto_sofa:
        cushion = _foto_sofa
        print("TEXTURA174 sofa almofada")
    # seats from the photo aspect: 2-seat / 3-seat / long (rodada 11)
    _asp = MED.get("aspect", 1.55)
    _seats = 2 if _asp < 1.28 else (4 if _asp > 2.05 else 3)
    _hw = 0.72 + _seats * 0.11
    soft_box("BaseSofa", (0, 0, 0.42), (_hw, 0.46, 0.24), fabric, power=0.62)
    # rodada 45: altura do encosto medida na foto
    _enc = clamp(MED.get("encosto_frac", 0.45) / 0.45, 0.78, 1.28)
    soft_box("EncostoSofa", (0, 0.36, 0.40 + 0.52 * _enc),
             (_hw, 0.20, 0.52 * _enc), fabric, power=0.62)
    for i in range(_seats):
        x = (i - (_seats - 1) / 2) * 0.66
        soft_box("AlmofadaEncosto", (x, 0.24, 0.56 + 0.40 * _enc),
                 (0.31, 0.15, 0.40 * _enc),
                 cushion, rot=(math.radians(-8), 0, 0), power=0.58)
        soft_box("AlmofadaAssento", (x, -0.12, 0.64), (0.31, 0.36, 0.14),
                 cushion, power=0.58)
        for bx in (-0.14, 0.14):  # tuft buttons
            sphere("BotaoSofa", (x + bx, 0.085, 1.02),
                   (0.025, 0.015, 0.025), SECUNDARIA)
    # rolled arms
    for sx in (_hw - 0.03, -(_hw - 0.03)):
        soft_box("BracoSofa", (sx, 0.02, 0.70), (0.16, 0.47, 0.36), fabric, power=0.6)
        cyl("RoloBracoSofa", (sx, 0.02, 1.04), 0.155, 0.90, fabric,
            (math.radians(90), 0, 0))
        sphere("FrenteBracoSofa", (sx, -0.46, 1.02), (0.17, 0.10, 0.22), fabric)
    # throw pillows in accent colors
    soft_box("AlmofadaDecorativa", (-0.70, 0.16, 0.86), (0.22, 0.10, 0.22),
             cushion, rot=(math.radians(-16), 0, math.radians(10)), power=0.55)
    soft_box("AlmofadaDecorativa2", (0.70, 0.16, 0.86), (0.22, 0.10, 0.22),
             fabric, rot=(math.radians(-16), 0, math.radians(-10)), power=0.55)
    # wooden legs, slightly splayed
    for sx in (_hw - 0.13, -(_hw - 0.13)):
        for sy in (0.36, -0.36):
            tube("PeSofa", (sx, sy, 0.24), (sx * 1.04, sy * 1.08, 0.02),
                 0.045, MARROM, r2=0.032)
    # front stitching line
    for i in range(9):
        box("CosturaSofa", (-0.80 + i * 0.20, -0.465, 0.52),
            (0.045, 0.008, 0.010), SECUNDARIA, 0.003)
    if PADRAO == "manchas":
        padrao_flancos(-0.9, 0.9, 0.475, 0.35, 0.85)

    # rodada 22 sofa: cushion piping, seat seams, arm stitching,
    # throw over one arm in the cushion tone, leg ferrules
    for i in range(_seats):
        x = (i - (_seats - 1) / 2) * 0.66
        tube("FileteAlmofadaAssento", (x - 0.29, -0.46, 0.70),
             (x + 0.29, -0.46, 0.70), 0.013, fabric)
    for sx in (_hw - 0.03, -(_hw - 0.03)):
        for i in range(5):
            raw_box("CosturaBracoSofa", (sx, -0.475, 0.48 + i * 0.13),
                    (0.10, 0.006, 0.016), cushion)
    box("MantaSofa", (_hw - 0.03, -0.10, 1.06), (0.19, 0.30, 0.035),
        cushion, 0.015, rot=(0, math.radians(6), 0))
    box("MantaSofaCaida", (_hw + 0.10, -0.10, 0.82), (0.035, 0.30, 0.26),
        cushion, 0.015)
    for i in range(6):
        raw_box("FranjaMantaSofa", (_hw + 0.10, -0.32 + i * 0.09, 0.55),
                (0.012, 0.014, 0.05), cushion)
    for sx in (_hw - 0.13, -(_hw - 0.13)):
        for sy in (0.36, -0.36):
            cyl("PonteiraPeSofa", (sx * 1.04, sy * 1.08, 0.055), 0.038,
                0.06, CROMO)

def build_tenis():
    upper_m = pmat("CabedalCor", "cabedal", "fabric", PRINCIPAL, 0.85)
    sole_m = pmat("SolaCor", "sola", "rubber", BRANCO)
    accent = pmat("DetalheTenisCor", "detalhe_tenis", "fabric", EXTRA, 0.8)
    # sole: side profile with toe spring + heel, extruded across
    # rodada 14: the shoe built flat and wide (aspect scaling
    # widened it further); narrower last, taller collar below
    profile("SolaTenis", [
        (-1.08, 0.10), (-1.10, 0.24), (-0.60, 0.27), (0.55, 0.25),
        (1.02, 0.30), (1.14, 0.20), (1.05, 0.08), (0.40, 0.03),
        (-0.70, 0.03)], 0.29, sole_m, bevel=0.035, taper=0.88)
    profile("FaixaSolaTenis", [
        (-1.09, 0.13), (-0.60, 0.155), (0.55, 0.14), (1.08, 0.17),
        (1.10, 0.10), (0.40, 0.055), (-0.70, 0.055)], 0.305, accent,
        bevel=0.02, taper=0.9)
    # upper: collar height from the silhouette top width -- a
    # high-top has a wide top rows profile, a runner does not
    _prof = MED.get("perfil_largura") or []
    _cano = clamp((max(_prof[:3]) if len(_prof) == 10 else 0.4) / 0.45,
                  0.62, 1.05)
    _collar_z = 0.30 + 0.72 * _cano
    profile("CabedalTenis", [
        (-1.02, 0.24), (-1.04, _collar_z - 0.14), (-0.88, _collar_z),
        (-0.52, _collar_z - 0.02), (-0.28, 0.30 + 0.50 * _cano),
        (0.30, 0.56), (0.82, 0.44), (1.06, 0.32),
        (1.02, 0.24), (0.30, 0.22), (-0.60, 0.22)], 0.265, upper_m,
        bevel=0.045, taper=0.84)
    # toe cap + heel counter in accent/secondary
    profile("BiqueiraTenis", [
        (0.55, 0.24), (0.82, 0.44), (1.06, 0.32), (1.02, 0.24),
        (0.70, 0.22)], 0.28, sole_m, bevel=0.03, taper=0.86)
    # heel counter in the upper colour with an accent tab -- the
    # whole heel in accent yellow swallowed the shoe (rodada 14)
    profile("CalcanharTenis", [
        (-1.04, 0.24), (-1.04, _collar_z - 0.14), (-0.88, _collar_z), (-0.72, _collar_z - 0.06),
        (-0.70, 0.24)], 0.28, upper_m, bevel=0.03, taper=0.86)
    # ankle opening + padded collar + tongue
    sphere("AberturaTenis", (-0.62, 0, _collar_z - 0.02), (0.26, 0.18, 0.09), ESCURA)
    torus("ColarTenis", (-0.62, 0, _collar_z), 0.23, 0.05, upper_m)
    soft_box("LinguaTenis", (-0.18, 0, 0.82), (0.18, 0.15, 0.09), upper_m,
             rot=(0, math.radians(-24), 0), power=0.6)
    box("EtiquetaLingua", (-0.26, 0, 0.92), (0.07, 0.09, 0.03), accent, 0.01,
        rot=(0, math.radians(-24), 0))
    # laces crossing over the tongue slope + eyelets
    for i in range(5):
        x = -0.34 + i * 0.21
        z = 0.84 - i * 0.075
        tube("Cadarco", (x, -0.17, z - 0.05), (x + 0.13, 0.17, z + 0.03),
             0.022, BRANCO)
        tube("Cadarco", (x, 0.17, z - 0.05), (x + 0.13, -0.17, z + 0.03),
             0.022, BRANCO)
        for sy in (0.21, -0.21):
            cyl("IlhosTenis", (x + 0.02, sy, z - 0.02), 0.028, 0.03, CROMO,
                (math.radians(90), 0, 0))
    # side swoosh-like stripe + stitching
    for sy in (0.28, -0.28):
        stripe = profile("FaixaLateralTenis", [
            (-0.85, 0.34), (-0.10, 0.30), (0.55, 0.44), (0.72, 0.52),
            (0.30, 0.40), (-0.45, 0.44), (-0.88, 0.52)], 0.012, accent,
            bevel=0.008, taper=0.95)
        stripe.location.y = sy
        for i in range(6):
            box("CosturaTenis", (-0.75 + i * 0.30, sy * 1.01, 0.30),
                (0.05, 0.006, 0.008), BRANCO, 0.003)
    # pull tab + sole tread blocks
    tube("AlcaCalcanhar", (-1.04, 0, _collar_z - 0.06), (-1.14, 0, _collar_z + 0.12), 0.028, accent)
    tube("AlcaCalcanhar2", (-1.14, 0, _collar_z + 0.12), (-0.96, 0, _collar_z + 0.02), 0.028, accent)
    for i in range(9):
        box("SulcoSola", (-0.90 + i * 0.23, 0, 0.025),
            (0.07, 0.25, 0.028), sole_m, 0.008)

    # rodada 24 tenis: toe-cap stitching, midsole line, heel
    # stitching, lace aglets, collar label
    for sy in (0.285, -0.285):
        for i in range(5):
            raw_box("CosturaBiqueira", (0.62 + i * 0.02, sy,
                                       0.30 + i * 0.035),
                    (0.045, 0.006, 0.009), accent)
        tube("LinhaEntressola", (-1.02, sy * 1.02, 0.20),
             (1.02, sy * 1.02, 0.22), 0.009, accent)
        for i in range(4):
            raw_box("CosturaCalcanhar", (-0.94, sy, 0.38 + i * 0.13),
                    (0.040, 0.006, 0.009), BRANCO)
    for sy in (0.10, -0.10):
        cyl("PonteiraCadarco", (0.58, sy, 0.60), 0.016, 0.07, CROMO,
            (0, math.radians(65), 0), vertices=10)
    box("EtiquetaColarTenis", (-0.62, -0.20, _collar_z - 0.02),
        (0.09, 0.010, 0.05), accent, 0.005)

def build_peixe():
    corpo_m = pmat("CorpoCor", "corpo", "scales", PRINCIPAL, 0.45, 0.25)
    barriga_m = pmat("BarrigaCor", "barriga", "scales", SECUNDARIA, 0.5, 0.2)
    fin_m = pmat("NadadeiraCor", "bico", "plastic",
                 mat("NadadeiraPadrao", col("detalhe", (0.9, 0.4, 0.05)),
                     0.5, 0.0, "plastic", 2.0), 0.5)
    # tapered body: two overlapping ellipsoids + head
    sphere("CorpoPeixe", (-0.05, 0, 0.85), (0.78, 0.30, 0.42), corpo_m)
    sphere("CabecaPeixe", (0.62, 0, 0.85), (0.38, 0.28, 0.38), corpo_m)
    sphere("BarrigaPeixe", (0.05, 0, 0.62), (0.62, 0.26, 0.28), barriga_m)
    sphere("FocinhoPeixe", (0.92, 0, 0.80), (0.18, 0.20, 0.22), barriga_m)
    box("BocaPeixe", (1.06, 0, 0.74), (0.03, 0.10, 0.018), ESCURA)
    # tail fin: forked vertical fan (thin profile)
    profile("CaudaPeixe", [
        (-0.72, 0.85), (-1.18, 1.28), (-1.08, 0.85), (-1.18, 0.42)],
        0.035, fin_m, bevel=0.02, taper=0.9)
    tube("PedunculoPeixe", (-0.55, 0, 0.85), (-0.85, 0, 0.85), 0.13,
         corpo_m, r2=0.07)
    # dorsal + anal fins
    profile("NadadeiraDorsal", [
        (-0.45, 1.18), (-0.05, 1.52), (0.38, 1.20), (0.05, 1.12)],
        0.03, fin_m, bevel=0.018, taper=0.9)
    profile("NadadeiraAnal", [
        (-0.50, 0.52), (-0.12, 0.24), (0.28, 0.50), (-0.05, 0.58)],
        0.03, fin_m, bevel=0.018, taper=0.9)
    for sy in (0.24, -0.24):
        sphere("OlhoPeixeBranco", (0.78, sy, 0.96), (0.075, 0.045, 0.075), BRANCO)
        sphere("OlhoPeixe", (0.82, sy * 1.12, 0.96), (0.045, 0.03, 0.045), ESCURA)
        # gill curve
        pts = [(0.52, sy * 1.18, 1.14), (0.42, sy * 1.24, 0.88),
               (0.52, sy * 1.18, 0.62)]
        poly_tube("GuelraPeixe", pts, 0.016, SECUNDARIA)
        # pectoral fin, angled out
        fin = profile("NadadeiraPeitoral", [
            (0.34, 0.72), (0.02, 0.44), (-0.16, 0.40), (0.08, 0.66)],
            0.022, fin_m, bevel=0.012, taper=0.92)
        fin.location.y = sy * 1.18
        fin.rotation_euler = (math.radians(24 if sy > 0 else -24), 0, 0)
        # scale arcs on the flank
        for i in range(4):
            pts = [(0.28 - i * 0.24, sy * 1.22, 1.08),
                   (0.18 - i * 0.24, sy * 1.27, 0.85),
                   (0.28 - i * 0.24, sy * 1.22, 0.62)]
            poly_tube("EscamaPeixe", pts, 0.011, barriga_m)
    if PADRAO == "manchas":
        padrao_flancos(-0.62, 0.55, 0.305, 0.52, 1.18)

    # rodada 23 peixe: lateral line, fin rays, pelvic fins,
    # bubbles by the mouth, lip ring
    for sy in (0.27, -0.27):
        poly_tube("LinhaLateralPeixe",
                  [(0.55, sy, 0.92), (0.10, sy * 1.08, 0.88),
                   (-0.45, sy * 0.85, 0.86)], 0.010, fin_m)
        for i in range(4):
            tube("RaioNadadeiraCauda", (-0.78, sy * 0.18, 0.85),
                 (-1.12, sy * 0.18, 0.55 + i * 0.20), 0.007, barriga_m)
            tube("RaioNadadeiraDorsal", (-0.30 + i * 0.18, sy * 0.18, 1.16),
                 (-0.18 + i * 0.16, sy * 0.18, 1.42 - abs(i - 1.5) * 0.08),
                 0.007, barriga_m)
        _pf = profile("NadadeiraPelvica", [(0.30, 0.50), (0.05, 0.26),
                                           (-0.08, 0.28), (0.10, 0.48)],
                      0.020, fin_m, bevel=0.010, taper=0.92)
        _pf.location.y = sy * 0.55
    torus("LabioPeixe", (1.08, 0, 0.76), 0.055, 0.016, barriga_m,
          (0, math.radians(90), 0))
    for i, (bx, bz, br) in enumerate(((1.18, 0.90, 0.022), (1.26, 1.02, 0.032),
                                      (1.22, 1.16, 0.042))):
        sphere("BolhaPeixe", (bx, -0.05 + i * 0.04, bz), (br, br, br),
               BRANCO, segments=16, rings=10)


    # rodada 35 peixe: fileiras de escamas no flanco (cor da
    # nadadeira alternando com a barriga) + faixa do padrao
    for sy in (0.272, -0.272):
        for _row in range(3):
            for _col in range(7):
                sphere("EscamaPeixe",
                       (0.55 - _col * 0.17 - _row * 0.05, sy * (1 - _row * 0.06),
                        1.02 - _row * 0.17),
                       (0.065, 0.006, 0.055),
                       fin_m if (_row + _col) % 2 else barriga_m,
                       segments=12, rings=8)
    if PADRAO in ("listras_v", "manchas"):
        for _bx in (0.25, -0.15, -0.50):
            torus("FaixaCorpoPeixe", (_bx, 0, 0.85), 0.30, 0.028,
                  PADRAO_M, (0, math.radians(90), 0),
                  major_seg=24, minor_seg=8)

def build_cavalo():
    corpo_m = pmat("CorpoCor", "corpo", "fur", PRINCIPAL, 0.8)
    barriga_m = pmat("BarrigaCor", "barriga", "fur", SECUNDARIA, 0.8)
    mane_m = pmat("CrinaCor", "crina", "fur",
                  mat("CrinaPadrao", col("escura", (0.05, 0.03, 0.02)),
                      0.85, 0.0, "fur", 2.0), 0.85)
    sphere("CorpoCavalo", (-0.08, 0, 1.02), (0.68, 0.33, 0.36), corpo_m)
    sphere("PeitoCavalo", (0.48, 0, 1.04), (0.34, 0.30, 0.34), corpo_m)
    sphere("GarupaCavalo", (-0.58, 0, 1.06), (0.36, 0.32, 0.36), corpo_m)
    sphere("BarrigaCavalo", (-0.05, 0, 0.88), (0.56, 0.29, 0.28), barriga_m)
    # arched neck + long head
    tube("PescocoCavalo", (0.52, 0, 1.12), (0.94, 0, 1.62), 0.24,
         corpo_m, r2=0.17)
    sphere("BasePescocoCavalo", (0.62, 0, 1.30), (0.30, 0.26, 0.34), corpo_m)
    profile("CabecaCavalo", [
        (0.82, 1.52), (0.94, 1.86), (1.10, 1.88), (1.38, 1.62),
        (1.46, 1.44), (1.34, 1.34), (1.05, 1.40)], 0.15, corpo_m,
        bevel=0.04, taper=0.85)
    sphere("FocinhoCavalo", (1.40, 0, 1.46), (0.13, 0.13, 0.12), barriga_m)
    for sy in (0.09, -0.09):
        sphere("NarinaCavalo", (1.50, sy, 1.44), (0.035, 0.03, 0.035), ESCURA)
        sphere("OlhoCavalo", (1.08, sy * 1.75, 1.70), (0.04, 0.028, 0.04), ESCURA)
        ear = cone("OrelhaCavalo", (0.94, sy, 1.98), 0.055, 0.22, corpo_m,
                   (math.radians(10 if sy > 0 else -10), math.radians(-8), 0))
        scale_about(ear, (0.94, sy, 1.98), (1.0, 0.55, 1.0))
    # mane along the neck crest + forelock
    for i in range(6):
        t = i / 5
        x = 0.55 + t * 0.42
        z = 1.34 + t * 0.52
        soft_box("CrinaCavalo", (x - 0.14, 0, z), (0.10, 0.045, 0.20),
                 mane_m, rot=(0, math.radians(-38), 0), power=0.6)
    soft_box("TopeteCavalo", (1.00, 0, 1.92), (0.12, 0.06, 0.10), mane_m,
             rot=(0, math.radians(20), 0), power=0.6)
    # long legs with knee/hock joints + hooves
    for sx, front in ((0.46, True), (-0.56, False)):
        for sy in (0.20, -0.20):
            sphere("CoxaCavalo", (sx, sy, 0.82), (0.17, 0.12, 0.26), corpo_m)
            tube("PernaCavaloAlta", (sx, sy, 0.86),
                 (sx + (0.02 if front else -0.05), sy, 0.46), 0.095,
                 corpo_m, r2=0.06)
            sphere("JoelhoCavalo", (sx + (0.02 if front else -0.05), sy, 0.46),
                   (0.07, 0.065, 0.07), corpo_m)
            tube("PernaCavaloBaixa", (sx + (0.02 if front else -0.05), sy, 0.46),
                 (sx + 0.03, sy, 0.10), 0.052, corpo_m, r2=0.042)
            cyl("CascoCavalo", (sx + 0.045, sy, 0.045), 0.065, 0.09, ESCURA)
    # flowing tail
    pts = [(-0.88, 0, 1.22), (-1.06, 0, 0.92), (-1.10, 0, 0.55),
           (-1.04, 0, 0.28)]
    for i in range(len(pts) - 1):
        tube("RaboCavalo", pts[i], pts[i + 1], 0.085 - i * 0.016,
             mane_m, r2=0.070 - i * 0.016)
    # saddle only when the photo shows a contrasting back patch
    # (rodada 10: a wild horse was getting a fixed saddle+blanket)
    _sela_rgb = PEC.get("sela"); _corpo_rgb = PEC.get("corpo")
    _has_sela = bool(_sela_rgb and _corpo_rgb and DET.get("sela_frac", 0) > 0.20
                     and sum((a - b) ** 2 for a, b in zip(_sela_rgb, _corpo_rgb)) > 0.09)
    if _has_sela:
        soft_box("MantaCavalo", (-0.02, 0, 1.34), (0.34, 0.37, 0.07),
                 pmat("MantaCor", "sela", "fabric", EXTRA, 0.85), power=0.6)
        soft_box("SelaCavalo", (-0.02, 0, 1.44), (0.26, 0.24, 0.07), MARROM,
                 power=0.6)
        torus("CilhaCavalo", (-0.02, 0, 1.02), 0.40, 0.028, MARROM,
              (0, math.radians(90), 0))
    # rodada 23 cavalo: mane/tail strands, fetlock tufts, hoof
    # shine band, eye shine; bridle only with the saddle
    for i in range(6):
        t = i / 5
        tube("MechaCrina", (0.42 + t * 0.42, 0.05, 1.30 + t * 0.52),
             (0.34 + t * 0.42, 0.07, 1.02 + t * 0.52), 0.020, mane_m,
             r2=0.010)
    for i in range(4):
        tube("MechaRaboCavalo", (-0.94, -0.05 + i * 0.035, 1.05),
             (-1.08, -0.06 + i * 0.04, 0.38), 0.016, mane_m, r2=0.008)
    for sx in (0.49, -0.53):
        for sy in (0.20, -0.20):
            sphere("TufoBoletoCavalo", (sx - 0.05, sy, 0.14),
                   (0.055, 0.050, 0.075), mane_m, segments=14, rings=10)
            torus("BrilhoCascoCavalo", (sx + 0.015, sy, 0.075), 0.062,
                  0.010, DETALHE)
    for sy in (0.16, -0.16):
        sphere("BrilhoOlhoCavalo", (1.11, sy, 1.73), (0.012, 0.010, 0.012),
               BRANCO, segments=10, rings=6)
    if _has_sela:
        torus("CabecadaCavalo", (1.28, 0, 1.52), 0.15, 0.018, MARROM,
              (0, math.radians(72), 0))
        tube("RedeaCavalo", (1.30, 0.10, 1.48), (0.30, 0.20, 1.50),
             0.012, MARROM)

    # rodada 35 cavalo: estrela/faixa clara na testa + meias
    # claras quando a barriga amostrada e bem mais clara
    sphere("EstrelaTestaCavalo", (1.16, 0, 1.74), (0.07, 0.045, 0.09),
           barriga_m, segments=14, rings=10)
    _bc = PEC.get("barriga") or ()
    _cc = PEC.get("corpo") or ()
    if _bc and _cc and sum(_bc) > sum(_cc) + 0.55:
        for sx in (0.49, -0.53):
            for sy in (0.20, -0.20):
                cyl("MeiaPataCavalo", (sx, sy, 0.16), 0.058, 0.24,
                    barriga_m, r2=0.052)
    padrao_flancos(-0.62, 0.45, 0.34, 0.72, 1.30)



# ---- rodada 14: categorias novas (drone/navio/mesa/luminaria/
# predio/controle/celular), cores por peca amostradas da foto ----
def build_drone():
    corpo_m = pmat("CorpoDroneCor", "corpo", "plastic", PRINCIPAL, 0.4)
    rotor_m = pmat("RotorDroneCor", "rotor", "plastic", ESCURA, 0.55)
    acento_m = pmat("AcentoDroneCor", "acento", "plastic", EXTRA, 0.4)
    camera_m = pmat("CameraDroneCor", "camera", "plastic", ESCURA, 0.4)
    # central body + top shell + accent stripe
    soft_box("CorpoDrone", (0, 0, 0.88), (0.42, 0.34, 0.17), corpo_m, power=0.62)
    soft_box("CascoDrone", (0, 0, 1.03), (0.34, 0.27, 0.09), corpo_m, power=0.6)
    box("FaixaDrone", (0, -0.30, 0.92), (0.22, 0.05, 0.06), acento_m, 0.02)
    # front obstacle sensors (two eyes) + status LED
    for sx in (0.16, -0.16):
        cyl("SensorDrone", (sx, -0.335, 0.90), 0.045, 0.04, camera_m,
            (math.radians(90), 0, 0))
        sphere("LenteSensorDrone", (sx, -0.36, 0.90), (0.028, 0.015, 0.028), VIDRO)
    sphere("LedDrone", (0, -0.345, 0.78), (0.03, 0.015, 0.03), acento_m)
    # arms + motors + rotor discs; rodada 102: contagem de
    # rotores da IA (3/4/6/8; padrao 4 em X, identico ao de antes)
    _nrot = CONT.get("rotores") if CONT.get("rotores") in (3, 4, 6, 8) else 4
    if _nrot == 4:
        _rot_pos = [(sx * 0.82, sy * 0.64) for sx in (1, -1)
                    for sy in (1, -1)]
    else:
        _rot_pos = [(0.88 * math.cos(math.radians(90 + i * 360 / _nrot)),
                     0.72 * math.sin(math.radians(90 + i * 360 / _nrot)))
                    for i in range(_nrot)]
    for mx, my in _rot_pos:
        if True:
            sx = 1 if mx >= 0 else -1
            sy = 1 if my >= 0 else -1
            tube("BracoDrone", (sx * 0.28, sy * 0.20, 0.94), (mx, my, 1.02),
                 0.055, corpo_m, r2=0.045)
            cyl("MotorDrone", (mx, my, 1.06), 0.085, 0.11, rotor_m)
            sphere("CapaMotorDrone", (mx, my, 1.13), (0.055, 0.055, 0.04), acento_m)
            cyl("DiscoRotorDrone", (mx, my, 1.16), 0.37 if _nrot == 4 else 0.37 * (4 / _nrot) ** 0.5, 0.012, rotor_m)
            for i in range(2):
                a = math.radians(28 + i * 90 + (18 if sx * sy > 0 else -18))
                box("PaRotorDrone", (mx, my, 1.175), (0.36, 0.045, 0.008),
                    ESCURA, 0.004, rot=(0, 0, a))
            # arm LED: front white-ish, rear accent
            sphere("LedBracoDrone", (mx, my, 0.98), (0.035, 0.035, 0.025),
                   BRANCO if sy < 0 else acento_m)
    # gimbal camera under the nose
    tube("SuporteCameraDrone", (0, -0.16, 0.76), (0, -0.22, 0.62), 0.045, rotor_m)
    sphere("CameraDrone", (0, -0.24, 0.56), (0.13, 0.12, 0.13), camera_m)
    cyl("LenteDrone", (0, -0.35, 0.56), 0.065, 0.05, VIDRO,
        (math.radians(90), 0, 0))
    sphere("BrilhoLenteDrone", (-0.025, -0.38, 0.60), (0.02, 0.01, 0.02), BRANCO)
    # landing legs + skids
    for sx in (0.30, -0.30):
        tube("PernaDrone", (sx, 0.10, 0.78), (sx * 1.25, 0.16, 0.10), 0.035, rotor_m)
        tube("PernaDroneTras", (sx, -0.22, 0.78), (sx * 1.25, -0.30, 0.10), 0.035, rotor_m)
        tube("PatimDrone", (sx * 1.25, -0.42, 0.07), (sx * 1.25, 0.30, 0.07), 0.032, rotor_m)

    # rodada 24 drone: accent propeller tips (named PaRotorDrone
    # so they join the rotor pivot), battery seam, downward
    # sensors, gimbal yaw arm, foot pads, arm vents
    for mx, my in _rot_pos:
        if True:
            sx = 1 if mx >= 0 else -1
            sy = 1 if my >= 0 else -1
            for i in range(2):
                a = math.radians(28 + i * 90 + (18 if sx * sy > 0 else -18))
                for e in (1, -1):
                    box("PaRotorDrone",
                        (mx + math.cos(a) * 0.33 * e,
                         my + math.sin(a) * 0.33 * e, 1.178),
                        (0.055, 0.047, 0.009), acento_m, 0.004, rot=(0, 0, a))
            for i in range(3):
                raw_box("RespiroBracoDrone",
                        (sx * (0.42 + i * 0.10), sy * (0.30 + i * 0.08), 0.99),
                        (0.045, 0.030, 0.010), rotor_m)
    box("VaoBateriaDrone", (0, 0.345, 0.90), (0.24, 0.010, 0.10),
        rotor_m, 0.008)
    box("BotaoBateriaDrone", (0, 0.352, 0.90), (0.07, 0.010, 0.035),
        acento_m)
    for sx in (0.14, -0.14):
        cyl("SensorBaixoDrone", (sx, 0.05, 0.705), 0.040, 0.025, camera_m,
            vertices=16)
    tube("BracoGimbalDrone", (0, -0.24, 0.68), (0, -0.24, 0.56), 0.030,
         rotor_m)
    for sx in (0.375, -0.375):
        for sy in (-0.42, 0.30):
            box("PePatimDrone", (sx, sy, 0.035), (0.07, 0.10, 0.025),
                ESCURA, 0.008)

    # rodada 130: hardware fino -- antenas nas pernas, cabo do
    # gimbal, anel de filtro na lente, LED traseiro, parafusos
    # da raiz dos bracos, faixa refletiva nos bracos dianteiros
    for sx in (0.375, -0.375):
        tube("AntenaPernaDrone", (sx, -0.30, 0.42), (sx, -0.34, 0.16),
             0.012, rotor_m, r2=0.008)
        sphere("PontaAntenaDrone", (sx, -0.345, 0.14),
               (0.018, 0.018, 0.018), acento_m, segments=10, rings=6)
    poly_tube("CaboGimbalDrone",
              [(0.10, -0.18, 0.74), (0.14, -0.26, 0.64),
               (0.11, -0.28, 0.54)], 0.009, ESCURA)
    torus("AnelFiltroDrone", (0, -0.375, 0.56), 0.068, 0.012,
          acento_m, (math.radians(90), 0, 0), major_seg=20, minor_seg=6)
    sphere("LedTraseiroDrone", (0, 0.36, 0.78), (0.035, 0.016, 0.035),
           VERMELHO, segments=12, rings=8)
    for mx, my in _rot_pos:
        sx = 1 if mx >= 0 else -1
        sy = 1 if my >= 0 else -1
        for _off in (0.0, 0.09):
            raw_box("ParafusoBracoDrone",
                    (sx * (0.34 + _off), sy * (0.26 + _off * 0.7), 1.005),
                    (0.016, 0.016, 0.010), CROMO,
                    rot=(0, 0, math.radians(45)))
        if sy < 0:
            raw_box("FaixaRefletivaDrone",
                    (sx * 0.58, sy * 0.44, 1.005),
                    (0.09, 0.05, 0.012), acento_m,
                    rot=(0, 0, sx * sy * math.radians(38)))


def build_navio():
    casco_m = pmat("CascoNavioCor", "casco", "paint", PRINCIPAL, 0.4, 0.05)
    super_m = pmat("SuperNavioCor", "superestrutura", "paint", BRANCO, 0.45, 0.05)
    faixa_m = pmat("FaixaNavioCor", "faixa", "paint", EXTRA, 0.4, 0.05)
    chamine_m = pmat("ChamineNavioCor", "chamine", "paint", faixa_m, 0.45, 0.05)
    # hull: long profile, raked bow (+X), flat stern
    profile("CascoNavio", [
        (-1.42, 0.66), (0.95, 0.66), (1.38, 0.52), (1.52, 0.34),
        (1.18, 0.14), (-1.18, 0.14), (-1.44, 0.30)], 0.36, casco_m,
        bevel=0.03, taper=0.86)
    box("ConvesNavio", (0, 0, 0.68), (1.42, 0.37, 0.035), faixa_m, 0.01)
    box("LinhaAguaNavio", (0, 0, 0.24), (1.30, 0.375, 0.045), faixa_m, 0.01)
    for sy in (0.365, -0.365):  # portholes + railing
        for i in range(6):
            cyl("VigiaNavio", (-1.05 + i * 0.38, sy, 0.44), 0.045, 0.02,
                BRANCO, (math.radians(90), 0, 0))
        tube("GuardaMaoNavio", (-1.35, sy, 0.82), (1.15, sy, 0.82), 0.014, CROMO)
        for i in range(7):
            cyl("PosteGuardaNavio", (-1.30 + i * 0.40, sy, 0.75), 0.011, 0.14, CROMO)
    # containers: stacked boxes, sampled colour + signature palette
    _pal = [tuple(PEC.get("conteiner") or (0.58, 0.06, 0.03)),
            (0.02, 0.18, 0.55), (0.85, 0.42, 0.02), (0.03, 0.42, 0.16),
            (0.55, 0.10, 0.35), (0.05, 0.35, 0.45)]
    cont_mats = [mat(f"ConteinerCor{i}", c, 0.55, 0.15, "metal", 1.5)
                 for i, c in enumerate(_pal)]
    for row, yy in enumerate((0.19, -0.19)):
        for lvl in range(2):
            for i in range(4):
                x = -0.62 + i * 0.52
                z = 0.86 + lvl * 0.34
                cm = cont_mats[(i + lvl * 2 + row * 3) % len(cont_mats)]
                box("Conteiner", (x, yy, z), (0.24, 0.17, 0.16), cm, 0.012)
                for k in range(3):  # corrugation ribs on the flank
                    box("NervoConteiner", (x - 0.14 + k * 0.14,
                                           yy + (0.175 if yy > 0 else -0.175), z),
                        (0.016, 0.008, 0.145), cm, 0.004)
    # superstructure aft (-X): bridge block, window bands, funnel
    soft_box("SuperestruturaNavio", (-1.12, 0, 1.06), (0.30, 0.33, 0.40),
             super_m, power=0.72)
    for lvl in range(3):
        for sy in (0.335, -0.335):
            box("JanelaSuperNavio", (-1.12, sy, 0.92 + lvl * 0.24),
                (0.24, 0.012, 0.07), VIDRO, 0.01)
    box("PonteNavio", (-1.10, 0, 1.50), (0.34, 0.40, 0.09), super_m, 0.02)
    box("VidroPonteNavio", (-0.94, 0, 1.50), (0.20, 0.41, 0.065), VIDRO, 0.015)
    cyl("ChamineNavio", (-1.30, 0, 1.66), 0.13, 0.34, chamine_m)
    cyl("ChamineTopoNavio", (-1.30, 0, 1.82), 0.135, 0.07, ESCURA)
    tube("MastroNavio", (-1.05, 0, 1.54), (-1.05, 0, 1.98), 0.02, ESCURA)
    box("RadarNavio", (-1.05, 0, 1.94), (0.16, 0.03, 0.025), BRANCO)
    # lifeboat on davits + bow mast + anchor
    for sy in (0.40, -0.40):
        soft_box("BoteNavio", (-1.12, sy, 1.18), (0.24, 0.07, 0.09),
                 mat("BoteLaranja", (0.85, 0.30, 0.02), 0.5, 0.0, "plastic", 1.5),
                 power=0.6)
    tube("MastroProaNavio", (1.22, 0, 0.68), (1.22, 0, 1.28), 0.022, ESCURA)
    tube("EstaiNavio", (1.22, 0, 1.24), (-0.85, 0, 1.55), 0.008, ESCURA)
    box("AncoraNavio", (1.34, -0.30, 0.48), (0.05, 0.03, 0.12), ESCURA, 0.01)

    # rodada 24 navio: container door lines + lock rods, draft
    # marks, bulbous bow, propeller + rudder, life ring, funnel band
    for row, yy in enumerate((0.19, -0.19)):
        for lvl in range(2):
            for i in range(4):
                x = -0.62 + i * 0.52
                z = 0.86 + lvl * 0.34
                box("PortaConteiner", (x + 0.245, yy, z), (0.008, 0.15, 0.145),
                    ESCURA, 0.004)
                for dy in (-0.07, 0.07):
                    cyl("TrincoConteiner", (x + 0.252, yy + dy, z), 0.008,
                        0.26, CROMO, vertices=8)
    for sy in (0.378, -0.378):
        for i in range(4):
            raw_box("MarcaCaladoNavio", (1.18, sy, 0.18 + i * 0.09),
                    (0.09, 0.006, 0.018), BRANCO)
    sphere("BulboProaNavio", (1.34, 0, 0.16), (0.13, 0.09, 0.09), casco_m,
           segments=18, rings=12)
    for i in range(4):
        a = i * math.radians(90) + 0.4
        sphere("HeliceNavio", (-1.52, math.cos(a) * 0.11,
                               0.26 + math.sin(a) * 0.11),
               (0.020, 0.075, 0.045), AMBAR, segments=14, rings=10)
    box("LemeNavio", (-1.58, 0, 0.30), (0.035, 0.020, 0.24), casco_m, 0.01)
    torus("BoiaNavio", (-1.12, -0.42, 1.30), 0.085, 0.028, VERMELHO,
          (math.radians(90), 0, 0))
    cyl("FaixaChamineNavio", (-1.30, 0, 1.72), 0.133, 0.06, BRANCO,
        vertices=24)

def build_mesa():
    tampo_m = pmat("TampoMesaCor", "tampo", "wood", PRINCIPAL, 0.6)
    pernas_m = pmat("PernasMesaCor", "pernas", "wood", tampo_m, 0.65)
    if SUB == "redonda":
        cyl("TampoMesaRedonda", (0, 0, 1.02), 0.78, 0.09, tampo_m, vertices=36)
        cyl("BordaMesaRedonda", (0, 0, 0.965), 0.80, 0.035, pernas_m, vertices=36)
        cyl("PedestalMesa", (0, 0, 0.50), 0.11, 0.92, pernas_m, r2=0.085)
        cyl("BaseMesa", (0, 0, 0.05), 0.42, 0.09, pernas_m, vertices=32)
        for i in range(4):
            a = math.radians(45 + i * 90)
            tube("PeMesaRedonda", (0, 0, 0.16),
                 (math.cos(a) * 0.52, math.sin(a) * 0.52, 0.04), 0.04, pernas_m)
    else:
        box("TampoMesa", (0, 0, 1.04), (0.95, 0.52, 0.055), tampo_m, 0.03)
        box("SaiaMesa", (0, 0, 0.94), (0.84, 0.43, 0.06), pernas_m, 0.015)
        # drawer front + knob on the front apron
        box("GavetaMesa", (0, -0.445, 0.94), (0.42, 0.02, 0.055), tampo_m, 0.01)
        sphere("PuxadorMesa", (0, -0.475, 0.94), (0.035, 0.025, 0.035), CROMO)
        for sx in (0.80, -0.80):
            for sy in (0.40, -0.40):
                tube("PernaMesa", (sx, sy, 0.98), (sx * 1.06, sy * 1.10, 0.04),
                     0.055, pernas_m, r2=0.038)
                cyl("PeMesa", (sx * 1.06, sy * 1.10, 0.025), 0.055, 0.05, ESCURA)
        for sy in (0.43, -0.43):  # side stretchers
            tube("TravessaMesa", (-0.84, sy, 0.30), (0.84, sy, 0.30), 0.032, pernas_m)
    # object on top only when the photo shows a contrasting accent
    _ac, _tp = PEC.get("acento"), PEC.get("tampo")
    if _ac and _tp and sum((a - b) ** 2 for a, b in zip(_ac, _tp)) > 0.03 \
            and DET.get("objeto_topo_frac", 1.0) > 0.04:
        livro_m = pmat("LivroMesaCor", "acento", "plastic", EXTRA, 0.55)
        box("LivroMesa", (-0.28, 0.05, 1.13), (0.24, 0.17, 0.035), livro_m, 0.01,
            rot=(0, 0, math.radians(12)))
        box("PaginasLivroMesa", (-0.28, 0.05, 1.145), (0.22, 0.155, 0.02), BRANCO, 0.008,
            rot=(0, 0, math.radians(12)))

    # rodada 22 mesa: top edge band, drawer seam, cable grommet,
    # apron screws (both top shapes share the edge detail)
    if SUB != "redonda":
        box("BordaTampoMesa", (0, -0.525, 1.04), (0.95, 0.012, 0.045),
            pernas_m, 0.008)
        box("VaoGavetaMesa", (0, -0.448, 1.005), (0.44, 0.010, 0.010),
            ESCURA)
        cyl("PassaCaboMesa", (0.68, 0.34, 1.10), 0.055, 0.014, ESCURA)
        cyl("PassaCaboMesaCentro", (0.68, 0.34, 1.108), 0.032, 0.010,
            pernas_m)
        for sx in (0.72, -0.72):
            cyl("ParafusoSaiaMesa", (sx, -0.438, 0.94), 0.018, 0.012,
                CROMO, (math.radians(90), 0, 0))
    else:
        torus("FileteTampoRedondo", (0, 0, 1.065), 0.77, 0.014, pernas_m)
        cyl("AnelPedestalMesa", (0, 0, 0.88), 0.125, 0.045, CROMO)

def build_luminaria():
    cupula_m = pmat("CupulaCor", "cupula", "fabric", PRINCIPAL, 0.85)
    haste_m = pmat("HasteLuminariaCor", "haste", "metal", ESCURA, 0.4, 0.6)
    base_m = pmat("BaseLuminariaCor", "base", "metal", haste_m, 0.45, 0.5)
    bulbo_m = pmat("BulboCor", "bulbo", "plastic",
                   mat("BulboPadrao", (0.95, 0.82, 0.5), 0.35, 0.0, "plastic", 1.0), 0.35)
    chao = SUB == "chao"
    stem_top = 1.42 if chao else 1.18
    shade_z = stem_top + 0.34
    # base + stem + neck joint
    cyl("BaseLuminaria", (0, 0, 0.045), 0.34 if chao else 0.30, 0.09, base_m, vertices=32)
    cyl("BaseLuminariaTopo", (0, 0, 0.11), 0.20, 0.06, base_m, vertices=32)
    cyl("HasteLuminaria", (0, 0, (stem_top + 0.1) / 2), 0.035, stem_top - 0.05, haste_m)
    sphere("JuntaLuminaria", (0, 0, stem_top), (0.06, 0.06, 0.06), haste_m)
    # truncated-cone shade (lathe) + inner lining + rim rings
    lathe("CupulaLuminaria", (0, 0, 0), [
        (0.46, shade_z - 0.34), (0.40, shade_z - 0.10),
        (0.335, shade_z + 0.16), (0.32, shade_z + 0.20)], cupula_m, segments=36)
    lathe("ForroCupula", (0, 0, 0), [
        (0.44, shade_z - 0.33), (0.385, shade_z - 0.10),
        (0.32, shade_z + 0.15)], bulbo_m, segments=36)
    torus("AroCupulaBaixo", (0, 0, shade_z - 0.34), 0.46, 0.018, cupula_m)
    torus("AroCupulaTopo", (0, 0, shade_z + 0.20), 0.32, 0.016, cupula_m)
    # bulb glowing under the shade + socket + pull chain
    cyl("SoqueteLuminaria", (0, 0, shade_z - 0.16), 0.055, 0.12, haste_m)
    sphere("BulboLuminaria", (0, 0, shade_z - 0.30), (0.11, 0.11, 0.13), bulbo_m)
    for i in range(5):
        sphere("CorrenteLuminaria", (0.30, -0.18, shade_z - 0.36 - i * 0.055),
               (0.016, 0.016, 0.016), CROMO)
    sphere("PuxadorLuminaria", (0.30, -0.18, shade_z - 0.68), (0.03, 0.03, 0.045), haste_m)

    # rodada 22 luminaria: shade pleats, socket switch, power
    # cable with plug trailing from the base, felt ring
    for i in range(12):
        _a = i * math.radians(30)
        tube("PregaCupula", (math.cos(_a) * 0.465, math.sin(_a) * 0.465,
                             shade_z - 0.33),
             (math.cos(_a) * 0.335, math.sin(_a) * 0.335, shade_z + 0.18),
             0.007, shade_mat("PregaCupulaCor", "cupula", 0.78, "fabric",
                              col("principal", (0.8, 0.7, 0.5)), 0.85))
    cyl("InterruptorLuminaria", (0.075, 0, shade_z - 0.16), 0.022, 0.07,
        haste_m, (0, math.radians(90), 0))
    poly_tube("CaboLuminaria", [(0.22, 0.18, 0.05), (0.48, 0.34, 0.03),
                                (0.72, 0.30, 0.03), (0.88, 0.44, 0.03)],
              0.016, ESCURA)
    box("PlugueLuminaria", (0.94, 0.47, 0.04), (0.055, 0.04, 0.035),
        ESCURA, 0.01, rot=(0, 0, math.radians(35)))
    torus("FeltroBaseLuminaria", (0, 0, 0.012), 0.28 if chao else 0.24,
          0.014, ESCURA)

def build_predio():
    parede_m = pmat("ParedePredioCor", "parede", "plaster", PRINCIPAL, 0.85)
    janela_m = pmat("JanelaPredioCor", "janela", "glass", VIDRO, 0.15, 0.4)
    acesa_m = pmat("JanelaAcesaCor", "janela_acesa", "glass",
                   mat("JanelaAcesaPadrao", (0.95, 0.72, 0.30), 0.4, 0.0, "plastic", 1.0), 0.4)
    porta_m = pmat("PortaPredioCor", "porta", "wood", MARROM, 0.65)
    telhado_m = pmat("TelhadoPredioCor", "telhado", "plaster", parede_m, 0.85)
    H = 2.35
    box("Predio", (0, 0, H / 2), (0.62, 0.50, H / 2), parede_m, 0.025)
    box("PlatibandaPredio", (0, 0, H + 0.05), (0.66, 0.54, 0.06), telhado_m, 0.015)
    box("BasePredio", (0, 0, 0.09), (0.65, 0.53, 0.10),
        shade_mat("BasePredioCor", "parede", 0.62, "plaster",
                  col("principal", (0.5, 0.45, 0.4)), 0.85), 0.015)
    # rodada 102: andares/janelas contados pela IA (padrao 7x4)
    rows = CONT.get("andares") if isinstance(CONT.get("andares"), int) else 7
    _cols = CONT.get("janelas_por_andar") \
        if isinstance(CONT.get("janelas_por_andar"), int) else 4
    _win_h = min(0.115, (H - 0.62) / max(1, rows - 1) * 0.40)
    for r in range(rows):
        z = 0.42 + r * (H - 0.62) / max(1, rows - 1)
        for c in range(_cols):  # front (-Y) window grid, some lit
            x = (-0.45 + c * 0.90 / max(1, _cols - 1)) if _cols > 1 else 0
            lit = (r * _cols + c) % 5 == 0
            box("JanelaPredio", (x, -0.505, z), (0.095, 0.014, _win_h),
                acesa_m if lit else janela_m, 0.008)
            box("PeitorilPredio", (x, -0.51, z - _win_h - 0.02), (0.11, 0.02, 0.018), telhado_m, 0.005)
        for sx in (0.625, -0.625):  # side windows
            for c in range(3):
                y = -0.30 + c * 0.30
                lit = (r * 3 + c + (1 if sx > 0 else 2)) % 6 == 0
                box("JanelaLateralPredio", (sx, y, z), (0.014, 0.09, 0.115),
                    acesa_m if lit else janela_m, 0.008)
    # entrance: door, canopy, steps, sign band
    box("PortaPredio", (0, -0.51, 0.30), (0.16, 0.02, 0.30), porta_m, 0.01)
    box("VidroPortaPredio", (0, -0.525, 0.40), (0.11, 0.01, 0.16), janela_m, 0.008)
    box("MarquisePredio", (0, -0.62, 0.66), (0.30, 0.14, 0.03), telhado_m, 0.01)
    box("DegrauPredio", (0, -0.62, 0.05), (0.28, 0.16, 0.05), telhado_m, 0.01)
    # roof water tank + antenna + AC boxes on the flank
    cyl("CaixaAguaPredio", (0.32, 0.18, H + 0.24), 0.20, 0.28,
        mat("CaixaAguaCor", (0.75, 0.72, 0.68), 0.6, 0.0, "plastic", 1.5), vertices=24)
    cyl("TampaCaixaAgua", (0.32, 0.18, H + 0.40), 0.21, 0.05, telhado_m, vertices=24)
    tube("AntenaPredio", (-0.38, 0.15, H + 0.08), (-0.38, 0.15, H + 0.62), 0.014, ESCURA)
    tube("AntenaPredioCruz", (-0.52, 0.15, H + 0.52), (-0.24, 0.15, H + 0.52), 0.010, ESCURA)
    for r in range(3):
        box("ArCondPredio", (0.645, -0.30 + r * 0.30, 0.85 + r * 0.55),
            (0.035, 0.13, 0.11), BRANCO, 0.012)

    # rodada 24 predio: window cross frames, balcony rails on the
    # middle floors, storefront at ground level, roof edge lights,
    # AC grilles
    for r in range(2, min(6, rows)):
        z = 0.42 + r * (H - 0.62) / max(1, rows - 1)
        for c in range(_cols):
            x = (-0.45 + c * 0.90 / max(1, _cols - 1)) if _cols > 1 else 0
            raw_box("CruzJanelaPredio", (x, -0.522, z), (0.010, 0.006, _win_h * 0.92),
                    telhado_m)
            raw_box("CruzJanelaPredioH", (x, -0.522, z), (0.085, 0.006, 0.010),
                    telhado_m)
        if r in (3, 5):
            for c in (1, 2):
                x = -0.45 + c * 0.30
                box("SacadaPredio", (x, -0.58, z - 0.20), (0.16, 0.09, 0.020),
                    telhado_m, 0.008)
                for bx in (-0.13, -0.045, 0.045, 0.13):
                    cyl("GradeSacadaPredio", (x + bx, -0.66, z - 0.10),
                        0.009, 0.20, ESCURA, vertices=8)
                tube("CorrimaoSacadaPredio", (x - 0.15, -0.66, z),
                     (x + 0.15, -0.66, z), 0.011, ESCURA)
    for sx in (0.42, -0.42):
        box("VitrinePredio", (sx, -0.515, 0.28), (0.24, 0.015, 0.24),
            janela_m, 0.01)
        box("ToldoPredio", (sx, -0.60, 0.46), (0.27, 0.10, 0.025),
            telhado_m, 0.008, rot=(math.radians(16), 0, 0))
    for i in range(5):
        sphere("LuzPlatibandaPredio", (-0.48 + i * 0.24, -0.52, H + 0.10),
               (0.020, 0.020, 0.020), AMBAR, segments=10, rings=6)
    for r in range(3):
        for i in range(3):
            raw_box("GradeArCondPredio", (0.683, -0.30 + r * 0.30,
                                         0.80 + r * 0.55 + i * 0.05),
                    (0.006, 0.10, 0.014), ESCURA)

def build_controle():
    corpo_m = pmat("CorpoControleCor", "corpo", "plastic", PRINCIPAL, 0.45)
    analog_m = pmat("AnalogicoCor", "analogico", "rubber", ESCURA)
    acento_m = pmat("AcentoControleCor", "acento", "plastic", EXTRA, 0.4)
    # main shell + two angled grips (centre bottom stays open)
    soft_box("CorpoControle", (0, 0, 0.78), (0.80, 0.30, 0.30), corpo_m, power=0.66)
    for sx in (1, -1):
        soft_box("GripControle", (sx * 0.66, 0.02, 0.42), (0.21, 0.27, 0.44),
                 corpo_m, rot=(0, math.radians(sx * -16), 0), power=0.62)
        # shoulder buttons / triggers on top rear
        box("BotaoOmbroControle", (sx * 0.52, 0.16, 1.06), (0.20, 0.12, 0.055),
            analog_m, 0.02)
        box("GatilhoControle", (sx * 0.52, 0.26, 0.96), (0.18, 0.07, 0.10),
            corpo_m, 0.02)
    # touchpad + LED strip + speaker holes (front -Y)
    box("TouchpadControle", (0, -0.295, 0.92), (0.24, 0.02, 0.13), analog_m, 0.015)
    box("LedControle", (0, -0.305, 0.74), (0.16, 0.012, 0.022), acento_m, 0.006)
    for i in range(4):
        cyl("AltoFalanteControle", (-0.09 + i * 0.06, -0.30, 0.62), 0.012, 0.02,
            ESCURA, (math.radians(90), 0, 0))
    # d-pad (left)
    box("DpadControleV", (-0.52, -0.30, 0.88), (0.055, 0.025, 0.16), analog_m, 0.01)
    box("DpadControleH", (-0.52, -0.30, 0.88), (0.16, 0.025, 0.055), analog_m, 0.01)
    # analog sticks: base ring + stem + dished cap
    for sx, zz in ((-0.34, 0.62), (0.22, 0.62)):
        cyl("BaseAnalogico", (sx, -0.30, zz), 0.115, 0.03, analog_m,
            (math.radians(90), 0, 0))
        cyl("HasteAnalogico", (sx, -0.35, zz), 0.045, 0.09, analog_m,
            (math.radians(90), 0, 0))
        cyl("CapAnalogico", (sx, -0.40, zz), 0.105, 0.045, analog_m,
            (math.radians(90), 0, 0))
        torus("BordaAnalogico", (sx, -0.425, zz), 0.085, 0.02, analog_m,
              (math.radians(90), 0, 0))
    # action buttons (right): sampled colour leads the palette
    _pal = [tuple(PEC.get("botao") or (0.85, 0.55, 0.02)),
            (0.75, 0.05, 0.04), (0.04, 0.55, 0.14), (0.03, 0.22, 0.80)]
    for i, (dx, dz) in enumerate(((0, 0.14), (0.14, 0), (0, -0.14), (-0.14, 0))):
        cyl("BotaoAcaoControle", (0.54 + dx, -0.30, 0.88 + dz), 0.062, 0.035,
            mat(f"BotaoAcaoCor{i}", _pal[i % len(_pal)], 0.35, 0.0, "plastic", 1.5),
            (math.radians(90), 0, 0))
    # start/select pills
    for sx in (0.34, -0.34):
        box("BotaoMenuControle", (sx, -0.30, 0.98), (0.055, 0.018, 0.028),
            acento_m, 0.008)

    # rodada 22 controle: grip ribs, USB port, headphone jack,
    # button symbols, shell seam
    for sx in (1, -1):
        for i in range(4):
            box("NervoGripControle", (sx * (0.72 + i * 0.012), -0.228,
                                      0.30 + i * 0.13),
                (0.085, 0.008, 0.014),
                shade_mat("NervoGripCor", "corpo", 0.72, "plastic",
                          col("principal", (0.6, 0.1, 0.1)), 0.55), 0.005,
                rot=(0, math.radians(sx * -16), 0))
    box("PortaUsbControle", (0, 0.10, 1.09), (0.075, 0.05, 0.018),
        ESCURA, 0.006)
    cyl("FoneOuvidoControle", (0, -0.10, 0.50), 0.028, 0.03, ESCURA)
    for dx, dz in ((0, 0.14), (0.14, 0), (0, -0.14), (-0.14, 0)):
        raw_box("SimboloBotaoControle", (0.54 + dx, -0.322, 0.88 + dz),
                (0.020, 0.005, 0.020), BRANCO)
    tube("VincoCarcaçaControle".replace("ç", "c"), (-0.72, -0.285, 0.56),
         (0.72, -0.285, 0.56), 0.008, analog_m)

def build_celular():
    moldura_m = pmat("MolduraCelularCor", "moldura", "metal", ESCURA, 0.35, 0.6)
    _foto_m = _tela_foto_mat()
    tela_m = _foto_m or shade_mat("TelaCelularCor", "tela", 1.15, "glass",
                       (0.01, 0.05, 0.22), 0.12, 0.3)
    acento_m = pmat("AcentoCelularCor", "acento", "metal", CROMO, 0.3, 0.7)
    # slab body, screen on the front (-Y)
    # rodada 16: espessura real (0.064 total p/ 0.70 de largura;
    # antes 0.11 lia tijolo) e tela sem clarear 2.6x (azul demais)
    soft_box("CorpoCelular", (0, 0, 0.80), (0.35, 0.032, 0.74), moldura_m, power=0.80)
    _uv_frontal(box("TelaCelular", (0, -0.030, 0.82), (0.315, 0.008, 0.68), tela_m, 0.001))
    # com textura da foto, o conteudo ja e o da foto
    if not _foto_m:
        # wallpaper band + app icon grid + dock (screen content)
        box("PapelParedeCelular", (0, -0.040, 1.18), (0.30, 0.006, 0.30),
            shade_mat("PapelParedeCor", "tela", 2.2, "glass", (0.05, 0.25, 0.70), 0.15, 0.2), 0.008)
        _pal = [(0.75, 0.08, 0.06), (0.90, 0.55, 0.02), (0.05, 0.60, 0.18),
                (0.03, 0.30, 0.85), (0.55, 0.10, 0.65), (0.02, 0.65, 0.70)]
        for r in range(3):
            for c in range(4):
                box("IconeCelular", (-0.225 + c * 0.15, -0.042, 0.78 - r * 0.19),
                    (0.052, 0.006, 0.052),
                    mat(f"IconeCor{(r * 4 + c) % len(_pal)}",
                        _pal[(r * 4 + c) % len(_pal)], 0.4, 0.0, "plastic", 1.5), 0.012)
        box("DockCelular", (0, -0.040, 0.20), (0.29, 0.006, 0.075),
            mat("DockCor", (0.85, 0.87, 0.90), 0.4, 0.0, "plastic", 1.5), 0.01)
    # punch-hole camera + speaker slit + home bar
    cyl("CameraFrontalCelular", (0, -0.042, 1.42), 0.028, 0.015, ESCURA,
        (math.radians(90), 0, 0))
    box("AltoFalanteCelular", (0, -0.036, 1.50), (0.09, 0.008, 0.012), ESCURA)
    box("BarraHomeCelular", (0, -0.042, 0.10), (0.11, 0.006, 0.014), acento_m, 0.005)
    # side buttons + bottom port/speaker holes
    box("BotaoVolumeCelular", (0.355, 0, 1.08), (0.012, 0.03, 0.14), acento_m, 0.005)
    box("BotaoPowerCelular", (0.355, 0, 0.86), (0.012, 0.03, 0.08), acento_m, 0.005)
    box("PortaCelular", (0, 0, 0.055), (0.07, 0.025, 0.012), ESCURA, 0.004)
    for i in range(4):
        cyl("FuroSomCelular", (0.16 + i * 0.045, 0, 0.055), 0.011, 0.014, ESCURA)
    # rear camera island (+Y) with two lenses + flash
    soft_box("IlhaCameraCelular", (-0.16, 0.038, 1.24), (0.15, 0.018, 0.24),
             moldura_m, power=0.7)
    for dz in (0.11, -0.11):
        cyl("LenteTraseiraCelular", (-0.16, 0.058, 1.24 + dz), 0.062, 0.02,
            ESCURA, (math.radians(90), 0, 0))
        cyl("VidroLenteCelular", (-0.16, 0.070, 1.24 + dz), 0.04, 0.01,
            VIDRO, (math.radians(90), 0, 0))
    # rodada 22 celular: antenna lines, SIM tray, lens rings,
    # rear logo, status dots
    for zz in (1.46, 0.14):
        box("LinhaAntenaCelular", (0.352, 0, zz), (0.008, 0.030, 0.016),
            BRANCO, 0.003)
        box("LinhaAntenaCelular2", (-0.352, 0, zz), (0.008, 0.030, 0.016),
            BRANCO, 0.003)
    box("GavetaSimCelular", (-0.352, 0, 1.24), (0.008, 0.028, 0.11),
        acento_m, 0.003)
    for dz in (0.11, -0.11):
        torus("AnelLenteCelular", (-0.16, 0.072, 1.24 + dz), 0.052, 0.010,
              CROMO, (math.radians(90), 0, 0))
    cyl("LogoTraseiroCelular", (0.05, 0.038, 0.82), 0.055, 0.010,
        acento_m, (math.radians(90), 0, 0))
    for i in range(3):
        raw_box("StatusCelular", (0.20 + i * 0.045, -0.046, 1.44),
                (0.014, 0.004, 0.014), BRANCO)
    sphere("FlashCelular", (0.08, 0.040, 1.35), (0.03, 0.015, 0.03), BRANCO)


# ---- rodada 19: categorias novas (builders parametricos; cor por
# peca amostrada da foto via PEC, proporcao via _BASE_ASPECT) ----
def build_tv():
    _foto_m = _tela_foto_mat()
    tela_m = _foto_m or shade_mat("TelaTvCor", "tela", 1.25, "glass",
                       (0.01, 0.04, 0.16), 0.12, 0.3)
    moldura_m = pmat("MolduraTvCor", "moldura", "plastic", ESCURA)
    base_m = pmat("BaseTvCor", "base", "metal", moldura_m, 0.4, 0.5)
    acento_m = pmat("AcentoTvCor", "acento", "glass", VIDRO, 0.2)
    monitor = SUB == "monitor"
    sw = 0.72 if monitor else 0.88          # meia-largura da tela
    sh = 0.46 if monitor else 0.50          # meia-altura da tela
    cz = 1.02 if monitor else 0.98          # centro da tela
    # corpo fino + tela na frente (-Y) + reflexo diagonal
    box("CorpoTv", (0, 0, cz), (sw, 0.045, sh), moldura_m, 0.035)
    _uv_frontal(box("TelaTv", (0, -0.042, cz), (sw - 0.045, 0.012, sh - 0.045), tela_m, 0.001))
    if not _foto_m:  # reflexo/UI do molde nao cobrem a foto
        box("ReflexoTv", (-sw * 0.35, -0.056, cz), (sw * 0.16, 0.004, sh - 0.17),
            acento_m, 0.004, rot=(0, math.radians(18), 0))
        box("ReflexoTv2", (sw * 0.42, -0.056, cz), (sw * 0.08, 0.004, sh - 0.17),
            acento_m, 0.004, rot=(0, math.radians(18), 0))
    # faixa inferior: logo, LED, alto-falantes
    cyl("LogoTv", (0, -0.052, cz - sh + 0.028), 0.022, 0.012, CROMO,
        (math.radians(90), 0, 0))
    sphere("LedTv", (sw - 0.09, -0.052, cz - sh + 0.028),
           (0.014, 0.008, 0.014), VERMELHO)
    for sx in (1, -1):
        for i in range(5):
            cyl("SomTv", (sx * (sw * 0.55 + i * 0.045), -0.050,
                          cz - sh + 0.028), 0.009, 0.012, ESCURA,
                (math.radians(90), 0, 0))
    # traseira: tampa, respiros, entradas laterais
    box("TampaTv", (0, 0.052, cz - 0.06), (sw * 0.62, 0.02, sh * 0.62),
        moldura_m, 0.015)
    for i in range(6):
        box("RespiroTv", (-sw * 0.45 + i * sw * 0.18, 0.075, cz + sh * 0.42),
            (0.05, 0.008, 0.014), ESCURA, 0.004)
    for i in range(3):
        box("EntradaTv", (sw + 0.004, 0.01, cz - 0.18 + i * 0.16),
            (0.010, 0.035, 0.055), ESCURA, 0.004)
    if monitor:  # webcam no topo + pescoco alto + base retangular
        box("WebcamMonitor", (0, -0.01, cz + sh + 0.035), (0.09, 0.035, 0.032),
            moldura_m, 0.012)
        cyl("LenteWebcam", (0, -0.048, cz + sh + 0.035), 0.020, 0.012, VIDRO,
            (math.radians(90), 0, 0))
        box("PescocoMonitor", (0, 0.10, 0.30), (0.09, 0.05, 0.28), base_m, 0.02)
        box("JuncaoMonitor", (0, 0.06, cz - sh + 0.02), (0.16, 0.07, 0.09),
            base_m, 0.02)
        soft_box("BaseMonitor", (0, 0.02, 0.035), (0.42, 0.30, 0.035),
                 base_m, power=0.8)
    else:        # pescoco curto + base oval
        box("PescocoTv", (0, 0.05, 0.28), (0.13, 0.05, 0.24), base_m, 0.02)
        soft_box("BaseTv", (0, 0.0, 0.04), (0.52, 0.26, 0.04), base_m,
                 power=0.72)
        soft_box("BaseTvTopo", (0, 0.0, 0.085), (0.44, 0.20, 0.025), base_m,
                 power=0.72)

    # rodada 22 tv: screen UI bar, underside buttons, power cable,
    # VESA plate on the back
    if not _foto_m:
        box("BarraUiTv", (0, -0.058, cz - sh + 0.14), (sw * 0.55, 0.005, 0.035),
            acento_m, 0.006)
        for i in range(5):
            raw_box("IconeUiTv", (-sw * 0.42 + i * sw * 0.21, -0.062,
                                  cz - sh + 0.14), (0.035, 0.004, 0.022), BRANCO)
    for i in range(3):
        cyl("BotaoInferiorTv", (sw * 0.55 + i * 0.09, 0, cz - sh - 0.008),
            0.016, 0.014, ESCURA)
    box("PlacaVesaTv", (0, 0.082, cz - 0.02), (0.20, 0.012, 0.20),
        ESCURA)
    poly_tube("CaboTv", [(0.30, 0.09, cz - 0.30), (0.38, 0.16, 0.45),
                         (0.55, 0.30, 0.04), (0.80, 0.38, 0.03)],
              0.014, ESCURA)

def build_notebook():
    tela_m = _tela_foto_mat() or shade_mat("TelaNotebookCor", "tela", 1.25, "glass",
                       (0.01, 0.05, 0.20), 0.12, 0.3)
    corpo_m = pmat("CorpoNotebookCor", "corpo", "metal", PRINCIPAL, 0.35, 0.6)
    teclas_m = pmat("TeclasNotebookCor", "teclas", "plastic", ESCURA, 0.55)
    acento_m = pmat("AcentoNotebookCor", "acento", "glass", VIDRO, 0.2)
    # base fina com teclado, touchpad e apoio de pulso
    box("BaseNotebook", (0, 0, 0.065), (0.80, 0.54, 0.045), corpo_m, 0.04)
    box("DeckNotebook", (0, 0.10, 0.112), (0.72, 0.34, 0.008), teclas_m, 0.01)
    for r in range(5):
        for c in range(14):
            box("TeclaNotebook",
                (-0.65 + c * 0.10, 0.36 - r * 0.115, 0.124),
                (0.042, 0.046, 0.010), teclas_m, 0.006)
    box("EspacoNotebook", (0, -0.16, 0.124), (0.26, 0.046, 0.010),
        teclas_m, 0.006)
    box("TouchpadNotebook", (0, -0.34, 0.112), (0.30, 0.17, 0.008),
        shade_mat("TouchpadCor", "corpo", 0.82, "metal",
                  col("principal", (0.5, 0.5, 0.52)), 0.4, 0.5), 0.01)
    for sx in (1, -1):  # alto-falantes laterais do deck + portas
        for i in range(6):
            cyl("SomNotebook", (sx * 0.755, 0.34 - i * 0.11, 0.112),
                0.011, 0.010, ESCURA)
        box("PortaNotebook", (sx * 0.805, 0.28, 0.065), (0.008, 0.07, 0.022),
            ESCURA, 0.004)
        box("PortaNotebook2", (sx * 0.805, 0.08, 0.065), (0.008, 0.05, 0.018),
            ESCURA, 0.004)
    # dobradica + tela inclinada pra tras (topo em +Y)
    cyl("DobradicaNotebook", (0, 0.50, 0.13), 0.045, 1.30, corpo_m,
        (0, math.radians(90), 0))
    tilt = math.radians(-13)
    scz, scy = 0.13 + math.cos(tilt) * 0.52, 0.50 - math.sin(tilt) * 0.52
    box("TampaNotebook", (0, scy, scz), (0.80, 0.035, 0.52), corpo_m, 0.03,
        rot=(tilt, 0, 0))
    # tela na face frontal da tampa (deslocada em -Y local)
    fy = scy - math.cos(tilt) * 0.034
    fz = scz - math.sin(tilt) * 0.034
    _uv_frontal(box("TelaNotebook", (0, fy, fz), (0.74, 0.010, 0.46),
                    tela_m, 0.008, rot=(tilt, 0, 0)))
    box("ReflexoNotebook", (-0.28, fy - 0.012, fz), (0.13, 0.004, 0.35),
        acento_m, 0.004, rot=(tilt, math.radians(16), 0))
    # webcam no topo da tela + logo na tampa traseira
    wy = scy - math.sin(tilt) * 0.48 - math.cos(tilt) * 0.040
    wz = scz + math.cos(tilt) * 0.48 - math.sin(tilt) * 0.040
    cyl("WebcamNotebook", (0, wy, wz), 0.018, 0.012, ESCURA,
        (math.radians(90) + tilt, 0, 0))
    by = scy + math.cos(tilt) * 0.040
    bz = scz + math.sin(tilt) * 0.040
    cyl("LogoNotebook", (0, by, bz), 0.085, 0.012, CROMO,
        (math.radians(90) + tilt, 0, 0))

    # rodada 22 notebook: webcam LED, fingerprint reader, palm
    # stickers, hinge caps, taskbar on screen, rubber feet
    sphere("LedWebcamNotebook", (0.07, wy, wz), (0.012, 0.008, 0.012),
           VERDE_CLARO, segments=10, rings=6)
    box("DigitalNotebook", (0.62, -0.34, 0.114), (0.055, 0.055, 0.008),
        ESCURA, 0.008)
    for i, _c in enumerate((VERMELHO, AMBAR, VERDE_CLARO)):
        raw_box("AdesivoNotebook", (-0.62 + i * 0.13, -0.36, 0.114),
                (0.05, 0.035, 0.004), _c)
    for sx in (0.68, -0.68):
        cyl("TampaDobradicaNotebook", (sx, 0.50, 0.13), 0.050, 0.06,
            ESCURA, (0, math.radians(90), 0))
    box("BarraTarefasNotebook", (0, fy - 0.016, fz - 0.40),
        (0.70, 0.004, 0.035), acento_m, 0.004, rot=(tilt, 0, 0))
    for sx in (0.68, -0.68):
        for sy in (0.42, -0.42):
            cyl("PeBorrachaNotebook", (sx, sy, 0.012), 0.045, 0.018, ESCURA)

def build_fone():
    concha_m = pmat("ConchaFoneCor", "concha", "paint", PRINCIPAL, 0.35)
    arco_m = pmat("ArcoFoneCor", "arco", "plastic", ESCURA)
    almofada_m = pmat("AlmofadaFoneCor", "almofada", "rubber", ESCURA, 0.85)
    acento_m = pmat("AcentoFoneCor", "acento", "paint", concha_m, 0.35)
    for sx in (1, -1):
        cx = sx * 0.54
        # concha externa arredondada + tampa circular + logo
        soft_box("ConchaFone", (cx, 0, 0.56), (0.19, 0.30, 0.36), concha_m,
                 power=0.68)
        cyl("TampaFone", (cx + sx * 0.17, 0, 0.60), 0.20, 0.07, concha_m,
            (0, math.radians(90), 0))
        cyl("LogoFone", (cx + sx * 0.215, 0, 0.60), 0.085, 0.025, acento_m,
            (0, math.radians(90), 0))
        torus("AnelFone", (cx + sx * 0.20, 0, 0.60), 0.20, 0.018, CROMO,
              (0, math.radians(90), 0))
        # almofada interna (anel) + malha do alto-falante
        torus("AlmofadaFone", (cx - sx * 0.19, 0, 0.56), 0.215, 0.085,
              almofada_m, (0, math.radians(90), 0))
        cyl("MalhaFone", (cx - sx * 0.16, 0, 0.56), 0.20, 0.05, almofada_m,
            (0, math.radians(90), 0))
        # garfo que liga o arco a concha + botoes/LED
        tube("GarfoFone", (sx * 0.50, 0, 1.02), (cx, 0, 0.90), 0.035, CROMO)
        sphere("PivoFone", (cx, 0, 0.90), (0.055, 0.055, 0.055), arco_m)
        for i in range(3):
            cyl("BotaoFone", (cx + sx * 0.10, -0.24, 0.38 + i * 0.11),
                0.026, 0.05, arco_m, (math.radians(90), 0, 0))
    sphere("LedFone", (0.66, -0.20, 0.30), (0.018, 0.018, 0.018), VERMELHO)
    # arco acolchoado: semicirculo de tubos + almofada inferior
    pts = []
    for i in range(17):
        a = math.pi * (i / 16)
        pts.append((math.cos(a) * 0.54, 0, 0.92 + math.sin(a) * 0.62))
    poly_tube("ArcoFone", pts, 0.062, arco_m)
    pts2 = []
    for i in range(13):
        a = math.pi * (0.14 + 0.72 * i / 12)
        pts2.append((math.cos(a) * 0.50, 0, 0.92 + math.sin(a) * 0.57))
    poly_tube("AlmofadaArcoFone", pts2, 0.045, almofada_m)
    # microfone removivel de um lado
    tube("HasteMicFone", (-0.60, -0.18, 0.42), (-0.42, -0.42, 0.30), 0.020,
         arco_m)
    sphere("MicFone", (-0.40, -0.44, 0.30), (0.045, 0.06, 0.045), almofada_m)

    # rodada 22 fone: cushion stitching, ANC mic holes, hinge
    # screws, slider marks, detachable cable with plug
    for sx in (1, -1):
        torus("CosturaAlmofadaFone", (sx * 0.54 - sx * 0.27, 0, 0.56),
              0.215, 0.012, acento_m, (0, math.radians(90), 0))
        for i in range(3):
            cyl("MicrofoneAncFone", (sx * 0.74, -0.14 + i * 0.14, 0.82),
                0.014, 0.03, ESCURA, (0, math.radians(90), 0))
        cyl("ParafusoPivoFone", (sx * 0.60, 0, 0.90), 0.022, 0.03, CROMO,
            (0, math.radians(90), 0))
        for i in range(3):
            raw_box("MarcaAjusteFone", (sx * (0.50 - i * 0.015), -0.062,
                                        1.06 + i * 0.07),
                    (0.030, 0.005, 0.008), CROMO)
    poly_tube("CaboFone", [(0.60, -0.10, 0.24), (0.78, -0.30, 0.10),
                           (0.62, -0.55, 0.03), (0.38, -0.62, 0.03)],
              0.013, ESCURA)
    cyl("PlugueFone", (0.30, -0.63, 0.035), 0.020, 0.11, CROMO,
        (0, math.radians(90), 0))

def build_geladeira():
    corpo_m = pmat("CorpoGeladeiraCor", "corpo", "paint", PRINCIPAL, 0.3)
    puxador_m = pmat("PuxadorGeladeiraCor", "puxador", "metal", CROMO, 0.3, 0.8)
    display_m = pmat("DisplayGeladeiraCor", "display", "glass", VIDRO, 0.15)
    acento_m = pmat("AcentoGeladeiraCor", "acento", "plastic", EXTRA, 0.4)
    sbs = SUB == "side_by_side"
    w = 0.64 if sbs else 0.52
    # corpo + portas frontais (-Y) com vao de separacao
    box("CorpoGeladeira", (0, 0, 1.06), (w, 0.42, 1.03), corpo_m, 0.045)
    if sbs:
        for sx in (1, -1):
            box("PortaGeladeira", (sx * w * 0.505, -0.425, 1.10),
                (w * 0.475, 0.022, 0.96), corpo_m, 0.018)
            cyl("PuxadorGeladeira", (sx * 0.055, -0.50, 1.25), 0.024, 0.72,
                puxador_m)
            for dz in (0.32, -0.32):
                tube("SuportePuxador", (sx * 0.055, -0.445, 1.25 + dz),
                     (sx * 0.055, -0.50, 1.25 + dz), 0.016, puxador_m)
        # dispenser de agua/gelo na porta esquerda
        box("DispenserGeladeira", (-w * 0.52, -0.452, 1.28),
            (0.17, 0.018, 0.30), ESCURA)
        box("AlavancaDispenser", (-w * 0.52, -0.475, 1.36),
            (0.07, 0.015, 0.12), puxador_m, 0.01)
        box("BandejaDispenser", (-w * 0.52, -0.475, 1.06),
            (0.16, 0.045, 0.025), ESCURA, 0.008)
    else:
        # rodada 45: divisao freezer/geladeira medida na foto
        _fz = clamp((1.0 - MED.get("freezer_y", 0.35)) * 2.09, 1.05, 1.72)
        box("PortaFreezer", (0, -0.425, (_fz + 2.09) / 2),
            (w - 0.03, 0.022, (2.09 - _fz) / 2 - 0.02), corpo_m, 0.018)
        box("PortaGeladeira", (0, -0.425, _fz / 2),
            (w - 0.03, 0.022, _fz / 2 - 0.02), corpo_m, 0.018)
        box("VaoPortaGeladeira", (0, -0.428, _fz), (w - 0.02, 0.014, 0.016),
            ESCURA, 0.005)
        cyl("PuxadorFreezer", (w - 0.13, -0.50, 1.58), 0.024, 0.30, puxador_m)
        cyl("PuxadorGeladeira", (w - 0.13, -0.50, 1.05), 0.024, 0.52, puxador_m)
        for zz in (1.70, 1.46, 1.28, 0.82):
            tube("SuportePuxador", (w - 0.13, -0.445, zz),
                 (w - 0.13, -0.50, zz), 0.016, puxador_m)
    # display + imas coloridos na porta
    box("DisplayGeladeira", (-w * 0.45, -0.452, 1.88), (0.13, 0.012, 0.055),
        display_m, 0.008)
    _imas = [acento_m, VERMELHO, AMBAR,
             mat("ImaVerde", (0.05, 0.45, 0.12), 0.4, 0.0, "plastic", 1.5)]
    for i, (dx, dz) in enumerate(((-0.55, 1.68), (-0.30, 1.62),
                                  (-0.45, 1.48), (-0.18, 1.74))):
        cyl("ImaGeladeira", (dx * w, -0.455, dz), 0.038, 0.018,
            _imas[i % len(_imas)], (math.radians(90), 0, 0))
    # grade inferior, pes, dobradicas e respiros laterais
    box("GradeGeladeira", (0, -0.42, 0.10), (w - 0.06, 0.02, 0.07), ESCURA,
        0.01)
    for i in range(7):
        box("FrestaGradeGeladeira", (-w * 0.7 + i * w * 0.23, -0.445, 0.10),
            (0.035, 0.008, 0.045), puxador_m, 0.004)
    for sx in (1, -1):
        cyl("PeGeladeira", (sx * (w - 0.10), -0.30, 0.03), 0.05, 0.06, ESCURA)
        box("DobradicaGeladeira", (sx * (w - 0.08), -0.30, 2.11),
            (0.07, 0.10, 0.035), puxador_m, 0.01)
        for i in range(4):
            box("RespiroGeladeira", (sx * (w + 0.004), 0.18, 0.35 + i * 0.13),
                (0.008, 0.16, 0.035), ESCURA, 0.004)

    # rodada 22 geladeira: door gasket seams, logo plate, note
    # paper under a magnet, filter indicator, front levelers
    box("BorrachaPortaGeladeira", (0, -0.418, 1.06), (w - 0.015, 0.010, 0.98),
        ESCURA, 0.008)
    # rodada 57: interior simples atras das portas (painel de
    # fundo + prateleiras + potinhos entre corpo e porta; com a
    # porta fechada fica escondido, aberta no jogo aparece)
    box("InteriorFundoGeladeira", (0, -0.424, 1.06), (w - 0.06, 0.006, 0.94),
        BRANCO, 0.01)
    for _iz in (0.45, 0.85, 1.25, 1.65):
        box("InteriorPrateleiraGeladeira", (0, -0.432, _iz),
            (w - 0.10, 0.008, 0.012), DETALHE, 0.004)
        for _ix in (-0.55, -0.18, 0.20, 0.55):
            # rodada 62: pote achatado em Y (cilindro vazava pela
            # porta fechada: raio 0,045 > vao interior-porta)
            sphere("InteriorPoteGeladeira",
                   (_ix * w, -0.434, _iz + 0.07), (0.045, 0.008, 0.055),
                   [VERMELHO, AMBAR, VERDE_CLARO, BRANCO][
                       int((_ix + 1) * 2) % 4], segments=14, rings=10)
    box("InteriorLuzGeladeira", (0, -0.430, 1.98), (0.16, 0.006, 0.03),
        BRANCO, 0.004)
    box("LogoGeladeira", (w * 0.45, -0.455, 1.95), (0.11, 0.010, 0.030),
        puxador_m, 0.005)
    box("BilheteGeladeira", (-w * 0.38, -0.452, 1.30), (0.13, 0.008, 0.17),
        BRANCO, 0.004, rot=(0, 0, math.radians(-4)))
    for i in range(3):
        raw_box("LinhaBilheteGeladeira", (-w * 0.38, -0.458, 1.36 - i * 0.05),
                (0.09, 0.003, 0.008), DETALHE)
    sphere("LedFiltroGeladeira", (-w * 0.45 + 0.09, -0.458, 1.88),
           (0.014, 0.008, 0.014), VERDE_CLARO, segments=10, rings=6)
    for sx in (1, -1):
        cyl("NiveladorGeladeira", (sx * (w - 0.10), -0.38, 0.025), 0.045,
            0.05, puxador_m)

    # rodada 43: copo no dispenser/gaveta de gelo, selo, trava
    if sbs:
        cyl("CopoDispenserGeladeira", (-w * 0.52, -0.50, 1.16), 0.055, 0.13,
            VIDRO, vertices=18, r2=0.045)
    box("SeloEnergiaGeladeira", (w * 0.62, -0.455, 1.62), (0.075, 0.008, 0.11),
        AMBAR, 0.004)
    box("FaixaSeloGeladeira", (w * 0.62, -0.462, 1.66), (0.06, 0.004, 0.025),
        VERDE, 0.002)
    cyl("TravaPortaGeladeira", (w - 0.06, -0.46, 1.36), 0.022, 0.03,
        puxador_m, (math.radians(90), 0, 0), vertices=12)
    # rodada 62: imas coloridos e dobradicas do topo
    for _ix, _iz, _m in ((-0.55, 1.52, VERMELHO), (-0.30, 1.62, AMBAR),
                         (-0.42, 1.12, VERDE_CLARO)):
        cyl("ImaGeladeira", (_ix * w, -0.458, _iz), 0.028, 0.012, _m,
            (math.radians(90), 0, 0), vertices=16)
    for sx in (1, -1):
        box("DobradicaTopoGeladeira", (sx * (w - 0.12), -0.30, 2.06),
            (0.07, 0.10, 0.025), puxador_m, 0.006)
    # rodada 81: digitos do display, tampas dos puxadores,
    # parafusos da grade inferior, vedacao lateral das portas
    for i in range(3):
        box("DigitoGeladeira", (-w * 0.45 - 0.05 + i * 0.05, -0.466,
                                1.88), (0.016, 0.004, 0.032),
            VERDE_CLARO, 0.002)
    for _hz in ((1.73, 1.43, 1.31, 0.79) if not sbs else (1.61, 0.89)):
        _hx = (w - 0.13) if not sbs else 0.055
        sphere("TampaPuxadorGeladeira", (_hx, -0.50, _hz),
               (0.026, 0.026, 0.026), puxador_m, segments=12, rings=8)
    for sx in (-1, 1):
        cyl("ParafusoGradeGeladeira", (sx * (w - 0.12), -0.448, 0.10),
            0.012, 0.010, CROMO, (math.radians(90), 0, 0), vertices=10)
        box("VedacaoLateralGeladeira", (sx * (w - 0.035), -0.44, 1.06),
            (0.010, 0.012, 0.94), ESCURA)

def build_teclado():
    corpo_m = pmat("CorpoTecladoCor", "corpo", "plastic", ESCURA, 0.45)
    teclas_m = pmat("TeclasTecladoCor", "teclas", "plastic", BRANCO, 0.35)
    acento_m = pmat("AcentoTecladoCor", "acento", "plastic", EXTRA, 0.4)
    pe_m = pmat("PeTecladoCor", "pe", "metal", corpo_m, 0.4, 0.6)
    piano = SUB == "piano"
    bz = 0.98                                   # centro do corpo
    # corpo longo + painel traseiro (+Y) com display/botoes/caixas
    box("CorpoTeclado", (0, 0, bz), (1.06, 0.36, 0.10), corpo_m, 0.035)
    box("PainelTeclado", (0, 0.24, bz + 0.105), (1.00, 0.11, 0.018),
        corpo_m, 0.01)
    box("DisplayTeclado", (-0.62, 0.24, bz + 0.128), (0.20, 0.065, 0.010),
        shade_mat("DisplayTecladoCor", "acento", 1.1, "glass",
                  (0.02, 0.25, 0.45), 0.15), 0.006)
    _pal = [acento_m, VERMELHO, AMBAR,
            mat("BotaoVerdeTeclado", (0.05, 0.50, 0.14), 0.4, 0.0,
                "plastic", 1.5),
            mat("BotaoAzulTeclado", (0.03, 0.22, 0.80), 0.4, 0.0,
                "plastic", 1.5)]
    for i in range(8):
        cyl("BotaoTeclado", (-0.28 + i * 0.11, 0.24, bz + 0.125), 0.032,
            0.022, _pal[i % len(_pal)])
    for sx in (1, -1):                          # grades de alto-falante
        for r in range(3):
            for c in range(5):
                cyl("SomTeclado", (sx * (0.78 + c * 0.055), 0.17 + r * 0.07,
                                   bz + 0.122), 0.014, 0.012, ESCURA)
    # teclas brancas na frente (-Y) + pretas no padrao 2-3
    n = 29
    kw = 1.92 / n
    for i in range(n):
        x = -0.96 + kw * (i + 0.5)
        box("TeclaBranca", (x, -0.16, bz + 0.085), (kw * 0.46, 0.19, 0.028),
            teclas_m, 0.006)
    for i in range(n - 1):
        if i % 7 in (2, 6):
            continue
        x = -0.96 + kw * (i + 1)
        box("TeclaPreta", (x, -0.045, bz + 0.115), (kw * 0.30, 0.115, 0.035),
            ESCURA, 0.006)
    # rodas de pitch/modulacao na esquerda + estante de partitura
    for i, dx in enumerate((-1.00, -0.90)):
        cyl("RodaTeclado", (dx, 0.10, bz + 0.10), 0.045, 0.035,
            acento_m if i == 0 else corpo_m, (0, math.radians(90), 0))
    box("EstantePartitura", (0, 0.40, bz + 0.30), (0.42, 0.015, 0.26),
        corpo_m, 0.008, rot=(math.radians(-18), 0, 0))
    box("Partitura", (0, 0.385, bz + 0.31), (0.36, 0.008, 0.21), BRANCO,
        0.005, rot=(math.radians(-18), 0, 0))
    if piano:   # pes retos, lira de pedais e tampa de teclas
        for sx in (1, -1):
            for sy in (1, -1):
                box("PePiano", (sx * 0.94, sy * 0.26, 0.44),
                    (0.055, 0.055, 0.44), pe_m, 0.015)
                cyl("RodizioPiano", (sx * 0.94, sy * 0.26, 0.035), 0.045,
                    0.05, ESCURA, (0, math.radians(90), 0))
        box("LiraPedais", (0, -0.05, 0.30), (0.16, 0.05, 0.28), pe_m, 0.015)
        for i in range(3):
            box("PedalPiano", (-0.09 + i * 0.09, -0.16, 0.06),
                (0.030, 0.09, 0.018),
                mat("PedalOuro", (0.72, 0.50, 0.10), 0.3, 0.9, "chrome", 1.5),
                0.006)
    else:       # pe em X dos dois lados + barras de apoio
        for sx in (0.78, -0.78):
            tube("PeXTeclado", (sx, -0.30, 0.06), (sx, 0.30, bz - 0.12),
                 0.032, pe_m)
            tube("PeXTeclado", (sx, 0.30, 0.06), (sx, -0.30, bz - 0.12),
                 0.032, pe_m)
            sphere("PivoPeTeclado", (sx, 0, (bz - 0.06) / 2),
                   (0.05, 0.05, 0.05), ESCURA)
        for sy in (0.30, -0.30):
            tube("BarraPeTeclado", (-0.95, sy, 0.06), (0.95, sy, 0.06),
                 0.030, pe_m)
            tube("ApoioTeclado", (-0.95, sy * 0.8, bz - 0.12),
                 (0.95, sy * 0.8, bz - 0.12), 0.028, pe_m)

    # rodada 22 teclado: red felt strip over the keys, volume
    # knob, side headphone jack, sustain pedal + cable (teclado)
    box("FeltroTeclado", (0, 0.035, bz + 0.105), (0.97, 0.018, 0.012),
        VERMELHO, 0.004)
    cyl("VolumeTeclado", (-0.88, 0.24, bz + 0.13), 0.045, 0.035, acento_m)
    cyl("FoneTeclado", (1.065, -0.10, bz), 0.028, 0.03, ESCURA,
        (0, math.radians(90), 0))
    if not piano:
        box("PedalSustainTeclado", (0.25, -0.52, 0.035), (0.09, 0.16, 0.025),
            ESCURA, 0.01, rot=(math.radians(-8), 0, 0))
        poly_tube("CaboPedalTeclado", [(0.25, -0.38, 0.04),
                                       (0.42, -0.10, 0.03),
                                       (0.55, 0.28, 0.30),
                                       (0.55, 0.34, bz - 0.05)],
                  0.010, ESCURA)
    else:
        box("LogoPiano", (0, 0.045, bz + 0.16), (0.16, 0.010, 0.028),
            CROMO, 0.004)

def build_planta():
    folha_m = pmat("FolhaPlantaCor", "folha", "leaf", VERDE, 0.75)
    folha2_m = shade_mat("FolhaClaraPlantaCor", "folha", 1.45, "leaf",
                         (0.09, 0.45, 0.12), 0.75)
    vaso_m = pmat("VasoPlantaCor", "vaso", "plaster", EXTRA, 0.8)
    flor_m = pmat("FlorPlantaCor", "flor", "plastic", VERMELHO, 0.5)
    # prato + vaso afunilado (lathe) + borda + faixa + terra
    cyl("PratoPlanta", (0, 0, 0.035), 0.55, 0.07, vaso_m, vertices=32)
    torus("BordaPratoPlanta", (0, 0, 0.07), 0.53, 0.028, vaso_m)
    lathe("VasoPlanta", (0, 0, 0), [(0.37, 0.07), (0.42, 0.22), (0.49, 0.58),
                                    (0.52, 0.66)], vaso_m, segments=32)
    torus("BordaVasoPlanta", (0, 0, 0.68), 0.53, 0.05, vaso_m)
    cyl("FaixaVasoPlanta", (0, 0, 0.38), 0.47, 0.10,
        shade_mat("FaixaVasoCor", "vaso", 0.72, "fabric",
                  col("extra", (0.5, 0.25, 0.12)), 0.85), vertices=32)
    cyl("TerraPlanta", (0, 0, 0.66), 0.48, 0.05,
        mat("TerraCor", (0.10, 0.055, 0.025), 0.95, 0.0, "fabric", 3.0),
        vertices=28)
    for i in range(9):                          # pedrinhas na terra
        a = i * 2.4
        sphere("PedraPlanta", (math.cos(a) * 0.32, math.sin(a) * 0.32, 0.695),
               (0.045, 0.04, 0.028), BRANCO)
    # caules + folhas em duas camadas radiando do centro
    folhas = [(0.0, 0.95, 0.62), (0.8, 0.88, 0.55), (1.7, 0.98, 0.60),
              (2.5, 0.85, 0.52), (3.3, 0.94, 0.60), (4.1, 0.87, 0.54),
              (4.9, 0.96, 0.58), (5.6, 0.86, 0.52),
              (0.4, 0.62, 0.78), (1.3, 0.58, 0.84), (2.1, 0.64, 0.76),
              (3.0, 0.57, 0.86), (3.8, 0.63, 0.78), (4.6, 0.58, 0.83),
              (5.3, 0.62, 0.77), (6.0, 0.59, 0.85)]
    for i, (ang, dist, alt) in enumerate(folhas):
        tip = (math.cos(ang) * dist * 0.52, math.sin(ang) * dist * 0.52,
               0.68 + alt * 0.92)
        mid = (tip[0] * 0.55, tip[1] * 0.55, 0.68 + alt * 0.58)
        tube("CaulePlanta", (0, 0, 0.66), mid, 0.022, VERDE)
        tube("CaulePlanta", mid, tip, 0.016, VERDE, r2=0.010)
        sphere("FolhaPlanta", tip, (0.25, 0.085, 0.37),
               folha_m if i % 2 else folha2_m, segments=20, rings=12)
        # folha apontando pra fora: gira a elipse no rumo do caule
        _o = bpy.context.scene.objects[-1]
        _o.rotation_euler = (math.radians(38), 0, ang + math.pi / 2)
    if SUB == "flor":   # flores coloridas entre as folhas
        for i in range(7):
            ang = i * 0.9 + 0.3
            pos = (math.cos(ang) * 0.30, math.sin(ang) * 0.30,
                   1.22 + (i % 3) * 0.15)
            tube("CauleFlor", (0, 0, 0.68), pos, 0.014, VERDE)
            for k in range(5):
                pa = k * math.radians(72)
                sphere("PetalaFlor",
                       (pos[0] + math.cos(pa) * 0.075,
                        pos[1] + math.sin(pa) * 0.075, pos[2]),
                       (0.085, 0.085, 0.035), flor_m)
            sphere("MioloFlor", (pos[0], pos[1], pos[2] + 0.025),
                   (0.045, 0.045, 0.035),
                   mat("MioloFlorCor", (0.95, 0.70, 0.08), 0.6, 0.0,
                       "plastic", 1.5))

    # rodada 23 planta: center sprout, droplets on leaves, water
    # in the saucer, moss balls; buds when it is a flower plant
    tube("BrotoPlanta", (0, 0, 0.66), (0.03, -0.02, 1.05), 0.018, VERDE)
    sphere("FolhaBrotoPlanta", (0.05, -0.03, 1.14), (0.11, 0.045, 0.17),
           folha2_m, segments=16, rings=10)
    for i in range(8):
        ang = folhas[i][0]
        sphere("GotaFolhaPlanta",
               (math.cos(ang) * 0.30, math.sin(ang) * 0.30,
                1.02 + (i % 3) * 0.12),
               (0.022, 0.022, 0.028), VIDRO, segments=12, rings=8)
    cyl("AguaPratoPlanta", (0, 0, 0.075), 0.50, 0.012, VIDRO, vertices=28)
    for i in range(5):
        a = i * 1.7 + 0.5
        sphere("MusgoPlanta", (math.cos(a) * 0.34, math.sin(a) * 0.34, 0.70),
               (0.075, 0.07, 0.045), VERDE, segments=14, rings=10)
    if SUB == "flor":
        for i in range(4):
            ang = i * 1.6 + 0.8
            pos = (math.cos(ang) * 0.38, math.sin(ang) * 0.38, 1.30)
            tube("CauleBotaoFlor", (0, 0, 0.68), pos, 0.011, VERDE)
            cone("BotaoFlor", (pos[0], pos[1], pos[2] + 0.06), 0.045, 0.12,
                 flor_m, vertices=14)

def build_hamburguer():
    pao_m = pmat("PaoHamburguerCor", "pao", "plastic",
                 mat("PaoPadrao", (0.72, 0.38, 0.12), 0.8, 0.0, "fabric", 2.0),
                 0.8)
    alface_m = pmat("AlfaceHamburguerCor", "alface", "leaf", VERDE_CLARO, 0.7)
    queijo_m = pmat("QueijoHamburguerCor", "queijo", "plastic",
                    mat("QueijoPadrao", (0.90, 0.45, 0.03), 0.45, 0.0,
                        "plastic", 1.5), 0.45)
    carne_m = pmat("CarneHamburguerCor", "carne", "plastic",
                   mat("CarnePadrao", (0.20, 0.08, 0.03), 0.9, 0.0,
                       "fabric", 2.5), 0.9)
    tomate_m = pmat("TomateHamburguerCor", "tomate", "paint", VERMELHO, 0.35)
    # prato + pao de baixo + carne + tomate + queijo + alface + cupula
    cyl("PratoHamburguer", (0, 0, 0.035), 0.98, 0.07, BRANCO, vertices=40)
    torus("BordaPratoHamburguer", (0, 0, 0.07), 0.94, 0.035, BRANCO)
    sphere("PaoBaixoHamburguer", (0, 0, 0.20), (0.78, 0.78, 0.20), pao_m,
           segments=36, rings=18)
    cyl("CarneHamburguer", (0, 0, 0.42), 0.80, 0.20, carne_m, vertices=36)
    torus("BordaCarneHamburguer", (0, 0, 0.42), 0.78, 0.075, carne_m)
    cyl("TomateHamburguer", (0, 0, 0.555), 0.73, 0.075, tomate_m, vertices=36)
    box("QueijoHamburguer", (0, 0, 0.625), (0.64, 0.64, 0.028), queijo_m,
        0.02, rot=(0, 0, math.radians(45)))
    for i in range(4):                          # queijo escorrendo
        a = math.radians(45 + i * 90)
        sphere("QueijoEscorrendo", (math.cos(a) * 0.82, math.sin(a) * 0.82,
                                    0.55), (0.09, 0.09, 0.16), queijo_m)
    for i in range(11):                         # folhas de alface em volta
        a = i * 2 * math.pi / 11
        sphere("AlfaceHamburguer", (math.cos(a) * 0.76, math.sin(a) * 0.76,
                                    0.69), (0.24, 0.24, 0.075), alface_m)
    sphere("PaoTopoHamburguer", (0, 0, 0.74), (0.80, 0.80, 0.44), pao_m,
           segments=36, rings=18)
    _gergelim = mat("GergelimCor", (0.92, 0.84, 0.62), 0.7, 0.0, "fabric", 1.5)
    for i in range(16):                         # gergelim na cupula
        a = i * 2.39996
        rr = 0.18 + (i % 5) * 0.13
        x, y = math.cos(a) * rr, math.sin(a) * rr
        z = 0.74 + 0.44 * math.sqrt(max(0.0, 1 - (rr / 0.80) ** 2)) + 0.008
        sphere("GergelimHamburguer", (x, y, z), (0.045, 0.028, 0.018),
               _gergelim)

    # rodada 24 hamburguer: onion rings, bacon strips, pickle
    # slices, sauce drips, toothpick with flag in the bun colour
    for i, (ox, oy) in enumerate(((0.30, 0.18), (-0.28, -0.22), (0.05, -0.42))):
        torus("AnelCebolaHamburguer", (ox, oy, 0.66), 0.13, 0.028, BRANCO)
    for i, ang in enumerate((25, 145, 265)):
        a = math.radians(ang)
        box("BaconHamburguer", (math.cos(a) * 0.55, math.sin(a) * 0.55, 0.60),
            (0.34, 0.085, 0.022),
            mat("BaconCor", (0.45, 0.10, 0.06), 0.55, 0.0, "fabric", 2.0),
            0.01, rot=(0, 0, a + 0.5))
    for i in range(4):
        a = i * math.radians(90) + 0.6
        cyl("PiclesHamburguer", (math.cos(a) * 0.62, math.sin(a) * 0.62, 0.645),
            0.11, 0.035, VERDE, vertices=20)
    for i in range(5):
        a = i * 1.35 + 0.4
        sphere("MolhoHamburguer", (math.cos(a) * 0.80, math.sin(a) * 0.80,
                                   0.50), (0.055, 0.055, 0.10), queijo_m,
               segments=14, rings=10)
    cyl("PalitoHamburguer", (0, 0, 1.28), 0.014, 0.42, MARROM, vertices=10)
    box("BandeirinhaHamburguer", (0.09, 0, 1.44), (0.09, 0.008, 0.055),
        tomate_m, 0.004)

def build_castelo():
    parede_m = pmat("ParedeCasteloCor", "parede", "plaster", PRINCIPAL, 0.85)
    telhado_m = pmat("TelhadoCasteloCor", "telhado", "roof", EXTRA, 0.7)
    porta_m = pmat("PortaCasteloCor", "porta", "wood", MARROM, 0.7)
    janela_m = pmat("JanelaCasteloCor", "janela", "glass", VIDRO, 0.15, 0.3)
    bandeira_m = pmat("BandeiraCasteloCor", "bandeira", "fabric", VERMELHO, 0.8)
    pedra_m = shade_mat("PedraCasteloCor", "parede", 0.78, "plaster",
                        col("principal", (0.55, 0.52, 0.47)), 0.9)
    # plataforma + muralha central ameada
    box("BaseCastelo", (0, 0, 0.06), (1.12, 0.58, 0.06), pedra_m, 0.02)
    box("MuralhaCastelo", (0, 0, 0.72), (0.58, 0.44, 0.60), parede_m, 0.025)
    for i in range(5):
        x = -0.48 + i * 0.24
        box("AmeiaCastelo", (x, -0.40, 1.40), (0.075, 0.07, 0.09), parede_m,
            0.012)
        box("AmeiaCasteloTras", (x, 0.40, 1.40), (0.075, 0.07, 0.09),
            parede_m, 0.012)
    for sx in (1, -1):
        for i in range(3):
            box("AmeiaLateralCastelo", (sx * 0.55, -0.24 + i * 0.24, 1.40),
                (0.07, 0.075, 0.09), parede_m, 0.012)
    box("CornijaCastelo", (0, 0, 1.33), (0.62, 0.48, 0.045), pedra_m, 0.012)
    # torres laterais com telhado conico, janelas e fiadas de pedra
    for sx in (1, -1):
        cx = sx * 0.84
        cyl("TorreCastelo", (cx, 0, 0.78), 0.31, 1.44, parede_m, vertices=28)
        torus("CornijaTorreCastelo", (cx, 0, 1.48), 0.325, 0.040, pedra_m)
        cone("TelhadoTorreCastelo", (cx, 0, 1.82), 0.43, 0.68, telhado_m,
             vertices=28)
        sphere("PinaculoCastelo", (cx, 0, 2.20), (0.055, 0.055, 0.075),
               bandeira_m)
        for zz in (0.55, 1.05):
            box("JanelaTorreCastelo", (cx, -0.30, zz), (0.075, 0.03, 0.14),
                janela_m, 0.01)
            cyl("ArcoJanelaTorre", (cx, -0.30, zz + 0.14), 0.075, 0.06,
                janela_m, (math.radians(90), 0, 0))
            box("PeitorilTorreCastelo", (cx, -0.315, zz - 0.17),
                (0.11, 0.035, 0.025), pedra_m, 0.008)
        for i in range(4):
            torus("FiadaTorreCastelo", (cx, 0, 0.32 + i * 0.32), 0.312,
                  0.014, pedra_m)
    # torreao central com bandeira
    cyl("TorreaoCastelo", (0, 0.10, 1.58), 0.24, 0.52, parede_m, vertices=24)
    cone("TelhadoTorreaoCastelo", (0, 0.10, 2.02), 0.33, 0.50, telhado_m,
         vertices=24)
    tube("MastroCastelo", (0, 0.10, 2.24), (0, 0.10, 2.62), 0.016, ESCURA)
    box("BandeiraCastelo", (0.16, 0.10, 2.52), (0.16, 0.012, 0.085),
        bandeira_m, 0.006)
    box("JanelaTorreaoCastelo", (0, -0.13, 1.62), (0.07, 0.03, 0.13),
        janela_m, 0.01)
    # janelas da muralha + fiadas + estandartes
    for x in (-0.36, 0.36):
        box("JanelaCastelo", (x, -0.445, 1.02), (0.085, 0.025, 0.16),
            janela_m, 0.01)
        cyl("ArcoJanelaCastelo", (x, -0.445, 1.18), 0.085, 0.05, janela_m,
            (math.radians(90), 0, 0))
        box("EstandarteCastelo", (x, -0.465, 0.68), (0.11, 0.016, 0.26),
            bandeira_m, 0.008)
        cyl("BrasaoCastelo", (x, -0.478, 0.74), 0.055, 0.018, AMBAR,
            (math.radians(90), 0, 0))
    for i in range(4):
        box("FiadaMuralhaCastelo", (0, -0.448, 0.30 + i * 0.30),
            (0.57, 0.012, 0.018), pedra_m, 0.005)
    # portao em arco com grade, degraus e tochas
    box("PortaoCastelo", (0, -0.44, 0.42), (0.20, 0.035, 0.34), porta_m, 0.015)
    cyl("ArcoPortaoCastelo", (0, -0.44, 0.76), 0.20, 0.07, porta_m,
        (math.radians(90), 0, 0))
    torus("MolduraPortaoCastelo", (0, -0.465, 0.76), 0.21, 0.028, pedra_m,
          (math.radians(90), 0, 0))
    for i in range(5):
        box("GradePortaoCastelo", (-0.14 + i * 0.07, -0.462, 0.50),
            (0.014, 0.010, 0.30), ESCURA, 0.004)
    box("DegrauCastelo", (0, -0.62, 0.05), (0.34, 0.16, 0.05), pedra_m, 0.012)
    box("DegrauCastelo2", (0, -0.54, 0.12), (0.28, 0.10, 0.04), pedra_m, 0.012)
    for sx in (1, -1):
        tube("TochaCastelo", (sx * 0.30, -0.48, 0.55), (sx * 0.30, -0.52, 0.82),
             0.022, MARROM)
        cone("ChamaTochaCastelo", (sx * 0.30, -0.53, 0.92), 0.055, 0.18,
             AMBAR, vertices=14)
    # rodada 24 castelo: portcullis cross bars, drawbridge chains,
    # arrow slits, corner stones, moat ring in glass blue
    for i in range(3):
        box("GradePortaoCasteloH", (0, -0.464, 0.34 + i * 0.16),
            (0.17, 0.010, 0.016), ESCURA, 0.004)
    for sx in (1, -1):
        tube("CorrentePonteCastelo", (sx * 0.24, -0.46, 0.92),
             (sx * 0.30, -0.78, 0.10), 0.012, ESCURA)
        box("SeteiraCastelo", (sx * 0.84, -0.315, 1.32), (0.022, 0.020, 0.11),
            ESCURA, 0.004)
        for i in range(4):
            box("PedraCantoCastelo", (sx * 0.575, -0.435, 0.30 + i * 0.30),
                (0.055, 0.030, 0.11), pedra_m, 0.008)
    torus("FossoCastelo", (0, 0, 0.025), 1.02, 0.085, VIDRO)


# ---- rodada 28: categorias novas (estante/cama/bateria/pizza/guarda-roupa) ----
def build_estante():
    madeira_m = pmat("EstanteCor", "madeira", "wood", PRINCIPAL, 0.65)
    fundo_m = shade_mat("FundoEstanteCor", "madeira", 0.72, "wood",
                        col("principal", (0.45, 0.3, 0.18)), 0.75)
    livro_m = pmat("LivroEstanteCor", "livro", "plastic", EXTRA, 0.55)
    W, H, D = 0.85, 1.05, 0.24
    box("FundoEstante", (0, D - 0.02, H), (W, 0.025, H), fundo_m, 0.01)
    for sx in (-1, 1):
        box("LateralEstante", (sx * (W - 0.035), 0, H), (0.035, D, H), madeira_m, 0.012)
    box("TopoEstante", (0, 0, 2 * H - 0.035), (W, D, 0.035), madeira_m, 0.012)
    box("BaseEstante", (0, 0, 0.07), (W, D, 0.07), madeira_m, 0.012)
    box("RodapeEstante", (0, -D + 0.01, 0.035), (W - 0.04, 0.02, 0.035), fundo_m, 0.006)
    cores_livro = [livro_m, EXTRA, VERMELHO, VERDE, AMBAR, BRANCO, SECUNDARIA]
    for prateleira in range(4):
        z = 0.14 + prateleira * 0.48
        if prateleira:
            box("PrateleiraEstante", (0, 0, z), (W - 0.07, D - 0.02, 0.028), madeira_m, 0.008)
        # fileira de livros com alturas/larguras variadas + um deitado
        x = -W + 0.13
        i = 0
        while x < W - 0.24:
            lw = 0.030 + 0.012 * ((i * 7 + prateleira * 3) % 3)
            lh = 0.155 + 0.022 * ((i * 5 + prateleira) % 3)
            box("LivroEstante", (x + lw, -0.02, z + 0.028 + lh),
                (lw, 0.15, lh), cores_livro[(i + prateleira * 2) % len(cores_livro)], 0.006)
            x += 2 * lw + 0.008; i += 1
        box("LivroDeitadoEstante", (W - 0.20, -0.02, z + 0.055),
            (0.13, 0.15, 0.028), cores_livro[(prateleira + 3) % len(cores_livro)], 0.006)
        box("LivroDeitadoEstante2", (W - 0.20, -0.02, z + 0.112),
            (0.115, 0.14, 0.028), cores_livro[(prateleira + 5) % len(cores_livro)], 0.006)

    # rodada 43: pes, caixa organizadora (vaso/quadro no topo
    # testados e removidos: entravam na altura e encolhiam a estante)
    for sx in (-1, 1):
        cyl("PeEstante", (sx * (W - 0.10), -D + 0.08, 0.025), 0.035, 0.05,
            fundo_m, vertices=12)
    box("CaixaOrganizadoraEstante", (-W + 0.34, -0.02, 0.14 + 3 * 0.48 + 0.16),
        (0.20, 0.16, 0.14), EXTRA, 0.015)
    box("EtiquetaCaixaEstante", (-W + 0.34, -0.185, 0.14 + 3 * 0.48 + 0.16),
        (0.09, 0.006, 0.045), BRANCO, 0.003)

def build_cama():
    madeira_m = pmat("CamaCor", "madeira", "wood", PRINCIPAL, 0.65)
    colcha_m = pmat("ColchaCamaCor", "colcha", "fabric", EXTRA, 0.9)
    _foto_cama = _tela_foto_mat(0.0)  # rodada 179: estampa da colcha
    if _foto_cama:
        colcha_m = _foto_cama
        print("TEXTURA179 cama colcha")
    lencol_m = pmat("LencolCamaCor", "lencol", "fabric", BRANCO, 0.9)
    travesseiro_m = pmat("TravesseiroCamaCor", "travesseiro", "fabric", BRANCO, 0.95)
    casal = SUB == "casal"
    W = 0.95 if casal else 0.62   # meia largura
    L = 1.15                      # meio comprimento (x)
    # cabeceira + peseira + estrado
    box("CabeceiraCama", (-L, 0, 0.62), (0.055, W, 0.62), madeira_m, 0.025)
    for i in range(5 if casal else 3):
        y = -W + 0.18 + i * (2 * W - 0.36) / max(1, (4 if casal else 2))
        box("RipinhaCabeceira", (-L + 0.045, y, 0.72), (0.02, 0.045, 0.42), madeira_m, 0.01)
    box("PeseiraCama", (L, 0, 0.34), (0.05, W, 0.34), madeira_m, 0.025)
    box("EstradoCama", (0, 0, 0.26), (L, W, 0.09), madeira_m, 0.02)
    for sx in (-1, 1):
        for sy in (-1, 1):
            cyl("PeCama", (sx * (L - 0.08), sy * (W - 0.08), 0.09), 0.045, 0.18, madeira_m)
    # colchao + lencol dobrado + colcha com queda lateral
    soft_box("ColchaoCama", (0, 0, 0.44), (L - 0.03, W - 0.02, 0.13), lencol_m)
    soft_box("ColchaCama", (0.28, 0, 0.52), (L - 0.34, W + 0.015, 0.085), colcha_m)
    box("DobraLencolCama", (-0.52, 0, 0.565), (0.16, W - 0.04, 0.035), lencol_m, 0.015)
    for sy in (-1, 1):
        box("QuedaColchaCama", (0.28, sy * (W + 0.01), 0.38),
            (L - 0.36, 0.025, 0.16), colcha_m, 0.012)
    # travesseiro(s) encostado(s) na cabeceira
    ys = (-W / 2, W / 2) if casal else (0,)
    for y in ys:
        soft_box("TravesseiroCama", (-L + 0.30, y, 0.66),
                 (0.20, W / 2 - 0.06 if casal else W - 0.14, 0.11),
                 travesseiro_m, rot=(0, math.radians(-18), 0))
    # almofada decorativa na cor da colcha
    soft_box("AlmofadaCama", (-L + 0.52, 0, 0.62), (0.13, 0.24, 0.20),
             colcha_m, rot=(0, math.radians(-12), math.radians(6)))

    # rodada 43: costura da colcha, botoes, franja, rodizios
    # (tapete testado e removido: alargava o footprint pra 2,30m)
    for i in range(5):
        box("CosturaColchaCama", (-0.35 + i * 0.34, 0, 0.608),
            (0.008, W - 0.06, 0.006), lencol_m, 0.002)
    for y in ys:
        sphere("BotaoTravesseiroCama", (-L + 0.42, y, 0.74),
               (0.035, 0.035, 0.02), colcha_m, segments=12, rings=8)
    for i in range(9):
        cyl("FranjaColchaCama", (L - 0.10, -W + 0.12 + i * (2 * W - 0.24) / 8,
                                 0.30), 0.012, 0.14, colcha_m, vertices=8)
    for sx in (-1, 1):
        for sy in (-1, 1):
            sphere("RodizioCama", (sx * (L - 0.08), sy * (W - 0.08), 0.045),
                   (0.045, 0.045, 0.045), ESCURA, segments=12, rings=8)

def build_bateria():
    casco_m = pmat("CascoBateriaCor", "casco", "paint", PRINCIPAL, 0.3, 0.1)
    pele_m = pmat("PeleBateriaCor", "pele", "plastic", BRANCO, 0.6)
    prato_m = pmat("PratoBateriaCor", "prato", "metal",
                   mat("PratoPadrao", (0.72, 0.52, 0.14), 0.28, 0.9, "chrome", 1.0), 0.28, 0.9)
    def tambor(nome, loc, r, prof, rot=(math.radians(90), 0, 0)):
        cyl(nome, loc, r, prof, casco_m, rot, vertices=28)
        # pele frontal (circulo claro) + aro cromado
        d = prof / 2 + 0.006
        cyl(nome + "Pele", (loc[0], loc[1] - d, loc[2]), r * 0.92, 0.012, pele_m, rot, vertices=28)
        torus(nome + "Aro", (loc[0], loc[1] - d, loc[2]), r * 0.97, 0.016, CROMO,
              rot=(0, 0, 0))
    # bumbo central + logo na pele
    tambor("BumboBateria", (0, 0.05, 0.52), 0.50, 0.42)
    cyl("LogoBumbo", (0, -0.175, 0.62), 0.13, 0.014, casco_m, (math.radians(90), 0, 0), vertices=24)
    # tons sobre o bumbo, caixa e surdo dos lados
    tambor("TomBateria1", (-0.30, -0.02, 1.16), 0.235, 0.30)
    tambor("TomBateria2", (0.30, -0.02, 1.16), 0.26, 0.32)
    tambor("CaixaBateria", (-0.78, -0.28, 0.72), 0.30, 0.20, rot=(math.radians(78), 0, 0))
    tambor("SurdoBateria", (0.82, -0.10, 0.58), 0.34, 0.42, rot=(math.radians(84), 0, 0))
    # estantes (tripes) da caixa/surdo/pratos
    def tripe(x, y, ztop):
        cyl("EstanteBateria", (x, y, ztop / 2), 0.022, ztop, CROMO)
        for i in range(3):
            a = math.radians(i * 120 + 30)
            tube("PeEstanteBateria", (x, y, 0.22),
                 (x + math.cos(a) * 0.30, y + math.sin(a) * 0.30, 0.02), 0.016, CROMO)
    tripe(-0.78, -0.24, 0.62); tripe(0.82, -0.06, 0.42)
    # pratos: chimbal, crash e ride em estantes altas
    def prato(nome, x, y, z, r, tilt):
        tripe(x, y, z - 0.03)
        cone(nome, (x, y, z), r, 0.055, prato_m, rot=(tilt, 0, 0), vertices=32)
        sphere(nome + "Cupula", (x, y - math.sin(tilt) * 0.02, z + 0.035),
               (0.09, 0.09, 0.045), prato_m)
    prato("ChimbalBateria", -1.08, -0.30, 1.02, 0.30, math.radians(6))
    cyl("ChimbalBaixo", (-1.08, -0.30, 0.965), 0.30, 0.018, prato_m, vertices=32)
    prato("CrashBateria", -0.72, 0.08, 1.62, 0.36, math.radians(14))
    prato("RideBateria", 0.86, -0.02, 1.42, 0.42, math.radians(10))
    # pedal do bumbo + banqueta atras
    box("PedalBumbo", (0, -0.42, 0.035), (0.09, 0.20, 0.025), ESCURA, 0.01,
        rot=(math.radians(-10), 0, 0))
    cyl("BanquetaBateria", (0, 0.78, 0.62), 0.30, 0.11, ESCURA, vertices=28)
    tripe(0, 0.78, 0.56)
    # baquetas sobre a caixa
    for dx in (-0.05, 0.05):
        tube("BaquetaBateria", (-0.92 + dx, -0.48, 0.86), (-0.62 + dx, -0.16, 0.88), 0.016, MARROM)

def build_pizza():
    massa_m = pmat("MassaPizzaCor", "massa", "plastic",
                   mat("MassaPadrao", (0.76, 0.52, 0.24), 0.75, 0.0, "plastic", 2.0), 0.75)
    queijo_m = pmat("QueijoPizzaCor", "queijo", "plastic",
                    mat("QueijoPadrao", (0.92, 0.62, 0.14), 0.55, 0.0, "plastic", 2.0), 0.55)
    molho_m = pmat("MolhoPizzaCor", "molho", "plastic", VERMELHO, 0.6)
    cobertura_m = pmat("CoberturaPizzaCor", "cobertura", "plastic", VERMELHO, 0.55)
    # tabua/prato + massa com borda alta
    cyl("TabuaPizza", (0, 0, 0.035), 1.02, 0.07, MARROM, vertices=40)
    cyl("MassaPizza", (0, 0, 0.105), 0.90, 0.07, massa_m, vertices=40)
    torus("BordaPizza", (0, 0, 0.145), 0.845, 0.075, massa_m)
    cyl("MolhoPizza", (0, 0, 0.142), 0.80, 0.018, molho_m, vertices=40)
    cyl("QueijoPizza", (0, 0, 0.155), 0.77, 0.022, queijo_m, vertices=40)
    # queijo escorrendo na borda em alguns pontos
    for i in range(7):
        a = math.radians(i * 51 + 18)
        sphere("QueijoEscorrendo", (math.cos(a) * 0.80, math.sin(a) * 0.80, 0.125),
               (0.075, 0.075, 0.05), queijo_m)
    # pepperoni/cobertura em aneis + manjericao + azeitona
    pos = [(0, 0)]
    for ring, (rr, n) in enumerate(((0.34, 5), (0.62, 8))):
        for i in range(n):
            a = math.radians(i * 360 / n + ring * 24)
            pos.append((math.cos(a) * rr, math.sin(a) * rr))
    for (x, y) in pos:
        cyl("PepperoniPizza", (x, y, 0.175), 0.105, 0.022, cobertura_m, vertices=24)
        torus("BordaPepperoni", (x, y, 0.182), 0.098, 0.014, cobertura_m)
    for i in range(9):
        a = math.radians(i * 40 + 12); rr = 0.28 + 0.36 * (i % 2)
        sphere("ManjericaoPizza", (math.cos(a) * rr, math.sin(a) * rr, 0.178),
               (0.055, 0.04, 0.016), VERDE)
    for i in range(6):
        a = math.radians(i * 60 + 30)
        torus("AzeitonaPizza", (math.cos(a) * 0.48, math.sin(a) * 0.48, 0.178),
              0.038, 0.020, ESCURA)

def build_guarda_roupa():
    madeira_m = pmat("GuardaRoupaCor", "madeira", "wood", PRINCIPAL, 0.6)
    porta_m = pmat("PortaGuardaRoupaCor", "porta", "wood", madeira_m, 0.6)
    espelho_m = pmat("EspelhoGuardaRoupaCor", "espelho", "glass", VIDRO, 0.12, 0.5)
    W, H, D = 0.95, 1.12, 0.30
    box("CorpoGuardaRoupa", (0, 0.02, H), (W, D, H), madeira_m, 0.02)
    box("TopoGuardaRoupa", (0, 0, 2 * H + 0.025), (W + 0.03, D + 0.03, 0.035), madeira_m, 0.012)
    box("RodapeGuardaRoupa", (0, -D + 0.005, 0.06), (W - 0.03, 0.02, 0.06),
        shade_mat("RodapeGuardaRoupaCor", "madeira", 0.7, "wood",
                  col("principal", (0.45, 0.3, 0.18)), 0.7), 0.008)
    # 3 portas: laterais de madeira com moldura, central com espelho
    for i, cx in enumerate((-0.625, 0.0, 0.625)):
        box("PortaGuardaRoupa", (cx, -D - 0.012, H + 0.10), (0.30, 0.018, H - 0.22), porta_m, 0.01)
        if i == 1:
            box("EspelhoGuardaRoupa", (cx, -D - 0.034, H + 0.16), (0.24, 0.008, H - 0.34), espelho_m, 0.006)
            box("ReflexoEspelho", (cx - 0.08, -D - 0.045, H + 0.42), (0.045, 0.004, 0.42),
                BRANCO, 0.002, rot=(0, 0, math.radians(14)))
        else:
            box("MolduraPortaGuardaRoupa", (cx, -D - 0.034, H + 0.10),
                (0.235, 0.008, H - 0.32),
                shade_mat("MolduraGuardaRoupaCor", "porta", 0.82, "wood",
                          col("principal", (0.45, 0.3, 0.18)), 0.65), 0.006)
        # puxador vertical cromado na borda interna
        px = cx + (0.26 if i == 0 else -0.26 if i == 2 else 0.26)
        cyl("PuxadorGuardaRoupa", (px, -D - 0.065, H + 0.05), 0.016, 0.42, CROMO)
    # gavetas embaixo com puxadores horizontais
    for i, cx in enumerate((-0.47, 0.47)):
        box("GavetaGuardaRoupa", (cx, -D - 0.014, 0.24), (0.45, 0.018, 0.13), porta_m, 0.01)
        cyl("PuxadorGavetaGuardaRoupa", (cx, -D - 0.06, 0.24), 0.014, 0.30, CROMO,
            (0, math.radians(90), 0))

    # rodada 43: fechadura+chave, dobradicas, moldura do espelho, pes
    for i, cx in enumerate((-0.625, 0.0, 0.625)):
        for dz in (-0.62, 0.62):
            box("DobradicaGuardaRoupa", (cx + (0.31 if i < 2 else -0.31),
                -D - 0.02, H + 0.10 + dz), (0.025, 0.02, 0.09), CROMO, 0.005)
    cyl("FechaduraGuardaRoupa", (0.34, -D - 0.045, H + 0.02), 0.028, 0.025,
        CROMO, (math.radians(90), 0, 0), vertices=14)
    tube("ChaveGuardaRoupa", (0.34, -D - 0.06, H + 0.02),
         (0.34, -D - 0.10, H - 0.06), 0.010, CROMO)
    torus("ArgolaChaveGuardaRoupa", (0.34, -D - 0.105, H - 0.10), 0.035,
          0.008, CROMO, (math.radians(90), 0, 0), major_seg=18, minor_seg=6)
    for sx in (-1, 1):
        box("MolduraEspelhoGuardaRoupa", (sx * 0.255, -D - 0.038, H + 0.16),
            (0.018, 0.010, H - 0.30), madeira_m, 0.004)
    # rodada 57: interior do guarda-roupa (fundo, cabideiro,
    # roupas penduradas, prateleiras com caixas)
    box("InteriorFundoGuardaRoupa", (0, -D - 0.004, H + 0.10),
        (W - 0.16, 0.006, H - 0.24), BRANCO, 0.01)
    tube("InteriorCabideiroGuardaRoupa", (-0.80, -D - 0.012, 1.92),
         (0.80, -D - 0.012, 1.92), 0.012, CROMO)
    for _ix, _im in ((-0.62, VERMELHO), (-0.38, EXTRA), (-0.14, VERDE_CLARO),
                     (0.14, AMBAR), (0.38, DETALHE), (0.62, VERMELHO)):
        box("InteriorRoupaGuardaRoupa", (_ix, -D - 0.014, 1.55),
            (0.09, 0.008, 0.34), _im, 0.01)
        tube("InteriorCabideGuardaRoupa", (_ix, -D - 0.012, 1.92),
             (_ix, -D - 0.014, 1.80), 0.006, CROMO)
    for _iz in (0.55, 0.85):
        box("InteriorPrateleiraGuardaRoupa", (0, -D - 0.012, _iz),
            (W - 0.12, 0.008, 0.014), DETALHE, 0.004)
        for _ix in (-0.55, 0.0, 0.55):
            box("InteriorCaixaGuardaRoupa", (_ix, -D - 0.014, _iz + 0.11),
                (0.20, 0.008, 0.10), EXTRA, 0.008)
        cyl("PeGuardaRoupa", (sx * (W - 0.12), -D + 0.08, 0.03), 0.04, 0.06,
            ESCURA, vertices=12)

# ---- rodada 20: saida pronta pra jogo ----
# Pivos uteis (rodas no eixo, direcao/guidão, rotor/helice, pedais),
# nomes legiveis nos nos, escala em metros aproximados por categoria
# com origem no chao/centro. A geometria nao muda: so agrupamento,
# hierarquia e escala uniforme (previa reenquadra pelo bbox).
import re as _re
from mathutils import Matrix as _Matrix, Vector as _Vector

# (eixo do bbox que manda, tamanho real aproximado em metros)
_ESCALA_M = {
    "carro": ("x", 4.4), "moto": ("x", 2.1), "bicicleta": ("x", 1.75),
    "caminhao": ("x", 7.5), "trem": ("z", 4.2), "aviao": ("x", 37.0),
    "helicoptero": ("x", 12.0), "drone": ("x", 0.9), "barco": ("x", 6.0),
    "navio": ("x", 95.0),  # rodada 157: comprimento manda
    # rodada 198: comentario acima engolia dinossauro/sofa
    "dinossauro": ("x", 8.0), "sofa": ("x", 2.2),
    "tenis": ("x", 0.29), "controle": ("x", 0.16), "tv": ("x", 1.23),
    "notebook": ("x", 0.36), "teclado": ("x", 0.45), "hamburguer": ("x", 0.16),
    "casa": ("z", 5.5), "predio": ("z", 30.0), "castelo": ("z", 18.0),
    "arvore": ("z", 6.0), "robo": ("z", 1.8), "cadeira": ("z", 0.95),
    "mesa": ("z", 0.78), "luminaria": ("z", 1.6), "guitarra": ("z", 1.0),
    "celular": ("z", 0.16), "fone": ("z", 0.20), "geladeira": ("z", 1.85),
    "planta": ("z", 0.8), "animal": ("z", 0.9), "foguete": ("z", 30.0),
    "objeto": ("max", 1.0), "estante": ("z", 1.90),
    "cama": ("x", 2.05), "bateria": ("x", 1.70), "pizza": ("x", 0.40),
    "guarda_roupa": ("z", 2.15), "fogao": ("z", 0.95),
    "ventilador": ("z", 1.35), "skate": ("x", 0.82),
    "bola": ("max", 0.22), "mochila": ("z", 0.45),
    "relogio": ("max", 0.05),
    "microondas": ("x", 0.52), "patinete": ("z", 1.10),
    "mala": ("z", 0.95), "capacete": ("max", 0.32),
    "garrafa": ("z", 0.24), "caneca": ("z", 0.11),
    "guarda_chuva": ("z", 0.85), "livro": ("z", 0.24),
    "chave": ("x", 0.09), "oculos": ("x", 0.14),
    "chapeu": ("max", 0.38), "quadro": ("x", 0.80),
    "relogio_parede": ("max", 0.32), "bota": ("z", 0.32),
    "camera": ("x", 0.16), "violino": ("z", 0.59),
    "panela": ("max", 0.26), "trompete": ("x", 0.52),
    "cadeira_gamer": ("z", 1.25), "ar_condicionado": ("x", 0.85),
    "maquina_lavar": ("z", 0.85), "aspirador": ("x", 0.55),
    "halteres": ("x", 0.40),
    # rodada 82: categorias novas
    "barraca": ("x", 2.1), "fogueira": ("max", 0.9),
    "microfone": ("z", 0.26), "saxofone": ("z", 0.66),
    "patins": ("x", 0.32), "carrinho_bebe": ("x", 1.05),
    # rodada 92
    "piano": ("x", 1.85), "computador": ("x", 1.35),
    "impressora": ("x", 0.45), "chinelo": ("x", 0.27),
    "submarino": ("x", 12.0), "esteira": ("x", 1.85),
    # rodada 131
    "trator": ("x", 4.2), "empilhadeira": ("z", 2.1),
    # rodada 132
    "escavadeira": ("x", 7.5), "guindaste": ("z", 12.0),
    # rodada 133
    "tanque_guerra": ("x", 9.5), "canhao": ("x", 3.2),
    # rodada 134
    "dragao": ("x", 6.0), "unicornio": ("z", 1.9),
    # rodada 135
    "balao": ("z", 18.0), "paraquedas": ("x", 6.0),
    # rodada 136
    "prancha_surf": ("z", 1.9), "caiaque": ("x", 3.4),
    "jetski": ("x", 3.2),
    # rodada 138
    "espada": ("z", 1.1), "escudo": ("z", 0.9),
    "machado": ("z", 0.9), "picareta": ("x", 0.95),
    # rodada 139
    "satelite": ("x", 4.0), "telescopio": ("z", 1.3),
    "globo": ("z", 0.42),
    # rodada 191
    "bau": ("x", 0.85), "barril": ("z", 0.90),
    # rodada 192
    "semaforo": ("z", 3.20), "hidrante": ("z", 0.75),
}
if tipo == "carro" and SUB in ("van", "ambulancia"):
    _ESCALA_M["carro"] = ("x", 5.2)  # rodada 137
if tipo == "caminhao" and SUB == "onibus":
    _ESCALA_M["caminhao"] = ("x", 11.0)
if tipo == "animal" and SUB == "cavalo":
    _ESCALA_M["animal"] = ("z", 1.7)
if tipo == "animal" and SUB == "peixe":
    _ESCALA_M["animal"] = ("x", 0.45)
if tipo == "animal" and SUB == "ave":
    _ESCALA_M["animal"] = ("z", 0.35)
if tipo == "aviao" and SUB == "caca":
    _ESCALA_M["aviao"] = ("x", 15.0)
if tipo == "barco" and SUB == "lancha":
    _ESCALA_M["barco"] = ("x", 5.5)
# rodada 25: escala por subtipo -- teclado era 0.45m de largura
# (piano saia brinquedo de 45cm), monitor tinha tamanho de TV e
# luminaria de mesa altura de luminaria de chao
if tipo == "teclado":
    _ESCALA_M["teclado"] = ("x", 1.45 if SUB == "piano" else 0.95)
if tipo == "tv" and SUB == "monitor":
    _ESCALA_M["tv"] = ("x", 0.62)
if tipo == "luminaria" and SUB != "chao":
    _ESCALA_M["luminaria"] = ("z", 0.55)


# ---- rodada 36: categorias novas (fogao/ventilador/skate/bola/mochila/relogio) ----
def build_fogao():
    corpo_m = pmat("FogaoCor", "corpo", "paint", PRINCIPAL, 0.35, 0.05)
    tampo_m = pmat("TampoFogaoCor", "tampo", "metal", ESCURA, 0.4, 0.4)
    box("CorpoFogao", (0, 0, 0.48), (0.42, 0.34, 0.44), corpo_m, 0.025)
    box("TampoFogao", (0, 0, 0.94), (0.44, 0.36, 0.035), tampo_m, 0.012)
    box("PainelFogao", (0, 0.30, 1.04), (0.42, 0.045, 0.10), corpo_m, 0.015)
    for i in range(5):
        cyl("BotaoFogao", (-0.28 + i * 0.14, -0.365, 0.86), 0.032, 0.035,
            ESCURA, (math.radians(90), 0, 0), vertices=16)
        box("MarcaBotaoFogao", (-0.28 + i * 0.14, -0.386, 0.885),
            (0.006, 0.004, 0.018), BRANCO, 0.002)
    for bx in (-0.21, 0.21):
        for by in (-0.17, 0.17):
            cyl("BocaFogao", (bx, by, 0.985), 0.085, 0.018, ESCURA, vertices=24)
            cyl("QueimadorFogao", (bx, by, 1.0), 0.045, 0.02, CROMO, vertices=20)
            for a in (0, 90):
                box("GradeBocaFogao", (bx, by, 1.015),
                    (0.13, 0.018, 0.012) if a == 0 else (0.018, 0.13, 0.012),
                    ESCURA, 0.004)
    box("PortaFornoFogao", (0, -0.345, 0.46), (0.36, 0.018, 0.34), corpo_m, 0.015)
    box("VidroFornoFogao", (0, -0.358, 0.50), (0.27, 0.010, 0.22), VIDRO, 0.01)
    tube("PuxadorFornoFogao", (-0.30, -0.40, 0.78), (0.30, -0.40, 0.78),
         0.018, CROMO)
    box("GavetaFogao", (0, -0.345, 0.10), (0.36, 0.015, 0.07), corpo_m, 0.01)
    for sx in (-0.36, 0.36):
        for sy in (-0.28, 0.28):
            cyl("PeFogao", (sx, sy, 0.025), 0.03, 0.05, ESCURA, vertices=12)

    # rodada 43: relogio do painel, acendedor, grade do forno, gas
    box("RelogioFogao", (0, 0.252, 1.05), (0.13, 0.012, 0.045), ESCURA, 0.006)
    for i in range(4):
        sphere("DigitoRelogioFogao", (-0.06 + i * 0.04, 0.238, 1.05),
               (0.011, 0.006, 0.016), VERDE_CLARO, segments=8, rings=6)
    cyl("AcendedorFogao", (0.36, -0.365, 0.86), 0.024, 0.03, VERMELHO,
        (math.radians(90), 0, 0), vertices=14)
    for i in range(3):
        tube("GradeFornoFogao", (-0.24, -0.352, 0.40 + i * 0.11),
             (0.24, -0.352, 0.40 + i * 0.11), 0.006, CROMO)
    box("LogoFogao", (-0.30, -0.362, 0.86), (0.07, 0.006, 0.022), CROMO, 0.003)
    poly_tube("MangueiraGasFogao",
              [(0.24, 0.36, 0.55), (0.30, 0.52, 0.32), (0.26, 0.58, 0.06)],
              0.022, AMBAR)
    cyl("RegistroGasFogao", (0.26, 0.58, 0.10), 0.035, 0.07, VERMELHO,
        vertices=12)
    # rodada 57: interior do forno (fundo escuro, grade, assadeira)
    box("InteriorFundoFogao", (0, -0.342, 0.46), (0.34, 0.006, 0.32),
        ESCURA, 0.01)
    for _iz in (0.34, 0.50, 0.66):
        box("InteriorGradeFogao", (0, -0.350, _iz), (0.30, 0.006, 0.010),
            CROMO, 0.003)
    box("InteriorAssadeiraFogao", (0, -0.352, 0.40), (0.24, 0.008, 0.035),
        DETALHE, 0.006)
    sphere("InteriorAssadoFogao", (0, -0.356, 0.45), (0.13, 0.012, 0.045),
           AMBAR, segments=18, rings=10)
    # rodada 62: chama azul acesa numa boca + painel de fundo
    _chama_m = mat("ChamaFogao", (0.05, 0.25, 0.95), 0.3, 0.0,
                   "glass", 1.0)
    for i in range(8):
        _a = i * math.radians(45)
        cone("ChamaBocaFogao", (-0.21 + math.cos(_a) * 0.045,
             -0.17 + math.sin(_a) * 0.045, 1.03), 0.014, 0.055,
             _chama_m, vertices=10)
    box("PainelFundoFogao", (0, 0.345, 1.02), (0.42, 0.015, 0.12),
        corpo_m, 0.008)

def build_ventilador():
    corpo_m = pmat("VentiladorCor", "corpo", "plastic", PRINCIPAL, 0.45)
    pa_m = pmat("PaVentiladorCor", "pa", "plastic", EXTRA, 0.4)
    cyl("BaseVentilador", (0, 0, 0.05), 0.34, 0.10, corpo_m, vertices=28)
    cyl("ColunaVentilador", (0, 0.05, 0.55), 0.055, 0.95, corpo_m, vertices=18)
    box("PainelVentilador", (0, -0.10, 0.42), (0.11, 0.05, 0.20), corpo_m, 0.02)
    for i in range(3):
        cyl("BotaoVentilador", (0, -0.155, 0.32 + i * 0.11), 0.028, 0.025,
            ESCURA, (math.radians(90), 0, 0), vertices=14)
    # rodada 45: diametro da grade medido na foto
    _gf = clamp(MED.get("grade_frac", 0.78) / 0.78, 0.78, 1.22)
    sphere("MotorVentilador", (0, 0.10, 1.12), (0.16, 0.20, 0.16), corpo_m)
    cyl("EixoVentilador", (0, -0.10, 1.12), 0.035, 0.22, CROMO,
        (math.radians(90), 0, 0), vertices=14)
    # pas: petalas inclinadas em volta do eixo (frente = -Y)
    for i in range(5):
        # petala achatada orientada pelo eixo radial (sem
        # rotation_euler: a geometria ja vem baked na posicao e
        # girar o objeto orbita a peca pra fora da grade)
        a = i * math.radians(72)
        px, pz = math.cos(a) * 0.26 * _gf, 1.12 + math.sin(a) * 0.26 * _gf
        sphere("PaVentilador", (px, -0.16, pz),
               (0.09 + 0.11 * abs(math.cos(a)), 0.022,
                0.09 + 0.11 * abs(math.sin(a))), pa_m)
    sphere("CuboVentilador", (0, -0.20, 1.12), (0.11, 0.07, 0.11), corpo_m)
    # grade de protecao: aneis + raios na frente das pas
    for r in (0.18 * _gf, 0.30 * _gf, 0.42 * _gf, 0.52 * _gf):
        torus("GradeVentilador", (0, -0.30, 1.12), r, 0.006, CROMO,
              (math.radians(90), 0, 0), major_seg=36, minor_seg=6)
    for i in range(8):
        a = i * math.radians(45)
        tube("RaioGradeVentilador", (0, -0.30, 1.12),
             (math.cos(a) * 0.52 * _gf, -0.30, 1.12 + math.sin(a) * 0.52 * _gf),
             0.005, CROMO)
    sphere("LogoVentilador", (0, -0.32, 1.12), (0.07, 0.025, 0.07), EXTRA)

    # rodada 43: botao oscilacao, timer, cabo, aro da grade
    cyl("BotaoOscilacaoVentilador", (0, 0.10, 1.31), 0.035, 0.07, ESCURA,
        vertices=12)
    cyl("TimerVentilador", (0.13, -0.13, 0.42), 0.045, 0.03, ESCURA,
        (math.radians(90), 0, 0), vertices=16)
    torus("AroGradeVentilador", (0, -0.30, 1.12), 0.535 * _gf, 0.014, corpo_m,
          (math.radians(90), 0, 0), major_seg=40, minor_seg=8)
    poly_tube("CaboVentilador",
              [(0.10, 0.28, 0.08), (0.38, 0.42, 0.03), (0.62, 0.30, 0.025)],
              0.016, ESCURA)
    box("PlugueVentilador", (0.68, 0.28, 0.035), (0.055, 0.035, 0.03),
        ESCURA, 0.008, rot=(0, 0, math.radians(-20)))
    for i in range(4):
        a = math.radians(45 + i * 90)
        cyl("ParafusoBaseVentilador",
            (math.cos(a) * 0.26, math.sin(a) * 0.26, 0.105), 0.016, 0.012,
            CROMO, vertices=10)
    # rodada 62: presilhas da grade + controle remoto apoiado
    for i in range(4):
        a = math.radians(45 + i * 90)
        box("PresilhaGradeVentilador",
            (math.cos(a) * 0.535 * _gf, -0.285,
             1.12 + math.sin(a) * 0.535 * _gf),
            (0.030, 0.035, 0.045), corpo_m, 0.006)
    box("ControleVentilador", (0.30, -0.28, 0.035), (0.055, 0.16, 0.022),
        ESCURA, 0.010, rot=(0, 0, math.radians(24)))
    for i in range(3):
        cyl("BotaoControleVentilador",
            (0.30 - math.sin(math.radians(24)) * (i - 1) * 0.07,
             -0.28 + math.cos(math.radians(24)) * (i - 1) * 0.07,
             0.052), 0.016, 0.010, EXTRA if i == 0 else BRANCO,
            vertices=12)

def build_skate():
    shape_m = pmat("ShapeSkateCor", "shape", "wood", PRINCIPAL, 0.55)
    lixa_m = mat("LixaSkate", (0.015, 0.015, 0.018), 0.95, 0.0, "rubber", 4.0)
    # shape com nose/tail levantados (perfil extrudado)
    profile("ShapeSkate", [(-0.62, 0.22), (-0.52, 0.13), (-0.30, 0.105),
                           (0.30, 0.105), (0.52, 0.13), (0.62, 0.22),
                           (0.58, 0.17), (0.30, 0.075), (-0.30, 0.075),
                           (-0.58, 0.17)], 0.115, shape_m, bevel=0.012,
            taper=0.92)
    profile("LixaSkateTopo", [(-0.58, 0.205), (-0.48, 0.125), (0.48, 0.125),
                              (0.58, 0.205), (0.52, 0.145), (-0.52, 0.145)],
            0.108, lixa_m, bevel=0.006, taper=0.95)
    # grafismo da parte de baixo
    flank_ribbon("GrafismoSkate", [(-0.45, 0.062, 0.03), (0.0, 0.055, 0.05),
                                   (0.45, 0.062, 0.03)],
                 lambda x, z: 0.0, PADRAO_M, 1, thick=0.004)
    for sx in (0.38, -0.38):
        box("BaseTruckSkate", (sx, 0, 0.062), (0.07, 0.06, 0.018), CROMO, 0.006)
        cyl("EixoTruckSkate", (sx, 0, 0.045), 0.014, 0.30, CROMO,
            (math.radians(90), 0, 0), vertices=12)
        for sy in (0.135, -0.135):
            cyl("RodaSkate", (sx, sy, 0.045), 0.045, 0.035, BRANCO,
                (math.radians(90), 0, 0), vertices=24)
            cyl("CuboRodaSkate", (sx, sy * 1.08, 0.045), 0.016, 0.012, EXTRA,
                (math.radians(90), 0, 0), vertices=12)
    # rodada 53: kingpin, parafusos do truck, faixa de desgaste
    for sx in (0.38, -0.38):
        cyl("KingpinSkate", (sx, 0, 0.038), 0.011, 0.03, ESCURA, vertices=10)
        for dx in (-0.045, 0.045):
            for dy in (-0.04, 0.04):
                cyl("ParafusoTruckSkate", (sx + dx, dy, 0.128), 0.007,
                    0.008, CROMO, vertices=8)
    box("FaixaDesgasteSkate", (0, 0, 0.150), (0.30, 0.060, 0.003),
        EXTRA, 0.003)

def build_bola():
    corpo_m = pmat("BolaCor", "corpo", "leather", PRINCIPAL, 0.5)
    gomo_m = pmat("GomoBolaCor", "gomo", "leather", EXTRA, 0.5)
    sphere("Bola", (0, 0, 0.52), (0.52, 0.52, 0.52), corpo_m,
           segments=36, rings=24)
    # gomos pentagonal-ish: manchas achatadas sobre a esfera
    import math as _m
    pts = []
    for i in range(12):
        a = i * 2.399963  # golden angle
        zz = 1 - (i + 0.5) / 12 * 2
        rr = _m.sqrt(max(0.0, 1 - zz * zz))
        pts.append((rr * _m.cos(a), rr * _m.sin(a), zz))
    for (ux, uy, uz) in pts:
        if uz < -0.75:
            continue
        # centro afundado: so a calota aparece, rente a esfera
        # (centro na superficie lia como bolha na previa)
        sphere("GomoBola", (ux * 0.38, uy * 0.38, 0.52 + uz * 0.38),
               (0.17, 0.17, 0.17), gomo_m, segments=18, rings=12)
    # costuras: aneis finos
    for rot in ((0, 0, 0), (math.radians(90), 0, 0), (0, math.radians(90), 0)):
        torus("CosturaBola", (0, 0, 0.52), 0.518, 0.006, ESCURA, rot,
              major_seg=40, minor_seg=6)
    cyl("ValvulaBola", (0.30, -0.38, 0.80), 0.022, 0.03, ESCURA,
        (math.radians(50), 0, math.radians(-35)), vertices=12)
    # rodada 53: logo e tampa da valvula
    sphere("LogoBola", (0, -0.505, 0.62), (0.09, 0.02, 0.045), BRANCO,
           segments=16, rings=10)
    cyl("TampaValvulaBola", (0.315, -0.395, 0.815), 0.026, 0.018, EXTRA,
        (math.radians(50), 0, math.radians(-35)), vertices=12)

def build_mochila():
    corpo_m = pmat("MochilaCor", "corpo", "fabric", PRINCIPAL, 0.85)
    bolso_m = pmat("BolsoMochilaCor", "bolso", "fabric", EXTRA, 0.85)
    soft_box("CorpoMochila", (0, 0, 0.52), (0.34, 0.20, 0.50), corpo_m,
             power=0.72)
    soft_box("BolsoFrontalMochila", (0, -0.20, 0.38), (0.24, 0.07, 0.28),
             bolso_m, power=0.7)
    box("ZiperBolsoMochila", (0, -0.272, 0.60), (0.20, 0.008, 0.014),
        ESCURA, 0.004)
    sphere("PuxadorZiperMochila", (0.16, -0.285, 0.56), (0.018, 0.01, 0.03),
           CROMO, segments=12, rings=8)
    # ziper principal em arco no topo
    poly_tube("ZiperPrincipalMochila",
              [(-0.30, -0.10, 0.78), (-0.20, -0.17, 0.96), (0, -0.19, 1.02),
               (0.20, -0.17, 0.96), (0.30, -0.10, 0.78)], 0.012, ESCURA)
    for sx in (0.20, -0.20):
        # alcas de ombro atras, acolchoadas
        poly_tube("AlcaMochila",
                  [(sx, 0.16, 0.92), (sx * 1.15, 0.30, 0.62),
                   (sx, 0.18, 0.22)], 0.045, bolso_m)
        box("FivelaAlcaMochila", (sx, 0.24, 0.30), (0.05, 0.02, 0.07),
            ESCURA, 0.008)
        # bolso lateral de garrafa
        soft_box("BolsoLateralMochila", (sx * 1.75, 0, 0.30),
                 (0.055, 0.13, 0.20), bolso_m, power=0.7)
    poly_tube("AlcaMaoMochila", [(-0.10, 0, 1.0), (0, 0, 1.13),
                                 (0.10, 0, 1.0)], 0.022, ESCURA)
    _foto_m = _tela_foto_mat(0.0)
    if _foto_m:
        _uv_frontal(box("EstampaMochila", (0, -0.278, 0.42),
                        (0.15, 0.008, 0.17), _foto_m, 0.01))
    else:
        box("LogoMochila", (0, -0.275, 0.42), (0.09, 0.008, 0.05), BRANCO, 0.005)
    box("FundoMochila", (0, 0, 0.035), (0.30, 0.17, 0.035), ESCURA, 0.012)
    # rodada 53: refletor, fivela de peito, elastico bolso lateral
    box("RefletorMochila", (0, -0.282, 0.20), (0.16, 0.006, 0.025),
        BRANCO, 0.004)
    box("FivelaPeitoMochila", (0, 0.315, 0.62), (0.07, 0.02, 0.045),
        ESCURA, 0.008)
    for sx in (0.20, -0.20):
        torus("ElasticoBolsoMochila", (sx * 1.75, 0, 0.47), 0.075, 0.012,
              ESCURA, major_seg=20, minor_seg=6)

def build_relogio():
    caixa_m = pmat("CaixaRelogioCor", "caixa", "metal", CROMO, 0.3, 0.7)
    pulseira_m = pmat("PulseiraRelogioCor", "pulseira", "leather",
                      PRINCIPAL, 0.7)
    mostrador_m = pmat("MostradorRelogioCor", "mostrador", "glass",
                       BRANCO, 0.25)
    # pulseira em anel (relogio deitado, mostrador pra cima/frente)
    torus("PulseiraRelogio", (0, 0, 0.34), 0.30, 0.055, pulseira_m,
          (0, math.radians(90), 0), major_seg=36, minor_seg=10)
    for i in range(5):  # furos da pulseira
        a = math.radians(-50 + i * 22)
        sphere("FuroPulseiraRelogio",
               (0, math.sin(a) * 0.30, 0.34 + math.cos(a) * 0.30),
               (0.014, 0.014, 0.014), ESCURA, segments=10, rings=6)
    cyl("CaixaRelogio", (0, -0.30, 0.34), 0.20, 0.075, caixa_m,
        (math.radians(90), 0, 0), vertices=36)
    cyl("MostradorRelogio", (0, -0.345, 0.34), 0.17, 0.02, mostrador_m,
        (math.radians(90), 0, 0), vertices=36)
    torus("AroRelogio", (0, -0.35, 0.34), 0.185, 0.018, caixa_m,
          (math.radians(90), 0, 0), major_seg=36, minor_seg=8)
    for i in range(12):
        a = i * math.radians(30)
        box("MarcaHoraRelogio",
            (math.cos(a) * 0.135, -0.358, 0.34 + math.sin(a) * 0.135),
            (0.010, 0.006, 0.028 if i % 3 == 0 else 0.016), ESCURA, 0.002,
            rot=(0, -a, 0))
    # ponteiros 10:10
    tube("PonteiroHoraRelogio", (0, -0.362, 0.34), (-0.075, -0.362, 0.42),
         0.011, ESCURA)
    tube("PonteiroMinutoRelogio", (0, -0.362, 0.34), (0.10, -0.362, 0.44),
         0.008, ESCURA)
    tube("PonteiroSegundoRelogio", (0, -0.364, 0.34), (0.02, -0.364, 0.22),
         0.004, VERMELHO)
    sphere("CentroRelogio", (0, -0.365, 0.34), (0.018, 0.01, 0.018), CROMO,
           segments=12, rings=8)
    cyl("CoroaRelogio", (0.225, -0.30, 0.34), 0.035, 0.04, caixa_m,
        (0, 0, math.radians(90)), vertices=14)
    for sx in (0.13, -0.13):
        box("GarraRelogio", (sx, -0.27, 0.34), (0.035, 0.07, 0.09), caixa_m,
            0.01)
    # rodada 53: janela de data, botoes laterais, fivela
    box("DataRelogio", (0.105, -0.360, 0.34), (0.032, 0.006, 0.038),
        BRANCO, 0.003)
    for dz in (0.09, -0.09):
        cyl("BotaoLateralRelogio", (0.215, -0.30, 0.34 + dz), 0.020, 0.035,
            caixa_m, (0, 0, math.radians(90)), vertices=12)
    box("FivelaPulseiraRelogio", (0, 0.30, 0.34), (0.09, 0.03, 0.11),
        caixa_m, 0.01)
    tube("PinoFivelaRelogio", (0, 0.315, 0.34), (0, 0.24, 0.34), 0.008,
         CROMO)


# ---- rodada 44: categorias novas (microondas/patinete/mala/
# capacete/garrafa/caneca) ----
def build_microondas():
    corpo_m = pmat("MicroondasCor", "corpo", "paint", PRINCIPAL, 0.35, 0.05)
    painel_m = pmat("PainelMicroondasCor", "painel", "plastic", ESCURA, 0.4)
    box("CorpoMicroondas", (0, 0, 0.34), (0.52, 0.34, 0.30), corpo_m, 0.03)
    box("PortaMicroondas", (-0.13, -0.345, 0.34), (0.36, 0.018, 0.24),
        corpo_m, 0.015)
    _foto_m = _tela_foto_mat(0.12)
    _uv_frontal(box("VidroMicroondas", (-0.13, -0.358, 0.34),
                    (0.30, 0.010, 0.18), _foto_m or VIDRO, 0.01))
    for i in range(5):
        box("GradeVidroMicroondas", (-0.13, -0.366, 0.22 + i * 0.06),
            (0.28, 0.004, 0.006), ESCURA, 0.002)
    tube("PuxadorMicroondas", (0.20, -0.40, 0.16), (0.20, -0.40, 0.52),
         0.016, CROMO)
    # rodada 45: largura do painel medida (massa escura lateral)
    _pw = clamp(0.05 + MED.get("painel_frac", 0.5) * 0.10, 0.07, 0.15)
    _px = 0.52 - _pw
    box("PainelMicroondas", (_px, -0.345, 0.34), (_pw, 0.018, 0.24),
        painel_m, 0.012)
    box("DisplayMicroondas", (_px, -0.362, 0.50), (0.07, 0.008, 0.035),
        ESCURA, 0.004)
    for i in range(4):
        sphere("DigitoMicroondas", (_px - 0.035 + i * 0.024, -0.372, 0.50),
               (0.007, 0.004, 0.011), VERDE_CLARO, segments=8, rings=6)
    for r in range(4):
        for c in range(3):
            cyl("BotaoMicroondas", (_px - 0.045 + c * 0.045, -0.365, 0.42 - r * 0.055),
                0.014, 0.014, BRANCO, (math.radians(90), 0, 0), vertices=12)
    cyl("DialMicroondas", (_px, -0.37, 0.15), 0.04, 0.03, CROMO,
        (math.radians(90), 0, 0), vertices=20)
    for sx in (-0.44, 0.44):
        cyl("PeMicroondas", (sx, -0.24, 0.025), 0.035, 0.05, ESCURA,
            vertices=12)
    for i in range(4):
        box("RespiroMicroondas", (0.525, 0.05, 0.22 + i * 0.09),
            (0.006, 0.18, 0.025), ESCURA, 0.003)
    # rodada 53: botao abrir, logo, respiros topo, cabo
    box("BotaoAbrirMicroondas", (_px, -0.360, 0.055), (0.085, 0.010, 0.028),
        CROMO, 0.005)
    box("LogoMicroondas", (-0.38, -0.362, 0.565), (0.09, 0.006, 0.020),
        CROMO, 0.003)
    for i in range(5):
        box("RespiroTopoMicroondas", (-0.30 + i * 0.15, 0.18, 0.645),
            (0.05, 0.12, 0.006), ESCURA, 0.003)
    poly_tube("CaboMicroondas",
              [(0.40, 0.34, 0.30), (0.55, 0.48, 0.12), (0.64, 0.42, 0.03)],
              0.014, ESCURA)
    box("PlugueMicroondas", (0.68, 0.40, 0.035), (0.05, 0.032, 0.028),
        ESCURA, 0.008, rot=(0, 0, math.radians(-25)))
    # rodada 57: interior do micro-ondas (fundo, prato, caneca)
    box("InteriorFundoMicroondas", (-0.13, -0.342, 0.34), (0.34, 0.006, 0.26),
        BRANCO, 0.01)
    sphere("InteriorPratoMicroondas", (-0.13, -0.350, 0.16),
           (0.16, 0.008, 0.02), DETALHE, segments=24, rings=10)
    box("InteriorCanecaMicroondas", (-0.13, -0.350, 0.25),
        (0.07, 0.008, 0.065), VERMELHO, 0.01)
    box("InteriorLuzMicroondas", (0.02, -0.346, 0.55), (0.06, 0.006, 0.03),
        BRANCO, 0.004)
    # rodada 81: moldura de vedacao da porta, rotulos dos
    # botoes, pezinhos de borracha, marca do dial
    for _dz in (0.085, 0.595):
        box("VedacaoPortaMicroondas", (-0.13, -0.352, _dz),
            (0.35, 0.008, 0.014), ESCURA, 0.004)
    for r in range(4):
        box("RotuloBotaoMicroondas", (_px, -0.366, 0.42 - r * 0.055),
            (0.11, 0.004, 0.006), DETALHE, 0.002)
    for sx in (-0.44, 0.44):
        cyl("PeBorrachaMicroondas", (sx, -0.24, 0.006), 0.042, 0.012,
            ESCURA, vertices=14)
    box("MarcaDialMicroondas", (_px, -0.388, 0.185), (0.008, 0.004, 0.024),
        VERMELHO, 0.002)

def build_patinete():
    corpo_m = pmat("PatineteCor", "corpo", "paint", PRINCIPAL, 0.35, 0.1)
    deck_m = pmat("DeckPatineteCor", "deck", "rubber", ESCURA, 0.85)
    # deck baixo entre rodas pequenas, coluna inclinada, guidao
    box("DeckPatinete", (0, 0, 0.16), (0.40, 0.11, 0.025), corpo_m, 0.012)
    box("LixaDeckPatinete", (0, 0, 0.19), (0.37, 0.10, 0.008), deck_m, 0.006)
    for sx, r in ((0.44, 0.14), (-0.44, 0.14)):
        cyl("RodaPatinete", (sx, 0, r), r, 0.055, ESCURA,
            (math.radians(90), 0, 0), vertices=28)
        cyl("CuboPatinete", (sx, 0, r), r * 0.42, 0.065, corpo_m,
            (math.radians(90), 0, 0), vertices=20)
        for sy in (0.045, -0.045):
            tube("GarfoPatinete", (sx - 0.06, sy, 0.30), (sx, sy, r),
                 0.016, CROMO)
    tube("ColunaPatinete", (0.40, 0, 0.22), (0.52, 0, 1.02), 0.028, CROMO)
    cyl("TravaColunaPatinete", (0.45, 0, 0.55), 0.04, 0.09, ESCURA,
        vertices=14)
    tube("GuidaoPatinete", (0.52, -0.30, 1.05), (0.52, 0.30, 1.05), 0.02,
         CROMO)
    for sy in (0.26, -0.26):
        tube("ManoplaPatinete", (0.52, sy - 0.07, 1.05),
             (0.52, sy + 0.07, 1.05), 0.032, deck_m)
    box("DisplayPatinete", (0.52, 0, 1.09), (0.05, 0.09, 0.018), ESCURA, 0.006)
    box("ParalamaPatinete", (-0.44, 0, 0.31), (0.17, 0.07, 0.018), corpo_m,
        0.008, rot=(0, math.radians(-12), 0))
    sphere("FarolPatinete", (0.56, 0, 0.92), (0.035, 0.045, 0.045), BRANCO,
           segments=14, rings=10)
    box("LanternaPatinete", (-0.60, 0, 0.30), (0.02, 0.05, 0.035), VERMELHO,
        0.006)
    tube("PeApoioPatinete", (-0.24, 0.08, 0.14), (-0.34, 0.24, 0.01), 0.014,
         CROMO)
    # rodada 53: manete+cabo freio, campainha, refletores, tampa bateria
    tube("ManeteFreioPatinete", (0.52, -0.20, 1.06), (0.60, -0.30, 1.00),
         0.010, ESCURA)
    poly_tube("CaboFreioPatinete",
              [(0.53, -0.22, 1.04), (0.50, -0.08, 0.70),
               (0.44, -0.05, 0.30), (-0.40, -0.05, 0.22)], 0.007, ESCURA)
    sphere("CampainhaPatinete", (0.52, 0.16, 1.09), (0.035, 0.035, 0.025),
           CROMO, segments=14, rings=8)
    for sx in (0.44, -0.44):
        box("RefletorPatinete", (sx, -0.062, 0.14), (0.05, 0.006, 0.025),
            VERMELHO, 0.004)
    box("TampaBateriaPatinete", (0, 0, 0.128), (0.30, 0.085, 0.008),
        ESCURA, 0.005)
    for dx in (-0.26, 0.26):
        cyl("ParafusoDeckPatinete", (dx, 0, 0.20), 0.010, 0.008, CROMO,
            vertices=8)

def build_mala():
    corpo_m = pmat("MalaCor", "corpo", "fabric", PRINCIPAL, 0.8)
    faixa_m = pmat("FaixaMalaCor", "faixa", "fabric", EXTRA, 0.8)
    box("CorpoMala", (0, 0, 0.52), (0.34, 0.20, 0.46), corpo_m, 0.055)
    for x in (-0.20, 0.0, 0.20):
        box("SulcoMala", (x, -0.205, 0.52), (0.018, 0.008, 0.42),
            shade_mat("SulcoMalaCor", "corpo", 0.72, "fabric",
                      col("principal", (0.2, 0.3, 0.6)), 0.85), 0.004)
    box("FaixaMala", (0, -0.21, 0.52), (0.345, 0.010, 0.045), faixa_m, 0.006)
    box("ZiperMala", (0, -0.212, 0.90), (0.30, 0.008, 0.014), ESCURA, 0.004)
    sphere("PuxadorZiperMala", (0.24, -0.23, 0.86), (0.018, 0.01, 0.035),
           CROMO, segments=12, rings=8)
    # rodada 45: extensao da alca telescopica medida na foto
    _alca_z = 0.98 + clamp(MED.get("alca_frac", 0.18), 0.0, 0.40) * 0.85
    for sx in (-0.11, 0.11):
        tube("HasteMala", (sx, 0.16, 0.92), (sx, 0.16, _alca_z), 0.016, CROMO)
    tube("PuxadorMala", (-0.14, 0.16, _alca_z + 0.02),
         (0.14, 0.16, _alca_z + 0.02), 0.024, ESCURA)
    poly_tube("AlcaMaoMala", [(-0.12, -0.05, 0.98), (0, -0.05, 1.08),
                              (0.12, -0.05, 0.98)], 0.02, ESCURA)
    box("EtiquetaMala", (0.18, -0.225, 0.72), (0.07, 0.008, 0.10), BRANCO,
        0.005, rot=(0, 0, math.radians(-8)))
    _foto_m = _tela_foto_mat(0.0)
    if _foto_m:
        _uv_frontal(box("EstampaMala", (0, -0.215, 0.52),
                        (0.18, 0.006, 0.23), _foto_m, 0.008))
    else:
        box("LogoMala", (-0.16, -0.22, 0.78), (0.09, 0.008, 0.035), CROMO, 0.004)
    for sx in (-0.24, 0.24):
        for sy in (-0.12, 0.12):
            sphere("RodinhaMala", (sx, sy, 0.055), (0.055, 0.04, 0.055),
                   ESCURA, segments=14, rings=10)
            box("SuporteRodinhaMala", (sx, sy, 0.11), (0.04, 0.04, 0.035),
                ESCURA, 0.008)
    # rodada 53: cadeado TSA, alca lateral, cantoneiras, costura
    box("CadeadoMala", (0.30, -0.215, 0.90), (0.035, 0.012, 0.055), CROMO,
        0.006)
    sphere("DialCadeadoMala", (0.30, -0.228, 0.90), (0.016, 0.006, 0.016),
           ESCURA, segments=12, rings=8)
    poly_tube("AlcaLateralMala",
              [(0.345, -0.07, 0.60), (0.40, 0, 0.52), (0.345, 0.07, 0.44)],
              0.018, ESCURA)
    for sx in (-0.325, 0.325):
        for sz in (0.14, 0.90):
            sphere("CantoneiraMala", (sx, -0.19, sz), (0.035, 0.03, 0.035),
                   ESCURA, segments=12, rings=8)
    for i in range(7):
        box("CosturaMala", (-0.27 + i * 0.09, -0.214, 0.16),
            (0.028, 0.004, 0.008), BRANCO, 0.002)

def build_capacete():
    casco_m = pmat("CapaceteCor", "corpo", "paint", PRINCIPAL, 0.3, 0.05)
    viseira_m = pmat("ViseiraCapaceteCor", "viseira", "glass", VIDRO, 0.15)
    # casco esferico cortado embaixo (esfera afundada no chao nao:
    # centro alto + queixeira fecha a frente)
    sphere("CascoCapacete", (0, 0.02, 0.34), (0.36, 0.40, 0.34), casco_m,
           segments=32, rings=20)
    soft_box("QueixeiraCapacete", (0.20, 0, 0.20), (0.22, 0.30, 0.17),
             casco_m, power=0.75)
    box("ViseiraCapacete", (0.27, 0, 0.42), (0.07, 0.26, 0.12), viseira_m,
        0.03, rot=(0, math.radians(-14), 0))
    box("RespiroQueixeiraCapacete", (0.42, 0, 0.20), (0.025, 0.14, 0.07),
        ESCURA, 0.01)
    for sy in (-0.16, 0.0, 0.16):
        box("RespiroTopoCapacete", (0.05, sy, 0.665), (0.12, 0.035, 0.018),
            ESCURA, 0.006)
    torus("BorrachaBaseCapacete", (0, 0.02, 0.045), 0.34, 0.028, ESCURA,
          major_seg=36, minor_seg=8)
    tube("CintaCapacete", (-0.10, -0.20, 0.08), (0.05, -0.30, 0.03),
         0.018, ESCURA)
    box("FivelaCapacete", (0.08, -0.31, 0.04), (0.045, 0.02, 0.035), CROMO,
        0.006)
    # rodada 53: spoiler, faixa grafismo, trava viseira, forro
    box("SpoilerCapacete", (-0.34, 0, 0.52), (0.10, 0.24, 0.035), casco_m,
        0.012, rot=(0, math.radians(18), 0))
    box("FaixaCapacete", (0, 0, 0.668), (0.24, 0.032, 0.010), ESCURA, 0.004)
    for sy in (-0.27, 0.27):
        cyl("TravaViseiraCapacete", (0.24, sy, 0.42), 0.032, 0.025, ESCURA,
            (math.radians(90), 0, 0), vertices=14)
    torus("ForroCapacete", (0, 0.02, 0.075), 0.315, 0.022, ESCURA,
          major_seg=32, minor_seg=8)
    box("LogoCapacete", (0.335, 0, 0.585), (0.018, 0.07, 0.020), CROMO,
        0.004, rot=(0, math.radians(-24), 0))

def build_garrafa():
    corpo_m = pmat("GarrafaCor", "corpo", "plastic", PRINCIPAL, 0.35)
    tampa_m = pmat("TampaGarrafaCor", "tampa", "plastic", EXTRA, 0.5)
    rotulo_m = pmat("RotuloGarrafaCor", "rotulo", "plastic", BRANCO, 0.55)
    cyl("CorpoGarrafa", (0, 0, 0.34), 0.17, 0.62, corpo_m, vertices=32)
    cyl("OmbroGarrafa", (0, 0, 0.72), 0.17, 0.16, corpo_m, vertices=32,
        r2=0.075)
    cyl("GargaloGarrafa", (0, 0, 0.83), 0.075, 0.08, corpo_m, vertices=24)
    cyl("TampaGarrafa", (0, 0, 0.915), 0.085, 0.09, tampa_m, vertices=24)
    for i in range(12):
        a = i * math.radians(30)
        box("NervoTampaGarrafa", (math.cos(a) * 0.086, math.sin(a) * 0.086,
                                  0.915), (0.008, 0.008, 0.04), tampa_m, 0.002)
    _foto_m = _tela_foto_mat(0.0)
    cyl("RotuloGarrafa", (0, 0, 0.36), 0.174, 0.30,
        _foto_m or rotulo_m, vertices=32)
    sphere("LogoRotuloGarrafa", (0, -0.172, 0.38), (0.07, 0.012, 0.07),
           EXTRA, segments=18, rings=12)
    for i in range(3):
        box("LinhaRotuloGarrafa", (0, -0.176, 0.27 - i * 0.035),
            (0.09, 0.004, 0.008), DETALHE, 0.002)
    # rodada 53: anel lacre, marcas de medida, logo tampa
    torus("LacreGarrafa", (0, 0, 0.865), 0.082, 0.010, tampa_m,
          major_seg=24, minor_seg=6)
    cyl("LogoTampaGarrafa", (0, 0, 0.965), 0.045, 0.012, BRANCO,
        vertices=20)
    for i in range(4):
        box("MarcaMedidaGarrafa", (0.168, -0.03, 0.18 + i * 0.11),
            (0.006, 0.035, 0.008), BRANCO, 0.002)
    torus("AnelBaseGarrafa", (0, 0, 0.045), 0.165, 0.014,
          shade_mat("BaseGarrafaCor", "corpo", 0.75, "plastic",
                    col("principal", (0.2, 0.5, 0.8)), 0.5),
          major_seg=32, minor_seg=8)

def build_caneca():
    corpo_m = pmat("CanecaCor", "corpo", "ceramic", PRINCIPAL, 0.3)
    cafe_m = mat("CafeCaneca", (0.10, 0.045, 0.015), 0.25, 0.0, "plastic", 2.0)
    cyl("CorpoCaneca", (0, 0, 0.30), 0.30, 0.58, corpo_m, vertices=36,
        r2=0.27)
    torus("BordaCaneca", (0, 0, 0.59), 0.285, 0.022, corpo_m,
          major_seg=36, minor_seg=10)
    cyl("CafeCanecaTopo", (0, 0, 0.565), 0.265, 0.02, cafe_m, vertices=32)
    sphere("EspumaCafeCaneca", (0.05, 0.04, 0.58), (0.10, 0.08, 0.012),
           mat("EspumaCafe", (0.55, 0.38, 0.20), 0.6, 0.0, "plastic", 2.0),
           segments=18, rings=10)
    # alca em C no lado +X
    poly_tube("AlcaCaneca",
              [(0.28, 0, 0.48), (0.48, 0, 0.46), (0.54, 0, 0.32),
               (0.48, 0, 0.18), (0.28, 0, 0.16)], 0.045, corpo_m)
    _foto_m = _tela_foto_mat(0.0)
    if _foto_m:
        _uv_frontal(box("EstampaCaneca", (0, -0.298, 0.32),
                        (0.125, 0.006, 0.125), _foto_m, 0.008))
    else:
        sphere("LogoCaneca", (0, -0.295, 0.32), (0.11, 0.014, 0.11), EXTRA,
               segments=20, rings=14)
    torus("PeCaneca", (0, 0, 0.035), 0.26, 0.028,
          shade_mat("PeCanecaCor", "corpo", 0.78, "ceramic",
                    col("principal", (0.9, 0.7, 0.1)), 0.4),
          major_seg=36, minor_seg=10)
    cyl("PiresCaneca", (0, 0, 0.012), 0.44, 0.024, BRANCO, vertices=36,
        r2=0.36)
    # rodada 53: reforcos da alca, bolhas cafe, filete dourado
    for sz in (0.48, 0.16):
        sphere("ReforcoAlcaCaneca", (0.295, 0, sz), (0.035, 0.05, 0.045),
               corpo_m, segments=14, rings=10)
    for bx, by in ((-0.12, -0.08), (0.14, -0.12), (-0.05, 0.15)):
        sphere("BolhaCafeCaneca", (bx, by, 0.578), (0.028, 0.028, 0.008),
               mat("BolhaCafe", (0.65, 0.48, 0.28), 0.6, 0.0, "plastic", 2.0),
               segments=12, rings=8)
    torus("FileteCaneca", (0, 0, 0.52), 0.292, 0.008, EXTRA,
          major_seg=36, minor_seg=6)

# ---- rodada 54: categorias novas (guarda_chuva/livro/chave/
# oculos/chapeu) ----
def build_guarda_chuva():
    copa_m = pmat("GuardaChuvaCor", "corpo", "fabric", PRINCIPAL, 0.75)
    _foto_gc = _tela_foto_mat(0.0)  # rodada 179: estampa da copa
    if _foto_gc:
        copa_m = _foto_gc
        print("TEXTURA179 guarda_chuva copa")
    # copa: cone achatado com gomos (esferas achatadas em volta)
    cyl("CopaGuardaChuva", (0, 0, 0.98), 0.62, 0.34, copa_m, vertices=28,
        r2=0.06)
    for i in range(8):
        a = i * math.radians(45)
        sphere("GomoGuardaChuva",
               (math.cos(a) * 0.40, math.sin(a) * 0.40, 0.93),
               (0.22, 0.22, 0.065), copa_m, segments=16, rings=10)
        tube("VaretaGuardaChuva", (0, 0, 0.86),
             (math.cos(a) * 0.66, math.sin(a) * 0.66, 0.78), 0.008, ESCURA)
        sphere("PontaVaretaGuardaChuva",
               (math.cos(a) * 0.68, math.sin(a) * 0.68, 0.77),
               (0.018, 0.018, 0.018), CROMO, segments=10, rings=6)
    cyl("PonteiraGuardaChuva", (0, 0, 1.22), 0.018, 0.16, CROMO,
        vertices=12)
    cyl("HasteGuardaChuva", (0, 0, 0.48), 0.016, 0.96, CROMO, vertices=12)
    cyl("CursorGuardaChuva", (0, 0, 0.72), 0.032, 0.07, ESCURA,
        vertices=12)
    poly_tube("CaboGuardaChuva",
              [(0, 0, 0.10), (0, 0, 0.02), (0.10, 0, 0.0),
               (0.17, 0, 0.06), (0.17, 0, 0.16)], 0.022, MARROM)
    torus("FaixaGuardaChuva", (0, 0, 0.84), 0.50, 0.014, EXTRA,
          major_seg=36, minor_seg=6)
    # rodada 62: costura dos gomos, trava do cursor, alca no cabo
    for i in range(8):
        a = i * math.radians(45) + math.radians(22.5)
        tube("CosturaGomoGuardaChuva", (math.cos(a) * 0.08,
             math.sin(a) * 0.08, 1.12),
             (math.cos(a) * 0.60, math.sin(a) * 0.60, 0.82),
             0.006, EXTRA)
    box("TravaCursorGuardaChuva", (0, -0.035, 0.72),
        (0.018, 0.012, 0.030), VERMELHO, 0.004)
    torus("AlcaCaboGuardaChuva", (0.17, 0, 0.22), 0.055, 0.009,
          ESCURA, (0, math.radians(90), 0), major_seg=20, minor_seg=6)
    box("VelcroGuardaChuva", (0.30, -0.42, 0.66), (0.035, 0.008, 0.11),
        EXTRA, 0.004, rot=(math.radians(18), 0, math.radians(-30)))

def build_livro():
    capa_m = pmat("LivroCor", "corpo", "leather", PRINCIPAL, 0.6)
    pag_m = mat("PaginasLivro", (0.88, 0.85, 0.76), 0.85, 0.0, "fabric", 4.0)
    # livro em pe, capa pra frente (-Y), lombada a esquerda
    box("CapaFrenteLivro", (0, -0.055, 0.42), (0.30, 0.012, 0.42), capa_m,
        0.008)
    box("CapaTrasLivro", (0, 0.055, 0.42), (0.30, 0.012, 0.42), capa_m,
        0.008)
    box("PaginasLivro", (0.015, 0, 0.42), (0.285, 0.048, 0.405), pag_m,
        0.006)
    box("LombadaLivro", (-0.30, 0, 0.42), (0.018, 0.062, 0.42), capa_m,
        0.010)
    for i in range(9):  # linhas das paginas na lateral direita
        box("LinhaPaginaLivro", (0.302, 0, 0.10 + i * 0.08),
            (0.004, 0.045, 0.006), DETALHE, 0.002)
    _foto_m = _tela_foto_mat(0.0)
    if _foto_m:
        _uv_frontal(box("CapaFotoLivro", (0, -0.070, 0.48),
                        (0.20, 0.006, 0.26), _foto_m, 0.006))
    else:
        box("QuadroCapaLivro", (0, -0.070, 0.55), (0.18, 0.006, 0.14),
            BRANCO, 0.005)
        sphere("IlustracaoCapaLivro", (0, -0.078, 0.55),
               (0.07, 0.008, 0.07), EXTRA, segments=18, rings=12)
        for i in range(3):
            box("TituloLivro", (0, -0.072, 0.34 - i * 0.07),
                (0.17 - i * 0.035, 0.005, 0.016), BRANCO, 0.003)
    box("FitaMarcadorLivro", (0.16, -0.02, 0.10), (0.028, 0.006, 0.16),
        VERMELHO, 0.003)
    for sz in (0.78, 0.06):
        box("FileteCapaLivro", (0, -0.069, sz), (0.27, 0.004, 0.010),
            EXTRA, 0.002)
    # rodada 62: nervuras/titulo da lombada, cantos, linhas do topo
    for i in range(4):
        box("NervuraLombadaLivro", (-0.320, 0, 0.16 + i * 0.18),
            (0.006, 0.058, 0.016), EXTRA, 0.003)
    for i in range(5):
        box("TituloLombadaLivro", (-0.322, 0, 0.62 - i * 0.055),
            (0.005, 0.030, 0.020), BRANCO, 0.002)
    for sx in (-0.285, 0.285):
        for sz in (0.045, 0.795):
            box("CantoCapaLivro", (sx, -0.062, sz), (0.030, 0.010, 0.030),
                EXTRA, 0.004)
    for i in range(7):
        box("LinhaTopoLivro", (-0.24 + i * 0.08, 0, 0.828),
            (0.006, 0.045, 0.004), DETALHE, 0.002)

def build_chave():
    metal_m = pmat("ChaveCor", "corpo", "metal", CROMO, 0.3, 0.85)
    # chave deitada, cabeca redonda a esquerda, dentes pra baixo
    torus("CabecaChave", (-0.34, 0, 0.20), 0.17, 0.045, metal_m,
          (math.radians(90), 0, 0), major_seg=32, minor_seg=12)
    cyl("ColarChave", (-0.12, 0, 0.20), 0.075, 0.05, metal_m,
        (0, 0, math.radians(90)), vertices=20)
    tube("HasteChave", (-0.12, 0, 0.20), (0.48, 0, 0.20), 0.042, metal_m)
    box("DenteChave", (0.34, 0, 0.09), (0.045, 0.030, 0.075), metal_m, 0.008)
    box("DenteChave", (0.46, 0, 0.11), (0.040, 0.030, 0.055), metal_m, 0.008)
    box("SulcoChave", (0.18, -0.040, 0.20), (0.24, 0.006, 0.012), ESCURA,
        0.003)
    sphere("PontaChave", (0.50, 0, 0.20), (0.045, 0.042, 0.042), metal_m,
           segments=14, rings=10)
    torus("ArgolaChave", (-0.34, 0, 0.44), 0.09, 0.012, CROMO,
          major_seg=24, minor_seg=8)
    # rodada 62: terceiro dente, sulco do verso, pingente na argola
    box("DenteChave", (0.24, 0, 0.12), (0.035, 0.030, 0.045), metal_m,
        0.008)
    box("SulcoVersoChave", (0.18, 0.040, 0.20), (0.24, 0.006, 0.012),
        ESCURA, 0.003)
    torus("EloPingenteChave", (-0.43, 0, 0.44), 0.028, 0.008, CROMO,
          major_seg=16, minor_seg=6)
    sphere("PingenteChave", (-0.51, 0, 0.35), (0.055, 0.018, 0.055),
           EXTRA, segments=18, rings=12)
    sphere("MioloPingenteChave", (-0.51, -0.018, 0.35),
           (0.026, 0.008, 0.026), BRANCO, segments=14, rings=10)

def build_oculos():
    arm_m = pmat("OculosCor", "corpo", "plastic", PRINCIPAL, 0.4)
    # frente pra -Y, lentes escuras, hastes pra tras
    for sx in (-0.24, 0.24):
        torus("AroOculos", (sx, -0.10, 0.30), 0.17, 0.022, arm_m,
              (math.radians(90), 0, 0), major_seg=32, minor_seg=10)
        cyl("LenteOculos", (sx, -0.10, 0.30), 0.155, 0.012, VIDRO,
            (math.radians(90), 0, 0), vertices=32)
        sphere("ReflexoLenteOculos", (sx - 0.06, -0.112, 0.38),
               (0.022, 0.006, 0.045), BRANCO, segments=14, rings=10)
        tube("HasteOculos", (sx * 1.72, -0.10, 0.38),
             (sx * 1.72, 0.34, 0.36), 0.014, arm_m)
        poly_tube("PontaHasteOculos",
                  [(sx * 1.72, 0.34, 0.36), (sx * 1.72, 0.42, 0.28),
                   (sx * 1.72, 0.42, 0.18)], 0.016, ESCURA)
        sphere("PlaquetaOculos", (sx * 0.32, -0.06, 0.24),
               (0.025, 0.02, 0.035), BRANCO, segments=12, rings=8)
    tube("PonteOculos", (-0.09, -0.10, 0.40), (0.09, -0.10, 0.40), 0.016,
         arm_m)
    box("LogoHasteOculos", (0.415, 0.10, 0.375), (0.006, 0.07, 0.018),
        CROMO, 0.003)
    # rodada 62: dobradicas com parafuso, filete do aro, logo dos
    # dois lados, apoio da plaqueta
    for sx in (-0.24, 0.24):
        cyl("DobradicaOculos", (sx * 1.72, -0.10, 0.38), 0.020, 0.045,
            CROMO, vertices=12)
        cyl("ParafusoDobradicaOculos", (sx * 1.72, -0.10, 0.405),
            0.009, 0.006, ESCURA, vertices=10)
        torus("FileteAroOculos", (sx, -0.122, 0.30), 0.158, 0.005,
              CROMO, (math.radians(90), 0, 0), major_seg=36,
              minor_seg=6)
        tube("ApoioPlaquetaOculos", (sx * 0.55, -0.09, 0.27),
             (sx * 0.34, -0.065, 0.25), 0.006, CROMO)
    box("LogoHasteOculos", (-0.415, 0.10, 0.375), (0.006, 0.07, 0.018),
        CROMO, 0.003)

def build_chapeu():
    copa_m = pmat("ChapeuCor", "corpo", "fabric", PRINCIPAL, 0.8)
    _foto_ch = _tela_foto_mat(0.0)  # rodada 179: estampa do chapeu
    if _foto_ch:
        copa_m = _foto_ch
        print("TEXTURA179 chapeu copa")
    # aba larga levemente curvada (anel achatado) + copa
    cyl("AbaChapeu", (0, 0, 0.16), 0.52, 0.035, copa_m, vertices=40,
        r2=0.46)
    torus("BordaAbaChapeu", (0, 0, 0.155), 0.50, 0.020, copa_m,
          major_seg=40, minor_seg=8)
    cyl("CopaChapeu", (0, 0, 0.36), 0.30, 0.36, copa_m, vertices=36,
        r2=0.26)
    sphere("TopoChapeu", (0, 0, 0.53), (0.26, 0.26, 0.07), copa_m,
           segments=28, rings=14)
    cyl("FaixaChapeu", (0, 0, 0.24), 0.305, 0.11, EXTRA, vertices=36,
        r2=0.295)
    box("LacoChapeu", (0.30, -0.06, 0.24), (0.035, 0.07, 0.055), EXTRA,
        0.010, rot=(0, 0, math.radians(20)))
    torus("CosturaAbaChapeu", (0, 0, 0.182), 0.42, 0.006, DETALHE,
          major_seg=40, minor_seg=6)
    # rodada 62: segunda costura, forro, ilhos, fivela da faixa
    torus("CosturaAba2Chapeu", (0, 0, 0.184), 0.34, 0.005, DETALHE,
          major_seg=40, minor_seg=6)
    cyl("ForroChapeu", (0, 0, 0.138), 0.285, 0.012, ESCURA,
        vertices=32)
    for i in range(6):
        a = i * math.radians(60) + math.radians(30)
        sphere("IlhosChapeu", (math.cos(a) * 0.285,
               math.sin(a) * 0.285, 0.44), (0.016, 0.016, 0.016),
               CROMO, segments=10, rings=8)
    box("FivelaFaixaChapeu", (0, -0.308, 0.24), (0.055, 0.012, 0.045),
        CROMO, 0.005)
    box("MioloFivelaChapeu", (0, -0.316, 0.24), (0.034, 0.006, 0.026),
        ESCURA, 0.003)


# ---- rodada 63: categorias novas (quadro/relogio_parede/bota/
# camera/violino/panela) ----
def build_quadro():
    mold_m = pmat("QuadroCor", "corpo", "wood", MARROM, 0.6)
    # moldura em pe, frente -Y, pe de apoio atras (cavalete simples)
    box("FundoQuadro", (0, 0.01, 0.55), (0.52, 0.025, 0.42), ESCURA, 0.01)
    for sz in (0.955, 0.145):
        box("MolduraQuadro", (0, -0.02, sz), (0.56, 0.035, 0.045),
            mold_m, 0.012)
    for sx in (-0.545, 0.545):
        box("MolduraQuadro", (sx, -0.02, 0.55), (0.045, 0.035, 0.45),
            mold_m, 0.012)
    for sz in (0.90, 0.20):
        box("FileteQuadro", (0, -0.045, sz), (0.50, 0.012, 0.018),
            EXTRA, 0.005)
    for sx in (-0.49, 0.49):
        box("FileteQuadro", (sx, -0.045, 0.55), (0.018, 0.012, 0.37),
            EXTRA, 0.005)
    _foto_m = _tela_foto_mat(0.0)
    if _foto_m:
        _uv_frontal(box("TelaFotoQuadro", (0, -0.038, 0.55),
                        (0.47, 0.010, 0.35), _foto_m, 0.006))
    else:
        # paisagem por pecas: ceu, sol, montanhas, lago
        box("CeuQuadro", (0, -0.038, 0.55), (0.47, 0.010, 0.35),
            mat("CeuQuadroCor", (0.35, 0.62, 0.90), 0.7, 0.0,
                "plastic", 2.0), 0.006)
        sphere("SolQuadro", (0.30, -0.052, 0.74), (0.085, 0.012, 0.085),
               mat("SolQuadroCor", (0.98, 0.75, 0.15), 0.5, 0.0,
                   "plastic", 2.0), segments=20, rings=12)
        for _cx, _cz, _cs in ((-0.28, 0.78, 0.13), (-0.05, 0.82, 0.10)):
            sphere("NuvemQuadro", (_cx, -0.052, _cz),
                   (_cs, 0.012, _cs * 0.42), BRANCO,
                   segments=16, rings=10)
        _mont = profile("MontanhaQuadro",
                        [(-0.47, 0.20), (-0.18, 0.58), (0.05, 0.20)],
                        0.012, VERDE, bevel=0.008)
        _mont.location.y = -0.052
        _mont2 = profile("MontanhaQuadro",
                         [(-0.02, 0.20), (0.26, 0.50), (0.47, 0.20)],
                         0.012, VERDE_CLARO, bevel=0.008)
        _mont2.location.y = -0.054
        box("LagoQuadro", (0, -0.054, 0.26), (0.47, 0.010, 0.065),
            mat("LagoQuadroCor", (0.10, 0.35, 0.75), 0.35, 0.0,
                "glass", 1.0), 0.005)
    # rodada 72: passe-partout, cantoneiras e assinatura
    for sz in (0.885, 0.215):
        box("PassepartoutQuadro", (0, -0.056, sz), (0.48, 0.006, 0.030),
            BRANCO, 0.003)
    for sx in (-0.475, 0.475):
        box("PassepartoutQuadro", (sx, -0.056, 0.55),
            (0.030, 0.006, 0.36), BRANCO, 0.003)
    for sx in (-0.545, 0.545):
        for sz in (0.955, 0.145):
            box("CantoneiraQuadro", (sx, -0.058, sz),
                (0.055, 0.010, 0.055), CROMO, 0.004)
    poly_tube("AssinaturaQuadro",
              [(0.30, -0.062, 0.245), (0.36, -0.062, 0.265),
               (0.42, -0.062, 0.245)], 0.004, ESCURA)
    # pe de apoio inclinado atras + fio de pendurar
    box("ApoioQuadro", (0, 0.16, 0.30), (0.20, 0.018, 0.34), mold_m,
        0.008, rot=(math.radians(24), 0, 0))
    poly_tube("FioQuadro", [(-0.40, 0.05, 0.88), (0, 0.09, 1.04),
                            (0.40, 0.05, 0.88)], 0.007, CROMO)

def build_relogio_parede():
    aro_m = pmat("RelogioParedeCor", "corpo", "plastic", PRINCIPAL, 0.4)
    # disco em pe, frente -Y, ponteiros ~10:10
    cyl("CorpoRelogioParede", (0, 0, 0.55), 0.52, 0.07, aro_m,
        (math.radians(90), 0, 0), vertices=44)
    cyl("MostradorRelogioParede", (0, -0.038, 0.55), 0.46, 0.012,
        BRANCO, (math.radians(90), 0, 0), vertices=44)
    torus("AroRelogioParede", (0, -0.045, 0.55), 0.50, 0.022, aro_m,
          (math.radians(90), 0, 0), major_seg=44, minor_seg=10)
    for i in range(12):
        a = math.radians(i * 30)
        _big = i % 3 == 0
        box("MarcaHoraRelogioParede",
            (math.sin(a) * 0.39, -0.048, 0.55 + math.cos(a) * 0.39),
            (0.020 if _big else 0.011, 0.006,
             0.045 if _big else 0.028), ESCURA, 0.003,
            rot=(0, a, 0))
    tube("PonteiroHoraRelogioParede", (0, -0.055, 0.55),
         (-0.20, -0.055, 0.72), 0.020, ESCURA)
    tube("PonteiroMinutoRelogioParede", (0, -0.058, 0.55),
         (0.24, -0.058, 0.78), 0.014, ESCURA)
    tube("PonteiroSegundoRelogioParede", (0, -0.061, 0.55),
         (0.10, -0.061, 0.24), 0.006, VERMELHO)
    sphere("EixoRelogioParede", (0, -0.062, 0.55),
           (0.032, 0.014, 0.032), ESCURA, segments=14, rings=10)
    torus("ReflexoVidroRelogioParede", (-0.16, -0.068, 0.72), 0.13,
          0.008, BRANCO, (math.radians(90), 0, 0), major_seg=28,
          minor_seg=6)
    # rodada 72: aro interno, numeros 12/3/6/9 e marca
    torus("AroInternoRelogioParede", (0, -0.050, 0.55), 0.335, 0.006,
          aro_m, (math.radians(90), 0, 0), major_seg=40, minor_seg=6)
    for _nx, _nz, _nw in ((0, 0.875, 0.045), (0.325, 0.55, 0.030),
                          (0, 0.225, 0.045), (-0.325, 0.55, 0.030)):
        box("NumeroRelogioParede", (_nx, -0.052, _nz),
            (_nw, 0.006, 0.055), aro_m, 0.003)
    box("MarcaRelogioParede", (0, -0.052, 0.72),
        (0.10, 0.006, 0.022), EXTRA, 0.003)
    box("PenduradorRelogioParede", (0, 0.05, 1.09), (0.07, 0.03, 0.05),
        ESCURA, 0.008)
    box("CompartimentoPilhaRelogioParede", (0, 0.045, 0.42),
        (0.14, 0.025, 0.18), ESCURA, 0.008)

def build_bota():
    couro_m = pmat("BotaCor", "corpo", "leather", PRINCIPAL, 0.65)
    # cano alto, bico pra +X, sola e salto
    profile("CanoBota", [(-0.30, 0.10), (-0.30, 0.95), (0.02, 0.95),
                         (0.05, 0.45), (0.30, 0.30), (0.55, 0.22),
                         (0.60, 0.10)], 0.16, couro_m, bevel=0.045)
    cyl("BocaCanoBota", (-0.14, 0, 0.96), 0.175, 0.05, ESCURA,
        vertices=24)
    torus("BordaCanoBota", (-0.14, 0, 0.985), 0.175, 0.020, couro_m,
          major_seg=28, minor_seg=8)
    for sy in (0.17, -0.17):
        torus("AlcaBota", (-0.14, sy, 1.02), 0.055, 0.014, couro_m,
              (0, math.radians(90), 0), major_seg=18, minor_seg=8)
    soft_box("SolaBota", (0.14, 0, 0.055), (0.50, 0.185, 0.055),
             ESCURA, power=0.7)
    box("SaltoBota", (-0.24, 0, 0.05), (0.13, 0.16, 0.10), ESCURA, 0.015)
    for i in range(6):
        _z = 0.86 - i * 0.085
        tube("CadarcoBota", (0.045, -0.10, _z), (0.045, 0.10, _z - 0.04),
             0.013, DETALHE)
        tube("CadarcoBota", (0.045, 0.10, _z), (0.045, -0.10, _z - 0.04),
             0.013, DETALHE)
        for sy in (-0.115, 0.115):
            sphere("IlhosBota", (0.04, sy, _z), (0.018, 0.010, 0.018),
                   CROMO, segments=10, rings=8)
    box("CorreiaBota", (-0.12, 0, 0.34), (0.20, 0.185, 0.055), ESCURA,
        0.012)
    box("FivelaBota", (-0.12, -0.195, 0.34), (0.09, 0.014, 0.075),
        CROMO, 0.006)
    # rodada 72: costura da sola, reforco do calcanhar, faixa
    for i in range(9):
        box("CosturaSolaBota", (-0.28 + i * 0.10, -0.188, 0.085),
            (0.028, 0.006, 0.010), DETALHE, 0.002)
    box("ReforcoCalcanharBota", (-0.315, 0, 0.30),
        (0.020, 0.150, 0.22), ESCURA, 0.008)
    box("FaixaCanoBota", (-0.14, 0, 0.90), (0.185, 0.185, 0.035),
        EXTRA, 0.008)
    sphere("BiqueiraBota", (0.52, 0, 0.17), (0.14, 0.165, 0.095),
           couro_m, segments=20, rings=12)

def build_camera():
    corpo_m = pmat("CameraCor", "corpo", "plastic", PRINCIPAL, 0.45)
    lente_m = pmat("LenteCameraCor", "lente", "glass", VIDRO, 0.12)
    # corpo, frente -Y com lente grande
    soft_box("CorpoCamera", (0, 0, 0.42), (0.52, 0.20, 0.34), corpo_m,
             power=0.75)
    box("PrismaCamera", (0, 0, 0.80), (0.20, 0.17, 0.10), corpo_m, 0.025)
    box("SapataFlashCamera", (0, 0, 0.915), (0.11, 0.11, 0.018), CROMO,
        0.005)
    cyl("BarrilLenteCamera", (0, -0.24, 0.44), 0.21, 0.16, ESCURA,
        (math.radians(90), 0, 0), vertices=36)
    cyl("AnelFocoCamera", (0, -0.315, 0.44), 0.215, 0.045, corpo_m,
        (math.radians(90), 0, 0), vertices=36)
    for i in range(16):
        a = i * math.radians(22.5)
        box("FrestaAnelCamera", (math.cos(a) * 0.218, -0.315,
            0.44 + math.sin(a) * 0.218), (0.014, 0.048, 0.014),
            ESCURA, 0.003)
    cyl("VidroLenteCamera", (0, -0.345, 0.44), 0.175, 0.015, lente_m,
        (math.radians(90), 0, 0), vertices=36)
    cyl("MioloLenteCamera", (0, -0.355, 0.44), 0.10, 0.012,
        mat("MioloLenteCor", (0.02, 0.10, 0.30), 0.08, 0.0, "glass",
            1.0), (math.radians(90), 0, 0), vertices=28)
    sphere("ReflexoLenteCamera", (-0.06, -0.365, 0.52),
           (0.035, 0.008, 0.05), BRANCO, segments=14, rings=10)
    soft_box("GripCamera", (0.47, -0.06, 0.42), (0.10, 0.16, 0.32),
             mat("GripCameraCor", (0.03, 0.03, 0.035), 0.85, 0.0,
                 "rubber", 3.0), power=0.7)
    cyl("BotaoDisparoCamera", (0.38, -0.02, 0.755), 0.045, 0.035,
        VERMELHO, vertices=18)
    cyl("DialCamera", (-0.36, 0, 0.75), 0.085, 0.045, CROMO,
        vertices=24)
    box("FlashCamera", (-0.38, -0.205, 0.62), (0.10, 0.012, 0.075),
        mat("FlashCameraCor", (0.95, 0.92, 0.80), 0.25, 0.0, "glass",
            1.0), 0.006)
    sphere("LedCamera", (0.38, -0.208, 0.64), (0.022, 0.008, 0.022),
           VERMELHO, segments=12, rings=8)
    box("FaixaCamera", (0, -0.205, 0.14), (0.44, 0.010, 0.035), EXTRA,
        0.006)
    # rodada 72: anel prata da lente, sensor AF, logo, botoes
    torus("AnelPrataCamera", (0, -0.352, 0.44), 0.185, 0.010, CROMO,
          (math.radians(90), 0, 0), major_seg=36, minor_seg=8)
    sphere("SensorAFCamera", (0.30, -0.208, 0.52),
           (0.025, 0.008, 0.025), VERMELHO, segments=12, rings=8)
    box("LogoCamera", (0, -0.182, 0.80), (0.13, 0.008, 0.035),
        BRANCO, 0.003)
    for _bx in (0.22, 0.30):
        cyl("BotaoTopoCamera", (_bx, 0.08, 0.765), 0.028, 0.025,
            ESCURA, vertices=14)
    # rodada 76: tela traseira com a foto (fallback vidro)
    _foto_cam = _tela_foto_mat(0.25)
    if _foto_cam:
        _uv_frontal(box("TelaFotoCamera", (0, 0.198, 0.44),
                        (0.32, 0.010, 0.22), _foto_cam, 0.006))
    box("TelaTrasCamera", (0, 0.205, 0.44), (0.34, 0.012, 0.24),
        VIDRO, 0.008)

def build_violino():
    madeira_m = pmat("ViolinoCor", "corpo", "wood", PRINCIPAL, 0.45)
    escuro_m = mat("ViolinoEscuro", (0.10, 0.05, 0.02), 0.6, 0.0,
                   "wood", 2.0)
    # corpo em 8 deitado inclinado: perfil XZ extrudado, braco +X cima
    _lado = [(0.0, 0.04), (0.30, 0.06), (0.46, 0.16), (0.48, 0.30),
             (0.36, 0.42), (0.30, 0.50), (0.37, 0.60), (0.34, 0.72),
             (0.18, 0.82), (0.0, 0.84)]
    _pts = _lado + [(-x, z) for x, z in reversed(_lado[1:-1])]
    profile("CorpoViolino", _pts, 0.075, madeira_m, bevel=0.035)
    sphere("TampoViolino", (0, -0.075, 0.42), (0.46, 0.030, 0.36),
           madeira_m, segments=28, rings=16)
    for sx in (-0.20, 0.20):
        poly_tube("EfeViolino", [(sx, -0.108, 0.62), (sx * 1.25, -0.108,
                  0.44), (sx, -0.108, 0.26)], 0.013, escuro_m)
    box("CavaleteViolino", (0, -0.115, 0.42), (0.16, 0.018, 0.035),
        mat("CavaleteCor", (0.80, 0.62, 0.38), 0.7, 0.0, "wood", 2.0),
        0.006)
    profile("EstandarteViolino", [(-0.07, 0.30), (0.07, 0.30),
            (0.035, 0.08), (-0.035, 0.08)], 0.016, escuro_m,
            bevel=0.008).location.y = -0.105
    tube("BracoViolino", (0, 0.0, 0.78), (0, 0.02, 1.42), 0.045,
         escuro_m, r2=0.036)
    box("EspelhoViolino", (0, -0.055, 1.10), (0.055, 0.020, 0.36),
        escuro_m, 0.008)
    torus("VolutaViolino", (0, 0.02, 1.52), 0.075, 0.032, madeira_m,
          (0, math.radians(90), 0), major_seg=24, minor_seg=10)
    sphere("CentroVolutaViolino", (0, 0.02, 1.52), (0.035, 0.035, 0.035),
           madeira_m, segments=14, rings=10)
    for i, sz in enumerate((1.34, 1.42)):
        for sx in (-1, 1):
            tube("CravelhaViolino", (0, 0.02, sz),
                 (sx * 0.13, 0.02, sz + (0.03 if sx > 0 else -0.03)),
                 0.016, escuro_m)
            sphere("PontaCravelhaViolino",
                   (sx * 0.15, 0.02, sz + (0.035 if sx > 0 else -0.035)),
                   (0.030, 0.020, 0.045), escuro_m,
                   segments=12, rings=8)
    for i in range(4):
        _x = -0.045 + i * 0.030
        tube("CordaViolino", (_x, -0.125, 0.14), (_x * 0.7, -0.085, 1.40),
             0.0045, CROMO)
    # rodada 72: filete (purfling) do tampo + arco apoiado
    for sx in (-1, 1):
        poly_tube("FileteViolino",
                  [(sx * 0.40, -0.104, 0.30), (sx * 0.27, -0.104, 0.50),
                   (sx * 0.31, -0.104, 0.70)], 0.006, escuro_m)
    tube("ArcoViolino", (0.62, -0.05, 0.02), (0.50, -0.05, 1.30),
         0.011, escuro_m)
    tube("CrinaArcoViolino", (0.66, -0.05, 0.06), (0.545, -0.05, 1.26),
         0.004, BRANCO)
    box("TalaoArcoViolino", (0.635, -0.05, 0.10),
        (0.030, 0.020, 0.070), ESCURA, 0.004)
    sphere("QueixeiraViolino", (-0.24, -0.10, 0.14), (0.13, 0.025, 0.09),
           escuro_m, segments=18, rings=12)

def build_panela():
    corpo_m = pmat("PanelaCor", "corpo", "metal", PRINCIPAL, 0.35, 0.6)
    # corpo cilindrico, tampa com pegador, alcas laterais
    cyl("CorpoPanela", (0, 0, 0.34), 0.46, 0.52, corpo_m, vertices=40,
        r2=0.43)
    torus("BordaPanela", (0, 0, 0.605), 0.455, 0.020, CROMO,
          major_seg=40, minor_seg=8)
    cyl("FundoPanela", (0, 0, 0.075), 0.44, 0.05, ESCURA, vertices=40)
    sphere("TampaPanela", (0, 0, 0.62), (0.44, 0.44, 0.13), corpo_m,
           segments=36, rings=18)
    torus("AroTampaPanela", (0, 0, 0.615), 0.44, 0.016, CROMO,
          major_seg=40, minor_seg=8)
    cyl("BasePegadorPanela", (0, 0, 0.755), 0.075, 0.035, ESCURA,
        vertices=20)
    sphere("PegadorPanela", (0, 0, 0.815), (0.085, 0.085, 0.055), ESCURA,
           segments=20, rings=12)
    for sx in (-1, 1):
        poly_tube("AlcaPanela", [(sx * 0.44, 0, 0.52),
                  (sx * 0.60, 0, 0.50), (sx * 0.62, 0, 0.36),
                  (sx * 0.45, 0, 0.32)], 0.028, ESCURA)
        for sz in (0.52, 0.32):
            sphere("RebiteAlcaPanela", (sx * 0.455, 0, sz),
                   (0.028, 0.028, 0.028), CROMO, segments=12, rings=8)
    torus("FaixaPanela", (0, 0, 0.34), 0.462, 0.022, EXTRA,
          major_seg=40, minor_seg=8)
    box("LogoPanela", (0, -0.465, 0.46), (0.13, 0.012, 0.045), CROMO,
        0.006)
    # rodada 76: rotulo frontal com a foto (fallback logo cromo)
    _foto_pan = _tela_foto_mat(0.0)
    if _foto_pan:
        _uv_frontal(box("RotuloFotoPanela", (0, -0.462, 0.34),
                        (0.20, 0.010, 0.13), _foto_pan, 0.005))
    # rodada 72: valvula de vapor, aneis do fundo, cabos silicone
    cyl("ValvulaPanela", (0.24, -0.20, 0.72), 0.028, 0.045, CROMO,
        vertices=14)
    sphere("PinoValvulaPanela", (0.24, -0.20, 0.755),
           (0.020, 0.020, 0.020), VERMELHO, segments=12, rings=8)
    for _rr in (0.30, 0.20):
        torus("AnelFundoPanela", (0, 0, 0.045), _rr, 0.010, CROMO,
              major_seg=36, minor_seg=6)
    for sx in (-1, 1):
        sphere("CaboSiliconePanela", (sx * 0.615, 0, 0.44),
               (0.035, 0.045, 0.075), EXTRA, segments=14, rings=10)
    for i in range(3):
        sphere("VaporPanela", (-0.07 + i * 0.07, 0, 0.92 + i * 0.06),
               (0.028 + i * 0.008,) * 3, BRANCO, segments=14, rings=10)



# ---- rodada 73: categorias novas (trompete/cadeira_gamer/
# ar_condicionado/maquina_lavar/aspirador/halteres) ----
def build_trompete():
    ouro_m = pmat("TrompeteCor", "corpo", "metal", PRINCIPAL, 0.25, 0.85)
    # campana pra -X, tubos horizontais, 3 pistoes
    cone("CampanaTrompete", (-0.55, 0, 0.45), 0.30, 0.42,
         ouro_m, rot=(0, math.radians(90), 0), vertices=36)
    torus("AroCampanaTrompete", (-0.76, 0, 0.45), 0.30, 0.018, ouro_m,
          (0, math.radians(90), 0), major_seg=36, minor_seg=8)
    tube("TuboPrincipalTrompete", (-0.40, 0, 0.45), (0.62, 0, 0.45),
         0.035, ouro_m)
    tube("TuboRetornoTrompete", (-0.15, 0, 0.33), (0.45, 0, 0.33),
         0.030, ouro_m)
    poly_tube("CurvaTrompete", [(0.45, 0, 0.33), (0.58, 0, 0.33),
                                (0.62, 0, 0.45)], 0.030, ouro_m)
    for i, _x in enumerate((-0.02, 0.16, 0.34)):
        cyl("PistaoTrompete", (_x, 0, 0.45), 0.055, 0.34, ouro_m,
            vertices=20)
        cyl("BotaoPistaoTrompete", (_x, 0, 0.66), 0.045, 0.035,
            BRANCO, vertices=18)
        cyl("HastePistaoTrompete", (_x, 0, 0.63), 0.014, 0.06,
            CROMO, vertices=10)
        torus("AnelDedoTrompete", (_x, 0, 0.24), 0.045, 0.010, ouro_m,
              (math.radians(90), 0, 0), major_seg=18, minor_seg=6)
    cyl("BocalTrompete", (0.70, 0, 0.45), 0.028, 0.14, CROMO,
        (0, math.radians(90), 0), vertices=16)
    sphere("BoquilhaTrompete", (0.78, 0, 0.45), (0.030, 0.045, 0.045),
           CROMO, segments=14, rings=10)
    # rodada 81: tampas inferiores dos pistoes, chave de agua,
    # gancho de dedo, anel gravado da campana, brace do tubo
    for _x in (-0.02, 0.16, 0.34):
        cyl("TampaPistaoTrompete", (_x, 0, 0.265), 0.058, 0.025,
            ouro_m, vertices=20)
    tube("ChaveAguaTrompete", (0.30, 0, 0.40), (0.52, 0.05, 0.36),
         0.008, CROMO)
    sphere("PontaChaveAguaTrompete", (0.52, 0.05, 0.36),
           (0.018, 0.018, 0.012), BRANCO, segments=10, rings=8)
    torus("GanchoDedoTrompete", (0.48, 0, 0.53), 0.035, 0.009, ouro_m,
          (0, 0, 0), major_seg=18, minor_seg=6)
    torus("GravacaoCampanaTrompete", (-0.60, 0, 0.45), 0.245, 0.006,
          shade_mat("GravacaoTrompeteCor", "corpo", 0.72, "metal",
                    (0.55, 0.38, 0.08), 0.3, 0.85),
          (0, math.radians(90), 0), major_seg=36, minor_seg=6)
    tube("BraceTrompete", (0.42, 0, 0.34), (0.42, 0, 0.44), 0.012,
         ouro_m)


def build_cadeira_gamer():
    couro_m = pmat("CadeiraGamerCor", "corpo", "leather", PRINCIPAL, 0.6)
    # encosto alto com abas, assento, bracos, base 5 rodas
    soft_box("EncostoGamer", (0, 0.16, 0.78), (0.30, 0.09, 0.42),
             couro_m, power=0.7)
    for sx in (-1, 1):
        soft_box("AbaEncostoGamer", (sx * 0.30, 0.10, 0.82),
                 (0.09, 0.13, 0.38), EXTRA, power=0.7)
        box("FaixaEncostoGamer", (sx * 0.15, 0.055, 0.78),
            (0.045, 0.020, 0.36), EXTRA, 0.008)
    # rodada 76: estampa da foto no encosto (fallback faixas)
    _foto_gamer = _tela_foto_mat(0.0)
    if _foto_gamer:
        _uv_frontal(box("EstampaGamer", (0, 0.062, 0.80),
                        (0.20, 0.010, 0.30), _foto_gamer, 0.006))
    soft_box("AlmofadaCabecaGamer", (0, 0.06, 1.12),
             (0.16, 0.07, 0.09), BRANCO, power=0.7)
    soft_box("AlmofadaLombarGamer", (0, 0.05, 0.52),
             (0.18, 0.07, 0.11), EXTRA, power=0.7)
    soft_box("AssentoGamer", (0, -0.02, 0.36), (0.33, 0.30, 0.09),
             couro_m, power=0.7)
    for sx in (-1, 1):
        soft_box("AbaAssentoGamer", (sx * 0.31, -0.04, 0.40),
                 (0.08, 0.26, 0.11), EXTRA, power=0.7)
        cyl("SuporteBracoGamer", (sx * 0.40, 0.02, 0.50), 0.028, 0.26,
            ESCURA, vertices=14)
        soft_box("BracoGamer", (sx * 0.40, -0.02, 0.65),
                 (0.07, 0.24, 0.045), ESCURA, power=0.7)
    cyl("PistaoGamer", (0, 0.02, 0.20), 0.045, 0.26, CROMO, vertices=18)
    for i in range(5):
        a = math.radians(i * 72 + 18)
        _x, _y = math.sin(a) * 0.34, math.cos(a) * 0.34
        tube("PeBaseGamer", (0, 0.02, 0.10), (_x, _y, 0.07), 0.030,
             ESCURA)
        sphere("RodinhaGamer", (_x, _y, 0.045), (0.045, 0.045, 0.045),
               ESCURA, segments=14, rings=10)
    # rodada 81: costuras do assento/encosto, cinta da almofada,
    # botao de ajuste do braco, aneis do pistao, garfos das rodas
    for _dx in (-0.18, 0.0, 0.18):
        box("CosturaAssentoGamer", (_dx, -0.02, 0.452),
            (0.006, 0.26, 0.004), EXTRA, 0.002)
    for _dz in (0.62, 0.94):
        box("CosturaEncostoGamer", (0, 0.062, _dz),
            (0.26, 0.006, 0.006), EXTRA, 0.002)
    box("CintaAlmofadaGamer", (0, 0.10, 1.12), (0.05, 0.10, 0.10),
        ESCURA, 0.008)
    for sx in (-1, 1):
        cyl("BotaoBracoGamer", (sx * 0.475, -0.02, 0.60), 0.020,
            0.018, EXTRA, (0, math.radians(90), 0), vertices=12)
    for _dz in (0.13, 0.20, 0.27):
        torus("AnelPistaoGamer", (0, 0.02, _dz), 0.050, 0.008, ESCURA,
              (0, 0, 0), major_seg=20, minor_seg=6)
    for i in range(5):
        a = math.radians(i * 72 + 18)
        box("GarfoRodinhaGamer",
            (math.sin(a) * 0.34, 0.02 + math.cos(a) * 0.34, 0.085),
            (0.020, 0.020, 0.030), ESCURA, 0.005)


def build_ar_condicionado():
    corpo_m = pmat("ArCor", "corpo", "plastic", BRANCO, 0.35)
    # split de parede: caixa larga, aleta, grade, display
    soft_box("CorpoAr", (0, 0, 0.55), (0.62, 0.14, 0.20), corpo_m,
             power=0.75)
    box("FrenteAr", (0, -0.145, 0.60), (0.58, 0.012, 0.14), BRANCO,
        0.006)
    box("AletaAr", (0, -0.13, 0.40), (0.56, 0.020, 0.055), DETALHE,
        0.006, rot=(math.radians(-18), 0, 0))
    for i in range(11):
        box("GradeAr", (-0.50 + i * 0.10, -0.148, 0.475),
            (0.012, 0.008, 0.045), ESCURA, 0.002)
    box("DisplayAr", (0.42, -0.158, 0.63), (0.09, 0.008, 0.045),
        mat("DisplayArCor", (0.05, 0.75, 0.45), 0.2, 0.0, "glass", 1.0),
        0.003)
    sphere("LedAr", (0.55, -0.158, 0.63), (0.014, 0.006, 0.014),
           VERMELHO, segments=10, rings=8)
    box("LogoAr", (-0.42, -0.158, 0.63), (0.10, 0.008, 0.028), EXTRA,
        0.003)
    box("SuporteParedeAr", (0, 0.16, 0.55), (0.55, 0.02, 0.17), ESCURA,
        0.006)
    # rodada 81: aletas verticais, sensor, digitos, filtro no topo
    for i in range(9):
        box("AletaVerticalAr", (-0.44 + i * 0.11, -0.125, 0.40),
            (0.010, 0.012, 0.045), ESCURA, 0.002,
            rot=(0, math.radians(24), 0))
    sphere("SensorAr", (0.56, -0.152, 0.52), (0.020, 0.010, 0.020),
           ESCURA, segments=12, rings=8)
    for i in range(2):
        box("DigitoAr", (0.395 + i * 0.05, -0.168, 0.63),
            (0.016, 0.004, 0.030), BRANCO, 0.002)
    for i in range(6):
        box("FiltroTopoAr", (-0.45 + i * 0.18, 0, 0.758),
            (0.07, 0.10, 0.006), DETALHE, 0.002)
    for sx in (-1, 1):
        box("CosturaLateralAr", (sx * 0.615, 0, 0.55),
            (0.006, 0.12, 0.17), DETALHE, 0.002)


def build_maquina_lavar():
    corpo_m = pmat("LavarCor", "corpo", "paint", BRANCO, 0.35, 0.05)
    # frontal: corpo, painel, porta redonda com vidro e roupas
    soft_box("CorpoLavar", (0, 0, 0.48), (0.36, 0.30, 0.46), corpo_m,
             power=0.8)
    box("PainelLavar", (0, -0.295, 0.84), (0.34, 0.020, 0.09),
        DETALHE, 0.006)
    cyl("BotaoLavar", (-0.22, -0.315, 0.84), 0.045, 0.035, ESCURA,
        (math.radians(90), 0, 0), vertices=20)
    box("DisplayLavar", (0.14, -0.312, 0.84), (0.14, 0.010, 0.05),
        mat("DisplayLavarCor", (0.05, 0.60, 0.85), 0.2, 0.0, "glass",
            1.0), 0.003)
    torus("AroPortaLavar", (0, -0.30, 0.44), 0.255, 0.035, CROMO,
          (math.radians(90), 0, 0), major_seg=40, minor_seg=10)
    cyl("VidroPortaLavar", (0, -0.295, 0.44), 0.235, 0.025, VIDRO,
        (math.radians(90), 0, 0), vertices=40)
    for _x, _z, _m in ((-0.09, 0.36, EXTRA), (0.08, 0.33, PRINCIPAL),
                       (0.0, 0.50, BRANCO)):
        sphere("RoupaLavar", (_x, -0.27, _z), (0.11, 0.05, 0.10), _m,
               segments=16, rings=12)
    # rodada 76: foto no vidro da porta (fallback roupas por peca)
    _foto_lav = _tela_foto_mat(0.0)
    if _foto_lav:
        _uv_frontal(cyl("FotoPortaLavar", (0, -0.312, 0.44), 0.20,
                        0.012, _foto_lav, (math.radians(90), 0, 0),
                        vertices=36))
    box("GavetaSabaoLavar", (-0.20, -0.30, 0.70), (0.13, 0.015, 0.05),
        BRANCO, 0.004)
    for sx in (-1, 1):
        cyl("PeLavar", (sx * 0.28, -0.20, 0.025), 0.035, 0.05, ESCURA,
            vertices=14)
    # rodada 81: marcacoes do seletor, dobradicas, tampa do
    # filtro, sulco da gaveta, botoes de funcao
    for i in range(8):
        _a = math.radians(i * 45)
        sphere("MarcaSeletorLavar",
               (-0.22 + math.cos(_a) * 0.068, -0.312,
                0.84 + math.sin(_a) * 0.068),
               (0.008, 0.005, 0.008), ESCURA, segments=8, rings=6)
    for _dz in (0.28, 0.60):
        box("DobradicaLavar", (-0.30, -0.29, _dz), (0.035, 0.03, 0.07),
            CROMO, 0.006)
    box("TampaFiltroLavar", (0.22, -0.302, 0.12), (0.11, 0.010, 0.09),
        DETALHE, 0.006)
    box("SulcoGavetaLavar", (-0.20, -0.318, 0.70), (0.10, 0.006, 0.012),
        ESCURA, 0.003)
    for i in range(3):
        cyl("BotaoFuncaoLavar", (0.02 + i * 0.09, -0.318, 0.78),
            0.016, 0.014, BRANCO, (math.radians(90), 0, 0), vertices=12)


def build_aspirador():
    corpo_m = pmat("AspiradorCor", "corpo", "paint", PRINCIPAL, 0.4)
    # corpo com rodas, mangueira curva, tubo e bocal
    soft_box("CorpoAspirador", (-0.25, 0, 0.26), (0.38, 0.24, 0.20),
             corpo_m, power=0.7)
    box("TampaAspirador", (-0.28, 0, 0.47), (0.26, 0.18, 0.045),
        ESCURA, 0.01)
    poly_tube("AlcaAspirador", [(-0.48, 0, 0.48), (-0.28, 0, 0.60),
                                (-0.08, 0, 0.48)], 0.022, ESCURA)
    cyl("BotaoAspirador", (-0.45, -0.20, 0.42), 0.040, 0.030,
        VERMELHO, (math.radians(90), 0, 0), vertices=16)
    for sx, _r in ((-0.52, 0.11), (0.02, 0.075)):
        for sy in (-0.22, 0.22):
            cyl("RodaAspirador", (sx, sy, _r), _r, 0.045, ESCURA,
                (math.radians(90), 0, 0), vertices=24)
    poly_tube("MangueiraAspirador",
              [(0.10, 0, 0.34), (0.38, 0, 0.55), (0.52, 0, 0.92),
               (0.56, 0, 1.18)], 0.038, ESCURA)
    tube("TuboAspirador", (0.56, 0, 1.18), (0.78, 0, 0.30), 0.026,
         CROMO)
    soft_box("BocalAspirador", (0.82, 0, 0.20), (0.16, 0.13, 0.07),
             ESCURA, power=0.7)
    box("EscovaBocalAspirador", (0.82, 0, 0.125), (0.15, 0.12, 0.02),
        EXTRA, 0.005)
    # rodada 81: cabo enrolado, regulador de succao, indicador
    # de saco cheio, para-choque do corpo, presilha do tubo
    torus("CaboAspirador", (-0.28, -0.255, 0.28), 0.13, 0.016, ESCURA,
          (math.radians(90), 0, 0), major_seg=28, minor_seg=8)
    box("ReguladorAspirador", (0.63, -0.035, 0.86), (0.035, 0.02, 0.09),
        VERMELHO, rot=(0, math.radians(14), 0))
    box("IndicadorAspirador", (-0.28, -0.245, 0.38), (0.09, 0.008, 0.035),
        AMBAR, 0.004)
    box("ParaChoqueAspirador", (-0.63, 0, 0.22), (0.025, 0.20, 0.12),
        ESCURA, 0.010)
    torus("PresilhaTuboAspirador", (0.70, 0, 0.58), 0.034, 0.010,
          EXTRA, (0, math.radians(14), 0), major_seg=18, minor_seg=6)


def build_halteres():
    ferro_m = pmat("HalteresCor", "corpo", "metal", ESCURA, 0.5, 0.6)
    # barra com pegada e anilhas dos dois lados (par apoiado)
    for _dy, _dz in ((0.0, 0.30), (0.34, 0.26)):
        cyl("BarraHalteres", (0, _dy, _dz), 0.028, 0.86, CROMO,
            (0, math.radians(90), 0), vertices=18)
        cyl("PegadaHalteres", (0, _dy, _dz), 0.036, 0.30, ESCURA,
            (0, math.radians(90), 0), vertices=18)
        for sx in (-1, 1):
            cyl("AnilhaGrandeHalteres", (sx * 0.36, _dy, _dz), 0.27,
                0.09, ferro_m, (0, math.radians(90), 0), vertices=32)
            cyl("AnilhaPequenaHalteres", (sx * 0.27, _dy, _dz), 0.21,
                0.07, ferro_m, (0, math.radians(90), 0), vertices=32)
            cyl("PresilhaHalteres", (sx * 0.44, _dy, _dz), 0.055, 0.04,
                EXTRA, (0, math.radians(90), 0), vertices=16)
            torus("AroAnilhaHalteres", (sx * 0.41, _dy, _dz), 0.19,
                  0.014, EXTRA, (0, math.radians(90), 0),
                  major_seg=28, minor_seg=8)
        # rodada 81: recartilha da pegada e marcacao de peso
        for _dx in (-0.10, -0.05, 0.0, 0.05, 0.10):
            torus("RecartilhaHalteres", (_dx, _dy, _dz), 0.037, 0.005,
                  CROMO, (0, math.radians(90), 0),
                  major_seg=18, minor_seg=6)
        for sx in (-1, 1):
            for _dz2 in (-0.07, 0.0, 0.07):
                box("MarcacaoPesoHalteres",
                    (sx * 0.408, _dy, _dz + _dz2),
                    (0.006, 0.045, 0.020), BRANCO, 0.002)


# ---- rodada 82: categorias novas (barraca/fogueira/microfone/
# saxofone/patins/carrinho_bebe) ----
def build_barraca():
    lona_m = pmat("BarracaCor", "corpo", "fabric", PRINCIPAL, 0.75)
    acento_m = pmat("BarracaAcentoCor", "acento", "fabric", EXTRA, 0.75)
    # prisma triangular (frente -Y com porta), lona do chao, varetas
    facet_profile("CorpoBarraca",
                  [(-0.85, 0.03), (0.85, 0.03), (0.0, 0.98)], 0.60,
                  lona_m, bevel=0.02, taper=0.94)
    box("ChaoBarraca", (0, 0, 0.025), (0.92, 0.68, 0.025), ESCURA, 0.01)
    _porta = facet_profile("PortaBarraca",
                           [(-0.34, 0.04), (0.34, 0.04), (0.0, 0.66)],
                           0.018, ESCURA, bevel=0.008, taper=1.0)
    _porta.location.y = -0.585
    _aba = facet_profile("AbaPortaBarraca",
                         [(0.02, 0.04), (0.36, 0.04), (0.02, 0.64)],
                         0.014, acento_m, bevel=0.006, taper=1.0)
    _aba.location.y = -0.605
    tube("ZiperBarraca", (0, -0.615, 0.06), (0, -0.615, 0.62), 0.010,
         BRANCO)
    for sx in (-1, 1):
        tube("VaretaBarraca", (sx * 0.86, -0.58, 0.03),
             (0, -0.58, 0.99), 0.016, CROMO)
        tube("CordaBarraca", (sx * 0.80, -0.45, 0.18),
             (sx * 1.08, -0.78, 0.02), 0.007, BRANCO)
        cyl("EstacaBarraca", (sx * 1.08, -0.78, 0.05), 0.014, 0.10,
            ESCURA, vertices=10)
    box("JanelaBarraca", (0.46, -0.40, 0.52), (0.20, 0.012, 0.16),
        VIDRO, 0.008, rot=(0, math.radians(48), 0))
    cone("VentilacaoBarraca", (0, 0, 1.02), 0.16, 0.12, acento_m,
         vertices=20)
    # rodada 91: detalhe fino (costuras, faixa refletiva,
    # mosquiteiro, tapete de entrada, mosquetoes das cordas)
    for sx in (-1, 1):
        tube("CosturaBarraca", (sx * 0.55, -0.60, 0.06),
             (sx * 0.10, -0.60, 0.82), 0.008, acento_m)
        tube("FaixaRefletivaBarraca", (sx * 0.72, -0.60, 0.22),
             (sx * 0.40, -0.60, 0.58), 0.014, BRANCO)
        torus("MosquetaoBarraca", (sx * 0.80, -0.47, 0.18), 0.028,
              0.007, CROMO, (0, 0, 0), major_seg=14, minor_seg=6)
    for i in range(3):
        tube("MosquiteiroBarraca", (0.33 + i * 0.13, -0.46, 0.40),
             (0.33 + i * 0.13, -0.34, 0.64), 0.005, ESCURA)
    box("TapeteBarraca", (0, -0.72, 0.035), (0.34, 0.10, 0.018),
        acento_m, 0.008)


def build_fogueira():
    # troncos cruzados, pedras, chamas em camadas com emissao
    def _chama(nome, loc, escala, rgb):
        m = mat(nome + "Cor", rgb, 0.4, 0.0, "glass", 1.0)
        try:
            bsdf = m.node_tree.nodes["Principled BSDF"]
            bsdf.inputs["Emission Color"].default_value = (
                rgb[0], rgb[1], rgb[2], 1.0)
            bsdf.inputs["Emission Strength"].default_value = 1.6
        except Exception:
            pass
        sphere(nome, loc, escala, m, segments=20, rings=14)
        cone(nome + "Ponta", (loc[0], loc[1], loc[2] + escala[2] * 1.15),
             escala[0] * 0.72, escala[2] * 1.5, m, vertices=20)
    cyl("CinzaFogueira", (0, 0, 0.03), 0.52, 0.06,
        mat("CinzaCor", (0.42, 0.40, 0.38), 0.95, 0.0, "plaster", 2.0),
        vertices=28)
    for i in range(9):
        a = math.radians(i * 40 + 12)
        sphere("PedraFogueira",
               (math.cos(a) * 0.58, math.sin(a) * 0.58, 0.09),
               (0.13, 0.11, 0.09),
               mat("PedraCor", (0.32, 0.32, 0.35), 0.9, 0.0,
                   "plaster", 2.0), segments=14, rings=10)
    for i, a in enumerate((15, 75, 135, 195, 255, 315)):
        r = math.radians(a)
        tube("TroncoFogueira",
             (math.cos(r) * 0.48, math.sin(r) * 0.48, 0.10),
             (math.cos(r) * 0.08, math.sin(r) * 0.08, 0.34),
             0.065, MARROM)
        sphere("BrasaFogueira",
               (math.cos(r + 0.5) * 0.20, math.sin(r + 0.5) * 0.20, 0.14),
               (0.05, 0.05, 0.035), VERMELHO, segments=10, rings=8)
    _chama("ChamaExternaFogueira", (0, 0, 0.52), (0.30, 0.30, 0.42),
           (0.85, 0.28, 0.02))
    _chama("ChamaMediaFogueira", (0.13, -0.10, 0.48), (0.19, 0.19, 0.32),
           (0.95, 0.52, 0.04))
    _chama("ChamaInternaFogueira", (-0.03, 0.02, 0.46),
           (0.12, 0.12, 0.24), (1.0, 0.82, 0.25))
    # rodada 91: pontas cortadas dos troncos, manchas de cinza,
    # faiscas dentro do bbox da chama
    for i, a in enumerate((15, 75, 135, 195, 255, 315)):
        r = math.radians(a)
        cyl("PontaTroncoFogueira",
            (math.cos(r) * 0.48, math.sin(r) * 0.48, 0.11), 0.058,
            0.02, mat("CorteTroncoCor", (0.55, 0.38, 0.20), 0.85,
                      0.0, "wood", 2.0),
            (math.radians(90), 0, -r), vertices=14)
    for i in range(6):
        a = math.radians(i * 60 + 30)
        sphere("ManchaCinzaFogueira",
               (math.cos(a) * 0.34, math.sin(a) * 0.34, 0.065),
               (0.09, 0.07, 0.018), BRANCO, segments=12, rings=8)
    for i, (fx, fy, fz) in enumerate(((0.18, 0.05, 1.05),
                                      (-0.14, -0.08, 1.16),
                                      (0.05, 0.14, 1.24),
                                      (-0.20, 0.10, 0.92))):
        sphere("FaiscaFogueira", (fx, fy, fz), (0.016, 0.016, 0.028),
               AMBAR, segments=8, rings=6)


def build_microfone():
    corpo_m = pmat("MicrofoneCor", "corpo", "plastic", ESCURA, 0.45)
    # cabeca esferica com grade, faixa, cabo afunilado, fio
    sphere("CabecaMicrofone", (0, 0, 1.02), (0.21, 0.21, 0.23),
           corpo_m, segments=28, rings=20)
    for dz in (-0.12, -0.04, 0.04, 0.12):
        _r = 0.21 * math.sqrt(max(0.05, 1 - (dz / 0.23) ** 2))
        torus("GradeMicrofone", (0, 0, 1.02 + dz), _r, 0.008, CROMO,
              (0, 0, 0), major_seg=32, minor_seg=6)
    for a in (0, 60, 120):
        torus("GradeVerticalMicrofone", (0, 0, 1.02), 0.215, 0.007,
              CROMO, (0, math.radians(90), math.radians(a)),
              major_seg=32, minor_seg=6)
    cyl("FaixaMicrofone", (0, 0, 0.78), 0.145, 0.07, EXTRA, vertices=24)
    cyl("CaboMicrofone", (0, 0, 0.42), 0.105, 0.66, corpo_m,
        vertices=24, r2=0.085)
    box("BotaoMicrofone", (0, -0.105, 0.55), (0.035, 0.012, 0.07),
        BRANCO, 0.006)
    sphere("LogoMicrofone", (0, -0.115, 0.34), (0.030, 0.010, 0.030),
           EXTRA, segments=12, rings=8)
    cyl("BaseMicrofone", (0, 0, 0.075), 0.090, 0.05, CROMO, vertices=20)
    poly_tube("FioMicrofone",
              [(0, 0, 0.05), (0.10, 0.06, 0.02), (0.30, 0.16, 0.02),
               (0.48, 0.05, 0.02)], 0.016, ESCURA)
    # rodada 91: sulcos do cabo, anel da cabeca, conector XLR,
    # presilha do fio
    for z in (0.24, 0.30, 0.66):
        torus("SulcoMicrofone", (0, 0, z), 0.098 - (z - 0.24) * 0.03,
              0.006, ESCURA, (0, 0, 0), major_seg=24, minor_seg=6)
    torus("AnelCabecaMicrofone", (0, 0, 0.84), 0.165, 0.012, CROMO,
          (0, 0, 0), major_seg=28, minor_seg=6)
    cyl("ConectorMicrofone", (0.46, 0.05, 0.035), 0.030, 0.09, CROMO,
        (0, math.radians(90), math.radians(-14)), vertices=14)
    torus("PresilhaFioMicrofone", (0.30, 0.16, 0.03), 0.035, 0.008,
          EXTRA, (math.radians(90), 0, 0), major_seg=14, minor_seg=6)


def build_saxofone():
    ouro_m = pmat("SaxofoneCor", "corpo", "metal", PRINCIPAL, 0.28, 0.85)
    # corpo vertical, curva em U, campana pra cima, tudel curvo
    tube("CorpoSaxofone", (0.20, 0, 0.38), (0.20, 0, 1.18), 0.075,
         ouro_m)
    poly_tube("CurvaSaxofone",
              [(0.20, 0, 0.42), (0.16, 0, 0.18), (-0.02, 0, 0.10),
               (-0.20, 0, 0.18), (-0.24, 0, 0.42)], 0.072, ouro_m)
    cyl("CampanaSaxofone", (-0.24, 0, 0.62), 0.075, 0.42, ouro_m,
        vertices=32, r2=0.20)
    torus("AroCampanaSaxofone", (-0.24, 0, 0.83), 0.20, 0.016, ouro_m,
          (0, 0, 0), major_seg=32, minor_seg=8)
    poly_tube("TudelSaxofone",
              [(0.20, 0, 1.16), (0.24, 0, 1.34), (0.38, 0, 1.42),
               (0.52, 0, 1.40)], 0.040, ouro_m)
    box("BoquilhaSaxofone", (0.60, 0, 1.39), (0.09, 0.035, 0.028),
        ESCURA, 0.010, rot=(0, math.radians(-8), 0))
    for i, z in enumerate((1.02, 0.88, 0.74, 0.60)):
        cyl("ChaveSaxofone", (0.20, -0.085, z), 0.045, 0.018, BRANCO,
            (math.radians(90), 0, 0), vertices=18)
        tube("HasteChaveSaxofone", (0.285, -0.03, z - 0.05),
             (0.285, -0.03, z + 0.05), 0.010, ouro_m)
    for z in (0.48, 0.38):
        sphere("BotaoSaxofone", (0.13, -0.07, z), (0.032, 0.020, 0.032),
               ouro_m, segments=12, rings=8)
    torus("ArgolaSaxofone", (0.20, 0.09, 0.95), 0.035, 0.009, CROMO,
          (math.radians(90), 0, 0), major_seg=16, minor_seg=6)
    # rodada 91: aneis do corpo, cortica do tudel, guarda-chaves
    # (arame), parafuso do tudel, gravura da campana
    for z in (1.14, 0.44):
        torus("AnelCorpoSaxofone", (0.20, 0, z), 0.078, 0.010, ouro_m,
              (0, 0, 0), major_seg=24, minor_seg=6)
    tube("CorticaSaxofone", (0.50, 0, 1.40), (0.56, 0, 1.40), 0.036,
         mat("CorticaCor", (0.62, 0.45, 0.25), 0.9, 0.0, "wood", 2.0))
    poly_tube("GuardaChaveSaxofone",
              [(0.12, -0.10, 0.52), (0.10, -0.16, 0.72),
               (0.12, -0.10, 0.92)], 0.006, CROMO)
    cyl("ParafusoTudelSaxofone", (0.20, -0.08, 1.20), 0.020, 0.03,
        CROMO, (math.radians(90), 0, 0), vertices=12)
    torus("GravuraCampanaSaxofone", (-0.24, 0, 0.76), 0.175, 0.006,
          ESCURA, (0, 0, 0), major_seg=32, minor_seg=6)


def build_patins():
    bota_m = pmat("PatinsCor", "corpo", "fabric", PRINCIPAL, 0.65)
    acento_m = pmat("PatinsAcentoCor", "acento", "fabric", EXTRA, 0.65)
    # bota inline: cano, pe, lingua, cadarco, frame, 4 rodas
    facet_profile("BotaPatins",
                  [(-0.42, 0.30), (-0.42, 0.78), (-0.08, 0.78),
                   (0.02, 0.52), (0.38, 0.42), (0.46, 0.30)],
                  0.13, bota_m, bevel=0.03, taper=0.92)
    soft_box("CanoPatins", (-0.25, 0, 0.80), (0.16, 0.135, 0.07),
             acento_m, power=0.7)
    box("LinguaPatins", (-0.02, 0, 0.66), (0.10, 0.10, 0.16), ESCURA,
        0.02, rot=(0, math.radians(-24), 0))
    for i in range(4):
        _x, _z = -0.06 + i * 0.11, 0.62 - i * 0.055
        tube("CadarcoPatins", (_x, -0.135, _z), (_x + 0.07, -0.135,
             _z - 0.045), 0.013, BRANCO)
        tube("CadarcoPatins", (_x + 0.07, -0.135, _z), (_x, -0.135,
             _z - 0.045), 0.013, BRANCO)
    box("SolaPatins", (0.0, 0, 0.285), (0.47, 0.14, 0.035), ESCURA, 0.012)
    box("FramePatins", (0.0, 0, 0.225), (0.44, 0.045, 0.045), CROMO,
        0.010)
    for _x in (-0.34, -0.12, 0.12, 0.34):
        cyl("RodaPatins", (_x, 0, 0.115), 0.115, 0.055, acento_m,
            (math.radians(90), 0, 0), vertices=28)
        cyl("CuboPatins", (_x, 0, 0.115), 0.040, 0.065, ESCURA,
            (math.radians(90), 0, 0), vertices=16)
    box("FreioPatins", (-0.50, 0, 0.20), (0.045, 0.07, 0.09), ESCURA,
        0.012)
    torus("AlcaPatins", (-0.40, 0, 0.92), 0.055, 0.014, acento_m,
          (0, math.radians(90), 0), major_seg=18, minor_seg=6)
    # rodada 91: fivela do cano, tira de velcro, parafusos das
    # rodas, refletor traseiro, costura da biqueira
    box("FivelaPatins", (-0.25, -0.145, 0.80), (0.09, 0.012, 0.045),
        CROMO, 0.006)
    box("VelcroPatins", (0.08, -0.135, 0.50), (0.16, 0.010, 0.05),
        acento_m, 0.006, rot=(0, math.radians(-18), 0))
    for _x in (-0.34, -0.12, 0.12, 0.34):
        cyl("ParafusoRodaPatins", (_x, -0.038, 0.115), 0.018, 0.012,
            CROMO, (math.radians(90), 0, 0), vertices=10)
    box("RefletorPatins", (-0.545, 0, 0.20), (0.008, 0.05, 0.06),
        VERMELHO, 0.004)
    tube("CosturaBiqueiraPatins", (0.34, -0.125, 0.34),
         (0.42, -0.10, 0.42), 0.007, BRANCO)


def build_carrinho_bebe():
    corpo_m = pmat("CarrinhoBebeCor", "corpo", "fabric", PRINCIPAL, 0.7)
    acento_m = pmat("CarrinhoBebeAcentoCor", "acento", "fabric",
                    EXTRA, 0.7)
    # moises com capota, colchao/cobertor, chassi, rodas, cesto
    soft_box("MoisesCarrinhoBebe", (-0.08, 0, 0.78), (0.52, 0.34, 0.24),
             corpo_m, power=0.65)
    _borda = torus("BordaMoisesCarrinhoBebe", (-0.08, 0, 1.00), 0.40,
                   0.035, acento_m, (0, 0, 0), major_seg=36, minor_seg=8)
    _borda.scale = (1.28, 0.84, 1.0)
    soft_box("ColchaoCarrinhoBebe", (-0.08, 0, 0.99), (0.44, 0.28, 0.05),
             BRANCO, power=0.7)
    soft_box("CobertorCarrinhoBebe", (0.10, 0, 1.02), (0.26, 0.29, 0.06),
             acento_m, power=0.7)
    sphere("CapotaCarrinhoBebe", (-0.46, 0, 0.96), (0.27, 0.33, 0.30),
           corpo_m, segments=28, rings=18)
    box("JanelaCapotaCarrinhoBebe", (-0.62, 0, 1.18), (0.10, 0.20, 0.14),
        VIDRO, 0.02, rot=(0, math.radians(24), 0))
    for sy in (-0.30, 0.30):
        tube("AlcaCarrinhoBebe", (0.38, sy, 0.82), (0.78, sy, 1.12),
             0.026, CROMO)
        tube("ChassiCarrinhoBebe", (-0.42, sy, 0.62), (-0.52, sy, 0.24),
             0.024, CROMO)
        tube("ChassiCarrinhoBebe", (0.30, sy, 0.62), (0.48, sy, 0.20),
             0.024, CROMO)
        tube("ChassiCarrinhoBebe", (-0.52, sy, 0.24), (0.48, sy, 0.20),
             0.020, CROMO)
    tube("PunhoCarrinhoBebe", (0.78, -0.32, 1.12), (0.78, 0.32, 1.12),
         0.034, ESCURA)
    box("CestoCarrinhoBebe", (-0.02, 0, 0.38), (0.38, 0.28, 0.13),
        ESCURA, 0.02)
    for _x, _r in ((-0.52, 0.24), (0.48, 0.20)):
        for sy in (-0.34, 0.34):
            cyl("RodaCarrinhoBebe", (_x, sy, _r), _r, 0.055, ESCURA,
                (math.radians(90), 0, 0), vertices=32)
            cyl("CuboCarrinhoBebe", (_x, sy, _r), _r * 0.38, 0.068,
                CROMO, (math.radians(90), 0, 0), vertices=20)
            for i in range(5):
                a = math.radians(i * 72)
                tube("RaioCarrinhoBebe", (_x, sy, _r),
                     (_x + math.cos(a) * _r * 0.82, sy,
                      _r + math.sin(a) * _r * 0.82), 0.011, CROMO)
    # rodada 91: cinto de seguranca, bolso da capota, trava das
    # rodas, sulcos do punho, borda do mosquiteiro
    for sy in (-0.12, 0.12):
        tube("CintoCarrinhoBebe", (0.02, sy, 1.06), (0.30, sy * 0.4,
             1.08), 0.016, ESCURA)
    box("FivelaCintoCarrinhoBebe", (0.31, 0, 1.08), (0.035, 0.05,
        0.02), CROMO, 0.006)
    box("BolsoCapotaCarrinhoBebe", (-0.68, 0, 0.92), (0.03, 0.18,
        0.14), acento_m, 0.01, rot=(0, math.radians(18), 0))
    for sy in (-0.34, 0.34):
        box("TravaRodaCarrinhoBebe", (-0.52, sy, 0.50), (0.09, 0.03,
            0.025), VERMELHO, 0.006)
    for i in range(5):
        torus("SulcoPunhoCarrinhoBebe", (0.78, -0.24 + i * 0.12, 1.12),
              0.036, 0.005, ESCURA, (math.radians(90), 0, 0),
              major_seg=16, minor_seg=6)

# ---- rodada 92: categorias finais (piano/computador/impressora/
# chinelo/submarino/esteira) ----
def build_piano():
    corpo_m = pmat("PianoCor", "corpo", "paint", ESCURA, 0.22, 0.05)
    # corpo de cauda (perfil), tampa aberta, teclas, pernas, pedais
    facet_profile("CorpoPiano",
                  [(-0.95, 0.62), (0.75, 0.62), (0.95, 0.78),
                   (0.55, 0.92), (-0.55, 0.92), (-0.95, 0.82)],
                  0.42, corpo_m, bevel=0.03, taper=0.96)
    box("TampaPiano", (0.10, 0, 1.28), (0.70, 0.40, 0.022), corpo_m,
        0.01, rot=(0, math.radians(-36), 0))
    tube("HasteTampaPiano", (0.30, 0.30, 0.92), (0.48, 0.30, 1.38),
         0.014, CROMO)
    box("TecladoPiano", (-0.98, 0, 0.74), (0.14, 0.40, 0.07),
        corpo_m, 0.015)
    for i in range(14):
        box("TeclaBrancaPiano", (-1.06, -0.36 + i * 0.055, 0.79),
            (0.09, 0.024, 0.018), BRANCO, 0.004)
    for i in range(10):
        if i % 7 in (2, 6):
            continue
        box("TeclaPretaPiano", (-1.02, -0.33 + i * 0.07, 0.815),
            (0.06, 0.016, 0.02), ESCURA, 0.004)
    box("EstantePartituraPiano", (-0.72, 0, 1.06), (0.03, 0.30, 0.16),
        corpo_m, 0.008, rot=(0, math.radians(-16), 0))
    box("PartituraPiano", (-0.75, 0, 1.07), (0.012, 0.26, 0.13),
        BRANCO, 0.004, rot=(0, math.radians(-16), 0))
    for lx, ly in ((-0.80, -0.32), (-0.80, 0.32), (0.70, 0)):
        box("PePianoCauda", (lx, ly, 0.31), (0.06, 0.06, 0.31),
            corpo_m, 0.015)
        cyl("RodizioPianoCauda", (lx, ly, 0.035), 0.04, 0.045, CROMO,
            (math.radians(90), 0, 0), vertices=16)
    box("LiraPedaisPiano", (-0.55, 0, 0.28), (0.05, 0.10, 0.26),
        corpo_m, 0.012)
    for i in range(3):
        box("PedalPianoCauda", (-0.66, -0.08 + i * 0.08, 0.05),
            (0.09, 0.025, 0.015),
            mat("PedalOuroPiano", (0.72, 0.50, 0.10), 0.3, 0.9,
                "chrome", 1.5), 0.005)
    # cordas douradas sob a tampa
    box("QuadroCordasPiano", (0.05, 0, 0.90), (0.62, 0.34, 0.015),
        mat("QuadroOuroPiano", (0.65, 0.45, 0.12), 0.35, 0.85,
            "metal", 2.0), 0.006)


def build_computador():
    corpo_m = pmat("ComputadorCor", "corpo", "plastic", ESCURA, 0.45)
    acento_m = pmat("ComputadorAcentoCor", "acento", "plastic",
                    EXTRA, 0.4)
    # monitor + torre + teclado + mouse (setup de mesa)
    box("MonitorComputador", (-0.28, 0.18, 0.92), (0.52, 0.035, 0.34),
        corpo_m, 0.02)
    _tela = _tela_foto_mat() or shade_mat(
        "TelaComputadorCor", "acento", 1.1, "glass", (0.05, 0.30, 0.65),
        0.15)
    _tm = box("TelaComputador", (-0.28, 0.14, 0.92), (0.48, 0.012, 0.30),
              _tela, 0.008)
    _uv_frontal(_tm)
    box("PeMonitorComputador", (-0.28, 0.20, 0.48), (0.05, 0.05, 0.14),
        corpo_m, 0.012)
    box("BaseMonitorComputador", (-0.28, 0.16, 0.35), (0.24, 0.16, 0.02),
        corpo_m, 0.01)
    box("TorreComputador", (0.52, 0.16, 0.72), (0.17, 0.24, 0.42),
        corpo_m, 0.025)
    box("PainelTorreComputador", (0.52, -0.085, 0.86), (0.13, 0.012, 0.24),
        acento_m, 0.008)
    cyl("BotaoTorreComputador", (0.52, -0.10, 0.48), 0.032, 0.02,
        BRANCO, (math.radians(90), 0, 0), vertices=16)
    for i in range(4):
        box("GradeTorreComputador", (0.69, 0.16, 0.55 + i * 0.11),
            (0.008, 0.16, 0.03), ESCURA, 0.004)
    box("TecladoComputador", (-0.30, -0.34, 0.36), (0.46, 0.16, 0.025),
        corpo_m, 0.012, rot=(math.radians(4), 0, 0))
    for r in range(4):
        for c in range(12):
            box("TeclaComputador",
                (-0.70 + c * 0.073, -0.43 + r * 0.065, 0.395),
                (0.030, 0.026, 0.012), BRANCO, 0.004)
    box("EspacoComputador", (-0.30, -0.46, 0.395), (0.20, 0.026, 0.012),
        BRANCO, 0.004)
    sphere("MouseComputador", (0.34, -0.36, 0.38), (0.07, 0.10, 0.045),
           corpo_m, segments=20, rings=14)
    tube("RodaMouseComputador", (0.34, -0.43, 0.42), (0.34, -0.40, 0.42),
         0.012, acento_m)
    box("MesaComputador", (0, 0, 0.325), (0.85, 0.42, 0.025),
        mat("MesaComputadorCor", (0.45, 0.32, 0.20), 0.7, 0.0, "wood",
            2.0), 0.01)
    for sx in (-0.78, 0.78):
        for sy in (-0.36, 0.36):
            box("PeMesaComputador", (sx, sy, 0.16), (0.03, 0.03, 0.16),
                ESCURA, 0.008)


def build_impressora():
    corpo_m = pmat("ImpressoraCor", "corpo", "plastic", BRANCO, 0.5)
    acento_m = pmat("ImpressoraAcentoCor", "acento", "plastic",
                    EXTRA, 0.4)
    # bandeja de entrada com papel, corpo, saida com folha
    box("CorpoImpressora", (0, 0, 0.42), (0.52, 0.34, 0.20), corpo_m,
        0.055)
    box("TampaImpressora", (0, 0.02, 0.63), (0.48, 0.30, 0.025),
        corpo_m, 0.012)
    box("FaixaImpressora", (0, -0.345, 0.46), (0.50, 0.012, 0.07),
        ESCURA, 0.006)
    box("PapelEntradaImpressora", (0, 0.30, 0.88), (0.30, 0.012, 0.30),
        BRANCO, 0.004, rot=(math.radians(14), 0, 0))
    for i in range(5):
        box("LinhaPapelImpressora", (0, 0.275 - i * 0.012, 0.76 + i * 0.09),
            (0.24, 0.004, 0.012),
            mat("TintaImpressoraCor", (0.35, 0.40, 0.50), 0.8, 0.0,
                "plastic", 1.5), 0.002, rot=(math.radians(14), 0, 0))
    box("BandejaSaidaImpressora", (0, -0.48, 0.26), (0.36, 0.20, 0.018),
        corpo_m, 0.008, rot=(math.radians(-10), 0, 0))
    box("FolhaSaidaImpressora", (0, -0.50, 0.30), (0.28, 0.20, 0.006),
        BRANCO, 0.003, rot=(math.radians(-10), 0, 0))
    cyl("BotaoImpressora", (0.38, -0.20, 0.66), 0.035, 0.02, acento_m,
        vertices=18)
    box("DisplayImpressora", (-0.30, -0.18, 0.66), (0.14, 0.10, 0.012),
        shade_mat("DisplayImpressoraCor", "acento", 1.1, "glass",
                  (0.05, 0.35, 0.55), 0.15), 0.005,
        rot=(math.radians(-12), 0, 0))
    for sx in (-0.44, 0.44):
        box("PeImpressora", (sx, 0, 0.20), (0.05, 0.26, 0.02), ESCURA,
            0.006)


def build_chinelo():
    corpo_m = pmat("ChineloCor", "corpo", "rubber", PRINCIPAL, 0.8)
    acento_m = pmat("ChineloAcentoCor", "acento", "rubber", EXTRA, 0.7)
    # par de chinelos: sola alongada, palmilha, tiras em V
    for cy in (-0.20, 0.20):
        soft_box("SolaChinelo", (0, cy, 0.05), (0.52, 0.17, 0.05),
                 corpo_m, power=0.6)
        soft_box("PalmilhaChinelo", (0.01, cy, 0.105), (0.47, 0.14, 0.02),
                 acento_m, power=0.6)
        tube("TiraChinelo", (0.34, cy, 0.16), (0.02, cy - 0.14, 0.12),
             0.028, ESCURA)
        tube("TiraChinelo", (0.34, cy, 0.16), (0.02, cy + 0.14, 0.12),
             0.028, ESCURA)
        cyl("PinoChinelo", (0.34, cy, 0.13), 0.032, 0.07, ESCURA,
            vertices=14)
        for i in range(5):
            box("SulcoSolaChinelo", (-0.36 + i * 0.18, cy, 0.012),
                (0.03, 0.13, 0.012), ESCURA, 0.004)
        sphere("LogoChinelo", (-0.30, cy, 0.13), (0.07, 0.05, 0.012),
               BRANCO, segments=14, rings=10)


def build_submarino():
    corpo_m = pmat("SubmarinoCor", "corpo", "paint", PRINCIPAL, 0.4, 0.2)
    acento_m = pmat("SubmarinoAcentoCor", "acento", "paint", EXTRA,
                    0.4, 0.1)
    # casco alongado, torre, periscopio, vigias, lemes, helice
    sphere("CascoSubmarino", (0, 0, 0.55), (1.05, 0.30, 0.30), corpo_m,
           segments=36, rings=22)
    cyl("ProaSubmarino", (0.95, 0, 0.55), 0.20, 0.35, corpo_m,
        (0, math.radians(90), 0), vertices=28, r2=0.05)
    soft_box("TorreSubmarino", (0.18, 0, 0.95), (0.26, 0.16, 0.20),
             corpo_m, power=0.55)
    tube("PeriscopioSubmarino", (0.24, 0, 1.12), (0.24, 0, 1.34), 0.028,
         CROMO)
    tube("PeriscopioPontaSubmarino", (0.24, 0, 1.34), (0.40, 0, 1.34),
         0.026, CROMO)
    tube("AntenaSubmarino", (0.05, 0, 1.12), (0.05, 0, 1.30), 0.012,
         ESCURA)
    for i in range(5):
        for sy in (-1, 1):
            cyl("VigiaSubmarino", (-0.55 + i * 0.30, sy * 0.295, 0.60),
                0.055, 0.02, acento_m, (math.radians(90), 0, 0),
                vertices=18)
    for sy in (-1, 1):
        box("LemeProfundidadeSubmarino", (0.55, sy * 0.42, 0.55),
            (0.22, 0.16, 0.025), corpo_m, 0.01,
            rot=(0, 0, math.radians(sy * -8)))
        box("LemePopaSubmarino", (-0.98, sy * 0.30, 0.55),
            (0.16, 0.20, 0.025), corpo_m, 0.01)
    box("LemeVerticalSubmarino", (-0.98, 0, 0.82), (0.16, 0.025, 0.24),
        corpo_m, 0.01)
    cyl("EixoHeliceSubmarino", (-1.10, 0, 0.55), 0.035, 0.16, CROMO,
        (0, math.radians(90), 0), vertices=14)
    for i in range(4):
        a = math.radians(i * 90 + 25)
        box("PaHeliceSubmarino",
            (-1.20, math.cos(a) * 0.16, 0.55 + math.sin(a) * 0.16),
            (0.015, 0.09, 0.16), acento_m, 0.008,
            rot=(a, 0, 0))
    torus("FaixaCascoSubmarino", (0.62, 0, 0.55), 0.295, 0.014,
          acento_m, (0, math.radians(90), 0), major_seg=32, minor_seg=6)


def build_esteira():
    corpo_m = pmat("EsteiraCor", "corpo", "plastic", ESCURA, 0.5)
    acento_m = pmat("EsteiraAcentoCor", "acento", "plastic", EXTRA, 0.4)
    # lona longa, rolos, montantes, console com tela, corrimãos
    box("BaseEsteira", (-0.15, 0, 0.16), (0.95, 0.34, 0.10), corpo_m,
        0.03)
    box("LonaEsteira", (-0.20, 0, 0.225), (0.82, 0.26, 0.018),
        mat("LonaEsteiraCor", (0.16, 0.16, 0.18), 0.9, 0.0, "rubber",
            3.0), 0.006)
    for i in range(6):
        box("FaixaLonaEsteira", (-0.85 + i * 0.27, 0, 0.238),
            (0.05, 0.24, 0.004), BRANCO, 0.002)
    cyl("RoloEsteira", (0.72, 0, 0.20), 0.09, 0.56, corpo_m,
        (math.radians(90), 0, 0), vertices=24)
    cyl("RoloTraseiroEsteira", (-1.02, 0, 0.20), 0.09, 0.56, corpo_m,
        (math.radians(90), 0, 0), vertices=24)
    for sy in (-0.30, 0.30):
        tube("MontanteEsteira", (0.62, sy, 0.24), (0.86, sy, 1.18), 0.04,
             corpo_m)
        tube("CorrimaoEsteira", (0.86, sy, 1.18), (0.30, sy, 1.24), 0.028,
             ESCURA)
        cyl("RodinhaEsteira", (0.78, sy, 0.06), 0.06, 0.04, acento_m,
            (math.radians(90), 0, 0), vertices=18)
        box("PeEsteira", (-1.05, sy, 0.05), (0.10, 0.06, 0.05), ESCURA,
            0.012)
    box("ConsoleEsteira", (0.88, 0, 1.30), (0.14, 0.42, 0.20), corpo_m,
        0.025, rot=(0, math.radians(-14), 0))
    box("TelaEsteira", (0.735, 0, 1.33), (0.012, 0.32, 0.13),
        shade_mat("TelaEsteiraCor", "acento", 1.1, "glass",
                  (0.05, 0.35, 0.60), 0.15), 0.005,
        rot=(0, math.radians(-14), 0))
    for i in range(4):
        cyl("BotaoEsteira", (0.75, -0.18 + i * 0.12, 1.16), 0.028, 0.02,
            acento_m if i == 0 else BRANCO, (0, math.radians(90), 0),
            vertices=14)
    box("MotorEsteira", (0.72, 0, 0.30), (0.20, 0.34, 0.09), acento_m,
        0.025)


# ---- rodada 131: trator + empilhadeira ----
def build_trator():
    corpo_m = pmat("TratorCor", "corpo", "paint", PRINCIPAL, 0.35, 0.05)
    acento_m = pmat("TratorAcentoCor", "acento", "paint", EXTRA, 0.4, 0.05)
    vidro_m = pmat("TratorVidroCor", "vidro", "glass", VIDRO, 0.08)
    # chassi + capo longo + grade + farois + pesos dianteiros
    box("ChassiTrator", (0.05, 0, 0.52), (1.05, 0.30, 0.14), ESCURA, 0.03)
    profile("CapoTrator", [(0.05, 0.55), (0.08, 1.02), (0.55, 1.08),
                           (1.08, 1.02), (1.16, 0.78), (1.12, 0.52),
                           (0.55, 0.48)], 0.30, corpo_m, bevel=0.04,
            taper=0.88)
    box("GradeTrator", (1.17, 0, 0.78), (0.035, 0.24, 0.22), ESCURA, 0.015)
    for i in range(4):
        box("FileteGradeTrator", (1.21, 0, 0.64 + i * 0.10),
            (0.012, 0.21, 0.018), CROMO, 0.004)
    for sy in (0.24, -0.24):
        soft_box("FarolTrator", (1.16, sy, 0.98), (0.035, 0.075, 0.06),
                 BRANCO)
        box("FaixaCapoTrator", (0.58, sy * 1.28, 0.92),
            (0.48, 0.010, 0.045), acento_m, 0.006)
        tube("HasteRetrovisorTrator", (-0.02, sy * 1.5, 1.52),
             (0.10, sy * 1.85, 1.46), 0.014, ESCURA)
        soft_box("RetrovisorTrator", (0.11, sy * 1.88, 1.38),
                 (0.03, 0.025, 0.09), ESCURA)
        box("DegrauTrator", (-0.28, sy * 1.75, 0.34),
            (0.20, 0.11, 0.022), ESCURA, 0.008)
        box("DegrauTrator", (-0.28, sy * 1.55, 0.58),
            (0.18, 0.09, 0.022), ESCURA, 0.008)
    for i in range(3):
        box("PesoDianteiroTrator", (1.24 + i * 0.055, 0, 0.42),
            (0.024, 0.26, 0.17), ESCURA, 0.01)
    # cabine envidracada com pilares, teto, giroflex, escape vertical
    box("PisoCabineTrator", (-0.45, 0, 0.72), (0.46, 0.40, 0.06),
        corpo_m, 0.02)
    soft_box("CabineTrator", (-0.45, 0, 1.22), (0.42, 0.38, 0.44),
             vidro_m, power=0.62)
    for sx in (-0.84, -0.06):
        for sy in (0.37, -0.37):
            box("PilarCabineTrator", (sx, sy, 1.22), (0.035, 0.035, 0.46),
                corpo_m, 0.012)
    box("TetoCabineTrator", (-0.45, 0, 1.70), (0.48, 0.44, 0.05),
        corpo_m, 0.02)
    cyl("GiroflexTrator", (-0.72, 0, 1.80), 0.045, 0.09, AMBAR,
        vertices=16)
    cyl("EscapeTrator", (0.28, -0.30, 1.32), 0.035, 0.62, ESCURA,
        vertices=16)
    cyl("PontaEscapeTrator", (0.28, -0.30, 1.66), 0.045, 0.08, ESCURA,
        vertices=16, r2=0.055)
    cyl("FiltroArTrator", (0.02, 0.34, 1.05), 0.07, 0.30, ESCURA,
        vertices=18)
    # banco + volante dentro da cabine (silhueta no vidro)
    box("BancoTrator", (-0.62, 0, 0.95), (0.20, 0.24, 0.08), ESCURA, 0.02)
    box("EncostoBancoTrator", (-0.80, 0, 1.18), (0.06, 0.24, 0.24),
        ESCURA, 0.02)
    torus("VolanteTrator", (-0.18, 0, 1.18), 0.13, 0.018, ESCURA,
          (0, math.radians(65), 0))
    # rodas: traseira grande com cravos, dianteira menor
    for sy in (0.44, -0.44):
        _wheel_v(-0.62, sy, 0.54, 0.54, width=0.20)
        cyl("AroVeiculo", (-0.62, sy * 1.16, 0.54), 0.30, 0.06,
            acento_m, (math.radians(90), 0, 0), vertices=24)
        cyl("CuboVeiculo", (-0.62, sy * 1.22, 0.54), 0.10, 0.07,
            ESCURA, (math.radians(90), 0, 0), vertices=16)
        arc_panel("ParalamaTrator", (-0.62, sy, 0.54), 0.60, 0.24, 0.035,
                  15, 165, corpo_m)
    for sy in (0.40, -0.40):
        _wheel_v(0.82, sy, 0.34, 0.34, width=0.15)
        cyl("AroVeiculo", (0.82, sy * 1.18, 0.34), 0.17, 0.05,
            acento_m, (math.radians(90), 0, 0), vertices=20)
    # engate traseiro + bracos hidraulicos
    box("EngateTrator", (-1.12, 0, 0.42), (0.16, 0.07, 0.05), ESCURA, 0.01)
    for sy in (0.22, -0.22):
        tube("BracoHidraulicoTrator", (-0.85, sy, 0.62),
             (-1.22, sy * 1.3, 0.40), 0.028, CROMO)
    # rodada 141: detalhe fino do trator
    for sy in (0.40, -0.40):  # para-lama dianteiro + lanterna traseira
        arc_panel("ParalamaDianteiroTrator", (0.82, sy, 0.34), 0.40,
                  0.19, 0.028, 25, 155, corpo_m)
        raw_box("LanternaTraseiraTrator", (-0.90, sy * 1.02, 1.02),
                 (0.03, 0.07, 0.06), VERMELHO)
        # corrimão da escada + maçaneta/dobradiça da porta da cabine
        tube("CorrimaoTrator", (-0.08, sy * 1.18, 0.62),
             (-0.08, sy * 1.18, 1.30), 0.016, ESCURA)
        raw_box("MacanetaPortaTrator", (-0.14, sy * 1.03, 1.22),
            (0.09, 0.018, 0.025), ESCURA)
        for _z in (0.92, 1.48):
            raw_box("DobradicaPortaTrator", (-0.80, sy * 1.02, _z),
                (0.035, 0.018, 0.07), ESCURA)
        # farol de trabalho no teto da cabine (frente e trás)
        raw_box("FarolTrabalhoTrator", (-0.02, sy * 0.75, 1.68),
                 (0.035, 0.07, 0.055), BRANCO)
        raw_box("FarolTrabalhoTrator", (-0.88, sy * 0.75, 1.68),
                 (0.035, 0.07, 0.055), BRANCO)
    # limpador do para-brisa + antena + tampa do radiador
    tube("LimpadorTrator", (-0.03, -0.16, 0.86), (-0.01, 0.10, 1.38),
         0.012, ESCURA)
    tube("AntenaTrator", (-0.80, -0.36, 1.74), (-0.88, -0.42, 2.22),
         0.007, ESCURA)
    sphere("TampaRadiadorTrator", (0.92, 0, 1.10),
           (0.045, 0.045, 0.025), CROMO, segments=12, rings=8)
    # tanque de combustível lateral + barra de tiro com pino
    cyl("TanqueCombustivelTrator", (-0.18, 0.40, 0.60), 0.13, 0.52,
        acento_m, (0, math.radians(90), 0), vertices=18)
    raw_box("BarraTiroTrator", (-1.18, 0, 0.34), (0.20, 0.055, 0.035),
        ESCURA)
    tube("PinoEngateTrator", (-1.30, 0, 0.32), (-1.30, 0, 0.46),
         0.020, CROMO)
    padrao_flancos(-0.9, 1.0, 0.46, 0.55, 1.05)


def build_empilhadeira():
    corpo_m = pmat("EmpilhadeiraCor", "corpo", "paint", PRINCIPAL,
                   0.4, 0.05)
    acento_m = pmat("EmpilhadeiraAcentoCor", "acento", "paint", EXTRA,
                    0.45, 0.1)
    # corpo + contrapeso arredondado + tampa do motor
    soft_box("CorpoEmpilhadeira", (-0.28, 0, 0.52), (0.62, 0.40, 0.30),
             corpo_m, power=0.66)
    soft_box("ContrapesoEmpilhadeira", (-0.88, 0, 0.55),
             (0.20, 0.38, 0.32), corpo_m, power=0.6)
    box("TampaMotorEmpilhadeira", (-0.55, 0, 0.86), (0.38, 0.34, 0.05),
        shade_mat("EmpilhadeiraSombraCor", "corpo", 0.8, "paint",
                  col("principal", (0.9, 0.6, 0.05)), 0.45), 0.015)
    for sy in (0.405, -0.405):
        box("FaixaEmpilhadeira", (-0.35, sy, 0.55), (0.55, 0.010, 0.06),
            acento_m, 0.006)
        soft_box("FarolEmpilhadeira", (0.34, sy * 0.82, 0.72),
                 (0.03, 0.07, 0.055), BRANCO)
    # gaiola de protecao (4 montantes + teto gradeado)
    for sx in (-0.72, 0.22):
        for sy in (0.36, -0.36):
            tube("MontanteGaiolaEmpilhadeira", (sx, sy, 0.80),
                 (sx + (0.06 if sx < 0 else -0.04), sy, 1.72), 0.032,
                 ESCURA)
    for i in range(5):
        box("BarraTetoEmpilhadeira", (-0.68 + i * 0.22, 0, 1.74),
            (0.045, 0.40, 0.028), ESCURA, 0.008)
    for sy in (0.38, -0.38):
        box("LongarinaTetoEmpilhadeira", (-0.24, sy, 1.74),
            (0.52, 0.04, 0.028), ESCURA, 0.008)
    cyl("GiroflexEmpilhadeira", (-0.62, 0, 1.84), 0.04, 0.08, AMBAR,
        vertices=14)
    # banco, volante, alavancas
    box("BancoEmpilhadeira", (-0.42, 0, 0.94), (0.22, 0.24, 0.07),
        ESCURA, 0.02)
    box("EncostoEmpilhadeira", (-0.62, 0, 1.16), (0.06, 0.24, 0.24),
        ESCURA, 0.02)
    tube("ColunaVolanteEmpilhadeira", (0.02, 0, 0.92), (-0.10, 0, 1.16),
         0.025, ESCURA)
    torus("VolanteEmpilhadeira", (-0.12, 0, 1.20), 0.12, 0.017, ESCURA,
          (0, math.radians(60), 0))
    for i in range(3):
        tube("AlavancaEmpilhadeira", (0.16, -0.22 + i * 0.09, 0.92),
             (0.10, -0.22 + i * 0.09, 1.14), 0.012, CROMO)
        sphere("BotaoAlavancaEmpilhadeira",
               (0.10, -0.22 + i * 0.09, 1.16), (0.028,) * 3, ESCURA,
               segments=12, rings=8)
    # mastro duplo + correntes + carro + garfos (grupo que sobe)
    for sy in (0.34, -0.34):
        box("MastroEmpilhadeira", (0.52, sy, 1.05), (0.055, 0.05, 1.02),
            ESCURA, 0.012)
        box("MastroInternoEmpilhadeira", (0.60, sy * 0.82, 1.12),
            (0.04, 0.04, 0.95), acento_m, 0.01)
        tube("CorrenteEmpilhadeira", (0.57, sy * 0.55, 0.45),
             (0.57, sy * 0.55, 1.95), 0.012, CROMO)
    for z in (0.25, 1.05, 1.98):
        box("TravessaMastroEmpilhadeira", (0.54, 0, z),
            (0.05, 0.38, 0.06), ESCURA, 0.01)
    cyl("PistaoMastroEmpilhadeira", (0.50, 0, 1.0), 0.045, 1.15, CROMO,
        vertices=16)
    raw_box("CarroGarfoEmpilhadeira", (0.66, 0, 0.42), (0.035, 0.40, 0.30),
        acento_m)
    for sy in (0.22, -0.22):
        box("GarfoEmpilhadeira", (1.02, sy, 0.10), (0.38, 0.065, 0.028),
            CROMO, 0.008)
        box("EncostoGarfoEmpilhadeira", (0.67, sy, 0.30),
            (0.03, 0.065, 0.22), CROMO, 0.008)
    for sx, r in ((0.30, 0.30), (-0.72, 0.26)):
        for sy in (0.40, -0.40):
            _wheel_v(sx, sy, r, r, width=0.14)
    # rodada 141: detalhe fino da empilhadeira
    # encosto de carga gradeado (sobe junto com o garfo: mesmo nome
    # do carro do garfo entra no grupo animado)
    for _y in (-0.36, -0.18, 0.0, 0.18, 0.36):
        raw_box("CarroGarfoEmpilhadeira", (0.70, _y, 0.82),
            (0.025, 0.028, 0.42), acento_m)
    for _z in (0.48, 0.82, 1.16):
        raw_box("CarroGarfoEmpilhadeira", (0.70, 0, _z),
            (0.025, 0.40, 0.035), acento_m)
    # cilindros de inclinação do mastro + mangueiras hidráulicas
    for sy in (0.30, -0.30):
        tube("CilindroInclinacaoEmpilhadeira", (0.18, sy, 0.62),
             (0.50, sy, 1.02), 0.038, acento_m)
        tube("HasteInclinacaoEmpilhadeira", (0.50, sy, 1.02),
             (0.55, sy, 1.22), 0.020, CROMO)
        poly_tube("MangueiraEmpilhadeira",
                  [(0.30, sy * 0.8, 0.70), (0.48, sy * 0.95, 0.95),
                   (0.54, sy * 0.9, 1.45), (0.56, sy * 0.6, 1.90)],
                  0.014, ESCURA)
        raw_box("LanternaTraseiraEmpilhadeira", (-1.06, sy, 0.72),
                 (0.03, 0.07, 0.06), VERMELHO)
        raw_box("DegrauLateralEmpilhadeira", (-0.18, sy * 1.22, 0.30),
            (0.22, 0.10, 0.025), ESCURA)
    # cinto de segurança + pedais + buzina no volante
    raw_box("CintoEmpilhadeira", (-0.44, 0, 1.02), (0.20, 0.26, 0.022),
        VERMELHO, rot=(0, math.radians(18), 0))
    for _y in (-0.10, 0.02, 0.14):
        raw_box("PedalEmpilhadeira", (0.14, _y, 0.86), (0.07, 0.045, 0.02),
            ESCURA, rot=(0, math.radians(-32), 0))
    cyl("BuzinaEmpilhadeira", (-0.12, 0, 1.21), 0.045, 0.025, ESCURA,
        (0, math.radians(60), 0), vertices=14)
    padrao_flancos(-0.85, 0.3, 0.415, 0.35, 0.80)



# ---- rodada 132: escavadeira + guindaste ----
def _esteira_obra(cx, sy, comp, r, corpo_m):
    """Esteira de obra: banda, rodas de apoio, sapatas."""
    soft_box("EsteiraObra", (cx, sy, r), (comp / 2, 0.13, r), ESCURA,
             power=0.55)
    for i in range(5):
        x = cx - comp / 2 + 0.14 + i * (comp - 0.28) / 4
        cyl("RodaApoioObra", (x, sy * 1.14, r), r * 0.52, 0.05, corpo_m,
            (math.radians(90), 0, 0), vertices=18)
    for i in range(9):
        x = cx - comp / 2 + 0.08 + i * (comp - 0.16) / 8
        box("SapataEsteiraObra", (x, sy, 0.035), (0.055, 0.15, 0.035),
            ESCURA)


def build_escavadeira():
    corpo_m = pmat("EscavadeiraCor", "corpo", "paint", PRINCIPAL,
                   0.4, 0.05)
    acento_m = pmat("EscavadeiraAcentoCor", "acento", "paint", EXTRA,
                    0.45, 0.1)
    vidro_m = pmat("EscavadeiraVidroCor", "vidro", "glass", VIDRO, 0.08)
    for sy in (0.42, -0.42):
        _esteira_obra(-0.25, sy, 1.55, 0.24, acento_m)
    box("ChassiEscavadeira", (-0.25, 0, 0.52), (0.72, 0.44, 0.09),
        ESCURA, 0.02)
    cyl("GiroEscavadeira", (-0.25, 0, 0.63), 0.42, 0.12, acento_m,
        vertices=24)
    # corpo giratorio + contrapeso + cabine + motor com grades
    soft_box("CorpoEscavadeira", (-0.42, 0, 0.98), (0.62, 0.44, 0.34),
             corpo_m, power=0.66)
    soft_box("ContrapesoEscavadeira", (-0.98, 0, 0.98),
             (0.16, 0.42, 0.34), corpo_m, power=0.6)
    soft_box("CabineEscavadeira", (-0.18, 0.24, 1.28),
             (0.30, 0.24, 0.38), vidro_m, power=0.6)
    box("TetoCabineEscavadeira", (-0.18, 0.24, 1.70),
        (0.34, 0.28, 0.045), corpo_m, 0.015)
    for i in range(4):
        box("GradeMotorEscavadeira", (-0.72, -0.455, 0.84 + i * 0.11),
            (0.30, 0.010, 0.035), ESCURA, 0.005)
    cyl("EscapeEscavadeira", (-0.78, -0.25, 1.42), 0.035, 0.30, ESCURA,
        vertices=14)
    cyl("GiroflexEscavadeira", (-0.38, 0.24, 1.80), 0.04, 0.08, AMBAR,
        vertices=14)
    for sy in (0.30, -0.30):
        soft_box("FarolEscavadeira", (0.22, sy, 1.18),
                 (0.03, 0.07, 0.055), BRANCO)
    # lanca + braco + cacamba (grupo que balanca no pivo da base)
    tube("LancaEscavadeira", (0.12, 0, 1.05), (0.92, 0, 2.05), 0.13,
         corpo_m)
    box("ReforcoLancaEscavadeira", (0.52, 0, 1.55), (0.34, 0.10, 0.13),
        corpo_m, 0.03, rot=(0, math.radians(-51), 0))
    tube("BracoEscavadeira", (0.92, 0, 2.05), (1.42, 0, 1.05), 0.095,
         corpo_m)
    tube("PistaoLancaEscavadeira", (0.02, 0.16, 0.95), (0.62, 0.16, 1.72),
         0.045, CROMO)
    tube("PistaoBracoEscavadeira", (0.72, -0.13, 1.95),
         (1.22, -0.13, 1.42), 0.038, CROMO)
    # cacamba: fundo curvo + laterais + dentes
    arc_panel("CacambaEscavadeira", (1.42, 0, 0.72), 0.34, 0.52, 0.045,
              -95, 55, acento_m)
    for sy in (0.26, -0.26):
        profile("LateralCacambaEscavadeira",
                [(1.30, 1.02), (1.62, 0.88), (1.70, 0.48), (1.38, 0.40),
                 (1.22, 0.72)], 0.022, acento_m, bevel=0.01, taper=1.0)
        # desloca a lateral pro flanco (profile nasce no centro)
        _lat = bpy.context.scene.objects[-1]
        for _v in _lat.data.vertices:
            _v.co.y += sy
    for i in range(5):
        cone("DenteCacambaEscavadeira", (1.66, -0.20 + i * 0.10, 0.42),
             0.032, 0.16, ESCURA, rot=(0, math.radians(115), 0),
             vertices=10)
    # rodada 142: detalhe fino da escavadeira
    # grade de protecao (FOPS) na frente da cabine + limpador + espelho
    for _y in (0.06, 0.24, 0.42):
        tube("GradeCabineEscavadeira", (0.14, _y, 0.98),
             (0.14, _y, 1.62), 0.014, ESCURA)
    for _z in (1.06, 1.34, 1.60):
        tube("GradeCabineEscavadeira", (0.14, 0.04, _z),
             (0.14, 0.44, _z), 0.014, ESCURA)
    tube("LimpadorEscavadeira", (0.13, 0.10, 1.00), (0.15, 0.34, 1.50),
         0.010, ESCURA)
    tube("HasteEspelhoEscavadeira", (0.05, 0.48, 1.45),
         (0.16, 0.58, 1.42), 0.012, ESCURA)
    raw_box("EspelhoEscavadeira", (0.17, 0.59, 1.36),
            (0.025, 0.02, 0.09), ESCURA)
    # corrimao + degraus de acesso sobre a esteira
    tube("CorrimaoEscavadeira", (-0.55, 0.50, 0.72),
         (-0.55, 0.50, 1.25), 0.015, acento_m)
    tube("CorrimaoEscavadeira", (-0.55, 0.50, 1.25),
         (-0.10, 0.50, 1.25), 0.015, acento_m)
    for _z in (0.30, 0.52):
        raw_box("DegrauEscavadeira", (-0.45, 0.52, _z),
                (0.20, 0.09, 0.022), ESCURA)
    # mangueiras ao longo da lanca/braco (animam junto: nome do grupo)
    for sy in (0.10, -0.10):
        poly_tube("LancaEscavadeira",
                  [(0.05, sy, 1.12), (0.55, sy, 1.72), (0.94, sy, 2.12),
                   (1.30, sy, 1.35), (1.44, sy, 1.02)], 0.018, ESCURA)
    # pinos de articulacao + farol na lanca + engate rapido
    for _x, _z in ((0.12, 1.05), (0.92, 2.05), (1.42, 1.05)):
        tube("BracoEscavadeira", (_x, -0.17, _z), (_x, 0.17, _z),
             0.045, acento_m)
    raw_box("LancaEscavadeira", (0.62, 0.16, 1.78),
            (0.035, 0.06, 0.05), BRANCO)
    raw_box("CacambaEscavadeira", (1.40, 0, 1.08),
            (0.09, 0.16, 0.06), ESCURA)
    # lanterna no contrapeso + tanque hidraulico lateral
    for sy in (0.28, -0.28):
        raw_box("LanternaEscavadeira", (-1.15, sy, 1.12),
                (0.025, 0.07, 0.06), VERMELHO)
    tube("TanqueHidraulicoEscavadeira", (-0.75, -0.40, 0.78),
         (-0.15, -0.40, 0.78), 0.11, acento_m)
    padrao_flancos(-0.95, 0.1, 0.455, 0.75, 1.25)


def build_guindaste():
    corpo_m = pmat("GuindasteCor", "corpo", "paint", PRINCIPAL, 0.4, 0.05)
    acento_m = pmat("GuindasteAcentoCor", "acento", "paint", EXTRA,
                    0.45, 0.1)
    vidro_m = pmat("GuindasteVidroCor", "vidro", "glass", VIDRO, 0.08)
    for sy in (0.40, -0.40):
        _esteira_obra(-0.55, sy, 1.35, 0.22, acento_m)
    box("PlataformaGuindaste", (-0.55, 0, 0.50), (0.66, 0.44, 0.09),
        ESCURA, 0.02)
    soft_box("CorpoGuindaste", (-0.82, -0.08, 0.86), (0.40, 0.38, 0.30),
             corpo_m, power=0.66)
    soft_box("CabineGuindaste", (-0.16, 0.26, 1.04), (0.28, 0.26, 0.36),
             vidro_m, power=0.6)
    box("TetoCabineGuindaste", (-0.22, 0.22, 1.40), (0.30, 0.28, 0.04),
        corpo_m, 0.015)
    for i in range(3):
        box("ContrapesoGuindaste", (-1.22 - i * 0.09, 0, 0.86),
            (0.04, 0.40, 0.34), acento_m, 0.012)
    # torre trelicada
    for sx in (-0.52, -0.28):
        for sy in (0.16, -0.16):
            tube("MontanteTorreGuindaste", (sx, sy, 1.05),
                 (sx, sy, 2.85), 0.028, corpo_m)
    for i in range(6):
        z = 1.20 + i * 0.30
        for sy in (0.16, -0.16):
            tube("DiagonalTorreGuindaste", (-0.52, sy, z),
                 (-0.28, sy, z + 0.30), 0.016, corpo_m)
            tube("DiagonalTorreGuindaste", (-0.28, sy, z),
                 (-0.52, sy, z + 0.30), 0.016, corpo_m)
        box("AnelTorreGuindaste", (-0.40, 0, z), (0.15, 0.19, 0.025),
            corpo_m, 0.008)
    # lanca trelicada diagonal + tirantes
    _p0, _p1 = (-0.40, 0, 2.80), (1.55, 0, 2.05)
    for sy in (0.13, -0.13):
        tube("LancaGuindaste", (_p0[0], sy, _p0[2]), (_p1[0], sy, _p1[2]),
             0.030, corpo_m)
        tube("LancaBaixaGuindaste", (_p0[0], sy, _p0[2] - 0.34),
             (_p1[0], sy, _p1[2]), 0.024, corpo_m)
    for i in range(7):
        t = i / 6
        x = _p0[0] + (_p1[0] - _p0[0]) * t
        z = _p0[2] + (_p1[2] - _p0[2]) * t
        tube("DiagonalLancaGuindaste", (x, -0.13, z - 0.34 * (1 - t)),
             (x, 0.13, z), 0.014, corpo_m)
    tube("TiranteGuindaste", (-0.40, 0, 2.92), (1.45, 0, 2.12), 0.012,
         ESCURA)
    tube("TiranteTrasGuindaste", (-0.40, 0, 2.92), (-1.25, 0, 1.05),
         0.012, ESCURA)
    cyl("GiroflexGuindaste", (-0.40, 0, 2.98), 0.04, 0.08, AMBAR,
        vertices=14)
    # cabo + gancho + caixote (grupo que sobe/desce)
    tube("CaboGuindaste", (1.42, 0, 2.08), (1.42, 0, 1.28), 0.011, ESCURA)
    box("GanchoGuindaste", (1.42, 0, 1.22), (0.05, 0.05, 0.09), acento_m,
        0.012)
    _madeira = mat("CaixoteGuindasteCor", (0.35, 0.20, 0.08), 0.8, 0.0,
                   "wood", 2.0)
    box("CaixoteGuindaste", (1.42, 0, 0.86), (0.30, 0.30, 0.28), _madeira,
        0.015)
    for sy in (0.345, -0.345):
        box("TravessaCaixoteGuindaste", (1.42, sy, 0.82),
            (0.36, 0.012, 0.07), _madeira, 0.005,
            rot=(0, math.radians(42), 0))
        box("TravessaCaixoteGuindaste", (1.42, sy, 0.82),
            (0.36, 0.012, 0.07), _madeira, 0.005,
            rot=(0, math.radians(-42), 0))
    # rodada 142: detalhe fino do guindaste
    # escada da torre + plataforma com corrimao
    for _i in range(7):
        raw_box("DegrauTorreGuindaste", (-0.40, 0.22, 1.18 + _i * 0.26),
                (0.11, 0.02, 0.018), ESCURA)
    for sx in (-0.50, -0.30):
        tube("LongarinaEscadaGuindaste", (sx, 0.22, 1.05),
             (sx, 0.22, 2.85), 0.014, ESCURA)
    raw_box("PlataformaGuindaste", (-0.40, 0.30, 1.08),
            (0.22, 0.16, 0.025), ESCURA)
    tube("CorrimaoGuindaste", (-0.62, 0.46, 1.10), (-0.62, 0.46, 1.55),
         0.013, acento_m)
    tube("CorrimaoGuindaste", (-0.62, 0.46, 1.55), (-0.18, 0.46, 1.55),
         0.013, acento_m)
    tube("CorrimaoGuindaste", (-0.18, 0.46, 1.55), (-0.18, 0.46, 1.10),
         0.013, acento_m)
    # farois + limpador + espelho da cabine
    for sy in (0.12, 0.40):
        raw_box("FarolGuindaste", (0.13, sy, 1.18), (0.03, 0.06, 0.05),
                BRANCO)
    tube("LimpadorGuindaste", (0.13, 0.16, 0.82), (0.14, 0.36, 1.28),
         0.010, ESCURA)
    tube("HasteEspelhoGuindaste", (0.02, 0.52, 1.30),
         (0.12, 0.62, 1.28), 0.011, ESCURA)
    raw_box("EspelhoGuindaste", (0.13, 0.63, 1.22),
            (0.025, 0.02, 0.085), ESCURA)
    # tambor do guincho com cabo enrolado + polia na ponta da lanca
    tube("TamborGuinchoGuindaste", (-0.95, -0.20, 1.22),
         (-0.95, 0.20, 1.22), 0.13, ESCURA)
    for _i in range(5):
        torus("CaboTamborGuindaste", (-0.95, -0.14 + _i * 0.07, 1.22),
              0.135, 0.016, CROMO, (math.radians(90), 0, 0),
              major_seg=20, minor_seg=6)
    tube("PoliaGuindaste", (1.42, -0.06, 2.10), (1.42, 0.06, 2.10),
         0.075, acento_m)
    # eslingas do caixote (sobem junto com a carga: nome do grupo)
    for sx in (1.22, 1.62):
        for sy in (0.22, -0.22):
            tube("CaixoteGuindaste", (1.42, 0, 1.20), (sx, sy, 1.12),
                 0.012, ESCURA)
    # anemometro no topo + luz de obstrucao na ponta da lanca
    tube("MastroAnemometroGuindaste", (-0.40, 0, 3.02),
         (-0.40, 0, 3.22), 0.010, CROMO)
    for _i in range(3):
        _a = _i * math.radians(120)
        sphere("CopaAnemometroGuindaste",
               (-0.40 + math.cos(_a) * 0.07, math.sin(_a) * 0.07, 3.24),
               (0.035,) * 3, BRANCO, segments=10, rings=6)
    sphere("LuzObstrucaoGuindaste", (1.55, 0, 2.12), (0.035,) * 3,
           VERMELHO, segments=10, rings=6)
    padrao_flancos(-1.1, -0.1, 0.435, 0.65, 1.05)



# ---- rodada 133: tanque de guerra + canhao ----
def build_tanque_guerra():
    corpo_m = pmat("TanqueCor", "corpo", "paint", PRINCIPAL, 0.55, 0.15)
    acento_m = pmat("TanqueAcentoCor", "acento", "paint", EXTRA,
                    0.6, 0.1)
    # esteiras longas com rodas de apoio visiveis + saias laterais
    for sy in (0.46, -0.46):
        soft_box("EsteiraTanque", (-0.10, sy, 0.30), (1.08, 0.15, 0.30),
                 ESCURA, power=0.55)
        for i in range(6):
            x = -0.92 + i * 0.33
            cyl("RodaApoioTanque", (x, sy * 1.16, 0.30), 0.17, 0.06,
                acento_m, (math.radians(90), 0, 0), vertices=20)
            cyl("CuboTanque", (x, sy * 1.20, 0.30), 0.06, 0.07, ESCURA,
                (math.radians(90), 0, 0), vertices=12)
        for i in range(13):
            x = -1.08 + i * 0.165
            box("SapataTanque", (x, sy, 0.04), (0.06, 0.17, 0.04),
                ESCURA, 0.008)
        box("SaiaTanque", (-0.10, sy * 1.10, 0.62), (1.02, 0.025, 0.13),
            corpo_m, 0.01)
    # casco com glacis inclinado
    profile("CascoTanque", [(-1.12, 0.42), (-1.08, 0.78), (-0.55, 0.88),
                            (0.55, 0.88), (1.02, 0.62), (1.10, 0.42),
                            (0.60, 0.34), (-0.60, 0.34)], 0.42, corpo_m,
            bevel=0.035, taper=0.92)
    for sy in (0.30, -0.30):
        soft_box("FarolTanque", (1.02, sy, 0.72), (0.04, 0.07, 0.055),
                 BRANCO)
        tube("CaboReboqueTanque", (-0.95, sy * 1.35, 0.72),
             (0.75, sy * 1.35, 0.72), 0.016, ESCURA)
    box("EscotilhaMotoristaTanque", (0.72, 0.18, 0.91),
        (0.20, 0.20, 0.03), acento_m, 0.01)
    for i in range(4):
        box("GradeMotorTanque", (-0.88 + i * 0.16, 0, 0.90),
            (0.06, 0.34, 0.025), ESCURA, 0.006)
    # torre (grupo que gira) + canhao + cupula + antena
    profile("TorreTanque", [(-0.62, 0.90), (-0.48, 1.28), (0.18, 1.34),
                            (0.48, 1.16), (0.52, 0.92), (0.10, 0.86),
                            (-0.35, 0.86)], 0.36, corpo_m, bevel=0.04,
            taper=0.85)
    box("ManteleteTanque", (0.52, 0, 1.12), (0.10, 0.20, 0.16),
        acento_m, 0.02)
    cyl("CanhaoTanque", (1.18, 0, 1.14), 0.055, 1.35, acento_m,
        (0, math.radians(90), 0), vertices=18, r2=0.045)
    cyl("FreioBocaTanque", (1.72, 0, 1.14), 0.075, 0.20, acento_m,
        (0, math.radians(90), 0), vertices=18)
    cyl("CupulaTanque", (-0.18, 0.14, 1.40), 0.17, 0.12, acento_m,
        vertices=20)
    cyl("EscotilhaTorreTanque", (-0.18, 0.14, 1.48), 0.15, 0.035,
        corpo_m, vertices=20)
    cyl("EscotilhaTorreTanque", (0.08, -0.20, 1.38), 0.14, 0.035,
        corpo_m, vertices=20)
    tube("AntenaTanque", (-0.52, -0.28, 1.30), (-0.62, -0.34, 2.15),
         0.008, ESCURA)
    tube("MetralhadoraTanque", (-0.18, 0.14, 1.52), (0.22, 0.14, 1.56),
         0.022, ESCURA)
    for sy in (0.38, -0.38):
        box("CaixaTorreTanque", (-0.45, sy, 1.10), (0.28, 0.06, 0.18),
            acento_m, 0.012)
    # rodada 143: detalhe fino do tanque de guerra
    # blindagem reativa (blocos ERA) nos flancos da torre e do glacis
    for sy in (0.40, -0.40):
        for _i in range(4):
            raw_box("CaixaTorreTanque",
                    (-0.42 + _i * 0.24, sy, 1.10),
                    (0.105, 0.025, 0.13), acento_m,
                    rot=(0, math.radians(6), 0))
        for _i in range(3):
            raw_box("BlindagemCascoTanque",
                    (0.72 + _i * 0.16, sy * 0.82, 0.74 - _i * 0.05),
                    (0.07, 0.02, 0.10), acento_m,
                    rot=(0, math.radians(-28), 0))
        # lancadores de fumigenos na torre (giram com ela)
        for _i in range(3):
            tube("CaixaTorreTanque",
                 (0.34, sy * 0.92, 1.02 + _i * 0.09),
                 (0.52, sy * 1.02, 1.10 + _i * 0.09), 0.032, ESCURA)
        # grade de protecao dos farois + gancho de reboque
        for _i in range(3):
            tube("GradeFarolTanque", (1.08, sy - 0.06 + _i * 0.06, 0.62),
                 (1.08, sy - 0.06 + _i * 0.06, 0.84), 0.008, ESCURA)
        torus("GanchoReboqueTanque", (1.10, sy * 0.8, 0.46), 0.045,
              0.014, ESCURA, (0, math.radians(90), 0),
              major_seg=14, minor_seg=6)
    # periscopios da cupula + cesta traseira da torre (giram junto)
    for _a in (-40, 0, 40):
        _r = math.radians(_a)
        raw_box("EscotilhaTorreTanque",
                (-0.18 + math.cos(_r) * 0.15, 0.14 + math.sin(_r) * 0.15,
                 1.50), (0.035, 0.045, 0.035), VIDRO)
    for _y in (-0.30, -0.15, 0.0, 0.15, 0.30):
        tube("CaixaTorreTanque", (-0.78, _y, 0.98), (-0.78, _y, 1.24),
             0.011, ESCURA)
    for _z in (1.00, 1.22):
        tube("CaixaTorreTanque", (-0.78, -0.32, _z), (-0.78, 0.32, _z),
             0.011, ESCURA)
    tube("CaixaTorreTanque", (-0.62, -0.32, 0.98), (-0.78, -0.32, 1.22),
         0.011, ESCURA)
    tube("CaixaTorreTanque", (-0.62, 0.32, 0.98), (-0.78, 0.32, 1.22),
         0.011, ESCURA)
    # bidoes de combustivel traseiros + base de mola da antena
    for sy in (0.22, -0.22):
        tube("BidonTanque", (-1.16, sy, 0.72), (-1.16, sy, 1.02),
             0.10, acento_m)
        torus("CintaBidonTanque", (-1.16, sy, 0.87), 0.105, 0.014,
              ESCURA, major_seg=18, minor_seg=6)
    tube("BaseAntenaTanque", (-0.52, -0.28, 1.26), (-0.54, -0.29, 1.40),
         0.028, ESCURA)
    padrao_flancos(-1.0, 0.9, 0.53, 0.55, 0.88)


def build_canhao():
    corpo_m = pmat("CanhaoCor", "corpo", "paint", PRINCIPAL, 0.5, 0.2)
    acento_m = pmat("CanhaoAcentoCor", "acento", "paint", EXTRA,
                    0.6, 0.05)
    madeira_m = mat("CanhaoMadeiraCor", (0.32, 0.19, 0.07), 0.8, 0.0,
                    "wood", 2.0)
    # escudo frontal inclinado com janela de mira
    box("EscudoCanhao", (0.18, 0, 0.74), (0.045, 0.44, 0.44), corpo_m,
        0.015, rot=(0, math.radians(-10), 0))
    box("JanelaMiraCanhao", (0.23, 0.20, 1.02), (0.02, 0.10, 0.10),
        ESCURA, rot=(0, math.radians(-10), 0))
    # tubo diagonal + culatra + freio de boca (grupo que eleva)
    tube("TuboCanhao", (-0.05, 0, 0.82), (0.95, 0, 1.62), 0.085,
         corpo_m)
    tube("FreioBocaCanhao", (0.88, 0, 1.57), (1.08, 0, 1.72), 0.11,
         corpo_m)
    box("CulatraCanhao", (-0.16, 0, 0.74), (0.16, 0.14, 0.16), acento_m,
        0.02, rot=(0, math.radians(-38), 0))
    tube("RecuperadorCanhao", (0.02, 0, 0.66), (0.72, 0, 1.28), 0.05,
         acento_m)
    # rodas raiadas grandes
    for sy in (0.52, -0.52):
        torus("AroRodaCanhao", (-0.02, sy, 0.52), 0.47, 0.045, madeira_m,
              (math.radians(90), 0, 0), major_seg=30, minor_seg=10)
        cyl("CuboRodaCanhao", (-0.02, sy, 0.52), 0.10, 0.10, acento_m,
            (math.radians(90), 0, 0), vertices=16)
        for i in range(10):
            a = i * math.radians(36)
            tube("RaioRodaCanhao", (-0.02, sy, 0.52),
                 (-0.02 + math.cos(a) * 0.45, sy,
                  0.52 + math.sin(a) * 0.45), 0.024, madeira_m)
    cyl("EixoCanhao", (-0.02, 0, 0.52), 0.045, 1.10, ESCURA,
        (math.radians(90), 0, 0), vertices=14)
    # pernas de apoio (trails) + pa de ancoragem
    for sy in (0.30, -0.30):
        tube("PernaCanhao", (-0.05, sy * 0.6, 0.62), (-0.95, sy, 0.10),
             0.055, corpo_m)
        box("PaAncoragemCanhao", (-1.02, sy, 0.08), (0.16, 0.14, 0.05),
            acento_m, 0.01, rot=(0, math.radians(24), 0))
    torus("VolanteElevacaoCanhao", (-0.30, -0.42, 0.78), 0.13, 0.02,
          ESCURA, (math.radians(90), 0, 0))
    # caixa de municao + projeteis ao lado
    box("CaixaMunicaoCanhao", (-0.55, 0.62, 0.20), (0.30, 0.22, 0.20),
        madeira_m, 0.015)
    for i in range(3):
        cyl("ProjetilCanhao", (-0.68 + i * 0.14, 0.62, 0.52), 0.045,
            0.26, CROMO, vertices=14, r2=0.012)
    # rodada 143: detalhe fino do canhao
    # mira telescopica + alavanca da culatra (elevam junto com o tubo)
    tube("TuboCanhao", (-0.02, 0.20, 1.02), (0.42, 0.20, 1.40),
         0.030, ESCURA)
    tube("TuboCanhao", (0.10, 0.20, 0.98), (0.16, 0.20, 1.14),
         0.016, acento_m)
    sphere("TuboCanhao", (0.44, 0.20, 1.42), (0.035, 0.035, 0.035),
           VIDRO, segments=10, rings=6)
    tube("CulatraCanhao", (-0.24, 0.16, 0.72), (-0.34, 0.30, 0.56),
         0.020, ESCURA)
    sphere("CulatraCanhao", (-0.35, 0.31, 0.54), (0.035,) * 3, ESCURA,
           segments=10, rings=6)
    # furos do freio de boca + reforcos/rebites do escudo
    for _i in range(3):
        _t = _i / 2
        raw_box("FreioBocaCanhao",
                (0.93 + _t * 0.14, 0.10, 1.60 + _t * 0.11),
                (0.030, 0.015, 0.045), ESCURA,
                rot=(0, math.radians(-38), 0))
        raw_box("FreioBocaCanhao",
                (0.93 + _t * 0.14, -0.10, 1.60 + _t * 0.11),
                (0.030, 0.015, 0.045), ESCURA,
                rot=(0, math.radians(-38), 0))
    for sy in (0.34, -0.34):
        raw_box("ReforcoEscudoCanhao", (0.10, sy, 0.74),
                (0.03, 0.035, 0.42), acento_m,
                rot=(0, math.radians(-10), 0))
    for _y, _z in ((-0.38, 1.08), (0.38, 1.08), (-0.38, 0.42),
                   (0.38, 0.42), (0.0, 1.12)):
        sphere("RebiteEscudoCanhao", (0.245, _y, _z),
               (0.020, 0.028, 0.028), CROMO, segments=10, rings=6)
    # pneu de borracha sobre o aro de madeira + raios do volante
    for sy in (0.52, -0.52):
        torus("PneuCanhao", (-0.02, sy, 0.52), 0.50, 0.035, ESCURA,
              (math.radians(90), 0, 0), major_seg=30, minor_seg=8)
    for _i in range(4):
        _a = _i * math.radians(45)
        tube("RaioVolanteCanhao", (-0.30, -0.42, 0.78),
             (-0.30 + math.cos(_a) * 0.12, -0.42,
              0.78 + math.sin(_a) * 0.12), 0.011, ESCURA)
    # alcas de transporte nas pernas + dentes da pa de ancoragem
    for sy in (0.30, -0.30):
        torus("AlcaPernaCanhao", (-0.78, sy, 0.26), 0.055, 0.013,
              ESCURA, (math.radians(90), 0, 0), major_seg=14,
              minor_seg=6)
        for _i in range(3):
            cone("DentePaCanhao", (-1.14, sy - 0.08 + _i * 0.08, 0.05),
                 0.022, 0.11, acento_m, rot=(0, math.radians(105), 0),
                 vertices=8)
    # tampa/alcas da caixa de municao + faixas dos projeteis
    raw_box("TampaCaixaMunicaoCanhao", (-0.55, 0.62, 0.42),
            (0.32, 0.24, 0.025), madeira_m)
    for sx in (-0.82, -0.28):
        torus("AlcaCaixaMunicaoCanhao", (sx, 0.62, 0.28), 0.05, 0.012,
              ESCURA, (0, math.radians(90), 0), major_seg=14,
              minor_seg=6)
    for i in range(3):
        torus("FaixaProjetilCanhao", (-0.68 + i * 0.14, 0.62, 0.46),
              0.047, 0.012, VERMELHO, major_seg=16, minor_seg=6)
    padrao_flancos(-0.4, 0.3, 0.55, 0.45, 1.1)



# ---- rodada 134: dragao + unicornio ----
def build_dragao():
    corpo_m = pmat("DragaoCor", "corpo", "scales", PRINCIPAL, 0.55)
    acento_m = pmat("DragaoAcentoCor", "acento", "scales", EXTRA, 0.5)
    barriga_m = pmat("DragaoBarrigaCor", "barriga", "scales",
                     mat("DragaoBarrigaPadrao", (0.85, 0.75, 0.50), 0.6,
                         0.0, "scales", 2.0), 0.6)
    # corpo + peito + barriga segmentada
    sphere("CorpoDragao", (-0.15, 0, 0.92), (0.72, 0.40, 0.44), corpo_m)
    sphere("PeitoDragao", (0.42, 0, 0.98), (0.38, 0.36, 0.42), corpo_m)
    sphere("BarrigaDragao", (0.02, 0, 0.72), (0.62, 0.33, 0.34),
           barriga_m)
    for i in range(5):
        torus("AnelBarrigaDragao", (-0.38 + i * 0.22, 0, 0.78),
              0.34 - abs(i - 2) * 0.02, 0.018, acento_m,
              (0, math.radians(90), 0), major_seg=26, minor_seg=8)
    # pescoco + cabeca com focinho, chifres, dentes, olhos
    tube("PescocoDragao", (0.55, 0, 1.10), (0.98, 0, 1.62), 0.24,
         corpo_m, r2=0.18)
    profile("CabecaDragao", [(0.88, 1.52), (1.02, 1.88), (1.30, 1.90),
                             (1.62, 1.70), (1.66, 1.52), (1.40, 1.42),
                             (1.05, 1.44)], 0.17, corpo_m, bevel=0.04,
            taper=0.85)
    box("MandibulaDragao", (1.38, 0, 1.40), (0.26, 0.13, 0.05), corpo_m,
        0.015, rot=(0, math.radians(6), 0))
    for i in range(4):
        cone("DenteDragao", (1.24 + i * 0.11, 0.10, 1.46), 0.022, 0.09,
             BRANCO, rot=(math.radians(180), 0, 0), vertices=8)
        cone("DenteDragao", (1.24 + i * 0.11, -0.10, 1.46), 0.022, 0.09,
             BRANCO, rot=(math.radians(180), 0, 0), vertices=8)
    for sy in (0.13, -0.13):
        cone("ChifreDragao", (0.98, sy, 2.02), 0.055, 0.34, acento_m,
             (math.radians(18 if sy > 0 else -18),
              math.radians(-32), 0), vertices=12)
        sphere("OlhoDragao", (1.24, sy * 1.35, 1.74),
               (0.045, 0.03, 0.045), ESCURA, segments=14, rings=10)
        sphere("NarinaDragao", (1.62, sy * 0.55, 1.60),
               (0.03, 0.025, 0.03), ESCURA, segments=10, rings=8)
        cone("OrelhaDragao", (1.02, sy * 1.5, 1.82), 0.05, 0.20,
             acento_m, (math.radians(55 if sy > 0 else -55), 0, 0),
             vertices=10)
    # espinhos nas costas + cauda com ponta de lanca
    for i in range(6):
        x = -0.72 + i * 0.26
        cone("EspinhoDragao", (x, 0, 1.34 - abs(i - 2.5) * 0.045),
             0.06, 0.24, acento_m, rot=(0, math.radians(-14), 0),
             vertices=10)
    _cauda = [(-0.78, 0, 0.95), (-1.25, 0, 0.78), (-1.62, 0, 0.88),
              (-1.92, 0, 1.12)]
    for i in range(len(_cauda) - 1):
        tube("CaudaDragao", _cauda[i], _cauda[i + 1], 0.16 - i * 0.04,
             corpo_m, r2=0.12 - i * 0.04)
    cone("PontaCaudaDragao", (-2.02, 0, 1.22), 0.11, 0.34, acento_m,
         rot=(0, math.radians(-58), 0), vertices=12)
    # patas com garras
    for sx in (0.42, -0.58):
        for sy in (0.30, -0.30):
            sphere("CoxaDragao", (sx, sy, 0.68), (0.20, 0.15, 0.28),
                   corpo_m)
            tube("PernaDragao", (sx, sy, 0.66), (sx + 0.04, sy, 0.14),
                 0.105, corpo_m, r2=0.075)
            soft_box("PeDragao", (sx + 0.10, sy, 0.07),
                     (0.17, 0.11, 0.07), corpo_m, power=0.6)
            for j in range(3):
                cone("GarraDragao",
                     (sx + 0.30, sy - 0.07 + j * 0.07, 0.05), 0.028,
                     0.14, BRANCO, rot=(0, math.radians(96), 0),
                     vertices=8)
    # asas: braco + membrana recortada (grupo que bate por lado)
    for sgn, lado in ((1, "Esquerda"), (-1, "Direita")):
        tube("BracoAsaDragao" + lado, (0.05, sgn * 0.30, 1.28),
             (-0.35, sgn * 1.05, 2.02), 0.065, corpo_m, r2=0.04)
        tube("BracoAsaDragao" + lado, (-0.35, sgn * 1.05, 2.02),
             (-1.05, sgn * 1.55, 1.78), 0.04, corpo_m, r2=0.022)
        for fx, fy, fz in ((-0.62, 1.28, 1.42), (-0.95, 1.42, 1.30)):
            tube("DedoAsaDragao" + lado, (-0.35, sgn * 1.05, 2.02),
                 (fx, sgn * fy, fz), 0.02, corpo_m, r2=0.010)
        _mem = flat_panel(
            "MembranaAsaDragao" + lado,
            [(0.12, sgn * 0.26), (-0.30, sgn * 1.02),
             (-1.02, sgn * 1.52), (-0.78, sgn * 0.72),
             (-0.30, sgn * 0.38)],
            1.62, 0.035, acento_m, bevel=0.006)
        # inclina a membrana acompanhando o braco (sobe na ponta)
        for _v in _mem.data.vertices:
            _v.co.z += (abs(_v.co.y) - 0.28) * 0.42
        cone("GarraAsaDragao" + lado, (-0.35, sgn * 1.08, 2.10), 0.035,
             0.16, BRANCO, rot=(math.radians(sgn * 30), 0, 0),
             vertices=8)
    # rodada 144: detalhe fino do dragao
    # crista da sobrancelha + barbilha + dentes inferiores + lingua
    for sy in (0.16, -0.16):
        cone("CristaSobrancelhaDragao", (1.22, sy, 1.86), 0.045, 0.20,
             acento_m, (math.radians(30 if sy > 0 else -30),
                        math.radians(-40), 0), vertices=10)
        # aneis nos chifres
        for _i in range(3):
            _t = _i / 2
            torus("AnelChifreDragao",
                  (0.98 - _t * 0.09, sy * (1 + _t * 0.25),
                   1.96 + _t * 0.13), 0.048 - _t * 0.018, 0.010,
                  barriga_m,
                  (math.radians(18 if sy > 0 else -18),
                   math.radians(-32), 0), major_seg=14, minor_seg=6)
    cone("BarbilhaDragao", (1.30, 0, 1.28), 0.045, 0.22, acento_m,
         rot=(math.radians(180), 0, 0), vertices=10)
    for i in range(3):
        cone("DenteInferiorDragao", (1.34 + i * 0.10, 0.07, 1.42),
             0.018, 0.07, BRANCO, vertices=8)
        cone("DenteInferiorDragao", (1.34 + i * 0.10, -0.07, 1.42),
             0.018, 0.07, BRANCO, vertices=8)
    sphere("LinguaDragao", (1.52, 0, 1.42), (0.13, 0.045, 0.025),
           mat("LinguaDragaoCor", (0.65, 0.12, 0.22), 0.45, 0.0,
               "plastic", 2.0), segments=14, rings=8)
    # placas do peito + aneis de escama no pescoco
    for i in range(3):
        sphere("PlacaPeitoDragao", (0.62 - i * 0.10, 0, 0.82 - i * 0.16),
               (0.16, 0.26, 0.09), barriga_m, segments=16, rings=10)
    for i in range(3):
        _t = i / 2
        torus("AnelPescocoDragao",
              (0.68 + _t * 0.24, 0, 1.22 + _t * 0.30),
              0.225 - _t * 0.035, 0.020, acento_m,
              (0, math.radians(52), 0), major_seg=22, minor_seg=6)
    # espinhos menores ao longo da cauda
    for _x, _z in ((-1.05, 1.02), (-1.38, 0.98), (-1.68, 1.10)):
        cone("EspinhoCaudaDragao", (_x, 0, _z), 0.045, 0.17, acento_m,
             rot=(0, math.radians(-24), 0), vertices=10)
    # nervuras da membrana (batem junto com a asa: nome do grupo)
    for sgn, lado in ((1, "Esquerda"), (-1, "Direita")):
        for _fx, _fy, _fz in ((-0.45, 0.85, 1.55), (-0.80, 1.15, 1.48),
                              (-0.55, 0.55, 1.42)):
            tube("MembranaAsaDragao" + lado,
                 (-0.30, sgn * 0.95, 1.95), (_fx, sgn * _fy, _fz),
                 0.013, corpo_m, r2=0.008)
    padrao_flancos(-0.7, 0.5, 0.42, 0.65, 1.25)


def build_unicornio():
    # base cavalo aprovada + chifre espiral, crina/cauda coloridas
    # crina herda o acento da foto (nao o preto padrao do cavalo)
    if "crina" not in PEC and PEC.get("acento"):
        PEC["crina"] = PEC["acento"]
    build_cavalo()
    acento_m = pmat("UnicornioAcentoCor", "acento", "fur", EXTRA, 0.7)
    ouro_m = mat("ChifreUnicornioCor", (0.85, 0.62, 0.12), 0.25, 0.85,
                 "chrome", 2.0)
    cone("ChifreUnicornio", (1.16, 0, 2.02), 0.055, 0.46, ouro_m,
         rot=(0, math.radians(-38), 0), vertices=16)
    for i in range(4):
        t = i / 3
        torus("EspiralChifreUnicornio",
              (1.06 + t * 0.20, 0, 1.92 + t * 0.20),
              0.052 - t * 0.026, 0.011, ouro_m,
              (0, math.radians(52), 0), major_seg=18, minor_seg=6)
    _cores = [(0.85, 0.25, 0.55), (0.95, 0.55, 0.15), (0.25, 0.65, 0.90)]
    for i, rgb in enumerate(_cores):
        m = mat("CrinaUnicornioCor%d" % i, rgb, 0.75, 0.0, "fur", 2.0)
        for j in range(4):
            t = j / 3
            tube("MechaCrinaUnicornio",
                 (0.48 + t * 0.40, -0.06 + i * 0.06, 1.38 + t * 0.50),
                 (0.30 + t * 0.40, -0.08 + i * 0.07, 0.98 + t * 0.50),
                 0.046, m, r2=0.020)
        tube("MechaRaboUnicornio", (-0.92, -0.06 + i * 0.06, 1.15),
             (-1.14, -0.08 + i * 0.07, 0.34), 0.038, m, r2=0.016)
    for sx in (0.49, -0.53):
        for sy in (0.20, -0.20):
            torus("PulseiraCascoUnicornio", (sx, sy, 0.13), 0.062, 0.016,
                  acento_m)
    sphere("EstrelaTestaUnicornio", (1.10, 0, 1.80),
           (0.055, 0.04, 0.07), acento_m, segments=12, rings=8)
    # rodada 144: detalhe fino do unicornio
    # franja entre as orelhas + flores na crina
    for i, rgb in enumerate(_cores):
        m = mat("FrinjaUnicornioCor%d" % i, rgb, 0.75, 0.0, "fur", 2.0)
        tube("FranjaUnicornio", (0.86, -0.05 + i * 0.05, 1.86),
             (1.02, -0.06 + i * 0.06, 1.58), 0.040, m, r2=0.018)
    _flor_m = mat("FlorUnicornioCor", (0.95, 0.55, 0.75), 0.6, 0.0,
                  "plastic", 2.0)
    _centro_m = mat("FlorCentroUnicornioCor", (0.98, 0.85, 0.20), 0.6,
                    0.0, "plastic", 2.0)
    for _x, _z in ((0.52, 1.52), (0.68, 1.68), (0.82, 1.80)):
        for _i in range(5):
            _a = _i * math.radians(72)
            sphere("FlorCrinaUnicornio",
                   (_x + math.cos(_a) * 0.045, -0.14,
                    _z + math.sin(_a) * 0.045), (0.032,) * 3, _flor_m,
                   segments=10, rings=6)
        sphere("FlorCrinaUnicornio", (_x, -0.155, _z), (0.028,) * 3,
               _centro_m, segments=10, rings=6)
    # marca no flanco (estrela achatada dos dois lados) + colar com sino
    for sy in (0.30, -0.30):
        sphere("MarcaFlancoUnicornio", (-0.55, sy, 1.12),
               (0.11, 0.025, 0.11), acento_m, segments=14, rings=8)
        sphere("MarcaFlancoUnicornio", (-0.55, sy * 1.02, 1.12),
               (0.05, 0.02, 0.05), ouro_m, segments=12, rings=8)
    torus("ColarUnicornio", (0.62, 0, 1.42), 0.21, 0.022, acento_m,
          (0, math.radians(38), 0), major_seg=24, minor_seg=8)
    sphere("SinoUnicornio", (0.80, 0, 1.24), (0.045,) * 3, ouro_m,
           segments=12, rings=8)
    # faixa dourada nos cascos + aneis da tranca do rabo
    for sx in (0.49, -0.53):
        for sy in (0.20, -0.20):
            torus("FaixaCascoUnicornio", (sx, sy, 0.055), 0.062, 0.014,
                  ouro_m, major_seg=18, minor_seg=6)
    for i in range(3):
        _t = i / 2
        torus("AnelRaboUnicornio",
              (-0.98 - _t * 0.12, 0, 0.92 - _t * 0.42),
              0.075 - _t * 0.02, 0.016, ouro_m,
              (0, math.radians(18), 0), major_seg=16, minor_seg=6)



# ---- rodada 135: balao + paraquedas ----
def build_balao():
    corpo_m = pmat("BalaoCor", "corpo", "fabric", PRINCIPAL, 0.65)
    acento_m = pmat("BalaoAcentoCor", "acento", "fabric", EXTRA, 0.65)
    # envelope: lathe com perfil de balao + gomos (nervuras) + faixas
    lathe("EnvelopeBalao", (0, 0, 0.95),
          [(0.16, 0.0), (0.40, 0.12), (0.62, 0.38), (0.70, 0.72),
           (0.64, 1.04), (0.46, 1.28), (0.20, 1.42), (0.02, 1.46)],
          corpo_m, segments=36)
    for i in range(12):
        a = i * math.radians(30)
        pts = []
        for r, z in ((0.17, 0.97), (0.42, 1.09), (0.64, 1.35),
                     (0.72, 1.69), (0.66, 2.01), (0.48, 2.25),
                     (0.22, 2.39)):
            pts.append((math.cos(a) * r, math.sin(a) * r, z))
        poly_tube("GomoBalao", pts, 0.016,
                  acento_m if i % 2 == 0 else corpo_m)
    for z, r in ((1.34, 0.63), (1.82, 0.70), (2.22, 0.50)):
        torus("FaixaBalao", (0, 0, z), r, 0.022, acento_m,
              major_seg=36, minor_seg=8)
    cyl("BocaBalao", (0, 0, 0.92), 0.17, 0.12, acento_m, vertices=24,
        r2=0.13)
    # cordas + queimador com chama + cesto de vime
    for sx in (0.20, -0.20):
        for sy in (0.20, -0.20):
            tube("CordaBalao", (sx * 0.7, sy * 0.7, 0.90),
                 (sx, sy, 0.52), 0.012, ESCURA)
    box("QueimadorBalao", (0, 0, 0.62), (0.09, 0.09, 0.10), ESCURA, 0.015)
    cone("ChamaBalao", (0, 0, 0.82), 0.055, 0.26,
         mat("ChamaBalaoCor", (0.95, 0.45, 0.05), 0.4, 0.0, "glass", 1.0),
         vertices=14)
    _vime = mat("CestoBalaoCor", (0.42, 0.27, 0.12), 0.85, 0.0, "wood",
                3.0)
    box("CestoBalao", (0, 0, 0.30), (0.30, 0.30, 0.26), _vime, 0.03)
    for z in (0.16, 0.30, 0.44):
        box("TramaCestoBalao", (0, 0, z), (0.315, 0.315, 0.028),
            shade_mat("CestoBalaoSombraCor", "acento", 0.55, "wood",
                      (0.42, 0.27, 0.12), 0.85), 0.008)
    for sx in (0.16, -0.16):
        cyl("BotijaoBalao", (sx, 0, 0.52), 0.07, 0.24, CROMO,
            vertices=16)
    sphere("SacoAreiaBalao", (0.34, 0.10, 0.38), (0.09, 0.09, 0.13),
           acento_m, segments=14, rings=10)
    sphere("SacoAreiaBalao", (-0.34, -0.10, 0.38), (0.09, 0.09, 0.13),
           acento_m, segments=14, rings=10)
    # rodada 145: detalhe fino do balao
    # valvula do topo + corda da coroa descendo pelo envelope
    torus("ValvulaTopoBalao", (0, 0, 2.40), 0.13, 0.025, acento_m,
          major_seg=22, minor_seg=6)
    poly_tube("CordaCoroaBalao",
              [(0.10, 0.05, 2.42), (0.48, 0.10, 2.24), (0.70, 0.12, 1.82),
               (0.66, 0.10, 1.36), (0.34, 0.06, 0.96), (0.24, 0.04, 0.58)],
              0.011, ESCURA)
    # queimador duplo + mangueiras ate os botijoes + manometros
    for sx in (0.09, -0.09):
        tube("BicoQueimadorBalao", (sx, 0, 0.66), (sx, 0, 0.78),
             0.028, CROMO)
        poly_tube("MangueiraBalao",
                  [(sx, 0, 0.60), (sx * 1.8, 0.06, 0.54),
                   (sx * 1.78, 0.02, 0.62)], 0.013, ESCURA)
        sphere("ManometroBalao", (sx * 1.78, -0.07, 0.66),
               (0.035, 0.02, 0.035), BRANCO, segments=12, rings=8)
    # borda acolchoada do cesto + reforcos de canto + alcas
    for sx in (0.30, -0.30):
        raw_box("BordaCestoBalao", (sx, 0, 0.58), (0.035, 0.32, 0.045),
                acento_m)
        raw_box("BordaCestoBalao", (0, sx, 0.58), (0.32, 0.035, 0.045),
                acento_m)
        for sy in (0.30, -0.30):
            tube("CantoCestoBalao", (sx, sy, 0.06), (sx, sy, 0.56),
                 0.028, _vime)
    for sy in (0.33, -0.33):
        torus("AlcaCestoBalao", (0, sy, 0.42), 0.07, 0.014, ESCURA,
              (math.radians(90), 0, 0), major_seg=16, minor_seg=6)
    # extintor + radio no cesto, bandeirinha lateral
    tube("ExtintorBalao", (0.24, -0.24, 0.34), (0.24, -0.24, 0.58),
         0.045, VERMELHO)
    tube("BicoExtintorBalao", (0.24, -0.24, 0.58), (0.28, -0.20, 0.64),
         0.014, ESCURA)
    raw_box("RadioBalao", (-0.24, 0.24, 0.52), (0.05, 0.035, 0.09),
            ESCURA)
    tube("AntenaRadioBalao", (-0.24, 0.24, 0.60), (-0.28, 0.28, 0.82),
         0.006, ESCURA)
    tube("MastroBandeiraBalao", (-0.30, -0.30, 0.56),
         (-0.30, -0.30, 0.92), 0.010, ESCURA)
    raw_box("BandeiraBalao", (-0.41, -0.30, 0.86), (0.11, 0.008, 0.06),
            acento_m)


def build_paraquedas():
    corpo_m = pmat("ParaquedasCor", "corpo", "fabric", PRINCIPAL, 0.7)
    acento_m = pmat("ParaquedasAcentoCor", "acento", "fabric", EXTRA,
                    0.7)
    # velame: cupula lathe + nervuras radiais + borda
    lathe("VelameParaquedas", (0, 0, 1.55),
          [(0.92, 0.0), (0.90, 0.16), (0.78, 0.36), (0.55, 0.52),
           (0.28, 0.62), (0.02, 0.66)], corpo_m, segments=36)
    torus("BordaVelameParaquedas", (0, 0, 1.56), 0.92, 0.028, acento_m,
          major_seg=40, minor_seg=8)
    for i in range(12):
        a = i * math.radians(30)
        pts = [(math.cos(a) * r, math.sin(a) * r, 1.55 + z)
               for r, z in ((0.92, 0.02), (0.82, 0.30), (0.58, 0.50),
                            (0.30, 0.61), (0.05, 0.66))]
        poly_tube("NervuraVelameParaquedas", pts, 0.015,
                  acento_m if i % 2 == 0 else corpo_m)
    cyl("RespiroParaquedas", (0, 0, 2.23), 0.07, 0.05, acento_m,
        vertices=16)
    # linhas ate o arnes
    for i in range(10):
        a = i * math.radians(36)
        tube("LinhaParaquedas",
             (math.cos(a) * 0.90, math.sin(a) * 0.90, 1.56),
             (math.cos(a) * 0.10, math.sin(a) * 0.10, 0.78), 0.007,
             ESCURA)
    # pessoa pendurada: cabeca, torso, bracos pra cima, pernas dobradas
    _pele = mat("PeleParaquedasCor", (0.72, 0.48, 0.32), 0.65, 0.0,
                "plastic", 2.0)
    sphere("CabecaParaquedas", (0, 0, 0.86), (0.11, 0.10, 0.12), _pele,
           segments=20, rings=14)
    soft_box("CapaceteParaquedas", (0, -0.01, 0.94), (0.12, 0.11, 0.08),
             acento_m, power=0.6)
    soft_box("TorsoParaquedas", (0, 0, 0.58), (0.16, 0.13, 0.20),
             acento_m, power=0.62)
    box("ArnesParaquedas", (0, 0, 0.62), (0.17, 0.14, 0.05), ESCURA,
        0.01)
    for sy in (0.16, -0.16):
        tube("BracoParaquedas", (0, sy, 0.70), (0.02, sy * 1.5, 0.98),
             0.045, acento_m, r2=0.038)
        sphere("MaoParaquedas", (0.02, sy * 1.5, 1.0), (0.045,) * 3,
               _pele, segments=12, rings=8)
        tube("CoxaParaquedas", (0, sy * 0.55, 0.42),
             (0.20, sy * 0.7, 0.34), 0.06, ESCURA, r2=0.05)
        tube("CanelaParaquedas", (0.20, sy * 0.7, 0.34),
             (0.16, sy * 0.7, 0.08), 0.048, ESCURA, r2=0.04)
        soft_box("TenisParaquedas", (0.22, sy * 0.7, 0.05),
                 (0.11, 0.055, 0.045), BRANCO, power=0.6)
    box("MochilaParaquedas", (-0.17, 0, 0.60), (0.07, 0.14, 0.18),
        corpo_m, 0.02)
    # rodada 145: detalhe fino do paraquedas
    # faixas largas alternadas no velame + borda festonada
    for i in range(6):
        a = i * math.radians(60) + math.radians(15)
        pts = [(math.cos(a) * r, math.sin(a) * r, 1.55 + z)
               for r, z in ((0.93, 0.03), (0.84, 0.30), (0.60, 0.50),
                            (0.32, 0.61))]
        poly_tube("FaixaVelameParaquedas", pts, 0.045, acento_m)
    for i in range(16):
        a = i * math.radians(22.5)
        sphere("FestaoVelameParaquedas",
               (math.cos(a) * 0.92, math.sin(a) * 0.92, 1.52),
               (0.055, 0.055, 0.04), acento_m, segments=10, rings=6)
    # fitas riser largas + fivelas do arnes
    for sy in (0.13, -0.13):
        raw_box("RiserParaquedas", (0.0, sy, 0.86), (0.035, 0.028, 0.14),
                ESCURA)
        raw_box("FivelaArnesParaquedas", (0.10, sy, 0.62),
                (0.03, 0.045, 0.05), CROMO)
        raw_box("FivelaPernaParaquedas", (0.08, sy * 0.6, 0.44),
                (0.03, 0.05, 0.04), CROMO)
    # oculos + faixa/camera no capacete + luvas + reserva no peito
    raw_box("OculosParaquedas", (0.105, 0, 0.88), (0.025, 0.085, 0.035),
            ESCURA)
    torus("FaixaCapaceteParaquedas", (0, -0.01, 0.96), 0.115, 0.018,
          corpo_m, major_seg=20, minor_seg=6)
    raw_box("CameraCapaceteParaquedas", (0.10, 0.05, 1.02),
            (0.035, 0.035, 0.03), ESCURA)
    for sy in (0.24, -0.24):
        sphere("LuvaParaquedas", (0.02, sy, 1.0), (0.052,) * 3,
               ESCURA, segments=12, rings=8)
    raw_box("ReservaParaquedas", (0.17, 0, 0.56), (0.055, 0.13, 0.14),
            corpo_m)
    raw_box("AlcaReservaParaquedas", (0.235, 0, 0.60),
            (0.015, 0.05, 0.025), VERMELHO)
    # altimetro no pulso
    raw_box("AltimetroParaquedas", (0.06, 0.26, 0.92),
            (0.035, 0.02, 0.045), BRANCO)



# ---- rodada 136: prancha de surf + caiaque + jetski ----
def build_prancha_surf():
    corpo_m = pmat("PranchaCor", "corpo", "paint", PRINCIPAL, 0.3, 0.05)
    _foto_pr = _tela_foto_mat(0.0)  # rodada 174: desenho da foto
    if _foto_pr:
        corpo_m = _foto_pr
        print("TEXTURA174 prancha deck")
    acento_m = pmat("PranchaAcentoCor", "acento", "paint", EXTRA, 0.35)
    # prancha em pe (foto de produto): perfil apontado extrudado fino
    profile("PranchaSurf", [(0.0, 2.05), (0.16, 1.78), (0.24, 1.25),
                            (0.26, 0.65), (0.22, 0.18), (0.10, 0.02),
                            (-0.10, 0.02), (-0.22, 0.18), (-0.26, 0.65),
                            (-0.24, 1.25), (-0.16, 1.78)], 0.035, corpo_m,
            bevel=0.02, taper=0.92)
    # faixa central + listras + deck pad na frente (-Y)
    box("FaixaPranchaSurf", (0, -0.042, 1.05), (0.055, 0.010, 0.92),
        acento_m, 0.004)
    for z in (0.55, 1.45):
        box("ListraPranchaSurf", (0, -0.042, z), (0.20, 0.010, 0.045),
            BRANCO, 0.004)
    soft_box("DeckPadPranchaSurf", (0, -0.045, 0.32),
             (0.17, 0.012, 0.24), ESCURA, power=0.6)
    sphere("LogoPranchaSurf", (0, -0.048, 1.72), (0.07, 0.012, 0.07),
           acento_m, segments=16, rings=10)
    # quilhas atras (+Y) + leash enrolado
    for x in (0.0, 0.15, -0.15):
        profile("QuilhaPranchaSurf",
                [(x - 0.02, 0.34), (x + 0.05, 0.30), (x + 0.03, 0.06),
                 (x - 0.04, 0.05)], 0.012, acento_m, bevel=0.006,
                taper=1.0)
        _q = bpy.context.scene.objects[-1]
        for _v in _q.data.vertices:
            _v.co.y += 0.075
    torus("LeashPranchaSurf", (0.30, 0.02, 0.28), 0.13, 0.016, ESCURA,
          (0, math.radians(18), 0), major_seg=26, minor_seg=8)
    tube("CordaLeashPranchaSurf", (0.18, 0.02, 0.36), (0.05, 0.03, 0.30),
         0.012, ESCURA)
    # rodada 146: detalhe fino da prancha de surf
    # rails (bordas) na cor de acento seguindo o perfil
    for sgn in (1, -1):
        poly_tube("RailPranchaSurf",
                  [(sgn * 0.02, 0, 2.02), (sgn * 0.17, 0, 1.76),
                   (sgn * 0.25, 0, 1.22), (sgn * 0.27, 0, 0.64),
                   (sgn * 0.23, 0, 0.20), (sgn * 0.11, 0, 0.04)],
                  0.020, acento_m)
    # grafismo diagonal + segundo logo + sulcos do deck pad
    raw_box("GrafismoPranchaSurf", (0, -0.044, 1.02),
            (0.22, 0.008, 0.055), acento_m, rot=(0, math.radians(28), 0))
    raw_box("GrafismoPranchaSurf", (0, -0.044, 0.88),
            (0.22, 0.008, 0.030), BRANCO, rot=(0, math.radians(28), 0))
    sphere("LogoPranchaSurf", (0.10, -0.046, 0.62),
           (0.045, 0.010, 0.045), BRANCO, segments=14, rings=8)
    for i in range(4):
        raw_box("SulcoDeckPadPranchaSurf", (0, -0.058, 0.16 + i * 0.11),
                (0.15, 0.006, 0.018), acento_m)
    # parafina (bolinhas achatadas) na area dos pes + plug do leash
    for _x in (-0.10, 0.0, 0.10):
        for _z in (0.58, 0.72, 0.86):
            sphere("ParafinaPranchaSurf", (_x, -0.042, _z),
                   (0.035, 0.008, 0.035), BRANCO, segments=10, rings=6)
    sphere("PlugLeashPranchaSurf", (0.05, 0.045, 0.30),
           (0.03, 0.02, 0.03), ESCURA, segments=10, rings=6)


def build_caiaque():
    corpo_m = pmat("CaiaqueCor", "corpo", "paint", PRINCIPAL, 0.4, 0.05)
    acento_m = pmat("CaiaqueAcentoCor", "acento", "paint", EXTRA, 0.45)
    # casco longo apontado nas pontas (perfil + taper)
    profile("CascoCaiaque", [(-1.35, 0.30), (-1.05, 0.44), (-0.30, 0.50),
                             (0.55, 0.50), (1.15, 0.44), (1.40, 0.30),
                             (1.10, 0.14), (0.30, 0.06), (-0.60, 0.06),
                             (-1.15, 0.14)], 0.30, corpo_m, bevel=0.045,
            taper=0.72)
    # cockpit com aro + assento + encosto
    _aro = torus("AroCockpitCaiaque", (-0.05, 0, 0.50), 0.30, 0.035,
                 acento_m, major_seg=30, minor_seg=10)
    scale_about(_aro, (-0.05, 0, 0.50), (1.45, 0.85, 0.55))
    _fundo = cyl("FundoCockpitCaiaque", (-0.05, 0, 0.46), 0.28, 0.04,
                 ESCURA, vertices=26)
    scale_about(_fundo, (-0.05, 0, 0.46), (1.45, 0.85, 1.0))
    box("AssentoCaiaque", (-0.28, 0, 0.50), (0.20, 0.20, 0.035),
        ESCURA, 0.012)
    box("EncostoCaiaque", (-0.46, 0, 0.62), (0.045, 0.20, 0.14), ESCURA,
        0.015, rot=(0, math.radians(-14), 0))
    # tampas de compartimento + cordas elasticas + alcas
    for x in (0.88, -0.92):
        _t = cyl("TampaCaiaque", (x, 0, 0.47), 0.17, 0.035, acento_m,
                 vertices=22)
        scale_about(_t, (x, 0, 0.47), (1.35, 0.9, 1.0))
    for i in range(3):
        tube("CordaElasticaCaiaque", (0.62 + i * 0.16, -0.20, 0.50),
             (0.78 + i * 0.16, 0.20, 0.50), 0.010, ESCURA)
    for x in (1.38, -1.33):
        torus("AlcaCaiaque", (x, 0, 0.34), 0.07, 0.016, ESCURA,
              (0, math.radians(90), 0), major_seg=18, minor_seg=8)
    # remo apoiado atravessado
    tube("CaboRemoCaiaque", (-0.55, -0.78, 0.62), (0.35, 0.78, 0.62),
         0.022, ESCURA)
    for cx, cy, ang in ((-0.68, -0.92, 55), (0.48, 0.92, 55)):
        soft_box("PaRemoCaiaque", (cx, cy, 0.62), (0.24, 0.11, 0.018),
                 acento_m, rot=(0, 0, math.radians(ang)), power=0.55)
    # rodada 146: detalhe fino do caiaque
    # linhas de vida laterais + protetores de proa/popa
    for sy in (0.29, -0.29):
        poly_tube("LinhaVidaCaiaque",
                  [(-1.20, sy * 0.72, 0.36), (-0.60, sy, 0.42),
                   (0.0, sy, 0.44), (0.60, sy, 0.42),
                   (1.22, sy * 0.72, 0.36)], 0.012, acento_m)
    for sx in (1.40, -1.36):
        sphere("ProtetorPontaCaiaque", (sx, 0, 0.30),
               (0.07, 0.10, 0.09), ESCURA, segments=12, rings=8)
    # leme na popa + cabos ate o cockpit
    raw_box("LemeCaiaque", (-1.46, 0, 0.22), (0.16, 0.018, 0.20),
            acento_m, rot=(0, math.radians(-18), 0))
    for sy in (0.10, -0.10):
        tube("CaboLemeCaiaque", (-1.38, sy * 0.5, 0.36),
             (-0.45, sy * 2.2, 0.48), 0.008, ESCURA)
    # bolsa seca na proa + garrafa + rede de cordas na popa
    tube("BolsaSecaCaiaque", (0.72, 0, 0.58), (1.02, 0, 0.58), 0.11,
         acento_m)
    torus("FechoBolsaSecaCaiaque", (0.87, 0, 0.58), 0.115, 0.016,
          ESCURA, (0, math.radians(90), 0), major_seg=18, minor_seg=6)
    tube("GarrafaCaiaque", (0.38, 0.16, 0.52), (0.38, 0.16, 0.72),
         0.045, BRANCO)
    sphere("TampaGarrafaCaiaque", (0.38, 0.16, 0.74), (0.03,) * 3,
           acento_m, segments=10, rings=6)
    for i in range(3):
        tube("RedePopaCaiaque", (-1.12 + i * 0.14, -0.20, 0.48),
             (-0.98 + i * 0.14, 0.20, 0.48), 0.009, ESCURA)
        tube("RedePopaCaiaque", (-1.12 + i * 0.14, 0.20, 0.48),
             (-0.98 + i * 0.14, -0.20, 0.48), 0.009, ESCURA)
    # aneis pinga-gotas do remo + almofada do assento
    for _x, _y in ((-0.42, -0.58), (0.22, 0.58)):
        torus("AnelRemoCaiaque", (_x, _y, 0.62), 0.035, 0.012, ESCURA,
              (0, 0, math.radians(55)), major_seg=14, minor_seg=6)
    raw_box("AlmofadaAssentoCaiaque", (-0.28, 0, 0.545),
            (0.19, 0.19, 0.022), acento_m)
    padrao_flancos(-1.1, 1.1, 0.30, 0.16, 0.42)


def build_jetski():
    corpo_m = pmat("JetskiCor", "corpo", "paint", PRINCIPAL, 0.3, 0.05)
    acento_m = pmat("JetskiAcentoCor", "acento", "paint", EXTRA, 0.45)
    # casco + proa + faixa lateral
    profile("CascoJetski", [(-1.05, 0.28), (-1.02, 0.58), (-0.40, 0.68),
                            (0.45, 0.70), (0.95, 0.58), (1.12, 0.38),
                            (0.95, 0.16), (0.30, 0.08), (-0.60, 0.08),
                            (-1.0, 0.16)], 0.42, corpo_m, bevel=0.05,
            taper=0.80)
    profile("ProaJetski", [(0.35, 0.66), (0.78, 0.86), (1.05, 0.72),
                           (1.02, 0.52), (0.55, 0.52)], 0.34, corpo_m,
            bevel=0.04, taper=0.78)
    for sy in (0.43, -0.43):
        box("FaixaJetski", (-0.05, sy, 0.42), (0.92, 0.012, 0.07),
            acento_m, 0.006)
        box("ApoioPeJetski", (-0.35, sy * 0.88, 0.60),
            (0.55, 0.10, 0.035), ESCURA, 0.01)
        tube("HasteRetrovisorJetski", (0.72, sy * 0.72, 0.92),
             (0.82, sy * 1.02, 1.02), 0.014, ESCURA)
        soft_box("RetrovisorJetski", (0.83, sy * 1.05, 1.03),
                 (0.035, 0.03, 0.06), ESCURA)
    # banco longo em degraus
    soft_box("BancoJetski", (-0.45, 0, 0.80), (0.58, 0.24, 0.13),
             acento_m, power=0.62)
    soft_box("BancoTrasJetski", (-0.92, 0, 0.88), (0.22, 0.23, 0.12),
             acento_m, power=0.62)
    # coluna de direcao + guidao + painel
    tube("ColunaJetski", (0.55, 0, 0.72), (0.38, 0, 1.08), 0.055,
         acento_m, r2=0.045)
    soft_box("CarenagemGuidaoJetski", (0.36, 0, 1.10),
             (0.16, 0.20, 0.09), corpo_m, power=0.6)
    tube("GuidaoJetski", (0.34, -0.34, 1.14), (0.34, 0.34, 1.14), 0.022,
         ESCURA)
    for sy in (0.36, -0.36):
        tube("ManoplaJetski", (0.34, sy * 0.82, 1.14), (0.34, sy, 1.14),
             0.032, ESCURA)
    box("PainelJetski", (0.24, 0, 1.13), (0.03, 0.13, 0.07), ESCURA,
        0.01, rot=(0, math.radians(-24), 0))
    # bocal do jato + plataforma traseira + escapamento
    cyl("BocalJatoJetski", (-1.12, 0, 0.34), 0.09, 0.16, ESCURA,
        (0, math.radians(90), 0), vertices=18, r2=0.07)
    box("PlataformaJetski", (-1.02, 0, 0.58), (0.18, 0.36, 0.035),
        ESCURA, 0.01)
    cyl("EscapeJetski", (-1.08, 0.24, 0.52), 0.04, 0.12, CROMO,
        (0, math.radians(90), 0), vertices=14)
    # rodada 146: detalhe fino do jetski
    # friso de borracha lateral (rub rail) + grade de ar da proa
    for sy in (0.45, -0.45):
        poly_tube("FrisoJetski",
                  [(-1.02, sy * 0.92, 0.56), (-0.40, sy, 0.62),
                   (0.40, sy, 0.64), (0.92, sy * 0.88, 0.56),
                   (1.10, sy * 0.55, 0.42)], 0.028, ESCURA)
        for i in range(3):
            raw_box("GradeArJetski", (0.86, sy * 0.72, 0.66 + i * 0.07),
                    (0.10, 0.012, 0.022), ESCURA,
                    rot=(0, math.radians(-24), 0))
        # circulo de numero no flanco (sem texto modelado)
        sphere("CirculoNumeroJetski", (0.55, sy * 1.01, 0.50),
               (0.11, 0.014, 0.11), BRANCO, segments=16, rings=10)
        sphere("CirculoNumeroJetski", (0.55, sy * 1.03, 0.50),
               (0.055, 0.012, 0.055), acento_m, segments=14, rings=8)
    # costuras do banco + alca do passageiro + degrau de reembarque
    for _x in (-0.75, -0.55, -0.35, -0.15):
        raw_box("CosturaBancoJetski", (_x, 0, 0.935),
                (0.016, 0.22, 0.012), ESCURA)
    poly_tube("AlcaPassageiroJetski",
              [(-1.02, -0.16, 0.92), (-1.10, -0.16, 1.04),
               (-1.10, 0.16, 1.04), (-1.02, 0.16, 0.92)], 0.022, ESCURA)
    raw_box("DegrauReembarqueJetski", (-1.16, 0, 0.42),
            (0.06, 0.24, 0.025), ESCURA)
    # tela do painel + tampa de combustivel + cordao da chave
    raw_box("TelaPainelJetski", (0.225, 0, 1.14), (0.012, 0.10, 0.05),
            VIDRO, rot=(0, math.radians(-24), 0))
    sphere("TampaCombustivelJetski", (0.78, 0.18, 0.82),
           (0.055, 0.055, 0.025), ESCURA, segments=14, rings=8)
    poly_tube("CordaoChaveJetski",
              [(0.34, 0.30, 1.12), (0.30, 0.42, 0.98),
               (0.36, 0.46, 0.84)], 0.010, VERMELHO)
    raw_box("ChaveJetski", (0.36, 0.46, 0.80), (0.03, 0.02, 0.05),
            VERMELHO)
    padrao_flancos(-0.9, 0.9, 0.44, 0.30, 0.62)



# ---- rodada 138: espada + escudo + machado + picareta ----
def _metal_arma(nome, key="corpo"):
    return pmat(nome, key, "chrome", CROMO, 0.22, 0.9)


def build_espada():
    lamina_m = _metal_arma("EspadaLaminaCor")
    acento_m = pmat("EspadaAcentoCor", "acento", "leather", EXTRA, 0.7)
    ouro_m = mat("EspadaOuroCor", (0.85, 0.62, 0.12), 0.28, 0.85,
                 "chrome", 2.0)
    # lamina em pe com ponta, sulco central (fuller) dos dois lados
    profile("LaminaEspada", [(-0.055, 0.42), (-0.06, 1.28), (0.0, 1.52),
                             (0.06, 1.28), (0.055, 0.42)], 0.016,
            lamina_m, bevel=0.008, taper=0.55)
    for sy in (0.020, -0.020):
        box("SulcoLaminaEspada", (0, sy, 0.88), (0.014, 0.006, 0.42),
            shade_mat("EspadaSulcoCor", "corpo", 0.62, "chrome",
                      (0.75, 0.78, 0.82), 0.3, 0.9), 0.003)
    # guarda curva + gema + cabo enrolado + pomo
    tube("GuardaEspada", (-0.30, 0, 0.40), (0.30, 0, 0.40), 0.032,
         ouro_m)
    for sx in (0.30, -0.30):
        sphere("PontaGuardaEspada", (sx, 0, 0.40), (0.045,) * 3, ouro_m,
               segments=14, rings=10)
    sphere("GemaEspada", (0, -0.045, 0.40), (0.04, 0.025, 0.04),
           mat("GemaEspadaCor", (0.75, 0.05, 0.10), 0.15, 0.0, "glass",
               1.0), segments=14, rings=10)
    cyl("CaboEspada", (0, 0, 0.24), 0.038, 0.30, acento_m, vertices=16)
    for i in range(5):
        torus("EnrolamentoCaboEspada", (0, 0, 0.13 + i * 0.055), 0.040,
              0.009, ouro_m, major_seg=18, minor_seg=6)
    sphere("PomoEspada", (0, 0, 0.055), (0.055,) * 3, ouro_m,
           segments=16, rings=12)
    # rodada 148: detalhe fino da espada
    # fios claros nas bordas da lamina + runas no sulco
    _fio_m = mat("EspadaFioCor", (0.92, 0.94, 0.98), 0.15, 0.9,
                 "chrome", 2.0)
    for sx in (0.058, -0.058):
        raw_box("FioEspada", (sx, 0, 0.86), (0.008, 0.014, 0.42), _fio_m)
    for i in range(5):
        raw_box("RunaEspada", (0, -0.028, 0.62 + i * 0.13),
                (0.016, 0.004, 0.028), ouro_m,
                rot=(0, math.radians(24 if i % 2 else -24), 0))
    # pontas da guarda curvadas pra cima + gema no pomo
    for sx in (0.30, -0.30):
        cone("PontaGuardaEspada", (sx, 0, 0.47), 0.028, 0.13, ouro_m,
             rot=(0, math.radians(-18 if sx > 0 else 18), 0),
             vertices=10)
    sphere("GemaPomoEspada", (0, -0.045, 0.055), (0.028, 0.02, 0.028),
           mat("GemaEspadaCor", (0.75, 0.05, 0.10), 0.15, 0.0, "glass",
               1.0), segments=12, rings=8)
    # bainha encostada ao lado, com boca, faixas e ponteira
    _bainha_m = pmat("EspadaBainhaCor", "acento", "leather", EXTRA, 0.75)
    tube("BainhaEspada", (0.42, 0.10, 0.04), (0.24, 0.10, 1.02),
         0.055, _bainha_m, r2=0.042)
    tube("BocaBainhaEspada", (0.245, 0.10, 0.96), (0.235, 0.10, 1.05),
         0.052, ouro_m)
    cone("PonteiraBainhaEspada", (0.435, 0.10, 0.02), 0.045, 0.14,
         ouro_m, rot=(math.radians(180), math.radians(-10), 0),
         vertices=12)
    for _t in (0.35, 0.65):
        torus("FaixaBainhaEspada",
              (0.42 - _t * 0.18, 0.10, 0.04 + _t * 0.98), 0.056, 0.012,
              ouro_m, (0, math.radians(10), 0), major_seg=16,
              minor_seg=6)


def build_escudo():
    corpo_m = pmat("EscudoCor", "corpo", "paint", PRINCIPAL, 0.4, 0.3)
    _foto_esc = _tela_foto_mat(0.0)  # rodada 174: brasao da foto
    if _foto_esc:
        corpo_m = _foto_esc
        print("TEXTURA174 escudo brasao")
    acento_m = pmat("EscudoAcentoCor", "acento", "paint", EXTRA, 0.4, 0.3)
    # corpo em gota (profile no plano XZ, frente -Y) com curvatura
    _corpo = profile("CorpoEscudo",
                     [(-0.42, 1.02), (0.42, 1.02), (0.44, 0.55),
                      (0.30, 0.22), (0.0, 0.02), (-0.30, 0.22),
                      (-0.44, 0.55)], 0.035, corpo_m, bevel=0.015,
                     taper=0.9)
    for _v in _corpo.data.vertices:  # abaula a frente
        _v.co.y -= (0.44 - abs(_v.co.x)) * 0.16
    _borda = profile("BordaEscudo",
                     [(-0.46, 1.06), (0.46, 1.06), (0.48, 0.55),
                      (0.33, 0.20), (0.0, -0.02), (-0.33, 0.20),
                      (-0.48, 0.55)], 0.022, acento_m, bevel=0.01,
                     taper=0.9)
    for _v in _borda.data.vertices:
        _v.co.y += 0.012 - (0.48 - abs(_v.co.x)) * 0.16
    # cruz do brasao + umbo central + rebites
    box("CruzEscudoV", (0, -0.085, 0.58), (0.075, 0.014, 0.40),
        acento_m, 0.005)
    box("CruzEscudoH", (0, -0.085, 0.62), (0.30, 0.014, 0.075),
        acento_m, 0.005)
    sphere("UmboEscudo", (0, -0.10, 0.62), (0.11, 0.06, 0.11), CROMO,
           segments=20, rings=14)
    for x, z in ((-0.36, 0.96), (0.36, 0.96), (-0.40, 0.55),
                 (0.40, 0.55), (-0.20, 0.18), (0.20, 0.18)):
        sphere("RebiteEscudo", (x, -0.055, z), (0.028, 0.018, 0.028),
               CROMO, segments=12, rings=8)
    # alcas atras
    for sx in (0.16, -0.16):
        torus("AlcaEscudo", (sx, 0.075, 0.62), 0.09, 0.018,
              mat("EscudoCouroCor", (0.30, 0.18, 0.08), 0.8, 0.0,
                  "leather", 2.0), (0, math.radians(90), 0),
              major_seg=20, minor_seg=8)
    # rodada 148: detalhe fino do escudo
    # faixas diagonais do brasao + estrela sobre o umbo
    for _sgn in (1, -1):
        raw_box("FaixaBrasaoEscudo", (_sgn * 0.20, -0.078, 0.40),
                (0.20, 0.010, 0.045), acento_m,
                rot=(0, _sgn * math.radians(38), 0))
    sphere("EstrelaUmboEscudo", (0, -0.155, 0.62),
           (0.045, 0.02, 0.045),
           mat("EscudoOuroCor", (0.85, 0.62, 0.12), 0.3, 0.85,
               "chrome", 2.0), segments=12, rings=8)
    # rebites extras ao longo da borda superior
    for _x in (-0.28, -0.14, 0.14, 0.28):
        sphere("RebiteEscudo", (_x, -0.062, 0.99),
               (0.024, 0.016, 0.024), CROMO, segments=10, rings=6)
    # acolchoado do antebraco atras + correia com fivela
    raw_box("AcolchoadoEscudo", (0, 0.075, 0.62), (0.20, 0.025, 0.30),
            mat("EscudoCouroCor", (0.30, 0.18, 0.08), 0.8, 0.0,
                "leather", 2.0))
    raw_box("CorreiaEscudo", (0, 0.10, 0.62), (0.30, 0.012, 0.045),
            ESCURA)
    raw_box("FivelaCorreiaEscudo", (0.16, 0.11, 0.62),
            (0.04, 0.014, 0.055), CROMO)


def build_machado():
    lamina_m = _metal_arma("MachadoLaminaCor")
    cabo_m = pmat("MachadoCaboCor", "acento", "wood", EXTRA, 0.8)
    # cabo diagonal + cabeca em cunha com fio claro + cunha/olho
    tube("CaboMachado", (-0.42, 0, 0.06), (0.30, 0, 1.18), 0.045, cabo_m,
         r2=0.038)
    for i in range(4):
        t = i / 3
        torus("EnrolamentoCaboMachado",
              (-0.40 + t * 0.16, 0, 0.10 + t * 0.25), 0.048, 0.010,
              ESCURA, (0, math.radians(57), 0), major_seg=16,
              minor_seg=6)
    facet_profile("CabecaMachado",
            [(0.14, 1.30), (0.46, 1.44), (0.74, 1.30), (0.76, 0.92),
             (0.52, 0.74), (0.22, 0.92)], 0.045, lamina_m, bevel=0.012,
            taper=0.62)
    facet_profile("FioMachado",
            [(0.58, 1.36), (0.72, 1.18), (0.68, 0.86), (0.54, 0.84),
             (0.60, 1.10)], 0.048,
            mat("MachadoFioCor", (0.88, 0.90, 0.94), 0.18, 0.9,
                "chrome", 2.0), bevel=0.008, taper=0.5)
    box("OlhoMachado", (0.27, 0, 1.16), (0.07, 0.06, 0.10), cabo_m,
        0.012, rot=(0, math.radians(-33), 0))
    cone("EspinhoMachado", (0.08, 0, 1.30), 0.04, 0.22, lamina_m,
         rot=(0, math.radians(115), 0), vertices=12)
    # rodada 148: detalhe fino do machado
    # runas na cabeca + anel de reforco no olho + pomo de metal
    _ouro_m = mat("MachadoOuroCor", (0.85, 0.62, 0.12), 0.3, 0.85,
                  "chrome", 2.0)
    for i in range(3):
        raw_box("RunaMachado", (0.34 + i * 0.10, -0.052, 1.12),
                (0.018, 0.005, 0.05), _ouro_m,
                rot=(0, math.radians(24 if i % 2 else -24), 0))
    torus("AnelOlhoMachado", (0.27, 0, 1.16), 0.075, 0.016, _ouro_m,
          (0, math.radians(57), 0), major_seg=18, minor_seg=6)
    sphere("PomoMachado", (-0.44, 0, 0.04), (0.055,) * 3, lamina_m,
           segments=14, rings=10)
    # cordao de couro pendurado no cabo + entalhes de pegada
    poly_tube("CordaoMachado",
              [(-0.38, 0.03, 0.16), (-0.52, 0.10, 0.02),
               (-0.40, 0.14, -0.06), (-0.30, 0.08, 0.06)],
              0.012, ESCURA)
    for i in range(3):
        _t = i / 2
        torus("EntalheCaboMachado",
              (-0.28 + _t * 0.14, 0, 0.28 + _t * 0.22), 0.047, 0.009,
              ESCURA, (0, math.radians(57), 0), major_seg=16,
              minor_seg=6)


def build_picareta():
    lamina_m = _metal_arma("PicaretaLaminaCor")
    cabo_m = pmat("PicaretaCaboCor", "acento", "wood", EXTRA, 0.8)
    # cabo vertical + cabeca arqueada de duas pontas
    cyl("CaboPicareta", (0, 0, 0.52), 0.042, 1.04, cabo_m, vertices=16,
        r2=0.036)
    for i in range(4):
        torus("EnrolamentoCaboPicareta", (0, 0, 0.10 + i * 0.07), 0.045,
              0.009, ESCURA, major_seg=16, minor_seg=6)
    _pts = []
    for i in range(13):
        a = math.radians(180 - i * 15)
        _pts.append((math.cos(a) * 0.52, 0, 0.78 + math.sin(a) * 0.34))
    poly_tube("CabecaPicareta", _pts, 0.045, lamina_m)
    for sgn in (1, -1):
        cone("PontaPicareta", (sgn * 0.56, 0, 0.70), 0.042, 0.24,
             lamina_m, rot=(0, math.radians(sgn * 160), 0), vertices=12)
    box("OlhoPicareta", (0, 0, 1.10), (0.075, 0.065, 0.09), cabo_m, 0.012)
    cyl("CunhaPicareta", (0, 0, 1.18), 0.035, 0.05, CROMO, vertices=12)
    # rodada 148: detalhe fino da picareta
    # pontas claras de aco + aneis de reforco da cabeca
    _fio_m = mat("PicaretaFioCor", (0.92, 0.94, 0.98), 0.18, 0.9,
                 "chrome", 2.0)
    for sgn in (1, -1):
        cone("FioPontaPicareta", (sgn * 0.62, 0, 0.63), 0.030, 0.16,
             _fio_m, rot=(0, math.radians(sgn * 160), 0), vertices=10)
        torus("AnelCabecaPicareta", (sgn * 0.30, 0, 1.04), 0.052,
              0.013, CROMO, (0, math.radians(sgn * 55), 0),
              major_seg=16, minor_seg=6)
    # pomo de metal + cordao de couro + entalhes de pegada
    sphere("PomoPicareta", (0, 0, 0.02), (0.052,) * 3, lamina_m,
           segments=14, rings=10)
    poly_tube("CordaoPicareta",
              [(0.03, 0.03, 0.14), (0.16, 0.10, 0.02),
               (0.06, 0.14, -0.05), (-0.02, 0.08, 0.05)],
              0.011, ESCURA)
    for i in range(3):
        torus("EntalheCaboPicareta", (0, 0, 0.34 + i * 0.10), 0.044,
              0.008, ESCURA, major_seg=16, minor_seg=6)



# ---- rodada 139: satelite + telescopio + globo terrestre ----
def build_satelite():
    corpo_m = pmat("SateliteCor", "corpo", "chrome", PRINCIPAL, 0.32, 0.85)
    painel_m = pmat("SatelitePainelCor", "acento", "glass", EXTRA, 0.25, 0.4)
    ouro_m = mat("SateliteFolhaOuroCor", (0.82, 0.58, 0.14), 0.38, 0.8,
                 "chrome", 2.0)
    # barramento central (caixa dourada) flutuando no estudio
    soft_box("BarramentoSatelite", (0, 0, 1.05), (0.34, 0.30, 0.42),
             ouro_m, power=0.7)
    box("FaixaBarramentoSatelite", (0, 0, 1.28), (0.35, 0.31, 0.05),
        corpo_m, 0.01)
    cyl("BocalSatelite", (0, 0, 0.58), 0.13, 0.12, corpo_m, vertices=20,
        r2=0.09)
    # paineis solares dos dois lados com grade de celulas
    for sgn in (1, -1):
        cyl("BracoPainelSatelite", (sgn * 0.48, 0, 1.05), 0.035, 0.30,
            CROMO, (0, math.radians(90), 0), vertices=12)
        box("PainelSolarSatelite", (sgn * 1.12, 0, 1.05),
            (0.62, 0.022, 0.40), painel_m, 0.008)
        for i in range(5):
            box("GradePainelSatelite",
                (sgn * (0.62 + i * 0.25), -0.026, 1.05),
                (0.012, 0.006, 0.38), CROMO, 0.002)
        for zz in (0.86, 1.05, 1.24):
            box("GradePainelSateliteH", (sgn * 1.12, -0.026, zz),
                (0.60, 0.006, 0.012), CROMO, 0.002)
    # antena parabolica na frente + mastro com bolinha
    lathe("AntenaSatelite", (0, -0.30, 1.05),
          [(0.02, 0.0), (0.16, 0.03), (0.28, 0.10), (0.34, 0.18)],
          BRANCO, rot=(math.radians(90), 0, 0), segments=26)
    tube("AlimentadorAntenaSatelite", (0, -0.34, 1.05), (0, -0.52, 1.05),
         0.016, CROMO)
    sphere("PontaAntenaSatelite", (0, -0.53, 1.05), (0.035,) * 3, ESCURA,
           segments=12, rings=8)
    tube("MastroSatelite", (0.16, 0.10, 1.44), (0.24, 0.14, 1.86), 0.014,
         CROMO)
    sphere("FarolSatelite", (0.24, 0.14, 1.88), (0.035,) * 3, VERMELHO,
           segments=12, rings=8)
    for sx in (0.20, -0.20):
        sphere("SensorSatelite", (sx, -0.30, 1.32), (0.05,) * 3, VIDRO,
               segments=14, rings=10)
    # rodada 149: detalhe fino do satelite
    # moldura + dobradicas dos paineis solares
    for sgn in (1, -1):
        for _z in (0.66, 1.44):
            raw_box("MolduraPainelSatelite", (sgn * 1.12, 0, _z),
                    (0.63, 0.030, 0.025), CROMO)
        for _x in (0.52, 1.72):
            raw_box("MolduraPainelSatelite", (sgn * _x, 0, 1.05),
                    (0.025, 0.030, 0.40), CROMO)
        tube("DobradicaPainelSatelite", (sgn * 0.50, 0, 0.82),
             (sgn * 0.50, 0, 1.28), 0.035, ouro_m)
        # antenas chicote laterais com ponta
        tube("AntenaChicoteSatelite", (sgn * 0.30, 0.18, 0.78),
             (sgn * 0.55, 0.34, 0.42), 0.010, CROMO)
        sphere("PontaAntenaSatelite", (sgn * 0.56, 0.35, 0.40),
               (0.028,) * 3, VERMELHO, segments=10, rings=6)
    # propulsores de canto + camera frontal + radiador lateral
    for sx in (0.28, -0.28):
        for sy in (0.24, -0.24):
            cone("PropulsorSatelite", (sx, sy, 0.60), 0.055, 0.14,
                 corpo_m, rot=(math.radians(180), 0, 0), vertices=14)
    tube("CameraSatelite", (0, -0.30, 0.82), (0, -0.46, 0.82),
         0.075, corpo_m, r2=0.09)
    sphere("LenteCameraSatelite", (0, -0.47, 0.82), (0.06, 0.025, 0.06),
           VIDRO, segments=14, rings=8)
    for i in range(5):
        raw_box("AletaRadiadorSatelite", (0.355, -0.16 + i * 0.08, 1.05),
                (0.012, 0.030, 0.34), BRANCO)
    poly_tube("CaboSatelite",
              [(0.30, -0.20, 1.30), (0.42, -0.12, 1.08),
               (0.48, 0, 1.05)], 0.012, ESCURA)


def build_telescopio():
    tubo_m = pmat("TelescopioCor", "corpo", "paint", PRINCIPAL, 0.35, 0.4)
    acento_m = pmat("TelescopioAcentoCor", "acento", "chrome", EXTRA,
                    0.3, 0.8)
    # tubo diagonal apontado pra cima (frente +X)
    _a = (math.radians(38),)
    tube("TuboTelescopio", (-0.42, 0, 0.86), (0.52, 0, 1.58), 0.135,
         tubo_m, r2=0.15)
    tube("BocaTelescopio", (0.48, 0, 1.55), (0.62, 0, 1.66), 0.16,
         acento_m, r2=0.165)
    sphere("LenteTelescopio", (0.625, 0, 1.665), (0.03, 0.13, 0.13),
           VIDRO, segments=18, rings=12)
    tube("OcularTelescopio", (-0.44, 0, 0.85), (-0.60, 0, 0.74), 0.045,
         ESCURA, r2=0.035)
    # buscador em cima + aneis
    tube("BuscadorTelescopio", (-0.20, 0.10, 1.22), (0.30, 0.10, 1.60),
         0.038, acento_m, r2=0.042)
    for t in (0.25, 0.62):
        _p = (-0.42 + t * 0.94, 0, 0.86 + t * 0.72)
        torus("AnelTelescopio", _p, 0.148, 0.020, acento_m,
              (0, math.radians(-52), 0), major_seg=24, minor_seg=8)
    # montagem + tripe
    box("MontagemTelescopio", (-0.02, 0, 1.02), (0.16, 0.14, 0.16),
        ESCURA, 0.02)
    cyl("ColunaTelescopio", (-0.02, 0, 0.88), 0.055, 0.16, CROMO,
        vertices=16)
    for ang in (90, 210, 330):
        _r = math.radians(ang)
        _pe = (-0.02 + math.cos(_r) * 0.52, math.sin(_r) * 0.52, 0.03)
        tube("PernaTripeTelescopio", (-0.02, 0, 0.84), _pe, 0.032,
             acento_m, r2=0.024)
        sphere("PeTripeTelescopio", _pe, (0.045, 0.045, 0.03), ESCURA,
               segments=12, rings=8)
    torus("BandejaTripeTelescopio", (-0.02, 0, 0.38), 0.20, 0.014,
          ESCURA, major_seg=24, minor_seg=6)
    # rodada 149: detalhe fino do telescopio
    # haste de contrapeso + pesos
    tube("HasteContrapesoTelescopio", (-0.02, 0, 1.00),
         (-0.30, 0, 0.58), 0.018, CROMO)
    tube("ContrapesoTelescopio", (-0.24, 0, 0.68), (-0.33, 0, 0.54),
         0.075, ESCURA)
    # manoplas de foco + diagonal da ocular
    for sy in (0.16, -0.16):
        tube("ManoplaFocoTelescopio", (-0.38, sy * 0.6, 0.90),
             (-0.38, sy, 0.90), 0.035, ESCURA)
    tube("DiagonalTelescopio", (-0.46, 0, 0.84), (-0.52, 0, 0.98),
         0.040, acento_m)
    # suportes do buscador + tampa da lente pendurada por cordao
    for _x, _z in ((-0.08, 1.16), (0.22, 1.40)):
        tube("SuporteBuscadorTelescopio", (_x, 0.05, _z),
             (_x, 0.10, _z + 0.10), 0.014, ESCURA)
    tube("CordaoTampaTelescopio", (0.55, 0.10, 1.60),
         (0.48, 0.22, 1.28), 0.008, ESCURA)
    sphere("TampaLenteTelescopio", (0.48, 0.23, 1.22),
           (0.13, 0.03, 0.13), acento_m, segments=18, rings=10)
    # oculares extras na bandeja + aneis das pernas + nivel bolha
    for _x, _y in ((-0.14, 0.08), (0.08, -0.10)):
        tube("OcularExtraTelescopio", (_x, _y, 0.40), (_x, _y, 0.52),
             0.032, ESCURA, r2=0.024)
    for ang in (90, 210, 330):
        _r = math.radians(ang)
        _mx = -0.02 + math.cos(_r) * 0.30
        _my = math.sin(_r) * 0.30
        sphere("AnelPernaTelescopio", (_mx, _my, 0.46), (0.045,) * 3,
               ESCURA, segments=12, rings=8)
    raw_box("NivelBolhaTelescopio", (0.10, 0.10, 1.06),
            (0.07, 0.03, 0.02),
            mat("NivelTelescopioCor", (0.30, 0.85, 0.35), 0.2, 0.0,
                "glass", 1.0))


def build_globo():
    oceano_m = pmat("GloboOceanoCor", "corpo", "paint", PRINCIPAL, 0.42)
    terra_m = pmat("GloboTerraCor", "acento", "paint", EXTRA, 0.55)
    _c = (0, 0, 0.98)
    _r = 0.52
    sphere("EsferaGlobo", _c, (_r,) * 3, oceano_m, segments=36, rings=24)
    # continentes: manchas achatadas sobre a esfera (frente/lados)
    _conts = [(0.55, -0.75, 0.30, 0.20), (-0.15, -0.95, 0.55, 0.16),
              (-0.75, -0.55, -0.15, 0.15), (0.85, -0.45, -0.25, 0.13),
              (0.10, -0.85, -0.45, 0.14), (-0.45, -0.80, 0.42, 0.11),
              (0.95, 0.20, 0.35, 0.12), (-0.95, 0.25, 0.30, 0.11)]
    for dx, dy, dz, tam in _conts:
        _n = math.sqrt(dx * dx + dy * dy + dz * dz)
        _p = (_c[0] + dx / _n * _r * 0.94, _c[1] + dy / _n * _r * 0.94,
              _c[2] + dz / _n * _r * 0.94)
        sphere("ContinenteGlobo", _p,
                    (tam * 0.72, tam * 0.72, tam * 0.58),
                    terra_m, segments=16, rings=12)
    # eixo inclinado + arco meridiano + base
    tube("EixoGlobo", (0.14, 0, 0.42), (-0.14, 0, 1.58), 0.018, CROMO)
    _pts = []
    for i in range(17):
        a = math.radians(-90 + i * 11.25)
        _pts.append((math.cos(a) * 0.60 - 0.0, 0, 0.98 + math.sin(a) * 0.60))
    poly_tube("ArcoMeridianoGlobo", _pts, 0.020, CROMO)
    cyl("ColunaGlobo", (0, 0, 0.30), 0.045, 0.22, ESCURA, vertices=16)
    lathe("BaseGlobo", (0, 0, 0),
          [(0.34, 0.0), (0.36, 0.04), (0.24, 0.10),
           (0.10, 0.16), (0.09, 0.22)],
          mat("GloboBaseCor", (0.28, 0.17, 0.08), 0.55, 0.0, "wood", 2.0),
          segments=28)
    # rodada 149: detalhe fino do globo terrestre
    # paralelos (aneis inclinados com o eixo) + calotas polares
    _incl = math.radians(14)
    for _dz, _r in ((-0.34, 0.40), (-0.17, 0.49), (0.0, 0.525),
                    (0.17, 0.49), (0.34, 0.40)):
        torus("ParaleloGlobo",
              (-math.sin(_incl) * _dz, 0,
               0.98 + _dz * math.cos(_incl)),
              _r, 0.006, BRANCO, (0, -_incl, 0),
              major_seg=40, minor_seg=5)
    sphere("CalotaPolarGlobo", (-0.11, 0, 1.45), (0.16, 0.16, 0.07),
           BRANCO, segments=18, rings=10)
    sphere("CalotaPolarGlobo", (0.11, 0, 0.51), (0.16, 0.16, 0.07),
           BRANCO, segments=18, rings=10)
    # ilhas pequenas extras na frente
    for _dx, _dy, _dz in ((0.30, -0.88, -0.18), (-0.55, -0.78, 0.05),
                          (0.72, -0.62, 0.28)):
        _n = math.sqrt(_dx * _dx + _dy * _dy + _dz * _dz)
        sphere("IlhaGlobo",
               (_dx / _n * _r * 0.95, _dy / _n * _r * 0.95,
                0.98 + _dz / _n * _r * 0.95),
               (0.055, 0.055, 0.04), terra_m, segments=12, rings=8)
    # bussola na base + placa + ponteiras do eixo
    tube("BussolaGlobo", (0.24, -0.18, 0.10), (0.24, -0.18, 0.16),
         0.075, BRANCO)
    raw_box("AgulhaBussolaGlobo", (0.24, -0.18, 0.165),
            (0.055, 0.010, 0.006), VERMELHO,
            rot=(0, 0, math.radians(35)))
    raw_box("PlacaBaseGlobo", (0, -0.34, 0.07), (0.16, 0.012, 0.045),
            CROMO)
    sphere("PonteiraEixoGlobo", (-0.15, 0, 1.60), (0.035,) * 3, CROMO,
           segments=12, rings=8)

# ---- rodada 191: bau + barril (lacunas adiadas desde a 140) ----
def build_bau():
    corpo_m = pmat("BauCor", "corpo", "wood", PRINCIPAL, 0.62)
    tampa_m = pmat("TampaBauCor", "tampa", "wood", TOPO, 0.58)
    metal_m = pmat("MetalBauCor", "acento", "metal", DETALHE, 0.34, 0.8)
    escuro_m = shade_mat("BauSombraCor", "corpo", 0.62, "wood",
                         (0.22, 0.11, 0.05), 0.72)
    # corpo + pes
    box("CorpoBau", (0, 0, 0.33), (0.60, 0.36, 0.27), corpo_m, 0.025)
    for sx in (-0.50, 0.50):
        for sy in (-0.27, 0.27):
            box("PeBau", (sx, sy, 0.035), (0.07, 0.07, 0.035),
                escuro_m, 0.012)
    # tabuas horizontais frente/tras/lados (relevo fino, nao placa)
    for z in (0.16, 0.33, 0.50):
        for sy in (-0.365, 0.365):
            raw_box("TabuaBau", (0, sy, z), (0.585, 0.012, 0.012),
                    escuro_m)
        for sx in (-0.605, 0.605):
            raw_box("TabuaBau", (sx, 0, z), (0.012, 0.345, 0.012),
                    escuro_m)
    # tampa abaulada: meio cilindro (metade de baixo dentro do corpo)
    cyl("TampaBau", (0, 0, 0.60), 0.37, 1.20, tampa_m,
        (0, math.radians(90), 0), vertices=28)
    for x in (-0.42, -0.14, 0.14, 0.42):
        torus("ArcoTampaBau", (x, 0, 0.60), 0.375, 0.014, escuro_m,
              (0, math.radians(90), 0), major_seg=28, minor_seg=6)
    # cintas de metal verticais (frente, topo curvo em 3 trechos, tras)
    for x in (-0.42, 0.42):
        for sy in (-0.372, 0.372):
            raw_box("CintaBau", (x, sy, 0.33), (0.045, 0.014, 0.27),
                    metal_m)
        for ang in (-55, 0, 55):
            a = math.radians(ang)
            raw_box("CintaTampaBau",
                    (x, -math.sin(a) * 0.378, 0.60 + math.cos(a) * 0.378),
                    (0.045, 0.16, 0.014), metal_m,
                    rot=(a, 0, 0))
        for z in (0.12, 0.33, 0.54):
            sphere("RebiteBau", (x, -0.390, z), (0.020,) * 3,
                   CROMO, segments=10, rings=6)
    # cantoneiras
    for sx in (-0.585, 0.585):
        for sy in (-0.345, 0.345):
            raw_box("CantoneiraBau", (sx, sy, 0.33),
                    (0.035, 0.035, 0.27), metal_m)
    # fechadura frontal com cadeado
    box("FechaduraBau", (0, -0.385, 0.52), (0.11, 0.025, 0.13),
        metal_m, 0.012)
    torus("ArcoCadeadoBau", (0, -0.425, 0.50), 0.055, 0.014, CROMO,
          (0, 0, 0), major_seg=20, minor_seg=6)
    box("CadeadoBau", (0, -0.435, 0.40), (0.075, 0.030, 0.085),
        metal_m, 0.015)
    cyl("BuracoFechaduraBau", (0, -0.468, 0.42), 0.020, 0.012,
        ESCURA, (math.radians(90), 0, 0), vertices=14)
    # alcas laterais + dobradicas traseiras
    for sx in (-0.64, 0.64):
        torus("AlcaBau", (sx, 0, 0.38), 0.11, 0.018, metal_m,
              (0, math.radians(90), 0), major_seg=22, minor_seg=6)
        box("SuporteAlcaBau", (sx * 0.96, 0, 0.47),
            (0.025, 0.07, 0.05), metal_m, 0.01)
    for x in (-0.42, 0.42):
        cyl("DobradicaBau", (x, 0.375, 0.60), 0.035, 0.16,
            metal_m, (0, math.radians(90), 0), vertices=14)
    if SUB == "tesouro":
        # rodada 197: moedas douradas vazando pela fresta da
        # tampa + pilha no chao + gemas coloridas
        ouro_m = mat("OuroTesouro", (0.85, 0.58, 0.08), 0.22, 0.9,
                     "metal", 2.0)
        for i in range(26):
            _x = -0.48 + (i % 9) * 0.12 + (0.03 if i > 17 else 0)
            _y = -0.40 - (i // 9) * 0.07
            _z = 0.545 - (i // 9) * 0.16
            cyl("MoedaTesouro", (_x, _y, max(_z, 0.02)), 0.045,
                0.012, ouro_m,
                (math.radians(78), 0, i * 0.7), vertices=16)
        for i, _cor in enumerate(((0.65, 0.03, 0.08),
                                  (0.03, 0.35, 0.65),
                                  (0.05, 0.55, 0.20),
                                  (0.45, 0.10, 0.60))):
            sphere("GemaTesouro",
                   (-0.30 + i * 0.20, -0.52, 0.05),
                   (0.045, 0.045, 0.06),
                   mat("GemaTesouroCor", _cor, 0.12, 0.0,
                       "glass", 1.0), segments=10, rings=6)


def build_barril():
    corpo_m = pmat("BarrilCor", "corpo", "wood", PRINCIPAL, 0.66)
    tampa_m = pmat("TampaBarrilCor", "tampa", "wood", TOPO, 0.60)
    metal_m = pmat("AroBarrilCor", "acento", "metal", DETALHE, 0.38, 0.75)
    escuro_m = shade_mat("BarrilSombraCor", "corpo", 0.60, "wood",
                         (0.20, 0.10, 0.04), 0.75)
    lathe("CorpoBarril", (0, 0, 0),
          [(0.001, 0.0), (0.30, 0.0), (0.345, 0.10), (0.375, 0.30),
           (0.385, 0.50), (0.375, 0.70), (0.345, 0.90),
           (0.30, 1.0), (0.001, 1.0)],
          corpo_m, segments=36)
    # aduelas verticais (sulcos finos ao redor); tambor de metal
    # (rodada 197) nao tem aduela nem batoque
    for i in range(0 if SUB == "metal" else 14):
        a = i * 2 * math.pi / 14
        for z, r in ((0.22, 0.372), (0.50, 0.390), (0.78, 0.372)):
            raw_box("AduelaBarril",
                    (math.cos(a) * r, math.sin(a) * r, z),
                    (0.010, 0.010, 0.14), escuro_m,
                    rot=(0, 0, a))
    # aros de metal + rebites
    for z, r in ((0.10, 0.355), (0.50, 0.395), (0.90, 0.355)):
        torus("AroBarril", (0, 0, z), r, 0.026, metal_m,
              major_seg=40, minor_seg=8)
        for i in range(8):
            a = i * math.pi / 4 + 0.2
            sphere("RebiteBarril",
                   (math.cos(a) * (r + 0.022),
                    math.sin(a) * (r + 0.022), z),
                   (0.018,) * 3, CROMO, segments=10, rings=6)
    # tampa com tabuas + batoque frontal
    cyl("TampaBarril", (0, 0, 1.005), 0.295, 0.030, tampa_m,
        vertices=32)
    for x in (-0.18, 0.0, 0.18):
        raw_box("TabuaTampaBarril", (x, 0, 1.022),
                (0.012, 0.26, 0.006), escuro_m)
    if SUB == "metal":
        for _z in (0.28, 0.72):
            torus("FrisoTambor", (0, 0, _z), 0.392, 0.018,
                  metal_m, major_seg=40, minor_seg=6)
        cyl("BocalTambor", (0.16, 0, 1.045), 0.055, 0.05,
            metal_m, vertices=18)
        cyl("TampaBocalTambor", (0.16, 0, 1.075), 0.065, 0.025,
            escuro_m, vertices=18)
    if SUB != "metal":
        cyl("BatoqueBarril", (0, -0.392, 0.62), 0.045, 0.035,
            escuro_m, (math.radians(90), 0, 0), vertices=16)
        cyl("FuroBatoqueBarril", (0, -0.412, 0.62), 0.022, 0.012,
            ESCURA, (math.radians(90), 0, 0), vertices=12)



# ---- rodada 192: semaforo + hidrante (props de rua do jogo) ----
def build_semaforo():
    corpo_m = pmat("SemaforoCor", "corpo", "paint", PRINCIPAL, 0.42, 0.15)
    poste_m = shade_mat("PosteSemaforoCor", "corpo", 0.55, "metal",
                        (0.10, 0.11, 0.10), 0.45, 0.6)
    verde_luz = mat("VerdeSemaforo", (0.02, 0.55, 0.12), 0.18, 0.0,
                    "glass", 1.0)
    # base + poste
    lathe("BaseSemaforo", (0, 0, 0),
          [(0.001, 0.0), (0.30, 0.0), (0.32, 0.06), (0.18, 0.16),
           (0.11, 0.30), (0.11, 0.42)], poste_m, segments=28)
    cyl("PosteSemaforo", (0, 0, 1.55), 0.075, 2.30, poste_m,
        vertices=20)
    torus("AnelPosteSemaforo", (0, 0, 0.55), 0.085, 0.018, corpo_m,
          major_seg=24, minor_seg=6)
    for i in range(6):
        a = i * math.pi / 3
        cyl("ParafusoBaseSemaforo",
            (math.cos(a) * 0.24, math.sin(a) * 0.24, 0.075),
            0.028, 0.05, CROMO, vertices=6)
    # caixa das luzes (frente em -Y)
    _ped = SUB == "pedestre"
    box("CaixaSemaforo", (0, 0, 2.62), (0.24, 0.17,
                                        0.44 if _ped else 0.62),
        corpo_m, 0.045)
    box("FundoSemaforo", (0, 0.185, 2.62), (0.20, 0.025,
                                            0.38 if _ped else 0.56),
        poste_m, 0.02)
    cyl("SuporteCaixaSemaforo", (0, 0.10, 2.02), 0.055, 0.30,
        poste_m, (math.radians(35), 0, 0), vertices=14)
    # rodada 197: pedestre = so vermelho/verde, caixa menor
    luzes = ((("Vermelha", 2.85, VERMELHO),
              ("Verde", 2.40, verde_luz))
             if SUB == "pedestre" else
             (("Vermelha", 3.02, VERMELHO),
              ("Amarela", 2.62, AMBAR),
              ("Verde", 2.22, verde_luz)))
    for nome, z, lm in luzes:
        torus("AroLuz" + nome + "Semaforo", (0, -0.175, z), 0.145,
              0.028, poste_m, (math.radians(90), 0, 0),
              major_seg=28, minor_seg=8)
        cyl("Luz" + nome + "Semaforo", (0, -0.180, z), 0.135, 0.045,
            lm, (math.radians(90), 0, 0), vertices=28)
        sphere("Lente" + nome + "Semaforo", (0, -0.205, z),
               (0.125, 0.045, 0.125), lm, segments=24, rings=12)
        # pala (visor) sobre cada luz
        box("Pala" + nome + "Semaforo", (0, -0.26, z + 0.16),
            (0.17, 0.13, 0.018), corpo_m, 0.008,
            rot=(math.radians(-18), 0, 0))
        for sx in (-0.16, 0.16):
            raw_box("LateralPala" + nome + "Semaforo",
                    (sx, -0.24, z + 0.08), (0.014, 0.11, 0.09),
                    corpo_m)
    # botoeira de pedestre + cabo
    box("BotoeiraSemaforo", (0, -0.13, 1.25), (0.11, 0.055, 0.17),
        corpo_m, 0.02)
    cyl("BotaoPedestreSemaforo", (0, -0.19, 1.22), 0.040, 0.03,
        CROMO, (math.radians(90), 0, 0), vertices=18)
    cyl("SinalPedestreSemaforo", (0, -0.19, 1.36), 0.045, 0.03,
        verde_luz, (math.radians(90), 0, 0), vertices=18)
    poly_tube("CaboSemaforo",
              [(0.09, 0.06, 2.05), (0.13, 0.09, 1.65),
               (0.10, 0.07, 1.30)], 0.016, ESCURA)


def build_hidrante():
    corpo_m = pmat("HidranteCor", "corpo", "paint", PRINCIPAL, 0.36, 0.10)
    tampa_m = pmat("TampaHidranteCor", "tampa", "paint", TOPO, 0.34, 0.10)
    metal_m = pmat("MetalHidranteCor", "acento", "metal", DETALHE,
                   0.32, 0.8)
    escuro_m = shade_mat("HidranteSombraCor", "corpo", 0.62, "paint",
                         (0.30, 0.03, 0.02), 0.45)
    # flange da base + parafusos
    cyl("FlangeHidrante", (0, 0, 0.045), 0.34, 0.09, escuro_m,
        vertices=32)
    for i in range(8):
        a = i * math.pi / 4 + 0.2
        cyl("ParafusoFlangeHidrante",
            (math.cos(a) * 0.28, math.sin(a) * 0.28, 0.105),
            0.030, 0.045, metal_m, vertices=6)
    # corpo abaulado + aneis
    lathe("CorpoHidrante", (0, 0, 0),
          [(0.001, 0.06), (0.24, 0.06), (0.26, 0.16), (0.225, 0.34),
           (0.215, 0.62), (0.235, 0.78), (0.20, 0.88),
           (0.001, 0.88)],
          corpo_m, segments=36)
    for z, r in ((0.18, 0.265), (0.80, 0.245)):
        torus("AnelHidrante", (0, 0, z), r, 0.028, escuro_m,
              major_seg=36, minor_seg=8)
    # cupula + porca superior pentagonal
    sphere("CupulaHidrante", (0, 0, 0.90), (0.21, 0.21, 0.17),
           tampa_m, segments=32, rings=16)
    cyl("ColarTopoHidrante", (0, 0, 1.045), 0.085, 0.07, escuro_m,
        vertices=20)
    cyl("PorcaTopoHidrante", (0, 0, 1.115), 0.065, 0.08, metal_m,
        vertices=5)
    # saidas laterais com tampa e porca
    for sx in (-1, 1):
        cyl("SaidaLateralHidrante", (sx * 0.24, 0, 0.60), 0.105,
            0.16, corpo_m, (0, math.radians(90), 0), vertices=24)
        cyl("TampaLateralHidrante", (sx * 0.335, 0, 0.60), 0.125,
            0.07, tampa_m, (0, math.radians(90), 0), vertices=24)
        cyl("PorcaLateralHidrante", (sx * 0.395, 0, 0.60), 0.045,
            0.05, metal_m, (0, math.radians(90), 0), vertices=5)
        for i in range(6):
            a = i * math.pi / 3
            sphere("RebiteTampaHidrante",
                   (sx * 0.375, math.cos(a) * 0.095,
                    0.60 + math.sin(a) * 0.095),
                   (0.016,) * 3, metal_m, segments=8, rings=6)
    # saida frontal maior (frente -Y)
    cyl("SaidaFrontalHidrante", (0, -0.23, 0.52), 0.135, 0.15,
        corpo_m, (math.radians(90), 0, 0), vertices=28)
    cyl("TampaFrontalHidrante", (0, -0.325, 0.52), 0.160, 0.075,
        tampa_m, (math.radians(90), 0, 0), vertices=28)
    cyl("PorcaFrontalHidrante", (0, -0.385, 0.52), 0.055, 0.055,
        metal_m, (math.radians(90), 0, 0), vertices=5)
    # correntes das tampas laterais ate o corpo
    for sx in (-1, 1):
        poly_tube("CorrenteHidrante",
                  [(sx * 0.36, -0.06, 0.52), (sx * 0.34, -0.13, 0.38),
                   (sx * 0.26, -0.15, 0.30), (sx * 0.20, -0.12, 0.36)],
                  0.013, metal_m)



def _base_nome(o):
    return _re.sub(r"\.\d{3}$", "", o.name)


def _bbox(o):
    pts = [o.matrix_world @ _Vector(c) for c in o.bound_box]
    lo = _Vector((min(p.x for p in pts), min(p.y for p in pts),
                  min(p.z for p in pts)))
    hi = _Vector((max(p.x for p in pts), max(p.y for p in pts),
                  max(p.z for p in pts)))
    return lo, hi


def _centro(o):
    lo, hi = _bbox(o)
    return (lo + hi) / 2


def _join_objs(objs, nome):
    """Join parts (multi-material ok) into one mesh named nome."""
    objs = [o for o in objs if o.name in bpy.context.scene.objects]
    if not objs:
        return None
    if len(objs) > 1:
        bpy.ops.object.select_all(action="DESELECT")
        for o in objs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = objs[0]
        try:
            bpy.ops.object.join()
        except Exception as e:
            print("JOIN_ERRO", nome, e)
    objs[0].name = nome
    objs[0].data.name = nome
    bpy.ops.object.select_all(action="DESELECT")
    return objs[0]


def _pivo(nome, loc, tipo_pivo, eixo_gltf):
    """Empty pivot at loc; extras tell the game the spin axis
    (glTF coords: Y up; Blender (x,y,z) -> glTF (x,z,-y))."""
    e = bpy.data.objects.new(nome, None)
    bpy.context.collection.objects.link(e)
    e.empty_display_type = "PLAIN_AXES"
    e.empty_display_size = 0.05
    e.location = loc
    bpy.context.view_layer.update()  # matrix_world precisa estar fresca
    e["sol_tipo"] = tipo_pivo
    if tipo_pivo != "porta":
        e["sol_eixo_giro"] = eixo_gltf
    return e


def _pendurar(filho, pai):
    bpy.context.view_layer.update()
    filho.parent = pai
    filho.matrix_parent_inverse = pai.matrix_world.inverted()


def preparar_para_jogo():
    bpy.context.view_layer.update()
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    # bake any object transform into the mesh (geometry is already
    # world-baked; a few parts carry rotation/location offsets)
    for o in meshes:
        if o.matrix_world != _Matrix.Identity(4):
            o.data.transform(o.matrix_world)
            o.data.update()
            o.matrix_world = _Matrix.Identity(4)
    # --- escala em metros + origem no chao/centro ---
    lo = _Vector((1e9, 1e9, 1e9))
    hi = _Vector((-1e9, -1e9, -1e9))
    for o in meshes:
        a, b = _bbox(o)
        lo = _Vector((min(lo.x, a.x), min(lo.y, a.y), min(lo.z, a.z)))
        hi = _Vector((max(hi.x, b.x), max(hi.y, b.y), max(hi.z, b.z)))
    dims = hi - lo
    eixo, alvo = _ESCALA_M.get(tipo, ("max", 1.0))
    # rodada 61: animal sentado/deitado escala pelo comprimento
    # (pela altura, a pose era desfeita: deitado voltava a 0,9m)
    if tipo == "animal" and globals().get("_POSE_ANIMAL") in (
            "sentado", "deitado"):
        eixo, alvo = ("x", 1.38)
    atual = {"x": dims.x, "y": dims.y, "z": dims.z,
             "max": max(dims.x, dims.y, dims.z)}[eixo]
    s = alvo / atual if atual > 1e-6 else 1.0
    # custom moto is a site illustration, not a game asset: keep the
    # approved framing scale untouched there
    if CUSTOM:
        s = 1.0
    centro = (lo + hi) / 2
    m = (_Matrix.Translation((-centro.x * s, -centro.y * s, -lo.z * s))
         @ _Matrix.Diagonal((s, s, s, 1.0)))
    if abs(s - 1.0) > 1e-9 or True:
        for o in meshes:
            o.data.transform(m)
            o.data.update()
    bpy.context.view_layer.update()
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    usados = set()

    # --- rodas: semente = pneu/roda; pecas da roda pelo nome ---
    _SEMENTE = {"Pneu", "PneuCarro", "PneuBike", "PneuCustom",
                "PneuVeiculo", "RodaAviao", "RodaCaca", "RodaTrem",
                "RodaPatinete", "RodaSkate", "RodinhaMala",
                "RodaAspirador", "RodinhaGamer",
                # rodada 86: rodas das categorias novas
                "RodaPatins", "RodaCarrinhoBebe",
                # rodada 96: rolos e rodinhas da esteira
                "RoloEsteira", "RoloTraseiroEsteira",
                "RodinhaEsteira"}
    _PECA_RODA = {"DiscoRoda", "DiscoFreio", "DiscoFreioCarro",
                  "DiscoVeiculo", "DiscoCentro", "AnelPneuCarro",
                  "Aro", "AroMoto", "AroBike", "AroCustom", "AroVeiculo",
                  "AroRodaTrem", "Cubo", "CuboMoto", "CuboBike",
                  "CuboCustom", "CuboVeiculo", "CuboAviao", "EixoRoda",
                  "CalotaCentro", "GrafismoAro", "FuroDisco", "Pinhao",
                  "CuboPatinete", "CuboRodaSkate",
                  "PinhaoCustom", "PorcaEixoFrente", "PorcaEixoTras",
                  "CuboPatins", "CuboCarrinhoBebe"}
    _PREFIXO_RODA = ("SulcoPneu", "Raio", "ParafusoRoda",
                     "ParafusoVeiculo")
    sementes = [o for o in meshes if _base_nome(o) in _SEMENTE]
    rodas = []  # (pivo, centro, raio)
    for sd in sementes:
        c = _centro(sd)
        a, b = _bbox(sd)
        r = max(b.x - a.x, b.z - a.z) / 2
        rodas.append([sd, c, r, [sd]])
        usados.add(sd.name)
    for o in meshes:
        if o.name in usados or not rodas:
            continue
        bn = _base_nome(o)
        if bn not in _PECA_RODA and not bn.startswith(_PREFIXO_RODA):
            continue
        c = _centro(o)
        melhor = min(rodas, key=lambda w: (c.x - w[1].x) ** 2
                     + (c.z - w[1].z) ** 2)
        dist = ((c.x - melhor[1].x) ** 2 + (c.z - melhor[1].z) ** 2) ** 0.5
        if dist < melhor[2] * 1.35 + 0.03 and \
                abs(c.y - melhor[1].y) < melhor[2] * 1.8 + 0.12:
            melhor[3].append(o)
            usados.add(o.name)
    # nome da roda pela posicao (frente = +X, esquerda = +Y)
    rodas.sort(key=lambda w: (-w[1].x, -w[1].y))
    # rodada 86: dianteira/traseira pela mediana das rodas (o
    # centro do modelo nao e o meio das rodas: aspirador saia
    # com 4 rodas "Traseira") + nome de pivo unico garantido
    _xs_roda = sorted(w[1].x for w in rodas)
    _x_med_roda = (_xs_roda[len(_xs_roda) // 2] if _xs_roda else 0.0)
    _nomes_roda = set()
    pivos_roda = []
    for i, (sd, c, r, pecas) in enumerate(rodas):
        if tipo == "trem":
            nome = "Roda_%d" % (i + 1)
        elif tipo == "aviao" and c.x > 0:
            nome = "Roda_Nariz_" + ("Esquerda" if c.y > 0 else "Direita")
        else:
            pos = "Dianteira" if c.x >= _x_med_roda else "Traseira"
            lado = ""
            if abs(c.y) > 0.04:  # rodinha da mala fica em ~0,08m
                lado = "_Esquerda" if c.y > 0 else "_Direita"
            nome = "Roda_%s%s" % (pos, lado)
        if nome in _nomes_roda:
            _n = 2
            while "%s_%d" % (nome, _n) in _nomes_roda:
                _n += 1
            nome = "%s_%d" % (nome, _n)
        _nomes_roda.add(nome)
        malha = _join_objs(pecas, nome + "_Malha")
        pivo = _pivo(nome, c, "roda", "Z")
        pivo["sol_raio_m"] = round(r, 4)
        _pendurar(malha, pivo)
        pivos_roda.append((nome, c, pivo))

    meshes = [o for o in bpy.context.scene.objects
              if o.type == "MESH" and o.parent is None]
    # --- direcao ---
    if tipo in ("moto", "bicicleta"):
        _DIR = {"Guidao", "GuidaoBike", "GuidaoCustom", "Manopla",
                "ManoplaBike", "ManoplaCustom", "Manete", "ManeteCustom",
                "ManeteFreio", "RetrovisorMoto", "RetrovisorCustom",
                "RetrovisorVidroMoto", "RetrovisorVidroCustom",
                "HasteRetrovisor", "HasteRetrovisorCustom", "Manicoto",
                "ReservatorioFreio", "ProtetorMao", "SuporteProtetorMao",
                "CaboGuidao", "CarenagemGuidao", "BengalaBaixo",
                "BengalaCromo", "BengalaCustom", "BengalaCromoCustom",
                "ProtetorBengala", "RetentorBengala", "SanfonaCustom",
                "GarfoBike", "Campainha", "FarolBike", "Paralama",
                "ParalamaAlto", "ParalamaCustomF", "NervoManopla"}
        pecas = [o for o in meshes if o.name not in usados
                 and (_base_nome(o) in _DIR
                      or _base_nome(o).startswith("Cesta"))]
        # paralama dianteiro da bike: so o da frente (+X)
        pecas = [o for o in pecas if _base_nome(o) != "ParalamaBike"
                 or _centro(o).x > 0]
        if tipo == "bicicleta":
            pecas += [o for o in meshes if o.name not in usados
                      and _base_nome(o) == "ParalamaBike"
                      and _centro(o).x > 0]
        if pecas:
            guias = [o for o in pecas
                     if _base_nome(o).startswith("Guidao")]
            gc = _centro(guias[0]) if guias else _centro(pecas[0])
            frente = [p for p in pivos_roda if p[1].x >= 0]
            fx = frente[0][1].x if frente else gc.x + 0.4
            # eixo da caixa de direcao: inclinado (rake ~24 graus),
            # passando perto do guidao; vetor em coords glTF
            rake = math.radians(24)
            eixo = [round(-math.sin(rake), 3), round(math.cos(rake), 3), 0.0]
            pivo_dir = _pivo("Direcao", (gc.x, 0.0, gc.z - 0.05),
                             "direcao", eixo)
            usados.update(o.name for o in pecas)
            malha = _join_objs(pecas, "Direcao_Malha")
            _pendurar(malha, pivo_dir)
            for nome, c, pivo in frente:
                _pendurar(pivo, pivo_dir)
    elif tipo in ("carro", "caminhao"):
        # cada roda dianteira gira no seu pivo de direcao (kingpin)
        for nome, c, pivo in list(pivos_roda):
            if c.x >= 0:
                lado = "Esquerda" if c.y > 0 else "Direita"
                pd = _pivo("Direcao_Dianteira_" + lado, c, "direcao", "Y")
                _pendurar(pivo, pd)

    meshes = [o for o in bpy.context.scene.objects
              if o.type == "MESH" and o.parent is None]
    # --- rotor / helice / pedais / volante ---
    def _grupo_rotor(nome, nomes, eixo_gltf, tipo_pivo="rotor",
                     centro_de=None):
        vivos = [o for o in bpy.context.scene.objects
                 if o.type == "MESH" and o.parent is None]
        pecas = [o for o in vivos if o.name not in usados
                 and _base_nome(o) in nomes]
        if not pecas:
            return
        if centro_de:
            ref = [o for o in pecas if _base_nome(o) == centro_de]
            c = _centro(ref[0]) if ref else _centro(pecas[0])
        else:
            cs = [_centro(o) for o in pecas]
            c = _Vector((sum(v.x for v in cs) / len(cs),
                         sum(v.y for v in cs) / len(cs),
                         sum(v.z for v in cs) / len(cs)))
        usados.update(o.name for o in pecas)
        malha = _join_objs(pecas, nome + "_Malha")
        _pendurar(malha, _pivo(nome, c, tipo_pivo, eixo_gltf))

    if tipo == "helicoptero":
        _grupo_rotor("Rotor_Principal",
                     {"PaRotor", "PontaPaRotor", "CuboRotor"}, "Y",
                     centro_de="CuboRotor")
        _grupo_rotor("Rotor_Cauda", {"PaRotorCauda"}, "Z")
    if tipo == "drone":
        discos = [o for o in meshes if _base_nome(o) == "DiscoRotorDrone"]
        for i, d in enumerate(sorted(discos,
                                     key=lambda o: (-_centro(o).x,
                                                    -_centro(o).y))):
            c = _centro(d)
            vivos = [o for o in bpy.context.scene.objects
                     if o.type == "MESH" and o.parent is None]
            pecas = [o for o in vivos if o.name not in usados
                     and _base_nome(o) in ("DiscoRotorDrone",
                                           "PaRotorDrone",
                                           "CapaMotorDrone")
                     and (_centro(o) - c).length < 0.30]
            nome = "Rotor_%d" % (i + 1)
            usados.update(o.name for o in pecas)
            malha = _join_objs(pecas, nome + "_Malha")
            _pendurar(malha, _pivo(nome, c, "rotor", "Y"))
    if tipo == "barco":
        _grupo_rotor("Helice", {"Helice"}, "X", tipo_pivo="helice")
        _grupo_rotor("Volante", {"VolanteLancha"}, "X",
                     tipo_pivo="volante")
    if tipo == "bicicleta":
        _grupo_rotor("Pedais",
                     {"Coroa", "DenteCoroa", "Pedivela", "Pedal",
                      "LiraPedais"}, "Z", tipo_pivo="pedais",
                     centro_de="Coroa")

    if tipo == "ventilador":
        # pas + cubo num pivo de giro (rodada 38: animacao)
        _pas = [o for o in bpy.context.scene.objects
                if o.type == "MESH" and o.parent is None
                and o.name not in usados
                and _base_nome(o) in ("PaVentilador", "CuboVentilador")]
        if _pas:
            _cs = [_centro(o) for o in _pas]
            _c = _Vector((sum(v.x for v in _cs) / len(_cs),
                          sum(v.y for v in _cs) / len(_cs),
                          sum(v.z for v in _cs) / len(_cs)))
            # centro do cubo manda (pas sao simetricas em volta)
            _cubo = [o for o in _pas if _base_nome(o) == "CuboVentilador"]
            if _cubo:
                _c = _centro(_cubo[0])
            usados.update(o.name for o in _pas)
            _malha = _join_objs(_pas, "PasVentilador_Malha")
            _pendurar(_malha, _pivo("PasVentilador", _c, "ventilador", "Z"))


    # --- rodada 57: balanco dos bracos do robo (animacao) ---
    if tipo == "robo":
        _BRACO = {"BracoSup", "BracoInf", "Cotovelo", "CotoveloTampa",
                  "GarraRobo", "AnelBracoRobo", "JuntaDedoRobo",
                  "AnelOmbro"}
        _ombros = [o for o in bpy.context.scene.objects
                   if o.type == "MESH" and _base_nome(o) == "Ombro"
                   and o.parent is None]
        for _omb in _ombros:
            _oc = _centro(_omb)
            _lado = "Esquerdo" if _oc.y > 0 else "Direito"
            # ombro fica no eixo X do builder (lateral = X aqui)
            _lado = "Esquerdo" if _oc.x > 0 else "Direito"
            _pecas = [o for o in bpy.context.scene.objects
                      if o.type == "MESH" and o.parent is None
                      and o.name not in usados
                      and _base_nome(o) in _BRACO
                      and (_centro(o).x > 0) == (_oc.x > 0)]
            if not _pecas:
                continue
            usados.update(o.name for o in _pecas)
            _malha = _join_objs(_pecas, "Braco_%s_Malha" % _lado)
            _pv = _pivo("Braco_%s" % _lado, _oc, "balanco", "X")
            _pendurar(_malha, _pv)

    # --- rodada 47: portas que abrem (pivo na dobradica) ---
    # A porta e as pecas presas nela (vidro/puxador/display/imas)
    # viram uma malha so pendurada num pivo na borda da dobradica;
    # animacoes_jogo() embute o abrir/fechar. Pose de repouso =
    # fechada, entao a previa nao muda. Categorias sem porta de
    # verdade no builder (carro: painel decorativo) ficam fora.
    _PORTAS = {
        "geladeira": ({"PortaFreezer", "PortaGeladeira"},
                      {"PuxadorFreezer", "PuxadorGeladeira",
                       "SuportePuxador", "DispenserGeladeira",
                       "AlavancaDispenser", "BandejaDispenser",
                       "CopoDispenserGeladeira", "DisplayGeladeira",
                       "ImaGeladeira", "LogoGeladeira",
                       "BilheteGeladeira", "LinhaBilheteGeladeira",
                       "LedFiltroGeladeira", "SeloEnergiaGeladeira",
                       "FaixaSeloGeladeira", "TravaPortaGeladeira"},
                      "vertical"),
        "guarda_roupa": ({"PortaGuardaRoupa"},
                         {"EspelhoGuardaRoupa", "ReflexoEspelho",
                          "MolduraPortaGuardaRoupa",
                          "PuxadorGuardaRoupa",
                          "FechaduraGuardaRoupa", "ChaveGuardaRoupa",
                          "ArgolaChaveGuardaRoupa",
                          "MolduraEspelhoGuardaRoupa"},
                         "vertical"),
        "microondas": ({"PortaMicroondas"},
                       {"VidroMicroondas", "GradeVidroMicroondas",
                        "PuxadorMicroondas"},
                       "vertical"),
        "fogao": ({"PortaFornoFogao"},
                  {"VidroFornoFogao", "GradeFornoFogao",
                   "PuxadorFornoFogao"},
                  "baixo"),
        "casa": ({"Porta"}, {"JanelaPorta", "MacanetaCasa"},
                 "vertical"),
    }
    if tipo in _PORTAS:
        _nomes_semente, _nomes_acess, _modo_porta = _PORTAS[tipo]
        _vivos = [o for o in bpy.context.scene.objects
                  if o.type == "MESH" and o.parent is None
                  and o.name not in usados]
        _sementes = [o for o in _vivos
                     if _base_nome(o) in _nomes_semente]
        if tipo == "geladeira" and SUB != "side_by_side":
            _sementes.sort(key=lambda o: -_centro(o).z)
        else:
            _sementes.sort(key=lambda o: _centro(o).x)
        _grupos = [[sd] for sd in _sementes]
        _caixas = [_bbox(sd) for sd in _sementes]
        for o in _vivos:
            bn = _base_nome(o)
            if o in _sementes or bn not in _nomes_acess or not _grupos:
                continue
            c = _centro(o)
            idx = None
            # fechadura/chave ficam na porta central do guarda-roupa
            # mesmo encostando na borda da direita
            if tipo == "guarda_roupa" and bn in (
                    "FechaduraGuardaRoupa", "ChaveGuardaRoupa",
                    "ArgolaChaveGuardaRoupa") and len(_grupos) > 1:
                idx = 1
            elif (tipo == "geladeira"
                  and bn == "TravaPortaGeladeira"
                  and SUB != "side_by_side" and len(_grupos) > 1):
                idx = 1
            if idx is None:
                dentro = [i for i, (a, b) in enumerate(_caixas)
                          if a.x - 0.09 <= c.x <= b.x + 0.09
                          and a.z - 0.09 <= c.z <= b.z + 0.09]
                if len(dentro) == 1:
                    idx = dentro[0]
                else:
                    cand = dentro or list(range(len(_grupos)))
                    idx = min(cand, key=lambda i: (
                        (c.x - _centro(_sementes[i]).x) ** 2
                        + (c.z - _centro(_sementes[i]).z) ** 2))
            _grupos[idx].append(o)
        for i, (sd, pecas) in enumerate(zip(_sementes, _grupos)):
            a, b = _bbox(sd)
            c = _centro(sd)
            if tipo == "geladeira":
                if SUB == "side_by_side":
                    nome = ("Porta_Esquerda" if c.x < 0
                            else "Porta_Direita")
                    lado = -1 if c.x < 0 else 1
                elif _base_nome(sd) == "PortaFreezer":
                    nome, lado = "Porta_Freezer", -1
                else:
                    nome, lado = "Porta_Geladeira", -1
            elif tipo == "guarda_roupa":
                nome = ("Porta_Esquerda", "Porta_Central",
                        "Porta_Direita")[min(i, 2)]
                lado = 1 if i == 2 else -1
            elif tipo == "microondas":
                nome, lado = "Porta_Microondas", -1
            elif tipo == "fogao":
                nome, lado = "Porta_Forno", 0
            else:
                nome, lado = "Porta_Casa", -1
            usados.update(o.name for o in pecas)
            malha = _join_objs(pecas, nome + "_Malha")
            if _modo_porta == "baixo":
                # forno: dobradica embaixo, abre pra frente/baixo
                pivo = _pivo(nome, (c.x, a.y, a.z), "porta", "X")
                angulo = 75.0
            else:
                hinge_x = a.x if lado < 0 else b.x
                pivo = _pivo(nome, (hinge_x, a.y, c.z), "porta", "Y")
                angulo = -70.0 if lado < 0 else 70.0
            pivo["sol_eixo_abertura"] = (
                "X" if _modo_porta == "baixo" else "Y")
            pivo["sol_angulo_abertura_deg"] = angulo
            _pendurar(malha, pivo)

    # --- rodada 66: animacoes restantes viaveis ---
    if tipo == "relogio_parede":
        _eixo = [o for o in bpy.context.scene.objects
                 if o.type == "MESH"
                 and _base_nome(o) == "EixoRelogioParede"]
        _c = _centro(_eixo[0]) if _eixo else _Vector((0, 0, 0.5))
        for _nome_peca, _nome_pivo in (
                ("PonteiroHoraRelogioParede", "Ponteiro_Hora"),
                ("PonteiroMinutoRelogioParede", "Ponteiro_Minuto"),
                ("PonteiroSegundoRelogioParede", "Ponteiro_Segundo")):
            _pecas = [o for o in bpy.context.scene.objects
                      if o.type == "MESH" and o.parent is None
                      and o.name not in usados
                      and _base_nome(o) == _nome_peca]
            if _pecas:
                usados.update(o.name for o in _pecas)
                _malha = _join_objs(_pecas, _nome_pivo + "_Malha")
                _pendurar(_malha, _pivo(_nome_pivo, _c, "ponteiro", "Z"))
    if tipo == "panela":
        _pecas = [o for o in bpy.context.scene.objects
                  if o.type == "MESH" and o.parent is None
                  and o.name not in usados
                  and _base_nome(o) in ("TampaPanela", "AroTampaPanela",
                                        "BasePegadorPanela",
                                        "PegadorPanela")]
        if _pecas:
            _lo = _Vector((1e9, 1e9, 1e9)); _hi = _Vector((-1e9,) * 3)
            for _o in _pecas:
                _a, _b = _bbox(_o)
                _lo = _Vector((min(_lo.x, _a.x), min(_lo.y, _a.y),
                               min(_lo.z, _a.z)))
                _hi = _Vector((max(_hi.x, _b.x), max(_hi.y, _b.y),
                               max(_hi.z, _b.z)))
            usados.update(o.name for o in _pecas)
            _malha = _join_objs(_pecas, "Tampa_Malha")
            # dobradica na borda de tras (+Y), abre pra tras/cima
            _pendurar(_malha, _pivo("Tampa_Panela",
                                    ((_lo.x + _hi.x) / 2, _hi.y, _lo.z),
                                    "tampa", "X"))

    # --- rodada 77: jogo nas categorias novas ---
    if tipo == "maquina_lavar":
        _pecas = [o for o in bpy.context.scene.objects
                  if o.type == "MESH" and o.parent is None
                  and o.name not in usados
                  and _base_nome(o) in ("AroPortaLavar",
                                        "VidroPortaLavar",
                                        "FotoPortaLavar",
                                        "RoupaLavar")]
        if _pecas:
            _lo = _Vector((1e9, 1e9, 1e9)); _hi = _Vector((-1e9,) * 3)
            for _o in _pecas:
                _a, _b = _bbox(_o)
                _lo = _Vector((min(_lo.x, _a.x), min(_lo.y, _a.y),
                               min(_lo.z, _a.z)))
                _hi = _Vector((max(_hi.x, _b.x), max(_hi.y, _b.y),
                               max(_hi.z, _b.z)))
            usados.update(o.name for o in _pecas)
            _malha = _join_objs(_pecas, "Porta_Lavar_Malha")
            _pv = _pivo("Porta_Lavar", (_lo.x, _lo.y,
                                        (_lo.z + _hi.z) / 2),
                        "porta", "Y")
            _pv["sol_eixo_abertura"] = "Y"
            _pv["sol_angulo_abertura_deg"] = -100.0
            _pendurar(_malha, _pv)
    if tipo == "ar_condicionado":
        _pecas = [o for o in bpy.context.scene.objects
                  if o.type == "MESH" and o.parent is None
                  and o.name not in usados
                  and _base_nome(o) == "AletaAr"]
        if _pecas:
            _c = _centro(_pecas[0])
            usados.update(o.name for o in _pecas)
            _malha = _join_objs(_pecas, "Aleta_Ar_Malha")
            _pendurar(_malha, _pivo("Aleta_Ar", _c, "aleta", "X"))
    if tipo == "trompete":
        _botoes = [o for o in bpy.context.scene.objects
                   if o.type == "MESH" and o.parent is None
                   and o.name not in usados
                   and _base_nome(o) in ("BotaoPistaoTrompete",
                                         "HastePistaoTrompete")]
        _botoes.sort(key=lambda o: _centro(o).x)
        for _i in range(0, len(_botoes) - 1, 2):
            _par = _botoes[_i:_i + 2]
            _c = _centro(_par[0])
            usados.update(o.name for o in _par)
            _malha = _join_objs(_par, "Pistao_%d_Malha" % (_i // 2 + 1))
            _pendurar(_malha, _pivo("Pistao_%d" % (_i // 2 + 1), _c,
                                    "pistao", "Y"))
    if tipo == "cadeira_gamer":
        _pecas = [o for o in bpy.context.scene.objects
                  if o.type == "MESH" and o.parent is None
                  and o.name not in usados
                  and _base_nome(o) in ("EncostoGamer",
                                        "AbaEncostoGamer",
                                        "FaixaEncostoGamer",
                                        "AlmofadaCabecaGamer",
                                        "AlmofadaLombarGamer",
                                        "EstampaGamer")]
        if _pecas:
            _lo = _Vector((1e9, 1e9, 1e9))
            for _o in _pecas:
                _a, _b = _bbox(_o)
                _lo = _Vector((min(_lo.x, _a.x), min(_lo.y, _a.y),
                               min(_lo.z, _a.z)))
            usados.update(o.name for o in _pecas)
            _malha = _join_objs(_pecas, "Encosto_Gamer_Malha")
            _pendurar(_malha, _pivo("Encosto_Gamer",
                                    (0, _lo.y, _lo.z), "aleta", "X"))
    # --- rodada 86: jogo nas categorias 82 ---
    if tipo == "fogueira":
        for _nome_chama in ("ChamaExternaFogueira",
                            "ChamaMediaFogueira",
                            "ChamaInternaFogueira"):
            _pecas = [o for o in bpy.context.scene.objects
                      if o.type == "MESH" and o.parent is None
                      and o.name not in usados
                      and _base_nome(o) in (_nome_chama,
                                            _nome_chama + "Ponta")]
            if _pecas:
                _lo = _Vector((1e9, 1e9, 1e9))
                _hi = _Vector((-1e9,) * 3)
                for _o in _pecas:
                    _a, _b = _bbox(_o)
                    _lo = _Vector((min(_lo.x, _a.x), min(_lo.y, _a.y),
                                   min(_lo.z, _a.z)))
                    _hi = _Vector((max(_hi.x, _b.x), max(_hi.y, _b.y),
                                   max(_hi.z, _b.z)))
                usados.update(o.name for o in _pecas)
                _malha = _join_objs(_pecas, _nome_chama + "_Malha")
                _pendurar(_malha, _pivo(
                    _nome_chama, ((_lo.x + _hi.x) / 2,
                                  (_lo.y + _hi.y) / 2, _lo.z),
                    "chama", "Y"))
    if tipo == "barraca":
        _pecas = [o for o in bpy.context.scene.objects
                  if o.type == "MESH" and o.parent is None
                  and o.name not in usados
                  and _base_nome(o) == "AbaPortaBarraca"]
        if _pecas:
            _a, _b = _bbox(_pecas[0])
            usados.update(o.name for o in _pecas)
            _malha = _join_objs(_pecas, "Aba_Barraca_Malha")
            _pv = _pivo("Aba_Barraca", (_a.x, _a.y, (_a.z + _b.z) / 2),
                        "porta", "Y")
            _pv["sol_eixo_abertura"] = "Y"
            _pv["sol_angulo_abertura_deg"] = -55.0
            _pendurar(_malha, _pv)
    if tipo == "saxofone":
        _chaves = [o for o in bpy.context.scene.objects
                   if o.type == "MESH" and o.parent is None
                   and o.name not in usados
                   and _base_nome(o) == "ChaveSaxofone"]
        _chaves.sort(key=lambda o: -_centro(o).z)
        for _i, _ch in enumerate(_chaves):
            _c = _centro(_ch)
            usados.add(_ch.name)
            _malha = _join_objs([_ch], "Tecla_%d_Malha" % (_i + 1))
            _pendurar(_malha, _pivo("Tecla_%d" % (_i + 1), _c,
                                    "tecla", "Y"))
    # --- rodada 96: jogo nas categorias 92 ---
    if tipo == "submarino":
        _grupo_rotor("Helice_Submarino",
                     {"PaHeliceSubmarino", "EixoHeliceSubmarino"},
                     "X", tipo_pivo="helice",
                     centro_de="EixoHeliceSubmarino")
    if tipo == "piano":
        _teclas = [o for o in bpy.context.scene.objects
                   if o.type == "MESH" and o.parent is None
                   and o.name not in usados
                   and _base_nome(o) == "TeclaBrancaPiano"]
        _teclas.sort(key=lambda o: _centro(o).y)
        for _i, _tc in enumerate(_teclas[5:9]):
            _c = _centro(_tc)
            usados.add(_tc.name)
            _malha = _join_objs([_tc], "Tecla_Piano_%d_Malha" % (_i + 1))
            _pendurar(_malha, _pivo("Tecla_Piano_%d" % (_i + 1), _c,
                                    "tecla", "Y"))
    if tipo == "impressora":
        _folha = [o for o in bpy.context.scene.objects
                  if o.type == "MESH" and o.parent is None
                  and o.name not in usados
                  and _base_nome(o) == "FolhaSaidaImpressora"]
        if _folha:
            _c = _centro(_folha[0])
            usados.add(_folha[0].name)
            _malha = _join_objs(_folha, "Folha_Impressora_Malha")
            _pendurar(_malha, _pivo("Folha_Impressora", _c,
                                    "folha", "Z"))
    # --- rodada 131: garfo da empilhadeira sobe/desce ---
    if tipo == "empilhadeira":
        _pecas = [o for o in bpy.context.scene.objects
                  if o.type == "MESH" and o.parent is None
                  and o.name not in usados
                  and _base_nome(o) in ("GarfoEmpilhadeira",
                                        "EncostoGarfoEmpilhadeira",
                                        "CarroGarfoEmpilhadeira")]
        if _pecas:
            _c = _centro(_pecas[0])
            usados.update(o.name for o in _pecas)
            _malha = _join_objs(_pecas, "Garfo_1_Malha")
            _pendurar(_malha, _pivo("Garfo_1", _c, "garfo", "Y"))
    # --- rodada 132: lanca da escavadeira / carga do guindaste ---
    if tipo == "escavadeira":
        _pecas = [o for o in bpy.context.scene.objects
                  if o.type == "MESH" and o.parent is None
                  and o.name not in usados
                  and _base_nome(o) in (
                      "LancaEscavadeira", "ReforcoLancaEscavadeira",
                      "BracoEscavadeira", "CacambaEscavadeira",
                      "LateralCacambaEscavadeira",
                      "DenteCacambaEscavadeira")]
        if _pecas:
            usados.update(o.name for o in _pecas)
            _malha = _join_objs(_pecas, "Lanca_1_Malha")
            # pivo na base da lanca (coords ja em metros)
            _lo = _Vector((1e9, 1e9, 1e9))
            _a, _b = _bbox(_malha)
            _pendurar(_malha, _pivo("Lanca_1",
                                    (_a.x + 0.35, 0.0, _a.z + 1.55),
                                    "lanca", "Z"))
    if tipo == "guindaste":
        _pecas = [o for o in bpy.context.scene.objects
                  if o.type == "MESH" and o.parent is None
                  and o.name not in usados
                  and _base_nome(o) in ("CaboGuindaste",
                                        "GanchoGuindaste",
                                        "CaixoteGuindaste",
                                        "TravessaCaixoteGuindaste")]
        if _pecas:
            _c = _centro(_pecas[0])
            usados.update(o.name for o in _pecas)
            _malha = _join_objs(_pecas, "Carga_1_Malha")
            _pendurar(_malha, _pivo("Carga_1", _c, "garfo", "Y"))
    # --- rodada 133: torre do tanque gira / tubo do canhao eleva ---
    if tipo == "tanque_guerra":
        _pecas = [o for o in bpy.context.scene.objects
                  if o.type == "MESH" and o.parent is None
                  and o.name not in usados
                  and _base_nome(o) in (
                      "TorreTanque", "ManteleteTanque", "CanhaoTanque",
                      "FreioBocaTanque", "CupulaTanque",
                      "EscotilhaTorreTanque", "AntenaTanque",
                      "MetralhadoraTanque", "CaixaTorreTanque")]
        if _pecas:
            usados.update(o.name for o in _pecas)
            _malha = _join_objs(_pecas, "Torre_1_Malha")
            _a, _b = _bbox(_malha)
            _pendurar(_malha, _pivo(
                "Torre_1", ((_a.x + _b.x) / 2 - 0.9, 0.0, _a.z),
                "torre", "Y"))
    if tipo == "canhao":
        _pecas = [o for o in bpy.context.scene.objects
                  if o.type == "MESH" and o.parent is None
                  and o.name not in usados
                  and _base_nome(o) in ("TuboCanhao", "FreioBocaCanhao",
                                        "CulatraCanhao",
                                        "RecuperadorCanhao")]
        if _pecas:
            usados.update(o.name for o in _pecas)
            _malha = _join_objs(_pecas, "Tubo_1_Malha")
            _a, _b = _bbox(_malha)
            _pendurar(_malha, _pivo("Tubo_1", (_a.x + 0.25, 0.0,
                                               _a.z + 0.30),
                                    "lanca", "Z"))
    # --- rodada 134: asas do dragao batem ---
    if tipo == "dragao":
        for _lado in ("Esquerda", "Direita"):
            _pecas = [o for o in bpy.context.scene.objects
                      if o.type == "MESH" and o.parent is None
                      and o.name not in usados
                      and _base_nome(o).endswith(_lado)
                      and "AsaDragao" in _base_nome(o)]
            if _pecas:
                usados.update(o.name for o in _pecas)
                _malha = _join_objs(_pecas, "Asa_%s_Malha" % _lado)
                _a, _b = _bbox(_malha)
                _sy = 1 if _lado == "Esquerda" else -1
                _pendurar(_malha, _pivo(
                    "Asa_%s" % _lado,
                    (0.0, _sy * min(abs(_a.y), abs(_b.y)), _a.z + 0.55),
                    "asa", "X"))
    # --- rodada 135: chama do balao / balanco do paraquedas ---
    if tipo == "balao":
        _pecas = [o for o in bpy.context.scene.objects
                  if o.type == "MESH" and o.parent is None
                  and o.name not in usados
                  and _base_nome(o) == "ChamaBalao"]
        if _pecas:
            _a, _b = _bbox(_pecas[0])
            _c = _centro(_pecas[0])
            usados.update(o.name for o in _pecas)
            _malha = _join_objs(_pecas, "ChamaBalao_Malha")
            _pendurar(_malha, _pivo("ChamaBalao",
                                    (_c.x, _c.y, _a.z), "chama", "Y"))
    if tipo == "paraquedas":
        _pecas = [o for o in bpy.context.scene.objects
                  if o.type == "MESH" and o.parent is None
                  and o.name not in usados]
        if _pecas:
            usados.update(o.name for o in _pecas)
            _malha = _join_objs(_pecas, "Paraquedas_1_Malha")
            _a, _b = _bbox(_malha)
            _pendurar(_malha, _pivo("Paraquedas_1",
                                    (0.0, 0.0, _b.z), "balanco", "X"))
    # --- rodada 151: pivos/animacoes que faltavam (navio/foguete/
    # jetski/lemes/porta corredica do trem) ---
    def _grupo_pivo(nome, nomes, tipo_pivo, eixo_gltf, borda=None):
        vivos = [o for o in bpy.context.scene.objects
                 if o.type == "MESH" and o.parent is None]
        pecas = [o for o in vivos if o.name not in usados
                 and _base_nome(o) in nomes]
        if not pecas:
            return
        usados.update(o.name for o in pecas)
        malha = _join_objs(pecas, nome + "_Malha")
        a, b = _bbox(malha)
        c = (a + b) / 2
        if borda == "frente":  # dobradica do leme na borda dianteira
            c = _Vector((b.x, c.y, c.z))
        elif borda == "topo":  # chama cresce a partir do bocal
            c = _Vector((c.x, c.y, b.z))
        _pendurar(malha, _pivo(nome, c, tipo_pivo, eixo_gltf))
    if tipo == "navio":
        _grupo_pivo("Helice_Navio", {"HeliceNavio"}, "helice", "X")
        _grupo_pivo("Radar_Navio", {"RadarNavio"}, "rotor", "Y")
        _grupo_pivo("Leme_Navio", {"LemeNavio"}, "leme", "Y",
                    borda="frente")
    if tipo == "barco":
        _grupo_pivo("Leme_Barco", {"LemeBarco"}, "leme", "Y",
                    borda="frente")
    if tipo == "caiaque":
        _grupo_pivo("Leme_Caiaque", {"LemeCaiaque"}, "leme", "Y",
                    borda="frente")
    if tipo == "submarino":
        _grupo_pivo("Leme_Profundidade",
                    {"LemeProfundidadeSubmarino"},
                    "leme_profundidade", "Z")
        _grupo_pivo("Leme_Vertical", {"LemeVerticalSubmarino"},
                    "leme", "Y", borda="frente")
    if tipo == "jetski":
        _grupo_pivo("Direcao_Jetski",
                    {"GuidaoJetski", "CarenagemGuidaoJetski"},
                    "direcao", "Y")
    if tipo == "foguete":
        _grupo_pivo("Chama_Foguete",
                    {"ChamaFoguete", "ChamaFogueteCentro"},
                    "chama", "Y", borda="topo")
    if tipo == "trem":
        _grupo_pivo("Portas_Trem",
                    {"PortaTrem", "PortaTremJanela", "PortaTremLinha",
                     "BotaoPortaTrem"},
                    "porta_corredica", "X")
    # --- rodada 152: bichos/robo ganham vida (pernas walk simples
    # sem rig, cauda, orelhas, asas da ave, cabeca do robo) ---
    def _vivos():
        return [o for o in bpy.context.scene.objects
                if o.type == "MESH" and o.parent is None
                and o.name not in usados]
    def _pernas(semente, acessorios, eixo_gltf, lateral_y=True):
        seeds = [o for o in _vivos() if _base_nome(o) == semente]
        if not seeds:
            return
        grupos = [[sd] for sd in seeds]
        for o in _vivos():
            if o in seeds or _base_nome(o) not in acessorios:
                continue
            c = _centro(o)
            idx = min(range(len(seeds)), key=lambda i: (
                (c.x - _centro(seeds[i]).x) ** 2
                + (c.y - _centro(seeds[i]).y) ** 2))
            grupos[idx].append(o)
        xs = sorted(_centro(sd).x for sd in seeds)
        x_med = xs[len(xs) // 2]
        for sd, pecas in zip(seeds, grupos):
            c = _centro(sd)
            lat = c.y if lateral_y else c.x
            lado = "Esquerda" if lat > 0 else "Direita"
            if len(seeds) > 2:
                pos = "Dianteira" if c.x >= x_med else "Traseira"
                nome = "Perna_%s_%s" % (pos, lado)
            else:
                nome = "Perna_" + lado
            usados.update(o.name for o in pecas)
            malha = _join_objs(pecas, nome + "_Malha")
            a, b = _bbox(malha)
            _pendurar(malha, _pivo(nome, (c.x, c.y, b.z),
                                   "perna", eixo_gltf))
    if tipo == "animal" and SUB not in ("ave", "peixe"):
        if SUB == "cavalo":
            _pernas("PernaCavaloAlta",
                    {"PernaCavaloBaixa", "CoxaCavalo", "CascoCavalo",
                     "JoelhoCavalo", "MeiaPataCavalo",
                     "TufoBoletoCavalo", "BrilhoCascoCavalo"}, "Z")
        else:
            _pernas("Perna",
                    {"Coxa", "Pata", "AlmofadaPata", "SulcoDedoPata",
                     "ListraPernaAnimal", "ManchaPernaAnimal",
                     "MeiaPataAnimal"}, "Z")
    if tipo == "unicornio":
        _pernas("PernaCavaloAlta",
                {"PernaCavaloBaixa", "CoxaCavalo", "CascoCavalo",
                 "JoelhoCavalo", "MeiaPataCavalo", "TufoBoletoCavalo",
                 "BrilhoCascoCavalo", "PulseiraCascoUnicornio",
                 "FaixaCascoUnicornio"}, "Z")
    if tipo == "dinossauro":
        _pernas("CoxaDino", {"CanelaDino", "PeDino", "GarraDino"}, "Z")
    if tipo == "robo":
        _pernas("PernaRobo", {"PeRobo", "AnelPernaRobo",
                              "SulcoPeRobo"}, "X", lateral_y=False)
        _grupo_pivo("Cabeca_Robo",
                    {"CabecaRobo", "AntenaRobo", "AntenaBola",
                     "CosturaCabecaRobo"}, "cabeca", "Y")
    if tipo in ("animal", "unicornio", "dinossauro"):
        _grupo_pivo("Cauda",
                    {"Rabo", "RaboFelino", "PontaRabo",
                     "PontaRaboFelino", "TufoRabo", "FaixaRabo",
                     "RaboCavalo", "MechaRaboCavalo",
                     "MechaRaboUnicornio", "AnelRaboUnicornio",
                     "RaboDino", "PontaRaboDino", "FaixaRaboDino",
                     "CaudaPeixe", "RaioNadadeiraCauda",
                     "PedunculoPeixe", "PenaRabo"},
                    "cauda", "Y", borda="frente")
        for _lado, _sgn in (("Esquerda", 1), ("Direita", -1)):
            _pecas = [o for o in _vivos()
                      if _base_nome(o) in ("Orelha", "OrelhaInterna",
                                           "OrelhaCaida",
                                           "OrelhaCaidaPonta",
                                           "OrelhaInternaCao",
                                           "TufoOrelhaFelino",
                                           "OrelhaCavalo")
                      and (_centro(o).y > 0) == (_sgn > 0)]
            if _pecas:
                usados.update(o.name for o in _pecas)
                _malha = _join_objs(_pecas,
                                    "Orelha_%s_Malha" % _lado)
                _a, _b = _bbox(_malha)
                _c = (_a + _b) / 2
                _pendurar(_malha, _pivo(
                    "Orelha_" + _lado, (_c.x, _c.y, _a.z),
                    "orelha", "X"))
    if tipo == "animal" and SUB == "ave":
        for _lado, _sgn in (("Esquerda", 1), ("Direita", -1)):
            _pecas = [o for o in _vivos()
                      if _base_nome(o) in ("AsaAve", "PenaAsa")
                      and (_centro(o).y > 0) == (_sgn > 0)]
            if _pecas:
                usados.update(o.name for o in _pecas)
                _malha = _join_objs(_pecas, "Asa_%s_Malha" % _lado)
                _a, _b = _bbox(_malha)
                _pendurar(_malha, _pivo(
                    "Asa_" + _lado,
                    (0.0, _sgn * min(abs(_a.y), abs(_b.y)),
                     (_a.z + _b.z) / 2), "asa", "X"))
    if tipo == "animal" and SUB == "peixe":
        for _lado, _sgn in (("Esquerda", 1), ("Direita", -1)):
            _pecas = [o for o in _vivos()
                      if _base_nome(o) == "NadadeiraPeitoral"
                      and (_centro(o).y > 0) == (_sgn > 0)]
            if _pecas:
                usados.update(o.name for o in _pecas)
                _malha = _join_objs(_pecas, "Nadadeira_%s_Malha" % _lado)
                _a, _b = _bbox(_malha)
                _c = (_a + _b) / 2
                _pendurar(_malha, _pivo(
                    "Nadadeira_" + _lado, (_c.x, _sgn * min(abs(_a.y),
                     abs(_b.y)), _c.z), "asa", "X"))
    # rodada 155: foto das pecas ANTES do join por material, pra
    # colisao por peca de verdade (Carroceria/Cabine/Roda...) e
    # nao blob de material com bbox gigante sobreposta
    # pecas individuais (agregar por nome juntava os 4 arcos de
    # roda numa caixa do tamanho do carro)
    _col_snap = []
    for _o in bpy.context.scene.objects:
        if _o.type != "MESH":
            continue
        _a, _b = _bbox(_o)
        _col_snap.append((_base_nome(_o), _a, _b))
    globals()["_COL_SNAP"] = _col_snap
    # --- rodada 159: pivos de objetos que faltavam ---
    if tipo == "notebook":
        _pecas = [o for o in _vivos() if _base_nome(o) in (
            "TampaNotebook", "TelaNotebook", "ReflexoNotebook",
            "WebcamNotebook", "LogoNotebook", "LedWebcamNotebook",
            "BarraTarefasNotebook")]
        _dob = [o for o in bpy.context.scene.objects
                if _base_nome(o) == "DobradicaNotebook"]
        if _pecas and _dob:
            usados.update(o.name for o in _pecas)
            _malha = _join_objs(_pecas, "Tampa_Notebook_Malha")
            _pendurar(_malha, _pivo("Tampa_Notebook",
                                    _centro(_dob[0]),
                                    "tampa_notebook", "X"))
    if tipo == "livro":
        _pecas = [o for o in _vivos() if _base_nome(o) in (
            "CapaFrenteLivro", "IlustracaoCapaLivro", "TituloLivro",
            "QuadroCapaLivro", "CantoCapaLivro", "FileteCapaLivro",
            "CapaFotoLivro")]
        if _pecas:
            usados.update(o.name for o in _pecas)
            _malha = _join_objs(_pecas, "Capa_Livro_Malha")
            _a, _b = _bbox(_malha)
            _pendurar(_malha, _pivo(
                "Capa_Livro", (_a.x, (_a.y + _b.y) / 2,
                               (_a.z + _b.z) / 2),
                "capa_livro", "Y"))
    if tipo == "satelite":
        for _lado, _sgn in (("Esquerdo", 1), ("Direito", -1)):
            _pecas = [o for o in _vivos() if _base_nome(o) in (
                "PainelSolarSatelite", "GradePainelSatelite",
                "GradePainelSateliteH", "MolduraPainelSatelite",
                "DobradicaPainelSatelite")
                and (_centro(o).x > 0) == (_sgn > 0)]
            if _pecas:
                usados.update(o.name for o in _pecas)
                _malha = _join_objs(_pecas,
                                    "Painel_Solar_%s_Malha" % _lado)
                _a, _b = _bbox(_malha)
                _c = (_a + _b) / 2
                _pendurar(_malha, _pivo(
                    "Painel_Solar_" + _lado,
                    (_sgn * min(abs(_a.x), abs(_b.x)), _c.y, _c.z),
                    "aleta", "X"))
    if tipo == "telescopio":
        _grupo_pivo("Tubo_Telescopio",
                    {"TuboTelescopio", "BocaTelescopio",
                     "LenteTelescopio", "AnelTelescopio",
                     "BuscadorTelescopio", "SuporteBuscadorTelescopio",
                     "DiagonalTelescopio", "OcularTelescopio",
                     "TampaLenteTelescopio"},
                    "tubo_telescopio", "Z")
    if tipo == "globo":
        _grupo_pivo("Esfera_Globo",
                    {"EsferaGlobo", "ContinenteGlobo", "IlhaGlobo",
                     "ParaleloGlobo", "CalotaPolarGlobo"},
                    "globo", "Y")
    if tipo == "bateria":
        _baq = [o for o in _vivos()
                if _base_nome(o) == "BaquetaBateria"]
        _baq.sort(key=lambda o: _centro(o).y)
        for _i, _o in enumerate(_baq):
            usados.add(_o.name)
            _malha = _join_objs([_o], "Baqueta_%d_Malha" % (_i + 1))
            _a, _b = _bbox(_malha)
            _pendurar(_malha, _pivo(
                "Baqueta_%d" % (_i + 1),
                (_a.x, (_a.y + _b.y) / 2, (_a.z + _b.z) / 2),
                "baqueta", "Z"))
    if tipo == "patinete":
        _grupo_pivo("Direcao_Patinete",
                    {"GuidaoPatinete", "ManoplaPatinete",
                     "ColunaPatinete", "CampainhaPatinete",
                     "ManeteFreioPatinete", "CaboFreioPatinete",
                     "FarolPatinete", "DisplayPatinete",
                     "GarfoPatinete", "TravaColunaPatinete"},
                    "direcao", "Y")
        _dir_p = bpy.data.objects.get("Direcao_Patinete")
        _roda_f = bpy.data.objects.get("Roda_Dianteira")
        if _dir_p is not None and _roda_f is not None:
            _pendurar(_roda_f, _dir_p)  # roda acompanha o esterco
    if tipo == "ventilador":
        _pecas = [o for o in _vivos() if _base_nome(o) in (
            "GradeVentilador", "RaioGradeVentilador",
            "AroGradeVentilador", "PresilhaGradeVentilador",
            "LogoVentilador", "MotorVentilador", "EixoVentilador")]
        _pas_pivo = bpy.data.objects.get("PasVentilador")
        if _pecas:
            usados.update(o.name for o in _pecas)
            _malha = _join_objs(_pecas, "Cabeca_Ventilador_Malha")
            _a, _b = _bbox(_malha)
            _c = (_a + _b) / 2
            _pv = _pivo("Cabeca_Ventilador", (0.0, 0.0, _c.z),
                        "cabeca_ventilador", "Y")
            _pendurar(_malha, _pv)
            if _pas_pivo is not None:
                _pendurar(_pas_pivo, _pv)
    # --- rodada 193: pivos de jogo dos props novos (191-192) ---
    if tipo == "bau":
        _pecas = [o for o in bpy.context.scene.objects
                  if o.type == "MESH" and o.parent is None
                  and o.name not in usados
                  and _base_nome(o) in ("TampaBau", "ArcoTampaBau",
                                        "CintaTampaBau")]
        if _pecas:
            usados.update(o.name for o in _pecas)
            _malha = _join_objs(_pecas, "Tampa_Bau_Malha")
            _a, _b = _bbox(_malha)
            _pv = _pivo("Tampa_Bau", (0.0, _b.y, _a.z + 0.02),
                        "porta", "X")
            _pv["sol_eixo_abertura"] = "X"
            _pv["sol_angulo_abertura_deg"] = -68.0
            _pendurar(_malha, _pv)
    if tipo == "barril":
        _pecas = [o for o in bpy.context.scene.objects
                  if o.type == "MESH" and o.parent is None
                  and o.name not in usados]
        if _pecas:
            usados.update(o.name for o in _pecas)
            _malha = _join_objs(_pecas, "Barril_Malha")
            _a, _b = _bbox(_malha)
            _pv = _pivo("Rolagem_Barril",
                        (0.0, 0.0, (_a.z + _b.z) / 2),
                        "rolagem", "X")
            _pv["sol_raio_m"] = round((_b.x - _a.x) / 2, 4)
            _pendurar(_malha, _pv)
    if tipo == "semaforo":
        for _nome, _cor, _ordem in (("Vermelha", "vermelho", 1),
                                    ("Amarela", "amarelo", 2),
                                    ("Verde", "verde", 3)):
            _pecas = [o for o in bpy.context.scene.objects
                      if o.type == "MESH" and o.parent is None
                      and o.name not in usados
                      and _base_nome(o) in
                      ("Luz" + _nome + "Semaforo",
                       "Lente" + _nome + "Semaforo")]
            if _pecas:
                usados.update(o.name for o in _pecas)
                _malha = _join_objs(_pecas,
                                    "Luz_" + _nome + "_Malha")
                _c = _centro(_malha)
                _pv = _pivo("Luz_" + _nome, _c, "luz_semaforo", "Z")
                _pv["sol_cor_luz"] = _cor
                _pv["sol_ordem_ciclo"] = _ordem
                _pendurar(_malha, _pv)
    if tipo == "hidrante":
        _pecas = [o for o in bpy.context.scene.objects
                  if o.type == "MESH" and o.parent is None
                  and o.name not in usados
                  and _base_nome(o) in ("TampaFrontalHidrante",
                                        "PorcaFrontalHidrante")]
        if _pecas:
            usados.update(o.name for o in _pecas)
            _malha = _join_objs(_pecas, "Tampa_Frontal_Malha")
            _c = _centro(_malha)
            _pv = _pivo("Tampa_Frontal_Hidrante", _c,
                        "tampa_rosca", "Z")
            _pendurar(_malha, _pv)
    # --- resto estatico: join por material, nome legivel ---
    from collections import defaultdict
    grupos = defaultdict(list)
    for o in list(bpy.context.scene.objects):
        if o.type != "MESH" or o.name in usados or o.parent is not None:
            continue
        if not o.data.materials:
            continue
        grupos[o.data.materials[0].name].append(o)
    prefixo = tipo.capitalize()
    for nome_mat, objs in grupos.items():
        if len(objs) < 2:
            continue
        _join_objs(objs, "%s_%s" % (prefixo, nome_mat))
    # nomes unicos sem sufixo .001
    # rodada 25: nome unico garantido sem sufixo .001 do Blender
    # (rodas traseiras duplas saiam Roda_..._Malha_2 E _Malha.001)
    # duas passadas: renomear direto pro nome final colide com o
    # objeto que ainda tem esse nome e o Blender devolve .001
    _finais = []
    vistos = set()
    for o in bpy.context.scene.objects:
        bn = _base_nome(o)
        nome = bn
        n = 2
        while nome in vistos:
            nome = "%s_%d" % (bn, n)
            n += 1
        vistos.add(nome)
        _finais.append((o, nome))
    for i, (o, nome) in enumerate(_finais):
        o.name = "__tmp_nome_%d" % i
    for o, nome in _finais:
        o.name = nome
    # --- raiz do modelo ---
    raiz = bpy.data.objects.new("Sol_" + tipo, None)
    bpy.context.collection.objects.link(raiz)
    raiz.empty_display_type = "PLAIN_AXES"
    raiz.empty_display_size = 0.05
    raiz["sol_categoria"] = tipo
    raiz["sol_subtipo"] = SUB
    # rodada 154: contrato do jogo nos extras (ver README-jogo-sol.md)
    raiz["sol_versao_formato"] = 2
    _pivos = [o for o in bpy.context.scene.objects
              if o.get("sol_tipo")]
    raiz["sol_pivos_nomes"] = [o.name for o in _pivos]
    raiz["sol_pivos_tipos"] = [str(o.get("sol_tipo")) for o in _pivos]
    raiz["sol_pivos_eixos"] = [
        str(o.get("sol_eixo_giro") or o.get("sol_eixo_abertura")
            or "") for o in _pivos]
    raiz["sol_animacoes"] = []  # preenchido em animacoes_jogo()
    raiz["sol_unidade"] = "metros"
    raiz["sol_origem"] = "chao_centro"
    # rodada 193: props novos tem frente em -Y (Blender) = +Z glTF;
    # barril e radial. Legado segue +X (contrato antigo do jogo).
    raiz["sol_frente"] = ("+Z" if tipo in ("bau", "semaforo",
                                           "hidrante")
                          else "radial" if tipo == "barril"
                          else "+X")
    bpy.context.view_layer.update()
    lo2 = _Vector((1e9, 1e9, 1e9))
    hi2 = _Vector((-1e9, -1e9, -1e9))
    for o in bpy.context.scene.objects:
        if o.type == "MESH":
            a, b = _bbox(o)
            lo2 = _Vector((min(lo2.x, a.x), min(lo2.y, a.y),
                           min(lo2.z, a.z)))
            hi2 = _Vector((max(hi2.x, b.x), max(hi2.y, b.y),
                           max(hi2.z, b.z)))
    d2 = hi2 - lo2
    # ordem glTF: X comprimento, Y altura, Z largura
    raiz["sol_dimensoes_m"] = [round(d2.x, 3), round(d2.z, 3),
                               round(d2.y, 3)]
    # rodada 47: colisao simples opcional pro jogo (caixa do bbox,
    # coords glTF: X comprimento, Y altura, Z largura; origem no
    # chao/centro, entao o centro da caixa fica a meia altura)
    raiz["sol_colisao_tipo"] = "caixa"
    raiz["sol_colisao_caixa_m"] = [round(d2.x, 3), round(d2.z, 3),
                                   round(d2.y, 3)]
    raiz["sol_colisao_centro_m"] = [0.0, round(d2.z / 2, 3), 0.0]
    # rodada 66: colisao por peca principal (ate 8 caixas, maiores
    # por volume; listas paralelas nos extras: nome, caixa e
    # centro em coords glTF X/Y/Z, origem chao/centro)
    # rodada 155: ate 12 pecas da foto pre-join (peca plana entra:
    # limiar 4mm), esfera por peca, esfera do modelo, centro de
    # massa ponderado por volume e massa estimada por categoria
    _pecas_col = []
    for _bn, a, b in globals().get("_COL_SNAP", []):
        d = b - a
        if min(d.x, d.y, d.z) < 0.004:
            continue
        _pecas_col.append((d.x * d.y * d.z, _bn, a, b, d))
    _pecas_col.sort(key=lambda t: -t[0])
    _pecas_col = _pecas_col[:12]
    _vistos_col = {}
    _unicas = []
    for _t in _pecas_col:
        _n = _vistos_col.get(_t[1], 0) + 1
        _vistos_col[_t[1]] = _n
        _unicas.append((_t[0], _t[1] if _n == 1
                        else "%s_%d" % (_t[1], _n),
                        _t[2], _t[3], _t[4]))
    _pecas_col = _unicas
    raiz["sol_colisao_pecas_raios_m"] = [
        round((t[4].length) / 2, 3) for t in _pecas_col]
    raiz["sol_colisao_esfera_raio_m"] = round(d2.length / 2, 3)
    raiz["sol_colisao_esfera_centro_m"] = [
        0.0, round(d2.z / 2, 3), 0.0]
    _vol_tot = sum(t[0] for t in _pecas_col) or 1.0
    raiz["sol_centro_massa_m"] = [
        round(sum(t[0] * (t[2].x + t[3].x) / 2
                  for t in _pecas_col) / _vol_tot, 3),
        round(sum(t[0] * (t[2].z + t[3].z) / 2
                  for t in _pecas_col) / _vol_tot, 3),
        round(-sum(t[0] * (t[2].y + t[3].y) / 2
                   for t in _pecas_col) / _vol_tot, 3)]
    _MASSA = {"carro": 1200, "moto": 180, "bicicleta": 14,
              "caminhao": 8000, "trem": 40000, "aviao": 60000,
              "helicoptero": 3000, "drone": 1.5, "barco": 900,
              "navio": 20000000, "jetski": 350, "trator": 3500,
              "empilhadeira": 3000, "escavadeira": 20000,
              "guindaste": 30000, "tanque_guerra": 50000,
              "animal": 25, "dinossauro": 6000, "robo": 60,
              "sofa": 45, "cadeira": 6, "mesa": 18, "geladeira": 70,
              "casa": 60000, "predio": 2000000, "foguete": 500000,
              "submarino": 300000, "balao": 600, "unicornio": 450,
              "dragao": 2000, "espada": 1.2, "escudo": 4,
              "machado": 1.5, "picareta": 2.5,
              # rodada 193
              "bau": 25, "barril": 45, "semaforo": 60,
              "hidrante": 55}
    raiz["sol_massa_kg"] = _MASSA.get(
        tipo, round(max(0.05, d2.x * d2.y * d2.z * 60), 2))
    raiz["sol_volume_caixa_m3"] = round(d2.x * d2.y * d2.z, 3)
    raiz["sol_colisao_pecas_nomes"] = [t[1] for t in _pecas_col]
    raiz["sol_colisao_pecas_caixas_m"] = [
        round(v, 3) for t in _pecas_col
        for v in (t[4].x, t[4].z, t[4].y)]
    raiz["sol_colisao_pecas_centros_m"] = [
        round(v, 3) for t in _pecas_col
        for v in ((t[2].x + t[3].x) / 2, (t[2].z + t[3].z) / 2,
                  -(t[2].y + t[3].y) / 2)]
    print("COLISAO_PECAS", len(_pecas_col),
          [t[1] for t in _pecas_col])
    for o in list(bpy.context.scene.objects):
        if o is not raiz and o.parent is None:
            _pendurar(o, raiz)
    print("JOGO_OK", tipo, "escala", round(s, 4),
          "dims_m", [round(v, 3) for v in (d2.x, d2.y, d2.z)],
          "pivos", [p[0] for p in pivos_roda])



def animacoes_jogo():
    """Rodada 38: giro embutido no .glb nos pivos que ja existem
    (roda/rotor/helice/pedais/pas). 1 volta em 60 frames, loop.
    A previa renderiza no frame 1 (pose de repouso)."""
    _EIXO = {"roda": 1, "rotor": 2, "helice": 0, "pedais": 1,
             "ventilador": 1, "ponteiro": 1, "globo": 2}
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = 61
    scene.frame_set(1)
    feitas = []
    for o in list(bpy.context.scene.objects):
        tp = o.get("sol_tipo")
        if tp == "porta":
            # rodada 47: abre ate o angulo da dobradica e fecha
            # (frame 1 fechada = pose da previa, 31 aberta, 61 fechada)
            eixo = 0 if o.get("sol_eixo_abertura") == "X" else 2
            ang = math.radians(
                float(o.get("sol_angulo_abertura_deg", 70.0)))
            o.rotation_euler = (0, 0, 0)
            o.keyframe_insert("rotation_euler", index=eixo, frame=1)
            rot = [0, 0, 0]
            rot[eixo] = ang
            o.rotation_euler = rot
            o.keyframe_insert("rotation_euler", index=eixo, frame=31)
            o.rotation_euler = (0, 0, 0)
            o.keyframe_insert("rotation_euler", index=eixo, frame=61)
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.name = (
                    "Sol_" + o.name + "_abrir")
            feitas.append(o.name)
            continue
        if tp == "tampa":
            # rodada 66: tampa da panela abre 28 graus e fecha
            for _fr, _ang in ((1, 0.0), (31, 28.0), (61, 0.0)):
                o.rotation_euler = (math.radians(_ang), 0, 0)
                o.keyframe_insert("rotation_euler", index=0, frame=_fr)
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.name = "Sol_" + o.name + "_abrir"
            o.rotation_euler = (0, 0, 0)
            feitas.append(o.name)
            continue
        if tp == "luz_semaforo":
            # rodada 193: ciclo vermelho->amarelo->verde em escala
            _ordem = int(o.get("sol_ordem_ciclo", 1))
            _janela = {1: (1, 21), 2: (21, 31), 3: (31, 61)}[_ordem]
            for _fr in (1, 21, 31, 61):
                _esc = 1.18 if _janela[0] <= _fr < _janela[1] \
                    or (_ordem == 3 and _fr == 61) else 1.0
                o.scale = (_esc, _esc, _esc)
                o.keyframe_insert("scale", frame=_fr)
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.name = (
                    "Sol_" + o.name + "_ciclo")
            o.scale = (1.0, 1.0, 1.0)
            feitas.append(o.name)
            continue
        if tp == "tampa_rosca":
            # rodada 193: tampa frontal desrosqueia (gira no eixo
            # frontal Y do Blender) e volta
            for _fr, _ang in ((1, 0.0), (31, 160.0), (61, 0.0)):
                o.rotation_euler = (0, math.radians(_ang), 0)
                o.keyframe_insert("rotation_euler", index=1,
                                  frame=_fr)
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.name = (
                    "Sol_" + o.name + "_rosquear")
            o.rotation_euler = (0, 0, 0)
            feitas.append(o.name)
            continue
        if tp == "balanco":
            # rodada 57: braco do robo balanca +-20 graus,
            # fases opostas entre os lados
            _fase = 1 if "Esquerdo" in o.name else -1
            for _fr, _ang in ((1, 0.0), (16, 20.0 * _fase),
                              (31, 0.0), (46, -20.0 * _fase),
                              (61, 0.0)):
                o.rotation_euler = (math.radians(_ang), 0, 0)
                o.keyframe_insert("rotation_euler", index=0, frame=_fr)
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.name = (
                    "Sol_" + o.name + "_balanco")
            o.rotation_euler = (0, 0, 0)
            feitas.append(o.name)
            continue
        if tp == "aleta":
            # rodada 77: aleta do ar / encosto gamer oscilam +-16
            for _fr, _ang in ((1, 0.0), (16, 16.0), (31, 0.0),
                              (46, -16.0), (61, 0.0)):
                o.rotation_euler = (math.radians(_ang), 0, 0)
                o.keyframe_insert("rotation_euler", index=0, frame=_fr)
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.name = (
                    "Sol_" + o.name + "_oscilar")
            o.rotation_euler = (0, 0, 0)
            feitas.append(o.name)
            continue
        if tp == "chama":
            # rodada 86: chama oscila em escala, fases por camada
            _fase = (1 if "Externa" in o.name else
                     2 if "Media" in o.name else 3)
            for _fr, _esc in ((1, 1.0), (16, 1.10), (31, 0.94),
                              (46, 1.07), (61, 1.0)):
                _k = 1.0 + (_esc - 1.0) * (0.7 + 0.15 * _fase)
                _xy = 2.0 - _k if _k > 1 else 1.0 + (1.0 - _k)
                o.scale = (_xy, _xy, _k)
                o.keyframe_insert("scale", frame=_fr)
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.name = (
                    "Sol_" + o.name + "_oscilar")
            o.scale = (1.0, 1.0, 1.0)
            feitas.append(o.name)
            continue
        if tp == "tecla":
            # rodada 86: teclas do sax descem em fases (curso curto)
            _fase = int(o.name.rsplit("_", 1)[-1]) if "_" in o.name else 1
            _z0 = o.location.z
            for _fr in (1, 16, 31, 46, 61):
                _dz = -0.012 if ((_fr // 15) + _fase) % 2 else 0.0
                o.location.z = _z0 + _dz
                o.keyframe_insert("location", index=2, frame=_fr)
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.name = (
                    "Sol_" + o.name + "_tocar")
            o.location.z = _z0
            feitas.append(o.name)
            continue
        if tp == "pistao":
            # rodada 77: pistoes do trompete sobem/descem em fases
            _fase = int(o.name.rsplit("_", 1)[-1]) if "_" in o.name else 1
            _z0 = o.location.z
            for _fr in (1, 16, 31, 46, 61):
                _dz = -0.035 if ((_fr // 15) + _fase) % 2 else 0.0
                o.location.z = _z0 + _dz
                o.keyframe_insert("location", index=2, frame=_fr)
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.name = (
                    "Sol_" + o.name + "_tocar")
            o.location.z = _z0
            feitas.append(o.name)
            continue
        if tp == "garfo":
            # rodada 131: garfo sobe 0,55m e volta (pose = baixo)
            _z0 = o.location.z
            for _fr, _dz in ((1, 0.0), (31, 0.55), (61, 0.0)):
                o.location.z = _z0 + _dz
                o.keyframe_insert("location", index=2, frame=_fr)
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.name = (
                    "Sol_" + o.name + "_levantar")
            o.location.z = _z0
            feitas.append(o.name)
            continue
        if tp == "lanca":
            # rodada 132: lanca sobe/desce +-7 graus no eixo Y
            for _fr, _ang in ((1, 0.0), (31, -7.0), (61, 0.0)):
                o.rotation_euler = (0, math.radians(_ang), 0)
                o.keyframe_insert("rotation_euler", index=1, frame=_fr)
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.name = (
                    "Sol_" + o.name + "_escavar")
            o.rotation_euler = (0, 0, 0)
            feitas.append(o.name)
            continue
        if tp == "torre":
            # rodada 133: torre gira +-25 graus (yaw)
            for _fr, _ang in ((1, 0.0), (31, 25.0), (61, 0.0)):
                o.rotation_euler = (0, 0, math.radians(_ang))
                o.keyframe_insert("rotation_euler", index=2, frame=_fr)
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.name = (
                    "Sol_" + o.name + "_girar")
            o.rotation_euler = (0, 0, 0)
            feitas.append(o.name)
            continue
        if tp == "asa":
            # rodada 134: asa bate +-18 graus (fases espelhadas)
            _fase = 1 if "Esquerda" in o.name else -1
            for _fr, _ang in ((1, 0.0), (16, 18.0 * _fase),
                              (31, 0.0), (46, -18.0 * _fase),
                              (61, 0.0)):
                o.rotation_euler = (math.radians(_ang), 0, 0)
                o.keyframe_insert("rotation_euler", index=0, frame=_fr)
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.name = (
                    "Sol_" + o.name + "_bater")
            o.rotation_euler = (0, 0, 0)
            feitas.append(o.name)
            continue
        if tp == "leme":
            # rodada 151: leme vira +-20 graus (yaw)
            for _fr, _ang in ((1, 0.0), (16, 20.0), (31, 0.0),
                              (46, -20.0), (61, 0.0)):
                o.rotation_euler = (0, 0, math.radians(_ang))
                o.keyframe_insert("rotation_euler", index=2, frame=_fr)
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.name = (
                    "Sol_" + o.name + "_virar")
            o.rotation_euler = (0, 0, 0)
            feitas.append(o.name)
            continue
        if tp == "leme_profundidade":
            for _fr, _ang in ((1, 0.0), (16, 14.0), (31, 0.0),
                              (46, -14.0), (61, 0.0)):
                o.rotation_euler = (0, math.radians(_ang), 0)
                o.keyframe_insert("rotation_euler", index=1, frame=_fr)
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.name = (
                    "Sol_" + o.name + "_inclinar")
            o.rotation_euler = (0, 0, 0)
            feitas.append(o.name)
            continue
        if tp == "porta_corredica":
            _x0 = o.location.x
            for _fr, _dx in ((1, 0.0), (31, 0.45), (61, 0.0)):
                o.location.x = _x0 + _dx
                o.keyframe_insert("location", index=0, frame=_fr)
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.name = (
                    "Sol_" + o.name + "_abrir")
            o.location.x = _x0
            feitas.append(o.name)
            continue
        if tp in ("perna", "cauda", "orelha", "cabeca"):
            # rodada 152: walk/idle simples sem rig. Perna balanca
            # +-16 graus com fases diagonais; cauda abana +-18;
            # orelha mexe +-10; cabeca olha pros lados +-15.
            if tp == "perna":
                _diag = ("Dianteira_Esquerda" in o.name
                         or "Traseira_Direita" in o.name
                         or o.name.endswith("Perna_Esquerda"))
                _fase = 1 if _diag else -1
                _amp, _suf = 16.0, "_andar"
                _eixo = 0 if o.get("sol_eixo_giro") == "X" else 1
            elif tp == "cauda":
                _fase, _amp, _suf, _eixo = 1, 18.0, "_abanar", 2
            elif tp == "orelha":
                _fase = 1 if "Esquerda" in o.name else -1
                _amp, _suf, _eixo = 10.0, "_mexer", 0
            else:
                _fase, _amp, _suf, _eixo = 1, 15.0, "_olhar", 2
            for _fr, _ang in ((1, 0.0), (16, _amp * _fase),
                              (31, 0.0), (46, -_amp * _fase),
                              (61, 0.0)):
                _rot = [0, 0, 0]
                _rot[_eixo] = math.radians(_ang)
                o.rotation_euler = _rot
                o.keyframe_insert("rotation_euler", index=_eixo,
                                  frame=_fr)
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.name = (
                    "Sol_" + o.name + _suf)
            o.rotation_euler = (0, 0, 0)
            feitas.append(o.name)
            continue
        if tp in ("tampa_notebook", "capa_livro", "baqueta",
                  "tubo_telescopio", "cabeca_ventilador"):
            # rodada 159
            if tp == "tampa_notebook":
                _eixo, _suf = 0, "_fechar"
                _angs = [0.0, 55.0, 0.0, 55.0, 0.0]
            elif tp == "capa_livro":
                _eixo, _suf = 2, "_abrir"
                _angs = [0.0, -70.0, 0.0, -70.0, 0.0]
            elif tp == "baqueta":
                _eixo, _suf = 1, "_tocar"
                _fase = 1 if o.name.endswith("_1") else -1
                _angs = [0.0, 18.0 * _fase, 0.0, -18.0 * _fase, 0.0]
            elif tp == "tubo_telescopio":
                _eixo, _suf = 1, "_mirar"
                _angs = [0.0, 10.0, 0.0, -10.0, 0.0]
            else:
                _eixo, _suf = 2, "_oscilar"
                _angs = [0.0, 25.0, 0.0, -25.0, 0.0]
            for _fr, _ang in zip((1, 16, 31, 46, 61), _angs):
                _rot = [0, 0, 0]
                _rot[_eixo] = math.radians(_ang)
                o.rotation_euler = _rot
                o.keyframe_insert("rotation_euler", index=_eixo,
                                  frame=_fr)
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.name = (
                    "Sol_" + o.name + _suf)
            o.rotation_euler = (0, 0, 0)
            feitas.append(o.name)
            continue
        if tp == "folha":
            # rodada 96: folha da impressora sai e volta
            _y0 = o.location.y
            for _fr, _dy in ((1, 0.0), (31, -0.09), (61, 0.0)):
                o.location.y = _y0 + _dy
                o.keyframe_insert("location", index=1, frame=_fr)
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.name = (
                    "Sol_" + o.name + "_imprimir")
            o.location.y = _y0
            feitas.append(o.name)
            continue
        if tp not in _EIXO:
            continue
        eixo = _EIXO[tp]
        # rotor de cauda gira no eixo lateral (Y), nao no vertical
        if o.name.startswith("Rotor_Cauda"):
            eixo = 1
        o.rotation_euler = (0, 0, 0)
        o.keyframe_insert("rotation_euler", index=eixo, frame=1)
        rot = [0, 0, 0]
        rot[eixo] = math.radians(360)
        o.rotation_euler = rot
        o.keyframe_insert("rotation_euler", index=eixo, frame=61)
        if o.animation_data and o.animation_data.action:
            o.animation_data.action.name = "Sol_" + o.name + "_giro"
            # interpolacao linear: giro constante, sem ease
            try:
                for fc in o.animation_data.action.fcurves:
                    for kp in fc.keyframe_points:
                        kp.interpolation = "LINEAR"
            except Exception:
                pass
        o.rotation_euler = (0, 0, 0)
        feitas.append(o.name)
    scene.frame_set(1)
    # rodada 154: lista final de animacoes nos extras da raiz
    _raiz = bpy.data.objects.get("Sol_" + tipo)
    if _raiz is not None:
        _raiz["sol_animacoes"] = sorted(
            a.name for a in bpy.data.actions
            if a.name.startswith("Sol_"))
    if feitas:
        print("ANIMACOES_OK", feitas)
    return feitas

BUILDERS = {"carro": build_carro, "cadeira": build_cadeira,
            "animal": build_animal, "objeto": build_objeto, "moto": build_moto,
            "aviao": build_aviao, "barco": build_barco, "bicicleta": build_bicicleta,
            "robo": build_robo, "dinossauro": build_dinossauro, "casa": build_casa,
            "arvore": build_arvore, "guitarra": build_guitarra,
            "caminhao": build_caminhao, "trem": build_trem,
            "helicoptero": build_helicoptero, "foguete": build_foguete,
            "sofa": build_sofa, "tenis": build_tenis,
            "drone": build_drone, "navio": build_navio,
            "mesa": build_mesa, "luminaria": build_luminaria,
            "predio": build_predio, "controle": build_controle,
            "celular": build_celular,
            "tv": build_tv, "notebook": build_notebook, "fone": build_fone,
            "geladeira": build_geladeira, "teclado": build_teclado,
            "planta": build_planta, "hamburguer": build_hamburguer,
            "castelo": build_castelo,
            "estante": build_estante, "cama": build_cama,
            "bateria": build_bateria, "pizza": build_pizza,
            "guarda_roupa": build_guarda_roupa,
            "fogao": build_fogao, "ventilador": build_ventilador,
            "skate": build_skate, "bola": build_bola,
            "mochila": build_mochila, "relogio": build_relogio,
            "microondas": build_microondas, "patinete": build_patinete,
            "mala": build_mala, "capacete": build_capacete,
            "garrafa": build_garrafa, "caneca": build_caneca,
            "guarda_chuva": build_guarda_chuva, "livro": build_livro,
            "chave": build_chave, "oculos": build_oculos,
            "chapeu": build_chapeu, "quadro": build_quadro,
            "relogio_parede": build_relogio_parede, "bota": build_bota,
            "camera": build_camera, "violino": build_violino,
            "panela": build_panela, "trompete": build_trompete,
            "cadeira_gamer": build_cadeira_gamer,
            "ar_condicionado": build_ar_condicionado,
            "maquina_lavar": build_maquina_lavar,
            "aspirador": build_aspirador, "halteres": build_halteres,
            # rodada 82: categorias novas
            "barraca": build_barraca, "fogueira": build_fogueira,
            "microfone": build_microfone, "saxofone": build_saxofone,
            "patins": build_patins,
            "carrinho_bebe": build_carrinho_bebe,
            # rodada 92: categorias finais
            "piano": build_piano, "computador": build_computador,
            "impressora": build_impressora, "chinelo": build_chinelo,
            "submarino": build_submarino, "esteira": build_esteira,
            # rodada 131
            "trator": build_trator, "empilhadeira": build_empilhadeira,
            # rodada 132
            "escavadeira": build_escavadeira,
            "guindaste": build_guindaste,
            # rodada 133
            "tanque_guerra": build_tanque_guerra,
            "canhao": build_canhao,
            # rodada 134
            "dragao": build_dragao, "unicornio": build_unicornio,
            # rodada 135
            "balao": build_balao, "paraquedas": build_paraquedas,
            # rodada 136
            "prancha_surf": build_prancha_surf,
            "caiaque": build_caiaque, "jetski": build_jetski,
            # rodada 138
            "espada": build_espada, "escudo": build_escudo,
            "machado": build_machado, "picareta": build_picareta,
            # rodada 139
            "satelite": build_satelite,
            "telescopio": build_telescopio, "globo": build_globo,
            # rodada 191
            "bau": build_bau, "barril": build_barril,
            # rodada 192
            "semaforo": build_semaforo, "hidrante": build_hidrante}
_marca("inicio_builder")
(build_moto_custom if CUSTOM else BUILDERS.get(tipo, build_objeto))()
_marca("builder")
# silhouette-aspect fidelity: widen/narrow + counter-scale height
# toward the photo's measured aspect (vehicles already measure
# wheelbase/cabin; distorting them would oval the wheels)
_BASE_ASPECT = {"animal": 1.30, "dinossauro": 1.75, "casa": 1.05,
                "arvore": 0.80, "guitarra": 0.40, "cadeira": 0.60,
                "robo": 0.62, "objeto": 1.0, "barco": 1.05,
                "aviao": 1.95, "foguete": 0.42, "sofa": 1.55,
                "helicoptero": 1.85, "drone": 1.80, "navio": 1.90,
                "mesa": 1.45, "luminaria": 0.65, "predio": 0.60,
                "controle": 1.55, "celular": 0.45,
                "tv": 1.35, "notebook": 1.25, "fone": 1.05,
                "geladeira": 0.50, "teclado": 1.85, "planta": 0.85,
                "hamburguer": 1.45, "castelo": 1.05,
                "estante": 0.81, "cama": 1.65, "bateria": 1.35,
                "pizza": 1.55, "guarda_roupa": 0.85, "fogao": 0.85,
                "ventilador": 0.72, "skate": 2.6, "bola": 1.0,
                "mochila": 0.72, "relogio": 0.85, "microondas": 1.6,
                "patinete": 1.15, "mala": 0.62, "capacete": 1.1,
                "garrafa": 0.36, "caneca": 1.25,
                # rodada 75: aspecto base das categorias novas
                "trompete": 1.65, "cadeira_gamer": 0.72,
                "ar_condicionado": 2.45, "maquina_lavar": 0.68,
                "aspirador": 1.25, "halteres": 1.95,
                "quadro": 1.30, "relogio_parede": 1.0,
                "bota": 0.95, "camera": 1.35, "violino": 0.62,
                "panela": 1.25,
                # rodada 82
                "barraca": 1.15, "fogueira": 0.85, "microfone": 0.38,
                "saxofone": 0.80, "patins": 1.20,
                "carrinho_bebe": 1.55,
                # rodada 92
                # rodada 94: aspecto base medido nos desenhos
                # (chinelo de um pe asp 0,49 nao pode estreitar
                # o par; piano/submarino/esteira sem clamp)
                "piano": 1.25, "computador": 1.15,
                "impressora": 1.05, "chinelo": 0.55,
                "submarino": 1.65, "esteira": 1.35}
if tipo in _BASE_ASPECT and MED.get("aspect") and not CUSTOM:
    _f = clamp((MED["aspect"] / _BASE_ASPECT[tipo]) ** 0.5, 0.84, 1.20)
    if abs(_f - 1) > 0.03:
        for _o in list(bpy.context.scene.objects):
            if _o.type == "MESH":
                scale_about(_o, (0, 0, 0), (_f, 1.0, 1.0 / (_f ** 0.55)))
# rodada 61: pose do animal (detalhes.pose/texto) deformando as
# pecas juntas: sentado = traseira desce + patas de tras dobram
# pra frente; deitado = corpo baixa (patas sob o corpo); costas
# = gira 180. So animal quadrupede (ave/peixe/cavalo intactos).
_POSE_ANIMAL = (COLORS.get("pose") or DET.get("pose") or "")
if (tipo == "animal" and SUB not in ("ave", "peixe", "cavalo")
        and _POSE_ANIMAL in ("sentado", "deitado", "costas")):
    def _pose_animal(x, y, z):
        if _POSE_ANIMAL == "costas":
            return (-x, -y, z)
        if _POSE_ANIMAL == "deitado":
            return (x * 1.04, y, z * (0.72 if x > 0.55 else 0.42))
        # sentado
        if x < 0.15:
            z = z - (0.15 - x) * 0.55
        if x < -0.15 and z < 0.55:
            x = x + (0.55 - z) * 0.75
            z = max(z * 0.45, 0.03)
        return (x, y, max(z, 0.02))
    for _o in list(bpy.context.scene.objects):
        if _o.type != "MESH":
            continue
        _inv = _o.matrix_world.inverted()
        for _v in _o.data.vertices:
            _w = _o.matrix_world @ _v.co
            _v.co = _inv @ _Vector(_pose_animal(_w.x, _w.y, _w.z))
        _o.data.update()
    print("POSE_ANIMAL_OK", _POSE_ANIMAL)
apply_pending()
_marca("apply_pending")
preparar_para_jogo()
_marca("preparar_jogo")
animacoes_jogo()
_marca("animacoes")

if preview and os.environ.get("SOL_NO_PREVIEW") != "1":
    from previa_estudio import render_studio
    angles = {"carro": (48, 0.30), "moto": (40, 0.28), "bicicleta": (40, 0.30),
              "animal": (40, 0.32), "dinossauro": (42, 0.34), "aviao": (48, 0.45),
              "barco": (44, 0.38), "casa": (26, 0.28), "arvore": (18, 0.24),
              "guitarra": (16, 0.22), "robo": (20, 0.26), "cadeira": (30, 0.32),
              "objeto": (32, 0.32), "caminhao": (42, 0.30),
              "trem": (40, 0.30), "helicoptero": (44, 0.38),
              "foguete": (24, 0.26), "sofa": (30, 0.34),
              "tenis": (42, 0.34), "drone": (38, 0.42),
              "navio": (42, 0.30), "mesa": (34, 0.36),
              "luminaria": (22, 0.26), "predio": (30, 0.30),
              "controle": (26, 0.38), "celular": (24, 0.26),
              "tv": (24, 0.30), "notebook": (34, 0.42), "fone": (28, 0.32),
              "geladeira": (26, 0.28), "teclado": (36, 0.44),
              "planta": (24, 0.30), "hamburguer": (30, 0.40),
              "castelo": (28, 0.30), "estante": (24, 0.26),
              "cama": (36, 0.40), "bateria": (28, 0.34),
              "pizza": (30, 0.62), "guarda_roupa": (24, 0.26),
              "fogao": (28, 0.34), "ventilador": (20, 0.28),
              "microondas": (26, 0.30), "patinete": (42, 0.30),
              "mala": (28, 0.30), "capacete": (36, 0.34),
              "garrafa": (24, 0.30), "caneca": (34, 0.40),
              "skate": (42, 0.34), "bola": (24, 0.34),
              "mochila": (28, 0.30), "relogio": (24, 0.38),
              # rodada 67: categorias de parede/frente mais
              # frontais (ponteiros/paisagem/lente leem melhor)
              "quadro": (20, 0.20), "relogio_parede": (16, 0.18),
              "bota": (40, 0.30), "camera": (26, 0.26),
              "violino": (26, 0.28), "panela": (32, 0.40),
              "trompete": (30, 0.30), "cadeira_gamer": (26, 0.26),
              "ar_condicionado": (20, 0.22),
              "maquina_lavar": (24, 0.28), "aspirador": (36, 0.34),
              "halteres": (34, 0.38),
              # rodada 82
              "barraca": (32, 0.30), "fogueira": (28, 0.34),
              "microfone": (24, 0.28), "saxofone": (30, 0.30),
              "patins": (40, 0.32), "carrinho_bebe": (36, 0.32),
              # rodada 92
              "piano": (38, 0.34), "computador": (26, 0.30),
              "impressora": (28, 0.34), "chinelo": (36, 0.48),
              "submarino": (36, 0.30), "esteira": (-42, 0.34),
              # rodada 131
              "trator": (42, 0.30), "empilhadeira": (38, 0.32),
              "escavadeira": (40, 0.30), "guindaste": (36, 0.30),
              "tanque_guerra": (42, 0.30), "canhao": (40, 0.32),
              "dragao": (40, 0.34), "unicornio": (40, 0.32),
              "balao": (30, 0.30), "paraquedas": (34, 0.34),
              "prancha_surf": (24, 0.26), "caiaque": (42, 0.38),
              "jetski": (42, 0.32),
              "espada": (26, 0.30),
              "escudo": (22, 0.26), "machado": (36, 0.32),
              "picareta": (30, 0.32),
              "satelite": (34, 0.30),
              "telescopio": (40, 0.34), "globo": (24, 0.28)}
    az, elev = angles.get(tipo, (32, 0.32))
    if CUSTOM:  # site illustration: side 3/4, dark blue mirrored studio
        # rodada 12: 960x676 -> 864x608 (render -1.3s, same look at
        # Discord size; custom was the slowest preview)
        render_studio(preview, azimuth=16, elevation=0.14, res_x=864,
                      res_y=608, target_frac=0.46, theme="azul", zoom=0.90)
    else:
        # tall thin models (celular/guitarra/predio) cropped at the
        # default zoom: pull back a little for those categories
        # rodada 25: categorias pequenas/finas (celular, controle,
        # fone, hamburguer) saiam pequenas no quadro pelo raio da
        # esfera envolvente; zoom mais perto pra elas
        # rodada 48: skate (longo) e garrafa (alta) cortavam nas
        # bordas com o zoom perto 0,80; patinete idem no 0,92
        _zoom = 1.12 if tipo in ("guitarra", "predio", "luminaria",
                                 "foguete", "geladeira", "estante",
                                 "guarda_roupa") else (
            1.02 if tipo in ("skate", "garrafa", "patinete") else (
            # rodada 67: quadro/bota ocupavam so 0,41-0,42 do
            # semi-quadro (medido PREVIEW_FIT); zoom mais perto
            # rodada 88: sax/patins/carrinho ocupavam dev
            # 0,428-0,448 do semi-quadro; zoom mais perto
            # rodada 97: piano/impressora dev 0,410-0,420 e
            # computador/submarino 0,429-0,431 (padrao 0,454+)
            0.84 if tipo in ("piano", "impressora") else (
            0.86 if tipo in ("quadro", "bota", "saxofone",
                             "patins", "carrinho_bebe",
                             "computador", "submarino") else (
            0.80 if tipo in ("celular", "controle", "fone",
                             "hamburguer", "bola", "relogio",
                             "caneca", "capacete", "camera",
                             "relogio_parede", "panela", "trompete",
                             "halteres", "microfone",
                             "fogueira", "espada", "escudo",
                             "machado", "picareta", "globo") else 0.92))))
        # rodada 58: 720->640; rodada 78: 640->576 (-19% pixels,
        # previa -1,4/-1,6s carro/panela, MAE 2,1-2,6/255 vs
        # base redimensionada; sem denoise MAE 48-53 rejeitado,
        # bounces0 MAE ~7 rejeitado, sem fast-GI mais lento)
        render_studio(preview, azimuth=az, elevation=elev, res_x=576,
                      res_y=576, zoom=_zoom)

_marca("previa")

# ---- rodada 154: exportacao limpa ----
# Materiais duplicados (pmat chamado varias vezes com mesmo nome/
# cor: ArCondTremCor.001 etc.) viram um so; malha ganha o nome do
# objeto; nenhum nome com sufixo .001 sai no .glb.
def _limpar_exportacao():
    def _chave_mat(m):
        try:
            _bsdf = next(n for n in m.node_tree.nodes
                         if n.type == "BSDF_PRINCIPLED")
            _imgs = tuple(sorted(
                n.image.name for n in m.node_tree.nodes
                if n.type == "TEX_IMAGE" and n.image))
            return (tuple(round(v, 3) for v in
                          _bsdf.inputs["Base Color"].default_value),
                    round(_bsdf.inputs["Roughness"].default_value, 3),
                    round(_bsdf.inputs["Metallic"].default_value, 3),
                    _imgs)
        except Exception:
            return (m.name,)
    _canon = {}
    _trocas = 0
    for _o in bpy.context.scene.objects:
        if _o.type != "MESH":
            continue
        for _slot in _o.material_slots:
            _m = _slot.material
            if not _m:
                continue
            _k = _chave_mat(_m)
            if _k in _canon:
                if _canon[_k] is not _m:
                    _slot.material = _canon[_k]
                    _trocas += 1
            else:
                _canon[_k] = _m
    for _m in list(bpy.data.materials):
        if _m.users == 0:
            bpy.data.materials.remove(_m)
    # renomeia sem .001 (duas passadas pra nao colidir)
    for _mesh in list(bpy.data.meshes):
        if _mesh.users == 0:  # orfa de join: colidia no rename
            bpy.data.meshes.remove(_mesh)
    for _colecao in (bpy.data.materials, bpy.data.meshes):
        _finais = []
        _vistos = set()
        for _item in _colecao:
            _bn = _re.sub(r"\.\d{3}$", "", _item.name)
            _nome, _n = _bn, 2
            while _nome in _vistos:
                _nome = "%s_%d" % (_bn, _n)
                _n += 1
            _vistos.add(_nome)
            _finais.append((_item, _nome))
        for _i, (_item, _nome) in enumerate(_finais):
            _item.name = "__tmp_exp_%d" % _i
        for _item, _nome in _finais:
            _item.name = _nome
    # nomes de objeto com .001 no meio (material duplicado)
    _vistos_o = set()
    _finais_o = []
    for _o in bpy.context.scene.objects:
        _bn = _re.sub(r"\.\d{3}(?=_|$)", "", _o.name)
        _nome, _n = _bn, 2
        while _nome in _vistos_o:
            _nome = "%s_%d" % (_bn, _n)
            _n += 1
        _vistos_o.add(_nome)
        _finais_o.append((_o, _nome))
    for _i, (_o, _nome) in enumerate(_finais_o):
        _o.name = "__tmp_obj_%d" % _i
    for _o, _nome in _finais_o:
        _o.name = _nome
    _malhas = [_o for _o in bpy.context.scene.objects
               if _o.type == "MESH"]
    for _o in _malhas:
        if _o.data.users > 1:  # malha compartilhada: exporter
            _o.data = _o.data.copy()  # criava nome .001
    for _i, _o in enumerate(_malhas):  # duas passadas: o nome
        _o.data.name = "__tmp_malha_%d" % _i  # alvo pode estar
    for _o in _malhas:  # ocupado por outra malha
        _o.data.name = _o.name
    if os.environ.get("SOL_DEBUG_EXPORT"):
        for _o in bpy.context.scene.objects:
            if _o.type == "MESH":
                print("DBG_OBJ", _o.name, "| data", _o.data.name,
                      "users", _o.data.users)
        print("DBG_MESHES", [m.name for m in bpy.data.meshes])
    # rodada 160: solda vertices duplicados (costuras das
    # primitivas/bevel) sem mudar a forma -- .glb menor
    import bmesh as _bmesh
    _verts_antes = 0
    _verts_depois = 0
    for _o in bpy.context.scene.objects:
        if _o.type != "MESH":
            continue
        _verts_antes += len(_o.data.vertices)
        _bm = _bmesh.new()
        _bm.from_mesh(_o.data)
        _bmesh.ops.remove_doubles(_bm, verts=_bm.verts, dist=0.00005)
        _bmesh.ops.dissolve_degenerate(_bm, edges=_bm.edges,
                                       dist=0.00005)
        # faces coplanares (bevel/tampa de primitiva) viram uma so
        _bmesh.ops.dissolve_limit(
            _bm, angle_limit=math.radians(3.0),
            use_dissolve_boundaries=False, verts=_bm.verts,
            edges=_bm.edges)
        _bm.to_mesh(_o.data)
        _bm.free()
        _o.data.update()
        _verts_depois += len(_o.data.vertices)
    print("EXPORT_SOLDA verts", _verts_antes, "->", _verts_depois)
    print("EXPORT_LIMPO trocas_material", _trocas,
          "materiais", len(bpy.data.materials))

_limpar_exportacao()
bpy.ops.object.select_all(action="SELECT")
try:
    bpy.ops.export_scene.gltf(filepath=out, export_format="GLB",
                              export_extras=True,
                              export_animations=True,
                              export_animation_mode="ACTIONS")
except TypeError:
    bpy.ops.export_scene.gltf(filepath=out, export_format="GLB",
                              export_extras=True)
_marca("export")
print("TEMPOS", tipo, _TEMPOS)
print("GLB_EXPORTED", tipo, out)
# LOD OPCIONAL (rodada 20; rodada 156: automatico por tamanho).
# SOL_LOD=1 gera -lod.glb (~30% dos tris); SOL_LOD=auto gera so se
# o modelo passa de 20k tris e, acima de 40k, tambem -lod2.glb
# (~10%); SOL_LOD=2 forca os dois. Padrao desligado: a entrega
# atual (poller/site/MCP) so conhece o .glb principal e nao pode
# quebrar nem atrasar por arquivo extra. Pivos/animacoes/extras
# vao junto (export com animacoes); raiz ganha sol_lod_nivel.
_sol_lod = os.environ.get("SOL_LOD", "")
if _sol_lod in ("1", "2", "auto") and out.endswith(".glb"):
    _tris_antes = sum(max(0, len(_p.vertices) - 2)
                      for _o in bpy.context.scene.objects
                      if _o.type == "MESH"
                      for _p in _o.data.polygons)
    _niveis = []
    if _sol_lod == "1":
        _niveis = [(1, 0.30)]
    elif _sol_lod == "2":
        _niveis = [(1, 0.30), (2, 0.10)]
    elif _tris_antes > 40000:
        _niveis = [(1, 0.30), (2, 0.10)]
    elif _tris_antes > 20000:
        _niveis = [(1, 0.30)]
    _raiz_lod = bpy.data.objects.get("Sol_" + tipo)
    for _nivel, _alvo in _niveis:
        _mods = []
        for _o in bpy.context.scene.objects:
            if _o.type == "MESH" and len(_o.data.polygons) > 150:
                _md = _o.modifiers.new("lod", "DECIMATE")
                # malha grande decima um pouco mais que a pequena
                _md.ratio = max(0.05, min(0.6, _alvo * (
                    0.8 if len(_o.data.polygons) > 4000 else 1.15)))
                _mods.append((_o, _md))
        if _raiz_lod is not None:
            _raiz_lod["sol_lod_nivel"] = _nivel
            _raiz_lod["sol_lod_tris_alvo"] = int(_tris_antes * _alvo)
        _suf = "-lod.glb" if _nivel == 1 else "-lod2.glb"
        bpy.ops.export_scene.gltf(filepath=out[:-4] + _suf,
                                  export_format="GLB",
                                  export_extras=True,
                                  export_animations=True,
                                  export_animation_mode="ACTIONS",
                                  export_apply=True)
        for _o, _md in _mods:
            _o.modifiers.remove(_md)
        print("LOD_EXPORTED", out[:-4] + _suf, "nivel", _nivel,
              "tris_antes", _tris_antes)
    if _raiz_lod is not None and "sol_lod_nivel" in _raiz_lod:
        del _raiz_lod["sol_lod_nivel"]
        del _raiz_lod["sol_lod_tris_alvo"]
