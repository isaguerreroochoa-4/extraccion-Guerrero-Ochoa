"""Comprueba que faster-whisper y PaddleOCR cargan en el entorno .venv.

IMPORTANTE (Windows): si un mismo programa usa los dos, importa
faster_whisper ANTES que paddle/paddleocr. En el orden contrario,
ctranslate2 (motor de faster-whisper) falla con
"OSError: [WinError 127]" por un choque de librerías internas.

Uso:  .venv\\Scripts\\python.exe scripts\\probar_entorno.py
"""
import os

os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

# 1) Primero faster-whisper
import faster_whisper
from faster_whisper import WhisperModel

WhisperModel("tiny", device="cpu", compute_type="int8")
print("faster-whisper", faster_whisper.__version__, "-> OK")

# 2) Después PaddleOCR
import paddle
from paddleocr import PaddleOCR

PaddleOCR(
    lang="es",
    use_doc_orientation_classify=False,
    use_doc_unwarping=False,
    use_textline_orientation=False,
)
print("paddlepaddle", paddle.__version__, "+ PaddleOCR -> OK")
