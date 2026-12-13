# Sol 1.0 MCP — gerador de modelos 3D ☀️🧊

Servidor MCP remoto do gerador de modelos 3D do Alves Cloud, pra
hospedar no **Render** e adicionar como **conector personalizado no
Claude** (pelo celular mesmo). Quem usa pede por imagem ou texto e
recebe a prévia + link pra baixar o arquivo `.glb`.

São **35 categorias**: pessoa, carro, moto, animal, cadeira, sofá,
objeto, avião, barco, bicicleta, robô, dinossauro, casa, árvore,
guitarra, caminhão/ônibus, trem, helicóptero, foguete, tênis, drone,
navio, mesa, luminária, prédio, controle, celular, TV/monitor,
notebook, fone, geladeira, teclado, planta, hambúrguer e castelo —
com subtipos (picape, esportiva, scooter, trail, ave, lancha,
sobrado, violão/elétrica...). Com
imagem, ele identifica o que é e analisa cores/proporções daquela
foto pra montar o modelo o mais fiel possível.

## Ferramentas MCP

| Ferramenta | O que faz |
|---|---|
| `gerar_modelo_3d` | `imagem_base64` e/ou `descricao` (+ `categoria` opcional) → prévia (imagem) + link do `.glb`. Com `incluir_glb_base64: true`, devolve também o `.glb` em base64 em `structuredContent.glb_base64` (com `glb_tamanho_bytes`), pra embutir em HTML/jogo |
| `listar_categorias` | Lista as 35 categorias e subtipos |
| `status` | Servidor no ar, tempo ligado, modelos gerados |

## Como subir no Render (pelo celular)

1. Coloque esta pasta num repositório do **GitHub** (pode ser privado).
2. No **render.com**: **New +** → **Web Service** → conecte o
   repositório.
3. Configuração:
   - **Runtime/Environment:** Docker (ele detecta o `Dockerfile`)
   - **Instance type:** Free
   - **Health check path:** `/`
4. Em **Environment Variables**, adicione:
   - `MCP_TOKEN` = uma senha longa inventada por você (recomendado;
     sem ela, qualquer um com a URL usa o gerador)
5. **Create Web Service** e espere o build (a primeira vez demora:
   baixa o Blender, ~10–20 min no plano free).
6. Quando ficar **Live**, sua URL é algo como
   `https://sol-1-0-mcp.onrender.com`

> Atalho: o arquivo `render.yaml` desta pasta é um *Blueprint* do
> Render — **New + → Blueprint** apontando pro repositório já cria o
> serviço configurado; aí é só preencher o `MCP_TOKEN`.

## Como adicionar no Claude

1. No app/site do Claude: **Configurações → Conectores →
   Adicionar conector personalizado**.
2. Nome: `Sol 1.0 — Modelos 3D`
3. URL do servidor MCP remoto:
   ```
   https://sol-1-0-mcp.onrender.com/mcp?token=SEU_TOKEN
   ```
   (troque pelo seu domínio do Render e pelo token que você criou;
   se não definiu `MCP_TOKEN`, use só `.../mcp`)
4. Salve, ative o conector na conversa e peça, por exemplo:
   *"gera um modelo 3D dessa moto"* (com a imagem) ou
   *"faz um robô azul em 3D"*.

## Limitações honestas (plano free do Render)

- **Dorme após ~15 min sem uso**: a primeira chamada depois disso
  demora ~1 min pra acordar, além do tempo de geração.
- **CPU fraca e sem GPU**: gerar leva bem mais que no bot do
  Discord — espere algo como **1 a 3 minutos por modelo** no free
  (aqui são ~10–15s). Uma geração por vez; pedidos simultâneos
  esperam na fila.
- **Modo leve (só neste MCP)**: o plano free tem 512MB de RAM e a
  geração completa passava disso, derrubando o servidor. Por isso
  aqui a prévia é 512px com 1 sample e sem denoiser, os materiais
  são planos (sem textura procedural) e cada geração tem teto de
  memória — se estourar, ela é encerrada com erro legível em vez
  de derrubar o servidor, e o `.glb` (exportado antes da prévia)
  ainda é entregue, com prévia simplificada se necessário. O
  gerador do bot Sol no Discord e da Sol 1.0 **não** usa modo
  leve: continua com qualidade total.
- **Links do `.glb` são temporários** (até **24 horas** enquanto o
  servidor estiver no ar; reinício/deploy apaga o disco efêmero
  antes): baixe ou embuta logo. **CORS é liberado**
  (`Access-Control-Allow-Origin: *`, com preflight `OPTIONS`) em
  `/files/*` e `/mcp`, então um jogo/página de outra origem
  consegue buscar o `.glb` direto do link. Pra não depender de
  link nenhum, peça `incluir_glb_base64: true` e embuta o base64
  no HTML (a resposta cresce ~33% sobre o tamanho do `.glb`,
  típico 100 KB–1,5 MB).
- O recorte de fundo usa só o modelo leve (u2netp); foto com fundo
  muito poluído pode identificar pior que no bot.
- É o mesmo gerador por peças do bot: aproxima a foto, não é
  réplica — costas/profundidade são inventadas e rosto não tem
  semelhança facial.

## Rodar local (teste)

```bash
pip install -r requirements.txt   # pillow, numpy, onnxruntime
BLENDER_BIN=/caminho/do/blender PORT=8000 MCP_TOKEN=teste python server.py
# MCP em http://localhost:8000/mcp?token=teste
```

Estrutura: `server.py` (MCP em JSON-RPC/HTTP, só biblioteca padrão),
`pipeline/` (o gerador do bot Sol), `models/u2netp/` (recorte de
fundo), `Dockerfile`, `render.yaml`.

## Saída pronta pra jogo (rodada 20)

O `.glb` vem em **metros aproximados** por categoria (carro 4,4 m,
moto 2,1 m, celular 0,16 m...), origem no **chão/centro**, frente
**+X**, raiz `Sol_<categoria>` com extras (`sol_dimensoes_m` etc.).
Peças móveis têm **pivô no eixo** com nome legível e extras
`sol_tipo`/`sol_eixo_giro`: `Roda_Dianteira_Esquerda` (gira em Z),
`Direcao`/`Direcao_Dianteira_*` (guidão/garfo ou kingpin),
`Rotor_Principal`, `Rotor_1..4` (drone), `Helice`, `Volante`,
`Pedais`. O resto é estático por material (`Carro_Principal`,
`Moto_Vidro`...). LOD opcional: `SOL_LOD=1` gera também um
`-lod.glb` decimado ao lado (padrão desligado).
