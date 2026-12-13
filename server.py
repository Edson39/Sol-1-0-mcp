#!/usr/bin/env python3
"""Sol 1.0 — servidor MCP remoto do gerador de modelos 3D (Alves Cloud).

Protocolo MCP (streamable HTTP) implementado direto em JSON-RPC 2.0
sobre a biblioteca padrao, sem SDK: initialize, ping, tools/list e
tools/call. Rota MCP: POST /mcp. Saude: GET /. Arquivos gerados:
GET /files/<id>.glb e /files/<id>-previa.png (temporarios, ~1h).

Ferramentas: gerar_modelo_3d, listar_categorias, status.

Autenticacao opcional: variavel MCP_TOKEN. Se definida, toda chamada
ao /mcp precisa do token, via header "Authorization: Bearer <token>"
ou "?token=<token>" na URL (o conector personalizado do Claude nao
deixa configurar header, entao a URL com token e o caminho pratico).
"""
import base64
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

BASE = os.path.dirname(os.path.abspath(__file__))
PIPELINE = os.path.join(BASE, "pipeline")
BLENDER = os.environ.get("BLENDER_BIN", "blender")
PORT = int(os.environ.get("PORT", "8000"))
TOKEN = os.environ.get("MCP_TOKEN", "").strip()
WORK = os.environ.get("SOL_WORK_DIR", "/tmp/sol-mcp")
os.makedirs(WORK, exist_ok=True)
START = time.time()
GEN_LOCK = threading.Lock()  # 1 geracao por vez (RAM do plano free)
STATS = {"gerados": 0, "erros": 0, "ultimo_tempo_s": None}

CATEGORIAS = {
    "humano": "personagem/pessoa (roupa e cores da imagem)",
    "carro": "carro (hatch, seda, SUV, picape, esportivo)",
    "moto": "moto (street, esportiva, naked, custom)",
    "animal": "animal (cao, felino, ave, peixe, cavalo)",
    "cadeira": "cadeira",
    "sofa": "sofa",
    "objeto": "objeto generico",
    "aviao": "aviao (comercial ou caca)",
    "barco": "barco (veleiro ou lancha)",
    "bicicleta": "bicicleta",
    "robo": "robo",
    "dinossauro": "dinossauro",
    "casa": "casa (terrea ou sobrado)",
    "arvore": "arvore",
    "guitarra": "guitarra/violao",
    "caminhao": "caminhao ou onibus",
    "trem": "trem/metro",
    "helicoptero": "helicoptero",
    "foguete": "foguete",
    "tenis": "tenis/sapato",
}

# palavras-chave (sem acento) -> categoria, para pedido so por texto
PALAVRAS = [
    ("helicoptero", ["helicoptero"]), ("foguete", ["foguete", "nave espacial"]),
    ("caminhao", ["caminhao", "onibus", "carreta"]),
    ("trem", ["trem", "metro", "locomotiva"]),
    ("moto", ["moto", "motocicleta", "titan", "cg "]),
    ("bicicleta", ["bicicleta", "bike"]),
    ("carro", ["carro", "picape", "pickup", "suv", "hatch", "sedan", "seda "]),
    ("aviao", ["aviao", "caca", "jato"]),
    ("barco", ["barco", "veleiro", "lancha", "navio"]),
    ("dinossauro", ["dinossauro", "t-rex", "trex", "dino"]),
    ("robo", ["robo", "android"]),
    ("guitarra", ["guitarra", "violao"]),
    ("cadeira", ["cadeira"]), ("sofa", ["sofa"]),
    ("casa", ["casa", "sobrado", "predio"]),
    ("arvore", ["arvore", "pinheiro", "palmeira"]),
    ("tenis", ["tenis", "sapato", "chuteira", "bota"]),
    ("animal", ["cachorro", "cao", "gato", "passaro", "ave", "peixe",
                "cavalo", "animal", "tubarao", "leao", "elefante"]),
    ("humano", ["pessoa", "homem", "mulher", "menino", "menina",
                "personagem", "garoto", "garota", "crianca"]),
]
SUBTIPOS_TEXTO = ["picape", "esportivo", "suv", "hatch", "onibus", "caca",
                  "lancha", "veleiro", "sobrado", "ave", "peixe", "cavalo",
                  "felino", "cao"]
CORES_TEXTO = {
    "vermelho": (0.75, 0.05, 0.05), "vermelha": (0.75, 0.05, 0.05),
    "azul": (0.05, 0.15, 0.75), "verde": (0.08, 0.5, 0.15),
    "amarelo": (0.9, 0.75, 0.05), "amarela": (0.9, 0.75, 0.05),
    "preto": (0.04, 0.04, 0.04), "preta": (0.04, 0.04, 0.04),
    "branco": (0.92, 0.92, 0.92), "branca": (0.92, 0.92, 0.92),
    "laranja": (0.9, 0.4, 0.05), "rosa": (0.9, 0.45, 0.65),
    "roxo": (0.45, 0.15, 0.65), "roxa": (0.45, 0.15, 0.65),
    "cinza": (0.5, 0.5, 0.52), "prata": (0.75, 0.76, 0.78),
    "dourado": (0.85, 0.65, 0.2), "marrom": (0.4, 0.25, 0.12),
    "bege": (0.82, 0.74, 0.6), "turquesa": (0.1, 0.75, 0.7),
}


def _sem_acento(s):
    return unicodedata.normalize("NFKD", s.lower()).encode(
        "ascii", "ignore").decode()


def _lin(rgb):
    return [round(c ** 2.2, 4) for c in rgb]


def cores_de_texto(descricao, categoria):
    """Monta o JSON de cores a partir da descricao (sem imagem)."""
    txt = _sem_acento(descricao or "")
    achadas = [rgb for nome, rgb in CORES_TEXTO.items()
               if re.search(r"\b" + nome + r"\b", txt)]
    principal = achadas[0] if achadas else (0.1, 0.35, 0.85)
    secundaria = achadas[1] if len(achadas) > 1 else (0.08, 0.08, 0.09)
    detalhe = achadas[2] if len(achadas) > 2 else (0.85, 0.85, 0.87)
    subtipo = next((s for s in SUBTIPOS_TEXTO
                    if re.search(r"\b" + s + r"\b", txt)), None)
    if categoria == "animal":
        subtipo = subtipo or ("ave" if "passaro" in txt or "ave" in txt
                              else "peixe" if "peixe" in txt or "tubarao" in txt
                              else "cavalo" if "cavalo" in txt
                              else "felino" if "gato" in txt else "cao")
    cores = {
        "tipo": categoria, "confianca": 1.0, "material": "plastico",
        "aspect": 1.4,
        "principal": _lin(principal), "secundaria": _lin(secundaria),
        "detalhe": _lin(detalhe), "extra": _lin((0.15, 0.15, 0.16)),
        "escura": _lin((0.05, 0.05, 0.05)),
        "regiao_topo": _lin(principal), "regiao_meio": _lin(principal),
        "regiao_base": _lin(secundaria),
        "regiao_esquerda": _lin(principal),
        "regiao_direita": _lin(secundaria),
        "hair": _lin((0.08, 0.05, 0.03)), "skin": _lin((0.76, 0.55, 0.4)),
        "shirt": _lin(principal), "jeans": _lin((0.12, 0.2, 0.45)),
        "shoe": _lin((0.9, 0.9, 0.9)),
        "hat": "bone" in txt or "chapeu" in txt,
        "hat_color": _lin(secundaria),
        "glasses": "oculos" in txt, "beard": "barba" in txt,
        "beard_color": _lin((0.08, 0.05, 0.03)),
        "long_sleeve": False,
        "hair_style": "longo" if "cabelo longo" in txt else "curto",
        "shorts": "shorts" in txt or "bermuda" in txt,
        "has_print": False, "print_color": _lin(detalhe),
        "print_shape": "circulo", "collar": False,
        "collar_color": _lin(detalhe), "chain": False,
        "medidas": {}, "pecas": {}, "detalhes": {},
    }
    if subtipo:
        cores["subtipo"] = subtipo
        cores["detalhes"]["subtipo"] = subtipo
    return cores


def categoria_de_texto(descricao):
    txt = " " + _sem_acento(descricao or "") + " "
    for cat, palavras in PALAVRAS:
        if any(p in txt for p in palavras):
            return cat
    return "objeto"


def _run(cmd, timeout, env=None):
    r = subprocess.run(cmd, capture_output=True, text=True,
                       timeout=timeout, env=env)
    if r.returncode != 0:
        raise RuntimeError(
            f"{os.path.basename(cmd[1] if len(cmd) > 1 else cmd[0])} "
            f"falhou: {(r.stderr or r.stdout)[-500:]}")
    return r


def gerar(imagem_b64, descricao, categoria):
    """Pipeline completo. Retorna dict com caminhos e analise."""
    job = uuid.uuid4().hex[:12]
    glb = os.path.join(WORK, f"{job}.glb")
    previa = os.path.join(WORK, f"{job}-previa.png")
    cores_path = os.path.join(WORK, f"{job}-cores.json")
    t0 = time.time()

    if imagem_b64:
        raw = base64.b64decode(imagem_b64.split(",")[-1])
        if len(raw) > 12 * 1024 * 1024:
            raise ValueError("imagem maior que 12MB")
        img_path = os.path.join(WORK, f"{job}-entrada.img")
        cut_path = os.path.join(WORK, f"{job}-cut.png")
        open(img_path, "wb").write(raw)
        env = dict(os.environ)
        try:
            _run([sys.executable, os.path.join(PIPELINE, "recortar_fundo.py"),
                  img_path, cut_path], timeout=180, env=env)
        except Exception:
            # sem recorte ainda da: normaliza pra PNG com alpha cheio
            from PIL import Image
            Image.open(img_path).convert("RGBA").save(cut_path)
        _run([sys.executable, os.path.join(PIPELINE, "extrair_cores.py"),
              cut_path, cores_path], timeout=120)
        analise = json.load(open(cores_path))
        if categoria:  # usuario forcou a categoria
            analise["tipo"] = categoria
            json.dump(analise, open(cores_path, "w"))
        tipo = analise.get("tipo", "objeto")
    else:
        tipo = categoria or categoria_de_texto(descricao)
        analise = cores_de_texto(descricao, tipo)
        cut_path = None
        json.dump(analise, open(cores_path, "w"))

    if tipo == "humano":
        cmd = [BLENDER, "-b", "--factory-startup", "-noaudio",
               "--python", os.path.join(PIPELINE, "personalizar_humano.py"),
               "--", os.path.join(PIPELINE, "humano-base.glb"),
               glb, cores_path, previa]
        if cut_path:
            cmd.append(cut_path)
    else:
        cmd = [BLENDER, "-b", "--factory-startup", "-noaudio",
               "--python", os.path.join(PIPELINE, "montar_objeto.py"),
               "--", cores_path, glb, previa]

    ultimo = None
    for extra in ({}, {"PREVIEW_SAMPLES": "2", "PREVIEW_SIMPLE": "1"}):
        try:
            _run(cmd, timeout=600, env=dict(os.environ, **extra))
            if os.path.exists(glb) and os.path.getsize(glb) > 1000:
                break
        except Exception as e:  # tenta de novo com previa mais leve
            ultimo = e
    if not (os.path.exists(glb) and open(glb, "rb").read(4) == b"glTF"):
        raise RuntimeError(f"geracao falhou: {ultimo}")
    return {"job": job, "tipo": tipo, "analise": analise, "glb": glb,
            "previa": previa if os.path.exists(previa) else None,
            "tempo_s": round(time.time() - t0, 1)}


TOOLS = [
    {
        "name": "gerar_modelo_3d",
        "description": (
            "Gera um modelo 3D (.glb) + imagem de previa a partir de uma "
            "imagem (base64) e/ou descricao de texto. Com imagem, o Sol "
            "identifica o que e (20 categorias: pessoa, carro, moto, "
            "animal, aviao, barco, robo, casa, caminhao, trem, "
            "helicoptero, foguete, tenis etc.), analisa cores/proporcoes "
            "daquela foto e monta o modelo o mais fiel possivel. "
            "Devolve a previa como imagem e o link para baixar o .glb."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "imagem_base64": {
                    "type": "string",
                    "description": "Imagem em base64 (PNG/JPG, com ou sem "
                                   "prefixo data:). Opcional se houver "
                                   "descricao."},
                "descricao": {
                    "type": "string",
                    "description": "Descricao do modelo, ex.: 'moto "
                                   "vermelha', 'robo azul'. Usada sozinha "
                                   "ou junto da imagem."},
                "categoria": {
                    "type": "string",
                    "enum": sorted(CATEGORIAS),
                    "description": "Forca a categoria (opcional; sem ela "
                                   "o Sol identifica pela imagem/texto)."},
            },
        },
    },
    {
        "name": "listar_categorias",
        "description": "Lista as 20 categorias que o gerador Sol 1.0 sabe "
                       "fazer, com subtipos.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "status",
        "description": "Status do servidor do gerador: no ar, tempo ligado, "
                       "modelos gerados e tempo da ultima geracao.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def call_tool(name, args, base_url):
    if name == "listar_categorias":
        linhas = [f"- {k}: {v}" for k, v in CATEGORIAS.items()]
        return {"content": [{"type": "text", "text":
                "Categorias do Sol 1.0 (20):\n" + "\n".join(linhas)}]}
    if name == "status":
        return {"content": [{"type": "text", "text": json.dumps({
            "servidor": "Sol 1.0 MCP (Alves Cloud)", "no_ar": True,
            "ligado_ha_s": int(time.time() - START),
            "categorias": len(CATEGORIAS), **STATS},
            ensure_ascii=False, indent=2)}]}
    if name != "gerar_modelo_3d":
        raise ValueError(f"ferramenta desconhecida: {name}")
    if not args.get("imagem_base64") and not args.get("descricao"):
        raise ValueError("mande imagem_base64 e/ou descricao")
    cat = args.get("categoria")
    if cat and cat not in CATEGORIAS:
        raise ValueError(f"categoria invalida: {cat}")
    with GEN_LOCK:
        try:
            r = gerar(args.get("imagem_base64"), args.get("descricao"), cat)
        except Exception:
            STATS["erros"] += 1
            raise
    STATS["gerados"] += 1
    STATS["ultimo_tempo_s"] = r["tempo_s"]
    glb_url = f"{base_url}/files/{r['job']}.glb"
    previa_url = f"{base_url}/files/{r['job']}-previa.png"
    conf = r["analise"].get("confianca")
    texto = (f"Modelo 3D pronto! Identifiquei: {r['tipo']}"
             + (f" (confianca {conf:.0%})" if isinstance(conf, (int, float))
                and args.get("imagem_base64") else "")
             + f". Gerado em {r['tempo_s']}s.\n"
             f"Baixar o .glb: {glb_url}\nPrevia: {previa_url}\n"
             "(links temporarios, valem por ~1 hora)")
    content = [{"type": "text", "text": texto}]
    if r["previa"]:
        content.append({
            "type": "image",
            "data": base64.b64encode(open(r["previa"], "rb").read()).decode(),
            "mimeType": "image/png"})
    content.append({"type": "resource_link", "uri": glb_url,
                    "name": f"modelo-{r['tipo']}.glb",
                    "mimeType": "model/gltf-binary",
                    "description": "Arquivo .glb do modelo gerado"})
    return {"content": content,
            "structuredContent": {"tipo": r["tipo"], "glb_url": glb_url,
                                  "previa_url": previa_url,
                                  "tempo_s": r["tempo_s"]}}


def handle_rpc(msg, base_url):
    """Retorna (status_http, objeto_resposta|None)."""
    method = msg.get("method", "")
    mid = msg.get("id")
    if method.startswith("notifications/"):
        return 202, None
    def ok(result):
        return 200, {"jsonrpc": "2.0", "id": mid, "result": result}
    def err(code, message):
        return 200, {"jsonrpc": "2.0", "id": mid,
                     "error": {"code": code, "message": message}}
    if method == "initialize":
        params = msg.get("params") or {}
        return ok({
            "protocolVersion": params.get("protocolVersion", "2025-03-26"),
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "sol-1-0-gerador-3d", "version": "1.0.0"},
            "instructions": "Gerador de modelos 3D do Alves Cloud: mande "
                            "uma imagem ou descricao e receba .glb + previa.",
        })
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": TOOLS})
    if method == "tools/call":
        params = msg.get("params") or {}
        try:
            return ok(call_tool(params.get("name"),
                                params.get("arguments") or {}, base_url))
        except Exception as e:
            return ok({"content": [{"type": "text",
                                    "text": f"Erro ao gerar: {e}"}],
                       "isError": True})
    return err(-32601, f"metodo nao suportado: {method}")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *a):
        sys.stderr.write("%s %s\n" % (self.command, self.path))

    def _send(self, code, body=b"", ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _base_url(self):
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host")
        proto = self.headers.get("X-Forwarded-Proto", "https")
        return f"{proto}://{host}"

    def _autorizado(self, query):
        if not TOKEN:
            return True
        auth = self.headers.get("Authorization", "")
        cand = auth[7:] if auth.lower().startswith("bearer ") else \
            (parse_qs(query).get("token") or [""])[0]
        return hmac.compare_digest(cand, TOKEN)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/health"):
            return self._send(200, json.dumps({
                "servico": "Sol 1.0 MCP — gerador de modelos 3D",
                "mcp": "/mcp", "categorias": len(CATEGORIAS),
                "auth": bool(TOKEN)}).encode())
        m = re.fullmatch(r"/files/([a-f0-9]{12}(-previa)?\.(glb|png))", u.path)
        if m:
            path = os.path.join(WORK, m.group(1))
            if os.path.exists(path):
                ctype = "model/gltf-binary" if path.endswith(".glb") \
                    else "image/png"
                return self._send(200, open(path, "rb").read(), ctype)
            return self._send(404, b'{"erro":"arquivo expirado ou nao existe"}')
        if u.path == "/mcp":
            return self._send(405, b'{"erro":"use POST /mcp (JSON-RPC)"}')
        return self._send(404, b'{"erro":"nao encontrado"}')

    def do_POST(self):
        u = urlparse(self.path)
        if u.path != "/mcp":
            return self._send(404, b'{"erro":"nao encontrado"}')
        if not self._autorizado(u.query):
            return self._send(401, b'{"erro":"token invalido"}')
        try:
            n = int(self.headers.get("Content-Length", 0))
            msg = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._send(400, b'{"erro":"JSON invalido"}')
        msgs = msg if isinstance(msg, list) else [msg]
        respostas, status = [], 200
        for m in msgs:
            st, resp = handle_rpc(m, self._base_url())
            status = st
            if resp is not None:
                respostas.append(resp)
        if not respostas:
            return self._send(202)
        body = json.dumps(respostas[0] if len(respostas) == 1
                          else respostas).encode()
        return self._send(200, body)


def limpar_antigos():
    while True:
        time.sleep(900)
        limite = time.time() - 3600
        for f in os.listdir(WORK):
            p = os.path.join(WORK, f)
            try:
                if os.path.getmtime(p) < limite:
                    os.remove(p)
            except OSError:
                pass


if __name__ == "__main__":
    threading.Thread(target=limpar_antigos, daemon=True).start()
    print(f"Sol MCP ouvindo na porta {PORT} (auth={'sim' if TOKEN else 'nao'})",
          flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
