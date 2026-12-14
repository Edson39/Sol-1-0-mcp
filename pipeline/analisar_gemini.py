#!/usr/bin/env python3
"""Analise por IA de visao (Gemini) pro gerador Sol -- pos-rodada 100.

Edson pediu: "botar uma ia pra analisar a imagem e ela fala oq e e
manda fazer". Este modulo manda a foto ORIGINAL pro Gemini (visao),
pede JSON estrito no formato que o pipeline ja consome e funde o
resultado na analise por regras do extrair_cores.py:

- categoria/subtipo/confianca/descricao vem da IA (validada contra
  as categorias do pipeline; fora da lista cai pra mais proxima)
- cores por peca da IA (hex) sobrescrevem so chaves de `pecas` que
  o builder da categoria ja usa, convertidas pra RGB linear
- se a categoria da IA difere da das regras, medidas/pecas/detalhes
  sao recalculados pra categoria nova (measure do extrair_cores)
- qualquer falha (sem chave, timeout ~15s, limite, JSON invalido)
  devolve a analise por regras intacta: nunca quebra, sempre gera

Credencial: NUNCA neste arquivo. Local/Discord usa o cofre
(custom.gemini, surrogate via dynamic_credentials, header
x-goog-api-key). No pacote MCP/Render, suporte opcional via variavel
de ambiente GEMINI_API_KEY (sem valor no repo; quem deploya define).

Uso CLI:
  analisar_gemini.py <imagem_original> <cut.png> <cores.json>
      funde IA no cores.json (gerado antes pelo extrair_cores)
  analisar_gemini.py --so-ia <imagem>
      imprime so o JSON validado da IA (teste)
  analisar_gemini.py --texto "descricao"
      IA classifica uma descricao em texto (Sol 1.0/MCP)
Desligar: SOL_SEM_GEMINI=1. Modelo: SOL_GEMINI_MODEL (padrao
gemini-3.5-flash-lite). Timeout: SOL_GEMINI_TIMEOUT (padrao 15s).
"""
import base64
import hashlib
import difflib
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request

HOST = "generativelanguage.googleapis.com"
# gemini-3.5-flash-lite aposentado p/ novos usuarios (404 medido em
# 2026-12-14; a propria API recomenda o 3.5-flash-lite)
MODELO_PADRAO = "gemini-3.5-flash-lite"
# rodada 106: versao do prompt entra na chave do cache; mudou o
# prompt, sobe a versao e o cache velho nao e reaproveitado
PROMPT_VERSION = "v4-rodada196"

CATEGORIAS = [
    "humano", "carro", "moto", "cadeira", "animal", "aviao", "barco",
    "bicicleta", "robo", "dinossauro", "casa", "arvore", "guitarra",
    "objeto", "caminhao", "trem", "helicoptero", "foguete", "sofa",
    "tenis", "drone", "navio", "mesa", "luminaria", "predio",
    "controle", "celular", "tv", "notebook", "fone", "geladeira",
    "teclado", "planta", "hamburguer", "castelo", "estante", "cama",
    "bateria", "pizza", "guarda_roupa", "fogao", "ventilador",
    "skate", "bola", "mochila", "relogio", "microondas", "patinete",
    "mala", "capacete", "garrafa", "caneca", "guarda_chuva", "livro",
    "chave", "oculos", "chapeu", "quadro", "relogio_parede", "bota",
    "camera", "violino", "panela", "trompete", "cadeira_gamer",
    "ar_condicionado", "maquina_lavar", "aspirador", "halteres",
    "barraca", "fogueira", "microfone", "saxofone", "patins",
    "carrinho_bebe", "piano", "computador", "impressora", "chinelo",
    "submarino", "esteira",
    # rodada 131
    "trator", "empilhadeira",
    # rodada 132
    "escavadeira", "guindaste",
    # rodada 133
    "tanque_guerra", "canhao",
    # rodada 134
    "dragao", "unicornio",
    # rodada 135
    "balao", "paraquedas",
    # rodada 136
    "prancha_surf", "caiaque", "jetski",
    # rodada 138
    "espada", "escudo", "machado", "picareta",
    # rodada 139
    "satelite", "telescopio", "globo",
    # rodadas 191-192
    "bau", "barril", "semaforo", "hidrante",
]

# sinonimos que a IA pode devolver -> categoria do pipeline
SINONIMOS = {
    "pessoa": "humano", "homem": "humano", "mulher": "humano",
    "personagem": "humano", "cachorro": "animal", "gato": "animal",
    "passaro": "animal", "peixe": "animal", "cavalo": "animal",
    "onibus": "caminhao", "violao": "guitarra", "monitor": "tv",
    "smartphone": "celular", "telefone": "celular",
    "motocicleta": "moto", "bike": "bicicleta",
    "quadricoptero": "drone", "veleiro": "barco", "lancha": "barco",
    "cargueiro": "navio", "flor": "planta", "arvorezinha": "planta",
    "sandalias": "chinelo", "sandalia": "chinelo", "havaianas": "chinelo",
    "pc": "computador", "desktop": "computador",
    "headphone": "fone", "headset": "fone", "oculos_de_sol": "oculos",
    "bone": "chapeu", "geladeira_duplex": "geladeira",
    "micro_ondas": "microondas", "arcondicionado": "ar_condicionado",
    "maquina_de_lavar": "maquina_lavar", "carrinho_de_bebe": "carrinho_bebe",
    "guarda_roupas": "guarda_roupa", "piano_de_cauda": "piano",
    "relogio_de_parede": "relogio_parede", "cadeira_de_escritorio": "cadeira_gamer",
    "controle_de_videogame": "controle", "joystick": "controle",
    "tenis_de_corrida": "tenis", "bota_de_cano": "bota",
    # rodada 131
    "trator_agricola": "trator", "empilhadeira_eletrica": "empilhadeira",
    "forklift": "empilhadeira", "tractor": "trator",
    # rodada 132
    "retroescavadeira": "escavadeira", "pa_mecanica": "escavadeira",
    "grua": "guindaste", "munck": "guindaste",
    # rodada 133 (tanque sozinho = tanque_guerra no contexto 3D;
    # caixa d'agua continua objeto pelas regras/IA)
    "tanque_de_guerra": "tanque_guerra", "blindado": "tanque_guerra",
    "canhao_de_guerra": "canhao", "artilharia": "canhao",
    # rodada 134
    "dragon": "dragao", "unicorn": "unicornio",
    # rodada 135
    "balao_de_ar_quente": "balao", "parapente": "paraquedas",
    "parachute": "paraquedas",
    # rodada 136
    "prancha_de_surf": "prancha_surf", "surfboard": "prancha_surf",
    "kayak": "caiaque", "jet_ski": "jetski", "moto_aquatica": "jetski",
    # rodada 138
    "sword": "espada", "katana": "espada", "shield": "escudo",
    "axe": "machado", "machado_de_guerra": "machado",
    "pickaxe": "picareta",
    # rodada 139
    "satellite": "satelite", "telescope": "telescopio",
    "globo_terrestre": "globo", "globe": "globo",
    # rodadas 191-192 (bau de caminhao continua caminhao: a IA
    # devolve caminhao nesse caso; aqui so o bau-objeto)
    "bau_de_tesouro": "bau", "bau_do_tesouro": "bau",
    "treasure_chest": "bau", "chest": "bau", "cofre_antigo": "bau",
    "barril_de_madeira": "barril", "tonel": "barril",
    "barrel": "barril", "tambor_de_oleo": "barril",
    "semaforo_de_transito": "semaforo",
    "sinal_de_transito": "semaforo", "farol_de_transito": "semaforo",
    "traffic_light": "semaforo",
    "hidrante_de_incendio": "hidrante", "fire_hydrant": "hidrante",
}

# subtipos que os builders conhecem (fora da lista = descartado)
SUBTIPOS = {
    "carro": {"seda", "hatch", "suv", "picape", "esportivo",
              # rodada 137
              "ambulancia", "viatura", "taxi", "van"},
    "caminhao": {"bau", "onibus"},
    "trem": {"trem", "metro"},
    "moto": {"street", "naked", "esportiva", "custom", "trail",
             "cross", "scooter"},
    "animal": {"cao", "felino", "ave", "peixe", "cavalo"},
    "dragao": {"padrao"}, "unicornio": {"padrao"},
    "casa": {"terrea", "sobrado"},
    "aviao": {"comercial", "caca"},
    "barco": {"veleiro", "lancha"},
    "guitarra": {"violao", "eletrica"},
    "navio": {"navio", "cargueiro"},
    "mesa": {"redonda", "retangular"},
    "luminaria": {"mesa", "chao"},
    "tv": {"tv", "monitor"},
    "geladeira": {"duplex", "side_by_side"},
    "teclado": {"teclado", "piano"},
    "planta": {"planta", "flor"},
    "cama": {"solteiro", "casal"},
    "objeto": {"redondo", "largo", "alto"},
    # rodada 197
    "bau": {"padrao", "tesouro"}, "barril": {"padrao", "metal"},
    "semaforo": {"padrao", "pedestre"},
    "hidrante": {"padrao"},
    "humano": {"padrao"},
}
# moto street e o classico do builder como "naked" nas regras
SUBTIPO_ALIAS = {("moto", "street"): "naked"}

PADROES = {"liso", "listras_h", "listras_v", "dois_tons", "manchas"}
POSES = {"em_pe", "sentado", "deitado", "costas", "perfil"}
# pose no formato que os builders leem (detalhes.pose)
POSE_PIPELINE = {"em_pe": "em_pe_ou_perfil", "perfil": "em_pe_ou_perfil",
                 "sentado": "sentado", "deitado": "deitado",
                 "costas": "costas"}

# rodada 101: acessorios que a IA ve viram peca no builder.
# nome IA -> (flag, chave_cor, extras) nas chaves que
# personalizar_humano.py / montar_objeto.py ja leem. Fora da
# lista = descartado (builder nao tem a peca; nao inventar flag).
ACESSORIOS_HUMANO = {
    "bone": ("hat", "hat_color", {"hat_style": "bone"}),
    "chapeu": ("hat", "hat_color", {"hat_style": "chapeu"}),
    "oculos": ("glasses", "glasses_color", {}),
    "oculos_de_sol": ("glasses", "glasses_color",
                      {"glasses_style": "sol"}),
    "oculos_escuros": ("glasses", "glasses_color",
                       {"glasses_style": "sol"}),
    "barba": ("beard", "beard_color", {}),
    "mochila": ("mochila", "mochila_cor", {}),
    "gravata": ("gravata", "gravata_cor", {}),
    "cachecol": ("cachecol", "cachecol_cor", {}),
    "luva": ("luva", "luva_cor", {}),
    "luvas": ("luva", "luva_cor", {}),
    "relogio": ("relogio", "relogio_cor", {}),
    "pulseira": ("pulseira", "pulseira_cor", {}),
    "brinco": ("brinco", None, {}),
    "brincos": ("brinco", None, {}),
    "corrente": ("chain", None, {}),
    "colar": ("chain", None, {}),
}
ACESSORIOS_ANIMAL = {
    "coleira": ("collar", "collar_color", {}),
    # rodada 170: acessorios pet que o builder ganhou na 168
    "peitoral": ("peitoral", "peitoral_cor", {}),
    "bandana": ("bandana", "bandana_cor", {}),
    "roupa_pet": ("roupa_pet", "roupa_pet_cor", {}),
    "roupa": ("roupa_pet", "roupa_pet_cor", {}),
    "camiseta_pet": ("roupa_pet", "roupa_pet_cor", {}),
}

# rodada 102: contagem de pecas que a IA consegue contar na foto.
# chave -> (min, max) aceito; fora da faixa = descartado (contagem
# absurda da IA nao quebra o molde). Builder le detalhes.contagens.
# rodada 103: material/acabamento que a IA ve na foto
MATERIAIS = {"plastico", "metal", "madeira", "tecido", "couro",
             "borracha", "vidro", "ceramica"}
ACABAMENTOS = {"fosco", "brilhante", "metalico", "transparente"}

# rodada 109: a IA nomeia a peca do jeito dela ("vidros",
# "helice", "pneus"); o builder le outra chave ("vidro",
# "rotor", "rodas"). Sinonimo so vale se a chave destino e
# lida por algum builder (PECAS_BUILDER) -- nao inventa chave.
SINONIMOS_PECAS = {
    "vidros": "vidro", "janelas": "janela", "pneus": "rodas",
    "pneu": "rodas", "farois": "farol", "lanternas": "lanterna",
    "para_choque": "parachoque", "helice": "rotor",
    "helices": "rotor", "propeler": "rotor", "asas": "asa",
    "paredes": "parede", "portas": "porta", "folhas": "copa",
    "orelhas": "orelha", "patas": "pata", "guidon": "guidao",
    "assento_moto": "banco", "selim_moto": "banco",
    "detalhe_cor": "acento", "base": "base_peca",
    "topo": "topo_peca", "tela": "display", "ecra": "display",
    "cabine_carro": "vidro", "capo": "carroceria",
    "porta_malas": "carroceria", "retrovisor": "carroceria",
    "retrovisores": "carroceria", "escapamentos": "escapamento",
    "rodas_dianteiras": "rodas", "rodas_traseiras": "rodas",
}
# chaves de pecas que montar_objeto.py le via pmat (levantado
# por grep); cor da IA pode criar a chave mesmo se a medida das
# regras nao amostrou aquela peca
PECAS_BUILDER = {
    "acento", "aleta", "alface", "almofada", "analogico",
    "antena_ponta", "arco", "aro", "asa", "assento", "banco",
    "bandeira", "barriga", "base", "base_peca", "bau", "bico",
    "bolso", "braco", "bulbo", "cabeca", "cabedal", "cabine",
    "caixa", "camera", "carne", "carroceria", "casco", "cauda",
    "cesta", "chamine", "cobertura", "colcha", "concha", "copa",
    "corpo", "crina", "cupula", "deck", "detalhe_tenis",
    "display", "encosto", "escala", "espelho", "faixa", "farol",
    "flor", "focinho", "folha", "fruta", "fuselagem", "gomo",
    "grade", "grafismo", "guidao", "haste", "janela",
    "janela_acesa", "lanterna", "lencol", "lente", "livro",
    "madeira", "massa", "mastro", "moldura", "molho",
    "mostrador", "motor", "olho", "orelha", "pa", "painel",
    "pao", "parachoque", "paralama", "parede", "pata", "pe",
    "pele", "perna", "pernas", "placa", "porta", "prato",
    "pulseira", "puxador", "quadro", "queijo", "rabo", "rotor",
    "rotulo", "sela", "selim", "shape", "sola", "superestrutura",
    "tampa", "tampo", "teclas", "telhado", "teto", "tomate",
    "topo_peca", "torso", "travesseiro", "tronco", "vaso",
    "vela", "vidro", "viseira",
    # amostradas pelo measure e lidas fora do pmat
    "tanque", "carenagem", "rodas", "escapamento", "padrao",
}

CONTAGENS = {
    "rotores": (3, 8),          # drone (4 padrao, 6 hexa, 8 octo)
    "andares": (2, 15),         # predio
    "janelas_por_andar": (2, 6),  # predio, fachada
    "motores": (1, 4),          # aviao comercial (2 ou 4)
    "rodas": (2, 10),           # registrado; builder usa quando couber
    "portas": (2, 5),           # carro (registrado)
}


def _norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode(
        "ascii", "ignore").decode().lower().strip()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def categoria_valida(bruta):
    """Categoria da IA -> categoria do pipeline ou None."""
    c = _norm(bruta)
    if c in CATEGORIAS:
        return c
    if c in SINONIMOS:
        return SINONIMOS[c]
    perto = difflib.get_close_matches(c, CATEGORIAS, n=1, cutoff=0.72)
    return perto[0] if perto else None


def hex_para_linear(h):
    """'#rrggbb' (sRGB) -> [r,g,b] linear, formato do pipeline."""
    if not isinstance(h, str):
        return None
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", h.strip())
    if not m:
        return None
    v = int(m.group(1), 16)
    out = []
    for shift in (16, 8, 0):
        c = ((v >> shift) & 255) / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return [round(x, 4) for x in out]


def _validar_contagens(bruto):
    out = {}
    if not isinstance(bruto, dict):
        return out
    for chave, (lo, hi) in CONTAGENS.items():
        try:
            n = int(bruto.get(chave))
        except (TypeError, ValueError):
            continue
        if lo <= n <= hi:
            out[chave] = n
    return out


# rodada 137: servico dito como categoria vira carro+subtipo
SUBTIPO_CATEGORIA = {"ambulancia": "ambulancia", "viatura": "viatura",
                     "taxi": "taxi", "van": "van",
                     "carro_de_policia": "viatura",
                     "policia": "viatura"}


def validar(bruto):
    """JSON bruto da IA -> dict limpo ou None se inutilizavel."""
    if not isinstance(bruto, dict):
        return None
    _bruta = _norm(bruto.get("categoria") or bruto.get("tipo"))
    tipo = categoria_valida(bruto.get("categoria") or bruto.get("tipo"))
    if _bruta in SUBTIPO_CATEGORIA:
        tipo = "carro"
        bruto = dict(bruto, subtipo=SUBTIPO_CATEGORIA[_bruta])
    if not tipo:
        return None
    conf = bruto.get("confianca")
    try:
        conf = float(conf)
    except (TypeError, ValueError):
        conf = 0.8
    conf = max(0.05, min(0.99, conf))
    subtipo = _norm(bruto.get("subtipo"))
    subtipo = SUBTIPO_ALIAS.get((tipo, subtipo), subtipo)
    if subtipo not in SUBTIPOS.get(tipo, {"padrao"}):
        subtipo = None
    cores = {}
    for chave, valor in (bruto.get("cores") or {}).items():
        lin = hex_para_linear(valor)
        if lin:
            cores[_norm(chave)] = lin
    pecas = {}
    for chave, valor in (bruto.get("pecas") or {}).items():
        lin = hex_para_linear(valor)
        if lin:
            pecas[_norm(chave)] = lin
    padrao = bruto.get("padrao") or {}
    if isinstance(padrao, str):
        padrao = {"tipo": padrao}
    padrao_tipo = _norm(padrao.get("tipo"))
    pose = _norm(bruto.get("pose"))
    # rodada 101: acessorios [{nome, cor}] ou ["bone", ...]
    acessorios = {}
    bruto_ac = bruto.get("acessorios") or []
    if isinstance(bruto_ac, dict):
        bruto_ac = [{"nome": k, "cor": v} for k, v in bruto_ac.items()]
    for item in bruto_ac if isinstance(bruto_ac, list) else []:
        if isinstance(item, str):
            nome, cor = _norm(item), None
        elif isinstance(item, dict):
            nome = _norm(item.get("nome") or item.get("tipo"))
            cor = hex_para_linear(item.get("cor"))
        else:
            continue
        if nome and nome not in acessorios:
            acessorios[nome] = cor
    # rodada 169: descricao da pessoa pela IA vira detalhe do
    # builder (cabelo/manga/parte de baixo/expressao/estampa)
    pessoa = {}
    bruto_p = bruto.get("pessoa") or {}
    if isinstance(bruto_p, dict):
        _opcoes_p = {
            "cabelo_estilo": {"curto", "longo", "cacheado",
                              "espetado", "preso", "moicano",
                              "careca", "ondulado"},
            "manga": {"curta", "longa"},
            "parte_baixo": {"calca", "shorts", "bermuda",
                            "vestido", "saia"},
            "expressao": {"sorriso", "serio", "surpreso", "triste"},
            "estampa": {"faixas", "circulo", "nenhuma"},
        }
        for _chave, _validos in _opcoes_p.items():
            _valor = _norm(bruto_p.get(_chave))
            if _valor in _validos:
                pessoa[_chave] = _valor
    # rodada 170: descricao do animal pela IA (porte/focinho/
    # orelha/cauda) vira detalhe do builder
    animal = {}
    bruto_a = bruto.get("animal") or {}
    if isinstance(bruto_a, dict):
        _opcoes_a = {
            "porte": {"pequeno", "medio", "grande"},
            "focinho": {"curto", "medio", "longo"},
            "orelha": {"ereta", "caida"},
            "cauda": {"curta", "media", "longa", "enrolada"},
        }
        for _chave, _validos in _opcoes_a.items():
            _valor = _norm(bruto_a.get(_chave))
            if _valor in _validos:
                animal[_chave] = _valor
    return {
        "animal": animal,
        "pessoa": pessoa,
        "tipo": tipo,
        "subtipo": subtipo,
        "confianca": round(conf, 3),
        "descricao": str(bruto.get("descricao") or "")[:160],
        "cores": cores,
        "pecas": pecas,
        "padrao": padrao_tipo if padrao_tipo in PADROES else None,
        "padrao_cor": hex_para_linear(padrao.get("cor")),
        "pose": pose if pose in POSES else None,
        "material": (_norm(bruto.get("material"))
                     if _norm(bruto.get("material")) in MATERIAIS
                     else None),
        "acabamento": (_norm(bruto.get("acabamento"))
                       if _norm(bruto.get("acabamento")) in ACABAMENTOS
                       else None),
        "acessorios": acessorios,
        "contagens": _validar_contagens(bruto.get("contagens")),
    }


PROMPT = """Voce e o olho do gerador de modelos 3D Sol. Analise a imagem e
identifique o objeto principal (o que a pessoa quer em 3D; ignore fundo,
maos segurando, texto de interface e outros objetos secundarios).

Responda SOMENTE um JSON valido, sem markdown, neste formato:
{"categoria": "...", "subtipo": "...", "confianca": 0.0,
 "descricao": "frase curta em portugues do que e",
 "cores": {"principal": "#rrggbb", "secundaria": "#rrggbb",
           "detalhe": "#rrggbb", "escura": "#rrggbb"},
 "pecas": {"corpo": "#rrggbb", "acento": "#rrggbb"},
 "padrao": {"tipo": "liso|listras_h|listras_v|dois_tons|manchas",
            "cor": "#rrggbb"},
 "pose": "em_pe|sentado|deitado|costas|perfil",
 "material": "plastico|metal|madeira|tecido|couro|borracha|vidro|ceramica",
 "acabamento": "fosco|brilhante|metalico|transparente",
 "acessorios": [{"nome": "bone", "cor": "#rrggbb"}],
 "pessoa": {"cabelo_estilo": "curto", "manga": "curta",
            "parte_baixo": "calca", "expressao": "sorriso",
            "estampa": "nenhuma"},
 "animal": {"porte": "medio", "focinho": "medio",
            "orelha": "caida", "cauda": "media"},
 "contagens": {"rotores": 4}}

categoria DEVE ser exatamente uma destas:
%s

subtipo: use quando couber (carro: seda/hatch/suv/picape/esportivo/
ambulancia/viatura/taxi/van;
moto: street/esportiva/custom/trail/cross/scooter; animal:
cao/felino/ave/peixe/cavalo; aviao: comercial/caca; barco:
veleiro/lancha; guitarra: violao/eletrica; caminhao: bau/onibus;
casa: terrea/sobrado; tv: tv/monitor; geladeira: duplex/side_by_side;
teclado: teclado/piano; planta: planta/flor). Sem subtipo claro,
use "padrao".
pecas: cores das pecas principais que voce ve (ex. moto: tanque,
banco, rodas, motor; pessoa: cabelo, pele, camisa, calca, tenis;
carro: carroceria, vidros, rodas). Use nomes curtos em portugues.
cores em hex da cor REAL do objeto (sem sombra/iluminacao).
pose so importa pra pessoa/animal; nos outros use "em_pe".
acessorios: SO os que voce ve de verdade. Pessoa: bone, chapeu,
oculos, oculos_de_sol, barba, mochila, gravata, cachecol, luva,
relogio, pulseira, brinco, corrente. Animal: coleira,
peitoral, bandana, roupa_pet. Sem
acessorio visivel, lista vazia [].
pessoa: SO se categoria humano -- cabelo_estilo
curto/longo/cacheado/espetado/preso/moicano/careca; manga
curta/longa; parte_baixo calca/shorts/vestido/saia; expressao
sorriso/serio/surpreso/triste; estampa faixas/circulo/nenhuma
(grafismo visivel no peito). Nao e pessoa: omita ou {}.
animal: SO se categoria animal -- porte pequeno/medio/grande;
focinho curto/medio/longo; orelha ereta/caida; cauda
curta/media/longa/enrolada. Nao e animal: omita ou {}.
material/acabamento: o do corpo principal (carro fosco =
"fosco", cromado = "metalico", garrafa de vidro = material
"vidro" + "transparente").
contagens: SO o que der pra contar na foto: drone rotores
(3/4/6/8); predio andares e janelas_por_andar; aviao motores
(2 ou 4); carro portas e rodas. Nao chute: sem certeza, omita.
confianca: 0 a 1, honesta.""" % ", ".join(CATEGORIAS)

PROMPT_TEXTO = PROMPT.replace(
    "Analise a imagem e\nidentifique o objeto principal (o que a pessoa "
    "quer em 3D; ignore fundo,\nmaos segurando, texto de interface e "
    "outros objetos secundarios).",
    "A pessoa descreveu em texto o modelo 3D que quer. Identifique o "
    "objeto principal da descricao e as cores citadas (sem cor citada, "
    "use a cor mais tipica do objeto).") + """

Descricao vaga (ex. so \"um carro\") vira especificacao rica e
tipica: preencha cores por peca coerentes entre si, material,
acabamento, padrao e contagens tipicas do objeto (carro: 4 rodas,
4 portas). O que a pessoa citou manda: cor/acessorio/pose citados
nunca sao trocados. Acessorio de pessoa/animal SO se citado (nao
invente bone/gravata/coleira). Subtipo: o mais comum do objeto."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect recusado")


def _imagem_b64(caminho, max_lado=768):
    """Imagem reduzida (max 768px, JPEG q78) em base64.

    Rodada 107: 1024->768px corta ~40% dos bytes do payload sem
    perder identificacao (medido na foto real do drone); upload
    e processamento da IA ficam mais rapidos.
    """
    try:
        from PIL import Image
        im = Image.open(caminho)
        im = im.convert("RGB")
        im.thumbnail((max_lado, max_lado))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=78)
        return base64.b64encode(buf.getvalue()).decode(), "image/jpeg"
    except Exception:
        dados = open(caminho, "rb").read()
        mime = "image/png" if dados[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
        return base64.b64encode(dados).decode(), mime


def chamar_gemini(partes, timeout=None):
    """POST generateContent; devolve o dict JSON da resposta da IA.

    Levanta excecao em qualquer falha -- quem chama decide o fallback.
    """
    if os.environ.get("SOL_SEM_GEMINI"):
        raise RuntimeError("SOL_SEM_GEMINI ligado")
    # rodada 107: timeout adaptativo (texto responde mais rapido
    # que visao); env continua mandando quando definido
    _tem_imagem = any("inline_data" in parte for parte in partes)
    timeout = timeout or float(os.environ.get(
        "SOL_GEMINI_TIMEOUT", "12" if _tem_imagem else "8"))
    modelo = os.environ.get("SOL_GEMINI_MODEL", MODELO_PADRAO)
    url = ("https://%s/v1beta/models/%s:generateContent"
           % (HOST, modelo))
    corpo = json.dumps({
        "contents": [{"parts": partes}],
        "generationConfig": {
            "temperature": 0,
            "maxOutputTokens": 1024,
            "responseMimeType": "application/json",
        },
    }).encode()
    req = urllib.request.Request(url, data=corpo, method="POST")
    req.add_header("Content-Type", "application/json")
    chave_env = os.environ.get("GEMINI_API_KEY")
    if chave_env:
        # MCP/Render: chave definida por quem deploya, nunca no repo
        req.add_header("x-goog-api-key", chave_env)
    else:
        # local/Discord: cofre via surrogate (nunca vemos a chave)
        sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
        from dynamic_credentials import add_surrogate_to_request
        add_surrogate_to_request(req, "custom.gemini",
                                 allowed_hosts=[HOST])
    opener = urllib.request.build_opener(_NoRedirect())
    # rodada 107: retry unico so em erro transitorio do servidor
    # (500/503) que falhou rapido; 429 (limite) NAO repete --
    # repetir so gasta mais cota e atrasa o fallback pras regras
    _inicio = time.time()
    for _tentativa in (1, 2):
        try:
            with opener.open(req, timeout=timeout) as resp:
                dados = json.loads(resp.read().decode("utf-8", "replace"))
            break
        except urllib.error.HTTPError as e:
            detalhe = e.read().decode("utf-8", "replace")[:300]
            if (_tentativa == 1 and e.code in (500, 503)
                    and time.time() - _inicio < 4):
                time.sleep(0.8)
                continue
            raise RuntimeError("Gemini HTTP %s: %s" % (e.code, detalhe))
    texto = ""
    for cand in dados.get("candidates") or []:
        for parte in (cand.get("content") or {}).get("parts") or []:
            texto += parte.get("text") or ""
    texto = texto.strip()
    if texto.startswith("```"):
        texto = re.sub(r"^```(?:json)?|```$", "", texto,
                       flags=re.M).strip()
    return json.loads(texto)


def _cache_dir():
    return os.environ.get(
        "SOL_GEMINI_CACHE_DIR",
        os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     ".cache-gemini"))


def _cache_ler(chave):
    """Analise cacheada (dict validado) ou None. TTL 30 dias."""
    if os.environ.get("SOL_SEM_GEMINI") or \
            os.environ.get("SOL_GEMINI_SEM_CACHE"):
        return None
    try:
        caminho = os.path.join(_cache_dir(), chave + ".json")
        dados = json.load(open(caminho))
        if time.time() - dados.get("ts", 0) > 30 * 86400:
            return None
        ia = dados.get("ia")
        return ia if isinstance(ia, dict) and ia.get("tipo") else None
    except Exception:
        return None


def _cache_gravar(chave, ia, dhash=None):
    if os.environ.get("SOL_GEMINI_SEM_CACHE"):
        return
    try:
        os.makedirs(_cache_dir(), exist_ok=True)
        caminho = os.path.join(_cache_dir(), chave + ".json")
        tmp = caminho + ".tmp"
        json.dump({"ts": time.time(), "ia": ia, "dhash": dhash},
                  open(tmp, "w"))
        os.replace(tmp, caminho)
    except Exception:
        pass  # cache e otimizacao; nunca quebra a entrega


def _dhash_imagem(caminho):
    """Hash perceptual 16x16 (gradiente horizontal).

    Rodada 119: a mesma foto reenviada recomprimida/redimen-
    sionada pelo Discord nao batia no cache por bytes exatos
    (teto da rodada 106) e gastava outra chamada da IA.
    Medido: mesma foto resize+JPEG dista <=4 bits, fotos
    diferentes >=28 -- limiar 12 e seguro.
    """
    try:
        from PIL import Image
        g = Image.open(caminho).convert("L").resize((17, 16))
        px = list(g.tobytes())
        bits = 0
        for y in range(16):
            for x in range(16):
                bits = (bits << 1) | (1 if px[y * 17 + x]
                                      > px[y * 17 + x + 1] else 0)
        return "%064x" % bits
    except Exception:
        return None


def _cache_ler_perceptual(dhash):
    if not dhash or os.environ.get("SOL_SEM_GEMINI") or \
            os.environ.get("SOL_GEMINI_SEM_CACHE"):
        return None
    try:
        alvo = int(dhash, 16)
        melhor, melhor_dist = None, 13
        for nome in os.listdir(_cache_dir()):
            if not nome.endswith(".json"):
                continue
            try:
                dados = json.load(open(os.path.join(_cache_dir(), nome)))
            except Exception:
                continue
            if time.time() - dados.get("ts", 0) > 30 * 86400:
                continue
            outro = dados.get("dhash")
            if not outro:
                continue
            dist = bin(alvo ^ int(outro, 16)).count("1")
            if dist < melhor_dist:
                ia = dados.get("ia")
                if isinstance(ia, dict) and ia.get("tipo"):
                    melhor, melhor_dist = ia, dist
        return melhor
    except Exception:
        return None


def _chave_cache(tipo_entrada, conteudo_bytes, versao=None):
    modelo = os.environ.get("SOL_GEMINI_MODEL", MODELO_PADRAO)
    h = hashlib.sha256()
    h.update(tipo_entrada.encode())
    h.update(b"|")
    h.update(modelo.encode())
    h.update(b"|")
    h.update((versao or PROMPT_VERSION).encode())
    h.update(b"|")
    h.update(conteudo_bytes)
    return h.hexdigest()


def analisar_imagem(caminho, timeout=None):
    """Foto -> dict validado da IA (ou excecao).

    Rodada 106: mesma foto (hash dos bytes) nao chama a IA de
    novo -- reaproveita a analise cacheada por 30 dias.
    """
    try:
        chave = _chave_cache("imagem", open(caminho, "rb").read())
    except Exception:
        chave = None
    if chave:
        ia = _cache_ler(chave)
        if ia:
            ia = dict(ia)
            ia["_cache"] = True
            return ia
    dhash = _dhash_imagem(caminho)
    ia = _cache_ler_perceptual(dhash)
    if ia:
        ia = dict(ia)
        ia["_cache"] = True
        ia["_cache_perceptual"] = True
        return ia
    b64, mime = _imagem_b64(caminho)
    bruto = chamar_gemini([
        {"text": PROMPT},
        {"inline_data": {"mime_type": mime, "data": b64}},
    ], timeout=timeout)
    ia = validar(bruto)
    if not ia:
        raise ValueError("JSON da IA sem categoria valida: %r" % (bruto,))
    if chave:
        _cache_gravar(chave, ia, dhash=dhash)
    return ia


def analisar_texto(descricao, timeout=None):
    texto = str(descricao)[:500]
    # rodada 108: prompt de texto mudou; versao propria na chave
    chave = _chave_cache("texto", _norm(texto).encode(),
                         versao="v4-texto196")
    ia = _cache_ler(chave)
    if ia:
        ia = dict(ia)
        ia["_cache"] = True
        return ia
    bruto = chamar_gemini([
        {"text": PROMPT_TEXTO + "\n\nDescricao: " + texto},
    ], timeout=timeout)
    ia = validar(bruto)
    if not ia:
        raise ValueError("JSON da IA sem categoria valida: %r" % (bruto,))
    _cache_gravar(chave, ia)
    return ia


def _linear_para_srgb(rgb):
    out = []
    for c in (list(rgb) + [0, 0, 0])[:3]:
        c = max(0.0, min(1.0, float(c)))
        out.append(c * 12.92 if c <= 0.0031308
                   else 1.055 * c ** (1 / 2.4) - 0.055)
    return out


def refinar_cor_ia(cor_ia, cor_pixel):
    """Rodada 177: cor da IA x pixel da mesma peca.

    A IA acerta a luz (cor real sem sombra) mas erra o matiz com
    frequencia (vermelho vinho vira vermelho vivo); o pixel
    amostrado acerta o matiz e erra a luz (sombra). Refino:
    escala o pixel pra luminancia da IA (matiz do pixel, luz da
    IA) e mistura 70/30. Pixel quase neutro nao tem matiz
    confiavel: IA manda. Sem pixel, IA manda.
    """
    if not cor_pixel:
        return cor_ia
    px = _linear_para_srgb(cor_pixel)
    ia = _linear_para_srgb(cor_ia)
    if max(px) - min(px) < 0.08:
        return cor_ia
    lum_px = 0.2126 * px[0] + 0.7152 * px[1] + 0.0722 * px[2]
    lum_ia = 0.2126 * ia[0] + 0.7152 * ia[1] + 0.0722 * ia[2]
    if lum_px <= 0.02:
        return cor_ia
    f = max(0.7, min(1.6, lum_ia / lum_px))
    esc = [min(1.0, c * f) for c in px]
    mist = [0.7 * esc[i] + 0.3 * ia[i] for i in range(3)]
    # sRGB -> linear (mesma curva do hex_para_linear)
    return [c / 12.92 if c <= 0.04045
            else ((c + 0.055) / 1.055) ** 2.4 for c in mist]


def cor_confere_com_foto(cor_ia, paleta):
    """Rodada 104: cor da IA x cores amostradas dos pixels.

    A IA as vezes inventa a cor tipica do objeto em vez da cor da
    foto (carro vermelho vira azul). Aceita se existe cor amostrada
    perto em sRGB (sombra/luz da mesma cor passa: vermelho vivo x
    vermelho na sombra dista ~0,37); rejeita divergencia grande
    (azul x paleta vermelha dista >0,5). Cor quase neutra (preto/
    branco/cinza) aceita se a paleta tem neutro de brilho parecido.
    """
    if not paleta:
        return True
    ia = _linear_para_srgb(cor_ia)
    amostras = [_linear_para_srgb(c) for c in paleta]
    d_min = min(sum((a - b) ** 2 for a, b in zip(ia, am)) ** 0.5
                for am in amostras)
    if d_min <= 0.45:
        return True
    sat_ia = max(ia) - min(ia)
    if sat_ia < 0.18:
        brilho = sum(ia) / 3
        return any(max(am) - min(am) < 0.25
                   and abs(sum(am) / 3 - brilho) < 0.38
                   for am in amostras)
    return False


def fundir(analise, ia, cut_path=None, conferir_cores=False):
    """Funde a IA na analise por regras (dict do extrair_cores).

    IA manda na identificacao; regras continuam mandando em medidas
    e cores amostradas dos pixels quando a IA nao opinou.
    """
    tipo_ia = ia["tipo"]
    tipo_regras = analise.get("tipo")
    analise = dict(analise)
    # rodada 105: confianca/fallback espertos. IA insegura nao
    # derruba regra confiante; IA que so viu "objeto" nao apaga
    # categoria especifica das regras; concordancia soma confianca.
    conf_ia = ia["confianca"]
    try:
        conf_regras = float(analise.get("confianca") or 0)
    except (TypeError, ValueError):
        conf_regras = 0.0
    if tipo_regras and tipo_ia != tipo_regras and (
            (conf_ia < 0.50 and conf_regras >= 0.70)
            or (tipo_ia == "objeto" and conf_ia < 0.65
                and tipo_regras != "objeto" and conf_regras >= 0.55)):
        analise["identificacao_fonte"] = "regras"
        analise["descricao_ia"] = ia["descricao"]
        analise["tipo_ia_descartado"] = tipo_ia
        analise["confianca_ia_descartada"] = conf_ia
        analise["segunda_opcao"] = tipo_ia
        analise["pedido_foto_melhor"] = True
        motivos = list(analise.get("identificacao_motivos") or [])
        motivos.append(
            "IA insegura (%s %.2f); regras confiantes (%s %.2f) "
            "prevalecem" % (tipo_ia, conf_ia, tipo_regras, conf_regras))
        analise["identificacao_motivos"] = motivos
        return analise
    analise["identificacao_fonte"] = "gemini"
    analise["descricao_ia"] = ia["descricao"]
    analise["confianca_regras"] = analise.get("confianca")
    analise["tipo_regras"] = tipo_regras
    analise["tipo"] = tipo_ia
    if tipo_regras == tipo_ia and conf_regras > 0:
        # concordancia IA+regras: confianca combinada (teto 0,99)
        analise["confianca"] = round(
            min(0.99, 1 - (1 - conf_ia) * (1 - conf_regras)), 3)
    else:
        analise["confianca"] = conf_ia
    if analise["confianca"] < 0.60:
        # entrega mesmo assim; poller avisa e pede foto melhor
        analise["pedido_foto_melhor"] = True
    motivos = ["IA de visao (Gemini): " + (ia["descricao"] or tipo_ia)]
    if tipo_regras and tipo_regras != tipo_ia:
        motivos.append("regras diriam %s; IA prevalece" % tipo_regras)
    analise["identificacao_motivos"] = motivos
    if tipo_regras and tipo_regras != tipo_ia:
        analise["segunda_opcao"] = tipo_regras

    # categoria mudou: medidas/pecas/detalhes eram da categoria
    # errada; recalcula pra nova a partir do recorte
    if cut_path and tipo_ia != tipo_regras:
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import extrair_cores as ec
            img = ec.Img(cut_path)
            dom = ec.dominant_colors(img)
            medidas, pecas, detalhes = ec.measure(img, tipo_ia, dom)
            analise["medidas"] = medidas
            analise["pecas"] = pecas
            analise["detalhes"] = detalhes
            if tipo_ia != "humano":
                analise.pop("tela_foto_b64", None)
        except Exception as e:
            print("GEMINI_REMEDIR_ERRO", type(e).__name__, e)

    detalhes = dict(analise.get("detalhes") or {})
    if ia.get("contagens"):
        detalhes["contagens"] = ia["contagens"]
    if ia["subtipo"]:
        detalhes["subtipo"] = ia["subtipo"]
        if tipo_ia != "humano":
            analise["subtipo"] = ia["subtipo"]
    elif tipo_ia != tipo_regras:
        analise.pop("subtipo", None)
    if ia["padrao"]:
        detalhes["padrao"] = ia["padrao"]
        if ia["padrao_cor"]:
            detalhes["padrao_cor"] = ia["padrao_cor"]
            detalhes["grafismo_cor"] = ia["padrao_cor"]
            if ia["padrao"] != "liso":
                detalhes["grafismo_presente"] = True
    if ia["pose"] and tipo_ia in ("humano", "animal"):
        detalhes["pose"] = POSE_PIPELINE[ia["pose"]]
    analise["detalhes"] = detalhes

    # rodada 104: paleta amostrada da foto (antes de sobrescrever)
    # pra conferir as cores da IA; so no caminho de imagem
    paleta = []
    if conferir_cores:
        for chave in ("principal", "secundaria", "detalhe", "escura",
                      "extra", "regiao_topo", "regiao_meio",
                      "regiao_base", "regiao_esquerda",
                      "regiao_direita", "shirt", "jeans", "hair",
                      "skin"):
            if isinstance(analise.get(chave), (list, tuple)):
                paleta.append(analise[chave])
        paleta += [c for c in (analise.get("pecas") or {}).values()
                   if isinstance(c, (list, tuple))]
    rejeitadas = []

    # cores gerais da IA (cor real sem sombra) por cima das amostradas
    for chave in ("principal", "secundaria", "detalhe", "escura"):
        if chave in ia["cores"]:
            if paleta and not cor_confere_com_foto(ia["cores"][chave],
                                                   paleta):
                rejeitadas.append("cores." + chave)
                continue
            analise[chave] = refinar_cor_ia(ia["cores"][chave],
                                            analise.get(chave)) \
                if conferir_cores else ia["cores"][chave]
    if ia.get("material"):
        analise["material"] = ia["material"]
    if ia.get("acabamento"):
        analise["acabamento"] = ia["acabamento"]

    # cores por peca: so chaves que o builder ja usa (nao inventa
    # chave nova que ninguem le, nao apaga a amostrada sem opiniao)
    pecas = dict(analise.get("pecas") or {})
    for chave, cor in ia["pecas"].items():
        destino = chave
        if chave in SINONIMOS_PECAS and chave not in pecas:
            destino = SINONIMOS_PECAS[chave]
        elif destino not in pecas and destino not in PECAS_BUILDER:
            destino = None
        if destino and (destino in pecas or destino in PECAS_BUILDER):
            if paleta and not cor_confere_com_foto(cor, paleta):
                rejeitadas.append("pecas." + chave)
                continue
            pecas[destino] = refinar_cor_ia(cor, pecas.get(destino)) \
                if conferir_cores else cor
    analise["pecas"] = pecas
    if rejeitadas:
        analise["cores_ia_rejeitadas"] = rejeitadas

    # rodada 101: acessorios da IA ligam a peca no builder (a IA
    # so LIGA: acessorio que as regras viram e a IA nao listou
    # continua; cor da IA sobrescreve a amostrada)
    tabela_ac = (ACESSORIOS_HUMANO if tipo_ia == "humano"
                 else ACESSORIOS_ANIMAL if tipo_ia == "animal"
                 else {})
    aplicados = []
    for nome, cor in (ia.get("acessorios") or {}).items():
        if nome not in tabela_ac:
            continue
        flag, chave_cor, extras = tabela_ac[nome]
        analise[flag] = True
        analise.update(extras)
        if cor and chave_cor:
            analise[chave_cor] = cor
        aplicados.append(nome)
    if aplicados:
        analise["acessorios_ia"] = aplicados

    # pessoa: roupa/cabelo da IA nas chaves do humano base
    if tipo_ia == "humano":
        mapa = {"cabelo": "hair", "pele": "skin", "camisa": "shirt",
                "blusa": "shirt", "camiseta": "shirt",
                "calca": "jeans", "tenis": "shoe",
                "sapato": "shoe", "sapatos": "shoe",
                "bone": "hat_color", "chapeu": "hat_color",
                "vestido": "vestido_cor", "saia": "vestido_cor",
                "shorts": "jeans", "bermuda": "jeans",
                "oculos": "glasses_color", "barba": "beard_color"}
        for chave, cor in ia["pecas"].items():
            if chave in mapa:
                if paleta and not cor_confere_com_foto(cor, paleta):
                    rejeitadas.append("humano." + chave)
                    continue
                analise[mapa[chave]] = cor
                if mapa[chave] == "hat_color":
                    analise["hat"] = True
                elif mapa[chave] == "vestido_cor":
                    analise["vestido"] = True
                    # torso do humano base pinta com shirt: vestido
                    # de uma cor so precisa das duas chaves
                    analise["shirt"] = cor
                elif mapa[chave] == "glasses_color":
                    analise["glasses"] = True
                elif mapa[chave] == "beard_color":
                    analise["beard"] = True
                if chave in ("shorts", "bermuda"):
                    analise["shorts"] = True
    # rodada 169: pessoa descrita pela IA nas flags do builder
    if tipo_ia == "humano" and ia.get("pessoa"):
        _p = ia["pessoa"]
        if _p.get("cabelo_estilo"):
            analise["hair_style"] = _p["cabelo_estilo"]
        if _p.get("manga"):
            analise["long_sleeve"] = _p["manga"] == "longa"
        if _p.get("parte_baixo") in ("shorts", "bermuda"):
            analise["shorts"] = True
        elif _p.get("parte_baixo") in ("vestido", "saia"):
            analise["vestido"] = True
        elif _p.get("parte_baixo") == "calca":
            analise["shorts"] = False
        if _p.get("expressao"):
            analise["expressao"] = _p["expressao"]
        if _p.get("estampa") in ("faixas", "circulo"):
            analise["has_print"] = True
            analise["print_shape"] = _p["estampa"]
        elif _p.get("estampa") == "nenhuma":
            analise["has_print"] = False
        analise["pessoa_ia"] = sorted(_p)
    # rodada 170: animal descrito pela IA nos detalhes do builder
    if tipo_ia == "animal" and ia.get("animal"):
        _a = ia["animal"]
        _det = dict(analise.get("detalhes") or {})
        if _a.get("porte") in ("pequeno", "grande"):
            _det["porte_animal"] = _a["porte"]
        if _a.get("focinho") in ("curto", "longo"):
            _det["focinho"] = _a["focinho"]
        if _a.get("orelha"):
            _det["orelha_estilo"] = _a["orelha"]
        if _a.get("cauda") in ("curta", "longa", "enrolada"):
            _det["cauda_estilo"] = _a["cauda"]
        analise["detalhes"] = _det
        analise["animal_ia"] = sorted(_a)
    if rejeitadas:
        analise["cores_ia_rejeitadas"] = rejeitadas
    return analise


def _telemetria(evento):
    """Rodada 110: log local da IA (JSONL), sem dado pessoal.

    So numeros/categorias: fonte, tipo, confiancas, segundos,
    quantas cores rejeitadas/acessorios/contagens. NUNCA imagem,
    descricao nem texto do usuario. Desligar:
    SOL_GEMINI_TELEMETRIA=0. Caminho alternativo: valor = caminho.
    """
    destino = os.environ.get("SOL_GEMINI_TELEMETRIA", "")
    if destino == "0":
        return
    if not destino:
        destino = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            ".telemetria-gemini.jsonl")
    try:
        evento = dict(evento)
        evento["ts"] = int(time.time())
        with open(destino, "a") as fh:
            fh.write(json.dumps(evento) + "\n")
    except Exception:
        pass  # telemetria nunca quebra a entrega


def resumo_telemetria(caminho=None):
    caminho = caminho or os.environ.get(
        "SOL_GEMINI_TELEMETRIA") or os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            ".telemetria-gemini.jsonl")
    eventos = []
    try:
        for linha in open(caminho):
            try:
                eventos.append(json.loads(linha))
            except Exception:
                continue
    except Exception:
        pass
    if not eventos:
        return {"eventos": 0}
    fontes = {}
    for e in eventos:
        fontes[e.get("fonte", "?")] = fontes.get(e.get("fonte", "?"), 0) + 1
    tempos = [e["segundos"] for e in eventos
              if isinstance(e.get("segundos"), (int, float))]
    confs = [e["confianca"] for e in eventos
             if isinstance(e.get("confianca"), (int, float))]
    return {
        "eventos": len(eventos),
        "fontes": fontes,
        "segundos_medio": round(sum(tempos) / len(tempos), 2)
        if tempos else None,
        "confianca_media": round(sum(confs) / len(confs), 3)
        if confs else None,
        "discordancias": sum(1 for e in eventos
                             if e.get("tipo") != e.get("tipo_regras")
                             and e.get("tipo_regras")),
        "cores_rejeitadas": sum(e.get("cores_rejeitadas", 0)
                                for e in eventos),
    }


def enriquecer(cores_path, imagem_original, cut_path=None, timeout=None):
    """Le cores.json, tenta a IA, grava de volta. Devolve (dict, ia|None).

    Falha da IA = cores.json intacto (regras), sem excecao.
    """
    analise = json.load(open(cores_path))
    inicio = time.time()
    try:
        ia = analisar_imagem(imagem_original, timeout=timeout)
    except Exception as e:
        print("GEMINI_FALLBACK_REGRAS", type(e).__name__, str(e)[:200])
        analise["identificacao_fonte"] = "regras"
        _telemetria({"fonte": "regras_fallback",
                     "tipo": analise.get("tipo"),
                     "tipo_regras": analise.get("tipo"),
                     "confianca": analise.get("confianca"),
                     "segundos": round(time.time() - inicio, 2),
                     "erro": type(e).__name__})
        json.dump(analise, open(cores_path, "w"))
        return analise, None
    tipo_regras = analise.get("tipo")
    conf_regras = analise.get("confianca")
    analise = fundir(analise, ia, cut_path=cut_path,
                     conferir_cores=True)
    analise["gemini_segundos"] = round(time.time() - inicio, 2)
    _telemetria({
        "fonte": "cache" if ia.get("_cache") else
                 analise.get("identificacao_fonte", "gemini"),
        "tipo": analise.get("tipo"), "tipo_regras": tipo_regras,
        "confianca": analise.get("confianca"),
        "confianca_regras": conf_regras,
        "segundos": analise["gemini_segundos"],
        "cores_rejeitadas": len(analise.get("cores_ia_rejeitadas")
                                or []),
        "acessorios": len(analise.get("acessorios_ia") or []),
        "contagens": sorted((analise.get("detalhes") or {})
                            .get("contagens") or {}),
    })
    json.dump(analise, open(cores_path, "w"))
    print("GEMINI_OK", ia["tipo"], ia["subtipo"], ia["confianca"],
          "%.1fs" % analise["gemini_segundos"], ia["descricao"])
    return analise, ia


def main():
    args = sys.argv[1:]
    if args[:1] == ["--telemetria"]:
        print(json.dumps(resumo_telemetria(), ensure_ascii=False))
    elif args[:1] == ["--so-ia"] and len(args) == 2:
        print(json.dumps(analisar_imagem(args[1]), ensure_ascii=False))
    elif args[:1] == ["--ia-arquivo"] and len(args) == 3:
        # rodada 181: so a chamada de rede da IA, gravando o JSON
        # validado -- o poller roda isso EM PARALELO com recorte+
        # analise por regras (rede espera, CPU trabalha) e funde
        # depois com --fundir-ia. Falha grava {"erro": tipo} e o
        # fundir mantem as regras (mesmo contrato do enriquecer).
        _t0 = time.time()
        try:
            _ia = analisar_imagem(args[1])
            _ia["_segundos"] = round(time.time() - _t0, 2)
            json.dump(_ia, open(args[2], "w"))
            print("IA_ARQUIVO_OK", _ia["tipo"], _ia["_segundos"])
        except Exception as e:
            json.dump({"erro": type(e).__name__,
                       "_segundos": round(time.time() - _t0, 2)},
                      open(args[2], "w"))
            print("IA_ARQUIVO_FALHA", type(e).__name__)
    elif args[:1] == ["--fundir-ia"] and len(args) == 4:
        # rodada 181: funde o JSON da IA (de --ia-arquivo) no
        # cores.json ja pronto; erro/ausente = regras intactas
        _ia_path, _cut, _cores = args[1], args[2], args[3]
        analise = json.load(open(_cores))
        try:
            ia = json.load(open(_ia_path))
            if ia.get("erro"):
                raise RuntimeError(ia["erro"])
        except Exception as e:
            print("GEMINI_FALLBACK_REGRAS", type(e).__name__,
                  str(e)[:200])
            analise["identificacao_fonte"] = "regras"
            json.dump(analise, open(_cores, "w"))
            return 0
        _tipo_regras, _conf_regras = (analise.get("tipo"),
                                      analise.get("confianca"))
        analise = fundir(analise, ia, cut_path=_cut,
                         conferir_cores=True)
        analise["gemini_segundos"] = ia.get("_segundos")
        _telemetria({
            "fonte": "cache" if ia.get("_cache") else
                     analise.get("identificacao_fonte", "gemini"),
            "tipo": analise.get("tipo"), "tipo_regras": _tipo_regras,
            "confianca": analise.get("confianca"),
            "confianca_regras": _conf_regras,
            "segundos": ia.get("_segundos"),
            "cores_rejeitadas": len(
                analise.get("cores_ia_rejeitadas") or []),
            "acessorios": len(analise.get("acessorios_ia") or []),
            "contagens": sorted((analise.get("detalhes") or {})
                                .get("contagens") or {}),
        })
        json.dump(analise, open(_cores, "w"))
        print("GEMINI_OK", ia["tipo"], ia["subtipo"], ia["confianca"],
              "%ss" % ia.get("_segundos"), ia["descricao"])
    elif args[:1] == ["--texto"] and len(args) == 2:
        print(json.dumps(analisar_texto(args[1]), ensure_ascii=False))
    elif args[:1] == ["--texto-fundir"] and len(args) == 3:
        # descricao + cores.json (texto do MCP/Sol 1.0): IA classifica
        # e funde; falha mantem o cores.json das regras de texto
        analise = json.load(open(args[2]))
        try:
            ia = analisar_texto(args[1])
            analise = fundir(analise, ia)
            print("GEMINI_OK", ia["tipo"], ia["subtipo"],
                  ia["confianca"], ia["descricao"])
        except Exception as e:
            print("GEMINI_FALLBACK_REGRAS", type(e).__name__,
                  str(e)[:200])
            analise["identificacao_fonte"] = "regras"
        json.dump(analise, open(args[2], "w"))
    elif len(args) == 3:
        imagem, cut, cores = args
        enriquecer(cores, imagem, cut_path=cut)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
