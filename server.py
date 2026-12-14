#!/usr/bin/env python3
"""Sol 1.0 — servidor MCP remoto do gerador de modelos 3D (Alves Cloud).

Protocolo MCP (streamable HTTP) implementado direto em JSON-RPC 2.0
sobre a biblioteca padrao, sem SDK: initialize, ping, tools/list e
tools/call. Rota MCP: POST /mcp. Saude: GET /. Arquivos gerados:
GET /files/<id>.glb e /files/<id>-previa.png (temporarios, ate
24h enquanto o servidor estiver no ar; CORS liberado pra qualquer
pagina/jogo buscar o .glb de outra origem).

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
import signal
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
# Modo leve: padrao neste pacote (Render free = 512MB). So afeta
# esta copia do gerador; o bot do Discord usa ~/workspace/tools/
# com qualidade total e nao le esta variavel.
LIGHT = os.environ.get("SOL_LIGHT_MODE", "1") == "1"
MAX_RSS_MB = int(os.environ.get("SOL_MAX_RSS_MB", "420"))
WORK = os.environ.get("SOL_WORK_DIR", "/tmp/sol-mcp")
# Validade dos links /files: 24h (disco efemero do Render;
# reinicio/deploy apaga antes). Limpeza tambem limita o total.
FILE_TTL_S = int(float(os.environ.get("SOL_FILE_TTL_HOURS", "24")) * 3600)
MAX_WORK_MB = int(os.environ.get("SOL_MAX_WORK_MB", "200"))
os.makedirs(WORK, exist_ok=True)
START = time.time()
GEN_LOCK = threading.Lock()  # 1 geracao por vez (RAM do plano free)
STATS = {"gerados": 0, "erros": 0, "ultimo_tempo_s": None,
         "cache_hits": 0}
# rodada 187: cache de resultado por texto (descricao+categoria
# normalizados -> glb/previa ja gerados; pedido repetido nao
# paga Blender de novo). Teto de 20 entradas, arquivos no WORK.
_CACHE_TEXTO = {}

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
    "drone": "drone (quadricoptero com camera)",
    "navio": "navio cargueiro (conteineres)",
    "mesa": "mesa (retangular ou redonda)",
    "luminaria": "luminaria (mesa ou chao)",
    "predio": "predio (grade de janelas)",
    "controle": "controle de videogame (gamepad)",
    "celular": "celular/smartphone",
    "tv": "televisao ou monitor",
    "notebook": "notebook/laptop",
    "fone": "fone de ouvido (headphone)",
    "geladeira": "geladeira (duplex, side by side)",
    "teclado": "teclado (musical/piano ou de computador)",
    "planta": "planta em vaso / flor",
    "hamburguer": "hamburguer/lanche",
    "castelo": "castelo medieval",
    "estante": "estante de livros/prateleira",
    "cama": "cama (solteiro ou casal)",
    "bateria": "bateria musical (kit com pratos)",
    "pizza": "pizza",
    "guarda_roupa": "guarda-roupa/armario",
    "fogao": "fogao (4 bocas com forno)",
    "ventilador": "ventilador de coluna (pas giram, animacao)",
    "skate": "skate (shape com rodas)",
    "bola": "bola (futebol/basquete)",
    "mochila": "mochila (bolso frontal e alcas)",
    "relogio": "relogio de pulso",
    "microondas": "micro-ondas (porta abre, animacao)",
    "patinete": "patinete (rodas giram, animacao)",
    "mala": "mala de viagem com rodinhas e alca telescopica",
    "capacete": "capacete integral com viseira",
    "garrafa": "garrafa com rotulo",
    "caneca": "caneca com alca e pires",
    "guarda_chuva": "guarda-chuva aberto (copa com gomos e cabo em J)",
    "livro": "livro/caderno (capa, lombada e paginas)",
    "chave": "chave de porta com argola",
    "oculos": "oculos de sol/grau (aros e lentes)",
    "chapeu": "chapeu de aba / bone",
    "quadro": "quadro com moldura (paisagem ou foto)",
    "relogio_parede": "relogio de parede (ponteiros giram, animacao)",
    "bota": "bota de cano alto com cadarco",
    "camera": "camera fotografica com lente",
    "violino": "violino (corpo em 8, voluta e cordas)",
    "panela": "panela com tampa (tampa abre, animacao)",
    # rodada 73/79: categorias novas
    "trompete": "trompete (pistoes animados)",
    "cadeira_gamer": "cadeira gamer (encosto reclina, animacao)",
    "ar_condicionado": "ar-condicionado split (aleta oscila)",
    "maquina_lavar": "maquina de lavar frontal (porta abre)",
    "aspirador": "aspirador de po com mangueira e rodas",
    "halteres": "halteres (par com anilhas)",
    # rodada 82/89: categorias novas
    "barraca": "barraca de camping (porta abre, animacao)",
    "fogueira": "fogueira com chamas animadas",
    "microfone": "microfone com grade e fio",
    "saxofone": "saxofone (teclas animadas)",
    "patins": "patins inline (rodas giram, animacao)",
    "carrinho_bebe": "carrinho de bebe com capota (rodas giram)",
    # rodada 92: categorias finais
    "piano": "piano de cauda (tampa aberta, pedais)",
    "computador": "computador de mesa (monitor, torre, teclado, mouse)",
    "impressora": "impressora com papel na entrada e na saida",
    "chinelo": "par de chinelos (sola e tiras)",
    "submarino": "submarino (torre, periscopio, helice)",
    "esteira": "esteira de academia (lona e console)",
    # rodadas 131-139: 20 categorias novas (105 no total com os props de rua)
    "trator": "trator agricola (rodas traseiras grandes)",
    "empilhadeira": "empilhadeira (torre e garfos que sobem)",
    "escavadeira": "escavadeira (lanca e cacamba articuladas)",
    "guindaste": "guindaste (lanca, cabo e gancho)",
    "tanque_guerra": "tanque de guerra (torre e canhao)",
    "canhao": "canhao de artilharia",
    "dragao": "dragao (asas, cauda e chifres)",
    "unicornio": "unicornio (chifre e crina)",
    "balao": "balao de ar quente (cesto e queimador)",
    "paraquedas": "paraquedista com paraquedas aberto",
    "prancha_surf": "prancha de surf em pe (desenho da foto)",
    "caiaque": "caiaque com remo",
    "jetski": "jetski",
    "espada": "espada (lamina, guarda e cabo)",
    "escudo": "escudo medieval (brasao da foto)",
    "machado": "machado de batalha",
    "picareta": "picareta",
    "satelite": "satelite (paineis solares)",
    "telescopio": "telescopio em tripe",
    "globo": "globo terrestre em suporte (gira, animacao)",
    # rodadas 191-193: props de rua (105 categorias)
    "bau": "bau de tesouro (tampa abre, animacao)",
    "barril": "barril de madeira/metal (pivo de rolagem)",
    "semaforo": "semaforo de transito (ciclo de luzes animado)",
    "hidrante": "hidrante de incendio (tampa rosqueia, animacao)",
}

# palavras-chave (sem acento) -> categoria, para pedido so por texto
PALAVRAS = [
    ("helicoptero", ["helicoptero"]), ("foguete", ["foguete", "nave espacial"]),
    ("caminhao", ["caminhao", "onibus", "carreta", "kombi", "van",
                  "micro-onibus", "micro onibus"]),
    ("trem", ["trem", "metro", "locomotiva"]),
    # rodada 196: props novos (caminhao antes: "bau do caminhao"
    # continua caminhao, nao bau de tesouro)
    ("semaforo", ["semaforo", "sinal de transito",
                  "farol de transito"]),
    ("hidrante", ["hidrante"]),
    ("barril", ["barril", "tonel", "tambor de oleo",
                "tambor de metal"]),
    ("bau", ["bau de tesouro", "bau do tesouro", "bau"]),
    ("drone", ["drone", "quadricoptero"]),
    ("navio", ["navio", "cargueiro", "conteineiro"]),
    ("celular", ["celular", "smartphone", "iphone", "telefone"]),
    ("tv", ["televisao", "monitor", "tv"]),
    ("notebook", ["notebook", "laptop", "macbook"]),
    ("fone", ["fone", "headphone", "headset"]),
    ("geladeira", ["geladeira", "refrigerador"]),
    ("piano", ["piano de cauda", "piano"]),
    ("teclado", ["teclado"]),
    ("planta", ["planta", "flor", "vaso"]),
    ("hamburguer", ["hamburguer", "lanche", "burger"]),
    ("castelo", ["castelo"]),
    ("guarda_roupa", ["guarda-roupa", "guarda roupa", "armario"]),
    ("estante", ["estante", "prateleira", "livreiro"]),
    ("bateria", ["bateria", "drums"]),
    ("pizza", ["pizza"]),
    ("sofa", ["sofa-cama", "sofa cama"]),
    ("cama", ["cama", "colchao"]),
    ("fogao", ["fogao", "cooktop"]),
    ("ventilador", ["ventilador"]),
    ("skate", ["skate", "longboard"]),
    ("bola", ["bola", "futebol", "basquete"]),
    ("mochila", ["mochila"]),
    ("relogio_parede", ["relogio de parede"]),
    ("relogio", ["relogio"]),
    ("microondas", ["microondas", "micro-ondas"]),
    ("patinete", ["patinete", "scooter eletrico"]),
    ("mala", ["mala", "bagagem"]),
    ("capacete", ["capacete"]),
    ("garrafa", ["garrafa"]),
    ("caneca", ["caneca", "xicara"]),
    ("controle", ["controle", "gamepad", "joystick"]),
    ("luminaria", ["luminaria", "abajur", "lampada"]),
    ("mesa", ["mesa", "escrivaninha"]),
    ("predio", ["predio", "edificio"]),
    ("moto", ["moto", "motocicleta", "titan", "cg ", "scooter",
              "esportiva", "trail", "cross"]),
    ("bicicleta", ["bicicleta", "bike"]),
    ("carro", ["carro", "picape", "pickup", "suv", "hatch", "sedan", "seda ",
               "caminhonete", "fusca", "conversivel", "utilitario",
               "ambulancia", "viatura", "taxi"]),
    ("aviao", ["aviao", "caca", "jato"]),
    ("barco", ["barco", "veleiro", "lancha"]),
    ("dinossauro", ["dinossauro", "t-rex", "trex", "dino"]),
    ("aspirador", ["aspirador robo", "robo aspirador"]),
    ("robo", ["robo", "android"]),
    ("guitarra", ["guitarra", "violao"]),
    ("cadeira_gamer", ["cadeira gamer", "cadeira de jogo"]),
    ("cadeira", ["cadeira"]), ("sofa", ["sofa", "poltrona"]),
    ("casa", ["casa", "sobrado"]),
    ("arvore", ["arvore", "pinheiro", "palmeira"]),
    ("tenis", ["tenis", "sapato", "chuteira"]),
    ("animal", ["cachorro", "cachorrinho", "cao", "gato", "gatinho",
                "passaro", "ave", "peixe", "cavalo", "animal",
                "tubarao", "leao", "elefante", "coelho", "urso",
                "gatinha", "cavalinho", "cachorra", "gata", "egua"]),
    ("humano", ["pessoa", "homem", "mulher", "menino", "menina",
                "personagem", "garoto", "garota", "crianca",
                "menininho", "menininha", "senhor", "senhora",
                "rapaz", "moca"]),
    # rodada 59: categorias da rodada 54 por texto. Oculos/chapeu
    # ficam depois de humano: "homem de chapeu" e pessoa com
    # chapeu, nao um chapeu solto.
    ("guarda_chuva", ["guarda-chuva", "guarda chuva", "sombrinha",
                      "guarda-sol", "guarda sol"]),
    ("livro", ["livro", "caderno", "revista", "agenda", "diario"]),
    ("chave", ["chave", "chaveiro"]),
    ("oculos", ["oculos"]),
    ("chapeu", ["chapeu", "bone", "gorro", "cartola"]),
    # rodada 69: categorias da rodada 63 por texto (camera depois
    # de drone: "drone com camera" segue drone)
    ("quadro", ["quadro", "pintura emoldurada"]),
    ("bota", ["bota", "botina", "coturno"]),
    ("camera", ["camera fotografica", "camera", "maquina fotografica"]),
    ("violino", ["violino"]),
    ("panela", ["panela", "cacaroa", "cacrola"]),
    # rodada 79: categorias novas por texto (cadeira gamer e
    # maquina de lavar antes das genericas cadeira/camera)
    ("maquina_lavar", ["maquina de lavar", "lavadora de roupas",
                       "lava e seca"]),
    ("ar_condicionado", ["ar-condicionado", "ar condicionado",
                         "split"]),
    ("trompete", ["trompete", "corneta"]),
    ("aspirador", ["aspirador de po", "aspirador"]),
    ("halteres", ["halteres", "halter", "pesos de academia"]),
    # rodada 89: categorias novas por texto (carrinho de bebe
    # nao casa com "carro" pela fronteira de palavra)
    ("carrinho_bebe", ["carrinho de bebe", "carrinho do bebe"]),
    ("barraca", ["barraca de camping", "barraca", "tenda"]),
    ("fogueira", ["fogueira", "fogo de acampamento"]),
    ("microfone", ["microfone", "mic"]),
    ("saxofone", ["saxofone", "sax"]),
    ("patins", ["patins", "patins inline", "roller"]),
    # rodada 92: categorias finais por texto
    ("computador", ["computador", "pc gamer", "setup gamer", "desktop"]),
    ("impressora", ["impressora"]),
    ("chinelo", ["chinelo", "sandalia", "havaianas"]),
    ("submarino", ["submarino"]),
    ("esteira", ["esteira de academia", "esteira"]),
    # rodadas 131-139 por texto
    ("trator", ["trator"]), ("empilhadeira", ["empilhadeira"]),
    ("escavadeira", ["escavadeira", "retroescavadeira"]),
    ("guindaste", ["guindaste", "grua"]),
    ("tanque_guerra", ["tanque de guerra", "blindado"]),
    ("canhao", ["canhao de artilharia", "canhao"]),
    ("dragao", ["dragao"]), ("unicornio", ["unicornio"]),
    ("balao", ["balao de ar quente", "balao"]),
    ("paraquedas", ["paraquedas", "paraquedista"]),
    ("prancha_surf", ["prancha de surf", "prancha"]),
    ("caiaque", ["caiaque", "canoa"]), ("jetski", ["jetski", "jet ski"]),
    ("espada", ["espada", "katana"]), ("escudo", ["escudo medieval", "escudo"]),
    ("machado", ["machado"]), ("picareta", ["picareta"]),
    ("satelite", ["satelite"]), ("telescopio", ["telescopio"]),
    ("globo", ["globo terrestre", "globo"]),
]
SUBTIPOS_TEXTO = ["monitor", "side_by_side", "picape", "esportivo", "suv", "hatch", "onibus", "caca",
                  "lancha", "veleiro", "sobrado", "ave", "peixe", "cavalo",
                  "felino", "cao", "scooter", "trail", "cross", "naked",
                  "custom", "violao", "eletrica", "redonda", "chao",
                  # rodada 69: subtipos que o builder ja entende
                  "piano", "metro", "flor", "casal", "seda", "esportiva"]
CORES_TEXTO = {
    "azul marinho": (0.02, 0.05, 0.35), "verde agua": (0.2, 0.8, 0.65),
    # rodada 69: cores compostas segunda passada
    "azul celeste": (0.45, 0.75, 0.95), "azul petroleo": (0.02, 0.25, 0.35),
    "verde musgo": (0.25, 0.38, 0.18), "verde limao": (0.55, 0.85, 0.15),
    "rosa choque": (0.95, 0.15, 0.55), "cinza chumbo": (0.28, 0.29, 0.32),
    "laranja queimado": (0.75, 0.32, 0.08), "amarelo ouro": (0.92, 0.72, 0.12),
    "vermelho vivo": (0.92, 0.06, 0.06), "marrom cafe": (0.32, 0.18, 0.09),
    "vinho": (0.4, 0.05, 0.12), "inox": (0.72, 0.74, 0.76),
    "madeira": (0.45, 0.3, 0.16), "creme": (0.93, 0.88, 0.75),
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
    # rodada 184: cores compostas pt-BR
    "azul bebe": (0.62, 0.82, 0.98), "azul piscina": (0.15, 0.75, 0.85),
    "verde bandeira": (0.05, 0.55, 0.25), "verde militar": (0.32, 0.38, 0.22),
    "amarelo canario": (0.98, 0.85, 0.15), "vermelho ferrari": (0.85, 0.05, 0.05),
    "cor de rosa": (0.96, 0.72, 0.78), "rosa bebe": (0.98, 0.80, 0.85),
    "cinza grafite": (0.22, 0.23, 0.26), "preto piano": (0.03, 0.03, 0.04),
    "branco gelo": (0.94, 0.96, 0.98), "lilas": (0.78, 0.68, 0.92),
    "violeta": (0.55, 0.25, 0.85), "magenta": (0.9, 0.1, 0.6),
    "ciano": (0.1, 0.85, 0.9), "oliva": (0.45, 0.48, 0.22),
    "terracota": (0.72, 0.35, 0.22), "salmao": (0.98, 0.55, 0.45),
    "mostarda": (0.85, 0.65, 0.15), "chocolate": (0.35, 0.18, 0.08),
}


def _sem_acento(s):
    return unicodedata.normalize("NFKD", s.lower()).encode(
        "ascii", "ignore").decode()


def _lin(rgb):
    return [round(c ** 2.2, 4) for c in rgb]


def cores_de_texto(descricao, categoria):
    """Monta o JSON de cores a partir da descricao (sem imagem)."""
    txt = _sem_acento(descricao or "")
    _achadas = [(m.start(), nome) for nome in CORES_TEXTO
                for m in [re.search(r"\b" + nome + r"\b", txt)] if m]
    # rodada 69: principal e a PRIMEIRA cor citada no texto
    # ("moto preta e vermelha" e preta, nao vermelha)
    _nomes = [nome for _, nome in sorted(_achadas)]
    # rodada 59/69: cor composta nao conta a simples de novo
    # ("azul marinho" nao vira principal marinho + secundaria azul)
    for _comp in [n for n in _nomes if " " in n]:
        for _parte in _comp.split():
            if _parte in _nomes:
                _nomes.remove(_parte)
    achadas = [CORES_TEXTO[n] for n in _nomes]
    principal = achadas[0] if achadas else (0.1, 0.35, 0.85)
    secundaria = achadas[1] if len(achadas) > 1 else (0.08, 0.08, 0.09)
    detalhe = achadas[2] if len(achadas) > 2 else (0.85, 0.85, 0.87)
    subtipo = next((s for s in SUBTIPOS_TEXTO
                    if re.search(r"\b" + s + r"\b", txt)), None)
    if not subtipo and "side by side" in txt:
        subtipo = "side_by_side"  # rodada 59: forma escrita
    if categoria == "animal":
        subtipo = subtipo or ("ave" if "passaro" in txt or "ave" in txt
                              else "peixe" if "peixe" in txt or "tubarao" in txt
                              else "cavalo" if "cavalo" in txt
                              else "felino" if "gato" in txt else "cao")
    cores = {
        "tipo": categoria, "confianca": 1.0, "material": "plastico",
        "aspect": {"celular": 0.45, "predio": 0.6, "luminaria": 0.65,
                   "guitarra": 0.4, "foguete": 0.42, "mesa": 1.45,
                   "drone": 1.8, "navio": 1.9, "controle": 1.55,
                   "carro": 2.35, "moto": 1.62,
                   # rodada 89: aspecto das categorias novas
                   "barraca": 1.15, "fogueira": 0.85,
                   "microfone": 0.38, "saxofone": 0.80,
                   "patins": 1.20,
                   "carrinho_bebe": 1.55,
                   # rodada 99: aspecto das categorias finais
                   "piano": 1.25, "computador": 1.15,
                   "impressora": 1.05, "chinelo": 0.55,
                   "submarino": 1.65,
                   "esteira": 1.35}.get(categoria, 1.4),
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
        # rodada 89: acessorios da rodada 85 por texto
        "gravata": "gravata" in txt, "gravata_cor": _lin(secundaria),
        "brinco": "brinco" in txt,
        "pulseira": "pulseira" in txt,
        "pulseira_cor": _lin(secundaria),
        # rodada 99: acessorios da rodada 95 por texto
        "cachecol": "cachecol" in txt,
        "cachecol_cor": _lin(secundaria),
        "luva": "luva" in txt, "luva_cor": _lin(secundaria),
        "print_shape": "circulo",
        # rodada 99: coleira do animal por texto
        "collar": "coleira" in txt,
        "collar_color": _lin(secundaria), "chain": False,
        "medidas": {}, "pecas": {}, "detalhes": {},
    }
    # rodada 89: cor por peca das categorias novas (corpo =
    # principal citada, acento = segunda cor)
    if categoria in ("barraca", "fogueira", "microfone", "saxofone",
                     "patins", "carrinho_bebe", "trompete",
                     "cadeira_gamer", "ar_condicionado",
                     "maquina_lavar", "aspirador", "halteres",
                     # rodada 99: categorias finais
                     "piano", "computador", "impressora", "chinelo",
                     "submarino", "esteira"):
        cores["pecas"] = {"corpo": _lin(principal),
                          "acento": _lin(secundaria)}
    # rodada 184: material/acabamento citados no texto mandam
    # (antes "carro preto fosco"/"robo cromado" saiam plastico
    # padrao e "cadeira de madeira" so ganhava a cor)
    for _pal, _mat in (("madeira", "madeira"), ("couro", "couro"),
                       ("tecido", "tecido"), ("veludo", "tecido"),
                       ("vidro", "vidro"), ("ceramica", "ceramica"),
                       ("borracha", "borracha"), ("metal", "metal"),
                       ("cromado", "metal"), ("inox", "metal"),
                       ("aluminio", "metal"), ("ferro", "metal")):
        if re.search(r"\b" + _pal + r"\b", txt):
            cores["material"] = _mat
            break
    for _pal, _acab in (("fosco", "fosco"), ("fosca", "fosco"),
                        ("brilhante", "brilhante"),
                        ("cromado", "metalico"), ("metalizado", "metalico"),
                        ("transparente", "transparente")):
        if re.search(r"\b" + _pal + r"\b", txt):
            cores["acabamento"] = _acab
            break
    # rodada 185: subtipos por sinonimo pt-BR
    _alias_sub = {"trilha": "trail", "conversivel": "esportivo",
                  "caminhonete": "picape", "kombi": "onibus",
                  "van": "onibus", "ambulancia": "ambulancia",
                  "viatura": "viatura", "taxi": "taxi",
                  "bis": "scooter", "cachorro": "cao",
                  "gato": "felino", "passaro": "ave",
                  "frost free": "side_by_side",
                  # rodada 197: subtipos dos props
                  "tesouro": "tesouro", "tambor": "metal",
                  "pedestre": "pedestre"}
    for _pal, _sub in _alias_sub.items():
        if re.search(r"\b" + _pal + r"\b", txt):
            subtipo = _sub
            break
    if categoria == "moto" and subtipo == "esportivo":
        subtipo = "esportiva"
    # rodada 185: acessorios da pessoa por texto (mochila nas
    # costas entra no modelo, nao so o chapeu/oculos/barba)
    if categoria == "humano":
        cores["mochila"] = "mochila" in txt
        cores["mochila_cor"] = _lin(secundaria)
        cores["vestido"] = "vestido" in txt
        cores["vestido_cor"] = _lin(principal)
    # rodada 185: texto sem categoria reconhecida nao finge
    # certeza -- aviso legivel com exemplos do que funciona
    if categoria == "objeto":
        cores["aviso_texto"] = (
            "nao reconheci a categoria nessa descricao; gerei um "
            "objeto generico. Tente nomear o objeto, ex.: 'moto "
            "vermelha', 'cachorro marrom', 'carro azul' -- ou "
            "mande uma imagem.")
    if subtipo:
        cores["subtipo"] = subtipo
        cores["detalhes"]["subtipo"] = subtipo
    # rodada 69: pose por texto (rodada 61 entrega sentado/
    # deitado/costas no builder)
    if categoria in ("humano", "animal"):
        for _pose, _palavras in (("sentado", ("sentado", "sentada")),
                                 ("deitado", ("deitado", "deitada")),
                                 ("costas", ("de costas",))):
            if any(re.search(r"\b" + _p + r"\b", txt)
                   for _p in _palavras):
                cores["detalhes"]["pose"] = _pose
                break
    return cores


def normalizar_categoria(cat):
    """Rodada 69: categoria forcada aceita caixa/acento/espaco
    ("Carro", "relógio de parede"); invalida levanta ValueError
    com sugestao, nunca gera objeto generico em silencio."""
    if not cat:
        return None
    norm = _sem_acento(str(cat)).strip().replace("-", "_").replace(" ", "_")
    norm = {"relogio_de_parede": "relogio_parede",
            "maquina_de_lavar": "maquina_lavar",
            "ar": "ar_condicionado",
            "gamer": "cadeira_gamer",
            "carrinho_de_bebe": "carrinho_bebe",
            # rodada 99: aliases das categorias finais
            "pc": "computador", "desktop": "computador",
            "havaianas": "chinelo", "sandalia": "chinelo",
            "piano_de_cauda": "piano",
            "esteira_de_academia": "esteira"}.get(norm, norm)
    if norm in CATEGORIAS:
        return norm
    import difflib
    sug = difflib.get_close_matches(norm, CATEGORIAS, n=3, cutoff=0.5)
    raise ValueError(
        f"categoria invalida: {cat!r}"
        + (f" (quis dizer: {', '.join(sug)}?)" if sug else "")
        + f". Categorias validas: {', '.join(sorted(CATEGORIAS))}")


# rodada 184: expressoes que contem a palavra mas nao sao o objeto
_EXCECOES_TEXTO = ("aviao de papel", "chave de fenda", "chave inglesa",
                   "bateria de carro", "bateria do carro",
                   "bateria de celular", "tanque de lavar",
                   "tanque de combustivel", "cama de gato",
                   "pe de mesa", "cabeca de chave")


def categoria_de_texto(descricao):
    # rodada 59: fronteira de palavra (+plural simples). Substring
    # pura errava feio: "chave"->animal (aVE), "casaco"->casa,
    # "motor"->moto, "bolacha"->bola.
    txt = _sem_acento(descricao or "")
    if any(e in txt for e in _EXCECOES_TEXTO):
        return "objeto"
    # rodada 185: "homem com mochila/chapeu/oculos" e pessoa com
    # acessorio, nao o acessorio solto (mochila vinha antes de
    # humano na lista e roubava o pedido)
    if re.search(r"\b(pessoa|homem|mulher|menino|menina|menininho|"
                 r"menininha|garoto|garota|crianca|senhor|senhora|"
                 r"rapaz|moca|personagem)\b[^.]*\bcom\b", txt):
        return "humano"
    for cat, palavras in PALAVRAS:
        for p in palavras:
            if re.search(r"(?<![a-z0-9])" + re.escape(p.strip())
                         + r"(?:s|es)?(?![a-z0-9])", txt):
                return cat
    return "objeto"


def _rss_grupo_mb(pgid):
    total = 0
    try:
        for nome in os.listdir("/proc"):
            if not nome.isdigit():
                continue
            try:
                with open(f"/proc/{nome}/stat", "rb") as f:
                    partes = f.read().rsplit(b")", 1)[-1].split()
                if int(partes[2]) != pgid:  # pgrp
                    continue
                with open(f"/proc/{nome}/status") as f:
                    for linha in f:
                        if linha.startswith("VmRSS:"):
                            total += int(linha.split()[1])
                            break
            except Exception:
                continue
    except Exception:
        return 0
    return total / 1024


def _run(cmd, timeout, env=None, max_rss_mb=None):
    """Roda subprocesso com timeout e teto de memoria.

    Se estourar o teto (ex.: Blender pesado demais pro Render
    free), mata o grupo inteiro ANTES de o container cair por
    OOM — o servidor continua de pe e devolve erro legivel.
    Saida vai pra arquivo temporario (sem pipe entupindo nem
    acumular log na RAM).
    """
    limite = max_rss_mb if max_rss_mb is not None else (
        MAX_RSS_MB if LIGHT else 0)
    log_path = os.path.join(WORK, f"log-{uuid.uuid4().hex[:8]}.txt")
    pico = 0.0
    estourou = False
    with open(log_path, "wb") as log:
        proc = subprocess.Popen(cmd, stdout=log,
                                stderr=subprocess.STDOUT,
                                env=env, start_new_session=True)
        t0 = time.time()
        while proc.poll() is None:
            if limite:
                pico = max(pico, _rss_grupo_mb(proc.pid))
                if pico > limite:
                    estourou = True
                    break
            if time.time() - t0 > timeout:
                break
            time.sleep(0.25)
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except Exception:
                proc.kill()
            proc.wait()
            trecho = ""
            try:
                with open(log_path, "rb") as f:
                    trecho = f.read()[-800:].decode("utf-8", "replace")
            except Exception:
                pass
            os.unlink(log_path)
            if estourou:
                raise MemoryError(
                    f"processo passou de {limite}MB de RAM "
                    f"(pico {pico:.0f}MB) e foi encerrado pra nao "
                    f"derrubar o servidor")
            raise TimeoutError(
                f"processo passou de {timeout}s e foi encerrado")
    trecho = ""
    try:
        with open(log_path, "rb") as f:
            trecho = f.read()[-1500:].decode("utf-8", "replace")
    except Exception:
        pass
    try:
        os.unlink(log_path)
    except OSError:
        pass
    if proc.returncode != 0:
        nome = os.path.basename(cmd[1] if len(cmd) > 1 else cmd[0])
        raise RuntimeError(f"{nome} falhou (codigo "
                           f"{proc.returncode}): {trecho[-500:]}")
    return trecho


def _env_leve(extra=None):
    env = dict(os.environ)
    if LIGHT:
        env.update({
            "SOL_LIGHT_MODE": "1",
            "OMP_THREAD_LIMIT": "1", "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
            "MALLOC_ARENA_MAX": "2",
        })
    if extra:
        env.update(extra)
    return env


def _glb_valido(path):
    try:
        return (os.path.getsize(path) > 1000
                and open(path, "rb").read(4) == b"glTF")
    except Exception:
        return False


def _previa_simples(path, tipo):
    """Previa de reserva (PIL, sem Blender) quando a previa 3D
    nao coube na memoria. O .glb continua sendo o modelo real."""
    try:
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (512, 512), (26, 43, 82))
        d = ImageDraw.Draw(img)
        d.ellipse([156, 96, 356, 296], fill=(250, 190, 40))
        d.text((256, 360), "Sol 1.0", fill=(255, 255, 255),
               anchor="mm")
        d.text((256, 392), f"modelo: {tipo}", fill=(210, 220, 240),
               anchor="mm")
        d.text((256, 424), "previa simplificada (modo leve)",
               fill=(160, 175, 205), anchor="mm")
        img.save(path, "PNG")
        return True
    except Exception:
        return False

# rodada 186: previa leve por rasterizador PIL/numpy direto do
# .glb (sem Blender). Medido: previa Cycles leve pico ~655MB
# local (estourava o teto de 420MB do Render e caia na previa
# simplificada com logo); raster 58-84MB, 0,4-0,7s, imagem
# limpa do modelo real (flat shading, cor media da textura).
# So o MCP leve usa; bot/Sol 1.0 seguem previa Cycles aprovada.

def _acc(js,binbuf,i):
    import numpy as np
    a=js['accessors'][i]; bv=js['bufferViews'][a['bufferView']]
    dt={5126:'f4',5123:'u2',5125:'u4',5121:'u1',5122:'i2'}[a['componentType']]
    n={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']]
    off=bv.get('byteOffset',0)+a.get('byteOffset',0)
    arr=np.frombuffer(binbuf,dtype=dt,count=a['count']*n,offset=off).reshape(-1,n)
    return arr.astype(np.float64) if dt=='f4' else arr

def _mat_cor(js,binbuf,mi,cache):
    import io
    import numpy as np
    from PIL import Image
    if mi in cache: return cache[mi]
    cor=(0.7,0.7,0.7)
    try:
        m=js['materials'][mi]; pbr=m.get('pbrMetallicRoughness',{})
        if 'baseColorFactor' in pbr:
            cor=tuple(pbr['baseColorFactor'][:3])
        tex=pbr.get('baseColorTexture')
        if tex is not None:
            img_i=js['textures'][tex['index']]['source']
            im=js['images'][img_i]; bv=js['bufferViews'][im['bufferView']]
            raw=binbuf[bv.get('byteOffset',0):bv.get('byteOffset',0)+bv['byteLength']]
            pil=Image.open(io.BytesIO(raw)).convert('RGB').resize((16,16))
            a=np.asarray(pil,float)/255.0
            # media ponderada pelo desvio (cor dominante, nao cinza lavado)
            media=a.reshape(-1,3).mean(0)
            cor=tuple(float(c) for c in media)
            if 'baseColorFactor' in pbr:
                cor=tuple(cor[i]*pbr['baseColorFactor'][i] for i in range(3))
    except Exception:
        pass
    cache[mi]=cor; return cor

def _trs(n):
    import numpy as np
    t=np.array(n.get('translation',[0,0,0]),float)
    q=n.get('rotation',[0,0,0,1]); x,y,z,w=q
    R=np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],
                [2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],
                [2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])
    s=np.array(n.get('scale',[1,1,1]),float)
    M=np.eye(4); M[:3,:3]=R@np.diag(s); M[:3,3]=t
    if 'matrix' in n: M=np.array(n['matrix'],float).reshape(4,4).T
    return M

def _previa_raster(glb_path,out_path,tamanho=512):
    import io, math, struct
    import numpy as np
    from PIL import Image, ImageDraw
    data=open(glb_path,'rb').read()
    if data[:4]!=b'glTF': return False
    ln=struct.unpack('<I',data[12:16])[0]
    js=json.loads(data[20:20+ln]); resto=data[20+ln:]
    bln=struct.unpack('<I',resto[:4])[0]; binbuf=resto[8:8+bln]
    tris=[]; cache={}
    def visita(ni,M):
        n=js['nodes'][ni]; M=M@_trs(n)
        if 'mesh' in n:
            for prim in js['meshes'][n['mesh']]['primitives']:
                pos=_acc(js,binbuf,prim['attributes']['POSITION'])
                pos=np.hstack([pos,np.ones((len(pos),1))])@M.T
                if 'indices' in prim:
                    idx=_acc(js,binbuf,prim['indices']).ravel().astype(int)
                else:
                    idx=np.arange(len(pos))
                cor=_mat_cor(js,binbuf,prim.get('material',0),cache) if 'material' in prim else (0.7,0.7,0.7)
                tris.append((pos[:,:3],idx.reshape(-1,3),cor))
        for c in n.get('children',[]): visita(c,M)
    for ni in js['scenes'][js.get('scene',0)]['nodes']:
        visita(ni,np.eye(4))
    if not tris: return False
    todos=np.vstack([t[0] for t in tris])
    centro=(todos.min(0)+todos.max(0))/2; raio=max(np.linalg.norm(todos.max(0)-todos.min(0))/2,1e-6)
    # camera 3/4: frente do modelo -Y (glTF +Z?) usa azimute 40 elev 18
    az,el=math.radians(35),math.radians(18)
    olho=centro+raio*3.2*np.array([math.cos(el)*math.sin(az),math.sin(el),math.cos(el)*math.cos(az)])  # glTF: Y pra cima
    fwd=(centro-olho); fwd/=np.linalg.norm(fwd)
    right=np.cross(fwd,[0,1,0]); right/=np.linalg.norm(right)
    up=np.cross(right,fwd)
    luz=np.array([0.4,0.75,-0.5]); luz/=np.linalg.norm(luz)
    img=Image.new('RGB',(tamanho,tamanho),(38,52,84))
    d=ImageDraw.Draw(img)
    # fundo gradiente simples
    for yy in range(tamanho):
        f=yy/tamanho; d.line([(0,yy),(tamanho,yy)],fill=(int(52-26*f),int(72-30*f),int(112-36*f)))
    faces=[]
    for pos,idx,cor in tris:
        rel=pos-centro
        sx=rel@right; sy=rel@up; sz=rel@fwd
        escala=tamanho*0.42/raio
        px=tamanho/2+sx*escala; py=tamanho/2-sy*escala
        tri=pos[idx]
        nrm=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
        nl=np.linalg.norm(nrm,axis=1,keepdims=True); nrm=nrm/np.maximum(nl,1e-9)
        dif=np.clip(nrm@luz,0,1)*0.75+0.25
        prof=sz[idx].mean(1)
        for i in range(len(idx)):
            faces.append((prof[i],px[idx[i]],py[idx[i]],cor,dif[i]))
    faces.sort(key=lambda f:-f[0])
    for _,xs,ys,cor,dif in faces:
        c=tuple(int(255*min(1,(v**0.4545)*dif)) for v in cor)
        d.polygon(list(zip(xs,ys)),fill=c)
    img.save(out_path,'PNG',optimize=True)
    return True



def gerar(imagem_b64, descricao, categoria):
    """Pipeline completo. Retorna dict com caminhos e analise."""
    categoria = normalizar_categoria(categoria)
    job = uuid.uuid4().hex[:12]
    _chave_cache = None
    if not imagem_b64 and descricao:
        _chave_cache = hashlib.sha256(
            (_sem_acento(descricao).strip() + "|" +
             (categoria or "")).encode()).hexdigest()[:24]
        _hit = _CACHE_TEXTO.get(_chave_cache)
        if _hit and _glb_valido(_hit["glb"]):
            import shutil
            glb_c = os.path.join(WORK, f"{job}.glb")
            previa_c = os.path.join(WORK, f"{job}-previa.png")
            shutil.copyfile(_hit["glb"], glb_c)
            previa_ok = False
            if _hit.get("previa") and os.path.exists(_hit["previa"]):
                shutil.copyfile(_hit["previa"], previa_c)
                previa_ok = True
            STATS["cache_hits"] += 1
            return {"job": job, "tipo": _hit["tipo"],
                    "analise": dict(_hit["analise"]), "glb": glb_c,
                    "previa": previa_c if previa_ok else None,
                    "tempo_s": 0.1, "cache": True}
    glb = os.path.join(WORK, f"{job}.glb")
    previa = os.path.join(WORK, f"{job}-previa.png")
    cores_path = os.path.join(WORK, f"{job}-cores.json")
    t0 = time.time()

    if not imagem_b64 and not (descricao or "").strip() \
            and not categoria:
        raise ValueError("mande imagem_base64 e/ou descricao "
                         "(ex.: 'moto vermelha')")
    if descricao is not None and not isinstance(descricao, str):
        raise ValueError("descricao precisa ser texto")
    if descricao and len(descricao) > 500:
        raise ValueError("descricao longa demais (maximo 500 caracteres)")
    if imagem_b64:
        if not isinstance(imagem_b64, str):
            raise ValueError("imagem_base64 precisa ser texto base64")
        _b64 = imagem_b64.split(",")[-1].strip()
        _b64 = "".join(_b64.split())  # quebra de linha/espaco ok
        if not _b64:
            raise ValueError("imagem_base64 vazio: mande a imagem "
                             "em base64 ou uma descricao")
        if len(_b64) > 16 * 1024 * 1024:
            raise ValueError("imagem grande demais (base64 acima "
                             "de 16MB); reduza a imagem")
        try:
            raw = base64.b64decode(_b64, validate=True)
        except Exception:
            raise ValueError("imagem_base64 invalido: nao e base64 "
                             "valido (mande PNG/JPG em base64, com "
                             "ou sem prefixo data:image/...)")
        _magics = (b"\x89PNG", b"\xff\xd8\xff", b"GIF8",
                   b"RIFF", b"BM")
        if not raw.startswith(_magics):
            raise ValueError("imagem_base64 nao parece uma imagem "
                             "(esperado PNG, JPG, WebP ou GIF)")
        limite_mb = 8 if LIGHT else 12
        if len(raw) > limite_mb * 1024 * 1024:
            raise ValueError(f"imagem maior que {limite_mb}MB")
        img_path = os.path.join(WORK, f"{job}-entrada.img")
        cut_path = os.path.join(WORK, f"{job}-cut.png")
        open(img_path, "wb").write(raw)
        try:
            _run([sys.executable, os.path.join(PIPELINE, "recortar_fundo.py"),
                  img_path, cut_path], timeout=90, env=_env_leve())
        except Exception:
            # sem recorte ainda da: normaliza pra PNG com alpha cheio
            from PIL import Image
            im = Image.open(img_path).convert("RGBA")
            if LIGHT:
                im.thumbnail((640, 640), Image.Resampling.LANCZOS)
            im.save(cut_path)
        _run([sys.executable, os.path.join(PIPELINE, "extrair_cores.py"),
              cut_path, cores_path], timeout=60, env=_env_leve())
        # IA de visao opcional (Gemini): so se GEMINI_API_KEY estiver
        # definida no ambiente do deploy (nunca no repo) e a categoria
        # nao foi forcada; falha cai pras regras sem quebrar
        if os.environ.get("GEMINI_API_KEY") and not categoria:
            try:
                _run([sys.executable,
                      os.path.join(PIPELINE, "analisar_gemini.py"),
                      img_path, cut_path, cores_path],
                     timeout=30, env=_env_leve())
            except Exception:
                pass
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
        if os.environ.get("GEMINI_API_KEY") and not categoria:
            try:
                _run([sys.executable,
                      os.path.join(PIPELINE, "analisar_gemini.py"),
                      "--texto-fundir", descricao, cores_path],
                     timeout=30, env=_env_leve())
                analise = json.load(open(cores_path))
                tipo = analise.get("tipo", tipo)
            except Exception:
                pass

    # pessoa: base corporal e o PADRAO (rodada 158; credito
    # CC-BY-4.0 de Wawan Ngawi/theba5tard no README e nos
    # metadados do .glb); humano-base antigo e o fallback.
    comandos = []
    if tipo == "humano":
        for _base in ("humano-base-corporal.glb", "humano-base.glb"):
            _bp = os.path.join(PIPELINE, _base)
            if not os.path.exists(_bp):
                continue
            _cmd = [BLENDER, "-b", "--factory-startup", "-noaudio",
                    "--python",
                    os.path.join(PIPELINE, "personalizar_humano.py"),
                    "--", _bp, glb, cores_path, previa]
            if cut_path:
                _cmd.append(cut_path)
            comandos.append(_cmd)
    else:
        comandos = [[BLENDER, "-b", "--factory-startup", "-noaudio",
                     "--python",
                     os.path.join(PIPELINE, "montar_objeto.py"),
                     "--", cores_path, glb, previa]]

    # Modo leve (rodada 175): modelo+previa no mesmo processo
    # passava do teto de 420MB (pico 427-560MB medidos com o
    # pipeline de 105 categorias). Gera SEM previa (cabe) e a
    # previa sai depois, do .glb, em processo separado.
    # Fora do leve: modelo + previa, retry sem previa.
    # Pessoa: se a base corporal falhar, tenta a antiga.
    ultimo = None
    _extras = ({"SOL_NO_PREVIEW": "1"},) if LIGHT else \
        ({}, {"SOL_NO_PREVIEW": "1"})
    for cmd in comandos:
        for extra in _extras:
            try:
                _run(cmd, timeout=300, env=_env_leve(extra))
            except Exception as e:
                ultimo = e
            if _glb_valido(glb):
                break
        if _glb_valido(glb):
            break
    if not _glb_valido(glb):
        raise RuntimeError(
            f"nao consegui gerar o modelo ({ultimo}). Tente de "
            f"novo ou mande uma imagem menor/mais simples.")
    previa_ok = os.path.exists(previa) and os.path.getsize(previa) > 1000
    if not previa_ok and LIGHT:
        # rodada 186: raster direto do .glb (58MB) antes do
        # Blender (655MB, estourava o teto); Blender vira
        # reserva se o raster falhar, simplificada por ultimo
        try:
            previa_ok = _previa_raster(glb, previa)
        except Exception:
            previa_ok = False
        if not previa_ok:
            try:
                _run([BLENDER, "-b", "--factory-startup", "-noaudio",
                      "--python",
                      os.path.join(PIPELINE, "previa_glb.py"),
                      "--", glb, previa],
                     timeout=180, env=_env_leve())
            except Exception:
                pass
            previa_ok = os.path.exists(previa) \
                and os.path.getsize(previa) > 1000
    if not previa_ok:
        previa_ok = _previa_simples(previa, tipo)
    elif LIGHT:
        # previa menor no retorno = menos RAM no base64
        try:
            from PIL import Image
            from PIL import ImageFilter
            im = Image.open(previa).convert("RGB")
            if max(im.size) > 512:
                im.thumbnail((512, 512), Image.Resampling.LANCZOS)
            # 1 sample sem denoiser granula; mediana barata suaviza
            im = im.filter(ImageFilter.MedianFilter(3))
            im.save(previa, "PNG", optimize=True)
        except Exception:
            pass
    for lixo in (cores_path,
                 os.path.join(WORK, f"{job}-entrada.img"),
                 os.path.join(WORK, f"{job}-cut.png")):
        try:
            os.unlink(lixo)
        except OSError:
            pass
    if _chave_cache:
        if len(_CACHE_TEXTO) >= 20:
            _CACHE_TEXTO.pop(next(iter(_CACHE_TEXTO)))
        _CACHE_TEXTO[_chave_cache] = {
            "tipo": tipo, "analise": dict(analise), "glb": glb,
            "previa": previa if previa_ok else None}
    return {"job": job, "tipo": tipo, "analise": analise, "glb": glb,
            "previa": previa if previa_ok else None,
            "tempo_s": round(time.time() - t0, 1)}

TOOLS = [
    {
        "name": "gerar_modelo_3d",
        "description": (
            "Gera um modelo 3D (.glb) + imagem de previa a partir de uma "
            "imagem (base64) e/ou descricao de texto. Com imagem, o Sol "
            "identifica o que e (105 categorias: pessoa, carro, moto, "
            "animal, aviao, barco, robo, casa, caminhao, trem, "
            "helicoptero, foguete, tenis etc.), analisa cores/proporcoes "
            "daquela foto e monta o modelo o mais fiel possivel. "
            "Devolve a previa como imagem e o link para baixar o .glb "
            "(CORS liberado, vale ate 24h). Com incluir_glb_base64=true "
            "devolve tambem o .glb em base64, pra embutir em HTML/jogo "
            "sem depender do link."),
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
                "incluir_glb_base64": {
                    "type": "boolean",
                    "description": "Se true, devolve tambem o arquivo "
                                   ".glb codificado em base64 em "
                                   "structuredContent.glb_base64 (e o "
                                   "tamanho em glb_tamanho_bytes), pra "
                                   "embutir em HTML/jogo. Aumenta a "
                                   "resposta em ~33% sobre o tamanho do "
                                   ".glb (tipico: 100KB-1,5MB)."},
            },
        },
    },
    {
        "name": "listar_categorias",
        "description": "Lista as 105 categorias que o gerador Sol 1.0 sabe "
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
                f"Categorias do Sol 1.0 ({len(CATEGORIAS)}):\n" + "\n".join(linhas)}]}
    if name == "status":
        return {"content": [{"type": "text", "text": json.dumps({
            "servidor": "Sol 1.0 MCP (Alves Cloud)", "no_ar": True,
            "ligado_ha_s": int(time.time() - START),
            "modo_leve": LIGHT, "cors": True,
            "validade_links_h": FILE_TTL_S // 3600,
            "categorias": len(CATEGORIAS),
            "gemini_opcional_configurado":
                bool(os.environ.get("GEMINI_API_KEY")),
            "cache_texto_entradas": len(_CACHE_TEXTO), **STATS},
            ensure_ascii=False, indent=2)}]}
    if name != "gerar_modelo_3d":
        raise ValueError(f"ferramenta desconhecida: {name}")
    if not args.get("imagem_base64") and not args.get("descricao"):
        raise ValueError("mande imagem_base64 e/ou descricao")
    cat = normalizar_categoria(args.get("categoria"))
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
             f"(links temporarios, valem ate {FILE_TTL_S // 3600}h "
             "enquanto o servidor estiver no ar; CORS liberado)")
    if r["analise"].get("aviso_texto"):
        texto += "\n⚠️ " + r["analise"]["aviso_texto"]
    if r.get("cache"):
        texto += "\n(resultado do cache: mesmo pedido de texto)"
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
    structured = {"tipo": r["tipo"], "glb_url": glb_url,
                  "previa_url": previa_url, "tempo_s": r["tempo_s"],
                  "validade_links_h": FILE_TTL_S // 3600}
    if args.get("incluir_glb_base64"):
        dados = open(r["glb"], "rb").read()
        structured["glb_base64"] = base64.b64encode(dados).decode()
        structured["glb_tamanho_bytes"] = len(dados)
        content[0]["text"] += (
            f"\n.glb em base64 incluido em structuredContent."
            f"glb_base64 ({len(dados)} bytes; "
            f"{len(structured['glb_base64'])} caracteres) — da pra "
            "embutir direto em HTML/jogo, sem depender do link.")
    return {"content": content, "structuredContent": structured}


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
        # CORS liberado: jogo/pagina de qualquer origem consegue
        # buscar o .glb de /files (e chamar o /mcp) sem Failed to fetch.
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods",
                         "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers",
                         "Content-Type, Authorization, Mcp-Session-Id, "
                         "MCP-Protocol-Version, Last-Event-ID")
        self.send_header("Access-Control-Expose-Headers",
                         "Content-Length, Content-Type, Mcp-Session-Id")
        self.send_header("Access-Control-Max-Age", "86400")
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

    def do_OPTIONS(self):
        # preflight do navegador (fetch de outra origem)
        return self._send(204)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/health"):
            return self._send(200, json.dumps({
                "servico": "Sol 1.0 MCP — gerador de modelos 3D",
                "mcp": "/mcp", "categorias": len(CATEGORIAS),
                "auth": bool(TOKEN), "cors": True,
                "validade_links_h": FILE_TTL_S // 3600}).encode())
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
        limite = time.time() - FILE_TTL_S
        arquivos = []
        for f in os.listdir(WORK):
            p = os.path.join(WORK, f)
            try:
                arquivos.append((os.path.getmtime(p),
                                 os.path.getsize(p), p))
            except OSError:
                pass
        # expira por idade (24h) e limita o total em disco
        total = sum(t for _, t, _ in arquivos)
        for mtime, tamanho, p in sorted(arquivos):
            if mtime < limite or total > MAX_WORK_MB * 1024 * 1024:
                try:
                    os.remove(p)
                    total -= tamanho
                except OSError:
                    pass


if __name__ == "__main__":
    threading.Thread(target=limpar_antigos, daemon=True).start()
    print(f"Sol MCP ouvindo na porta {PORT} (auth={'sim' if TOKEN else 'nao'})",
          flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
