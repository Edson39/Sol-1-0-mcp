# Base corporal (rodada 140, 2026-12-14)

Arquivo: `humano-base-corporal.glb` (gerado por `preparar_base_corporal.py`).

Origem: GLB enviado pelo Edson ("usar so o corpo"), modelo
"Ski Mask Robber (FIVEM)", autor **Wawan Ngawi / theba5tard**,
fonte **Sketchfab**, licença **CC-BY-4.0**. Atribuição obrigatória
em qualquer distribuição (inclusive MCP público, se um dia entrar):
autor + Sketchfab + CC-BY-4.0.

O que foi feito: mantidos só os volumes corporais (torso/casaco,
tronco/braços, pernas, mãos, calçados); removidos balaclava, gorro,
óculos, detalhes do rosto e bolsa/alça; cabeça/cabelo/rosto simples
recriados; normalizado ~1,78 m, origem no chão, frente em +X;
texturas pesadas trocadas por materiais planos por zona
(repintáveis). Original 3,9 MB → cópia otimizada ~0,38 MB.
Sem rig/skin/animações (o original também não tinha); torso/braços/
pernas são volumes das peças de roupa, não corpo nu.

Uso: base **PADRÃO de pessoa desde a rodada 158** (decisão do
Edson em 2026-12-14); o poller do Discord usa por padrão e cai
automaticamente no humano-base antigo se o arquivo faltar ou a
geração falhar (`SOL_BASE_PESSOA=antiga` força o antigo;
`base_corporal: false` na análise também). Personalização
(proporções, acessórios, estampa, poses) portada nas rodadas
150/158; falta rig/animações andar-idle (só a base antiga tem) e
decalque da estampa da foto. No sync do MCP (rodada 175) esta
base + crédito CC-BY-4.0 devem ir juntos no README/metadados,
com modo leve só no MCP.
