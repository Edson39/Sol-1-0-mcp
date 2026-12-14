"""Previa leve a partir do .glb ja exportado (SO pacote MCP).

Rodada 175: gerar modelo + previa Cycles no mesmo processo
passava do teto de 420MB do Render free (pico 434-560MB). O
server leve gera sem previa e chama este script num processo
separado: importa o .glb e renderiza o estudio leve (384px,
1 sample). Se falhar/estourar, o server usa a previa
simplificada e o .glb ja esta entregue.

Uso: blender -b --python previa_glb.py -- <modelo.glb> <previa.png>
"""
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
args = sys.argv[sys.argv.index("--") + 1:]
glb, preview = args[0], args[1]
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
bpy.ops.import_scene.gltf(filepath=glb)
from previa_estudio import render_studio
render_studio(preview, azimuth=40, elevation=0.30, res_x=320,
              res_y=320, zoom=0.92)
print("PREVIA_GLB_OK", preview)
