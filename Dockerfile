# Sol 1.0 MCP — gerador de modelos 3D no Render
FROM python:3.12-slim

# Blender 4.5.3 oficial (mesma versao usada no bot do Discord).
# O tarball tem ~360MB; a imagem final fica em torno de 1,6-1,9GB.
ARG BLENDER_VERSION=4.5.3
ARG BLENDER_URL=https://download.blender.org/release/Blender4.5/blender-4.5.3-linux-x64.tar.xz

RUN apt-get update && apt-get install -y --no-install-recommends \
        curl xz-utils ca-certificates \
        libgl1 libegl1 libx11-6 libxi6 libxkbcommon0 libsm6 libice6 \
        libxrender1 libxext6 libxfixes3 libdbus-1-3 libfontconfig1 \
    && curl -fsSL "$BLENDER_URL" -o /tmp/blender.tar.xz \
    && mkdir -p /opt/blender \
    && tar -xJf /tmp/blender.tar.xz -C /opt/blender --strip-components=1 \
    && rm /tmp/blender.tar.xz \
    && apt-get purge -y curl xz-utils && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*

ENV BLENDER_BIN=/opt/blender/blender \
    PYTHONUNBUFFERED=1 \
    OMP_THREAD_LIMIT=1 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    MALLOC_ARENA_MAX=2 \
    SOL_LIGHT_MODE=1 \
    SOL_MAX_RSS_MB=420

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY server.py .
COPY pipeline/ pipeline/
# Binarios nao vao no git (push so aceita texto): as bases humanas vem em
# base64 e o u2netp.onnx e baixado da release oficial do rembg.
RUN python -c "import base64,pathlib; [pathlib.Path('pipeline/'+n).write_bytes(base64.b64decode(pathlib.Path('pipeline/'+n+'.b64').read_text())) for n in ('humano-base.glb','humano-base-corporal.glb')]" \
    && mkdir -p models/u2netp \
    && python -c "import urllib.request; urllib.request.urlretrieve('https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx','models/u2netp/u2netp.onnx')" \
    && ls -lh pipeline/humano-base.glb pipeline/humano-base-corporal.glb models/u2netp/u2netp.onnx

# Render injeta $PORT; 8000 e o padrao local
EXPOSE 8000
CMD ["python", "server.py"]
