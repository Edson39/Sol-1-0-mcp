#!/usr/bin/env python3
"""Analise por IA de visao (Gemini) pro gerador Sol -- pos-rodada 100.

Edson pediu: "botar uma ia pra analisar a imagem e ela fala oq e e
manda fazer". Este modulo manda a foto ORIGINAL pro Gemini (visao),
pede JSON estrito no formato que o pipeline ja consome e funde o
resultado na analise por regras do extrair_cores.py:

- categoria/subtipo/confianca/descricao vem da IA (validada contra
  as 81 categorias; fora da lista cai pra mais proxima ou regras)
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
}

# subtipos que os builders conhecem (fora da lista = descartado)
SUBTIPOS = {
    "carro": {"seda", "hatch", "suv", "picape", "esportivo"},
    "caminhao": {"bau", "onibus"},
    "trem": {"trem", "metro"},
    "moto": {"street", "naked", "esportiva", "custom", "trail",
             "cross", "scooter"},
    "animal": {"cao", "felino", "ave", "peixe", "cavalo"},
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


def validar(bruto):
    """JSON bruto da IA -> dict limpo ou None se inutilizavel."""
    if not isinstance(bruto, dict):
        return None
    tipo = categoria_valida(bruto.get("categoria") or bruto.get("tipo"))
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
    return {
        "tipo": tipo,
        "subtipo": subtipo,
        "confianca": round(conf, 3),
        "descricao": str(bruto.get("descricao") or "")[:160],
        "cores": cores,
        "pecas": pecas,
        "padrao": padrao_tipo if padrao_tipo in PADROES else None,
        "padrao_cor": hex_para_linear(padrao.get("cor")),
        "pose": pose if pose in POSES else None,
        "material": _norm(bruto.get("material")) or None,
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
 "material": "plastico|metal|madeira|tecido|vidro"}

categoria DEVE ser exatamente uma destas 81:
%s

subtipo: use quando couber (carro: seda/hatch/suv/picape/esportivo;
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
confianca: 0 a 1, honesta.""" % ", ".join(CATEGORIAS)

PROMPT_TEXTO = PROMPT.replace(
    "Analise a imagem e\nidentifique o objeto principal (o que a pessoa "
    "quer em 3D; ignore fundo,\nmaos segurando, texto de interface e "
    "outros objetos secundarios).",
    "A pessoa descreveu em texto o modelo 3D que quer. Identifique o "
    "objeto principal da descricao e as cores citadas (sem cor citada, "
    "use a cor mais tipica do objeto).")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect recusado")


def _imagem_b64(caminho, max_lado=1024):
    """Imagem reduzida (max 1024px, JPEG) em base64: rapido e barato."""
    try:
        from PIL import Image
        im = Image.open(caminho)
        im = im.convert("RGB")
        im.thumbnail((max_lado, max_lado))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=82)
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
    timeout = timeout or float(os.environ.get("SOL_GEMINI_TIMEOUT", "15"))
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
    try:
        with opener.open(req, timeout=timeout) as resp:
            dados = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        # mensagem da API ajuda no diagnostico (nunca contem a chave)
        detalhe = e.read().decode("utf-8", "replace")[:300]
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


def analisar_imagem(caminho, timeout=None):
    """Foto -> dict validado da IA (ou excecao)."""
    b64, mime = _imagem_b64(caminho)
    bruto = chamar_gemini([
        {"text": PROMPT},
        {"inline_data": {"mime_type": mime, "data": b64}},
    ], timeout=timeout)
    ia = validar(bruto)
    if not ia:
        raise ValueError("JSON da IA sem categoria valida: %r" % (bruto,))
    return ia


def analisar_texto(descricao, timeout=None):
    bruto = chamar_gemini([
        {"text": PROMPT_TEXTO + "\n\nDescricao: " + str(descricao)[:500]},
    ], timeout=timeout)
    ia = validar(bruto)
    if not ia:
        raise ValueError("JSON da IA sem categoria valida: %r" % (bruto,))
    return ia


def fundir(analise, ia, cut_path=None):
    """Funde a IA na analise por regras (dict do extrair_cores).

    IA manda na identificacao; regras continuam mandando em medidas
    e cores amostradas dos pixels quando a IA nao opinou.
    """
    tipo_ia = ia["tipo"]
    tipo_regras = analise.get("tipo")
    analise = dict(analise)
    analise["identificacao_fonte"] = "gemini"
    analise["descricao_ia"] = ia["descricao"]
    analise["confianca_regras"] = analise.get("confianca")
    analise["tipo_regras"] = tipo_regras
    analise["tipo"] = tipo_ia
    analise["confianca"] = ia["confianca"]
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

    # cores gerais da IA (cor real sem sombra) por cima das amostradas
    for chave in ("principal", "secundaria", "detalhe", "escura"):
        if chave in ia["cores"]:
            analise[chave] = ia["cores"][chave]
    if ia["material"] in ("plastico", "metal", "madeira"):
        analise["material"] = ia["material"]

    # cores por peca: so chaves que o builder ja usa (nao inventa
    # chave nova que ninguem le, nao apaga a amostrada sem opiniao)
    pecas = dict(analise.get("pecas") or {})
    for chave, cor in ia["pecas"].items():
        if chave in pecas:
            pecas[chave] = cor
    analise["pecas"] = pecas

    # pessoa: roupa/cabelo da IA nas chaves do humano base
    if tipo_ia == "humano":
        mapa = {"cabelo": "hair", "pele": "skin", "camisa": "shirt",
                "blusa": "shirt", "calca": "jeans", "tenis": "shoe",
                "sapato": "shoe", "bone": "hat_color",
                "chapeu": "hat_color"}
        for chave, cor in ia["pecas"].items():
            if chave in mapa:
                analise[mapa[chave]] = cor
                if mapa[chave] == "hat_color":
                    analise["hat"] = True
    return analise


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
        json.dump(analise, open(cores_path, "w"))
        return analise, None
    analise = fundir(analise, ia, cut_path=cut_path)
    analise["gemini_segundos"] = round(time.time() - inicio, 2)
    json.dump(analise, open(cores_path, "w"))
    print("GEMINI_OK", ia["tipo"], ia["subtipo"], ia["confianca"],
          "%.1fs" % analise["gemini_segundos"], ia["descricao"])
    return analise, ia


def main():
    args = sys.argv[1:]
    if args[:1] == ["--so-ia"] and len(args) == 2:
        print(json.dumps(analisar_imagem(args[1]), ensure_ascii=False))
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
