"""Transcribe con Whisper (faster-whisper) los audios de audio/.

Salida en datos/transcripciones/:
    <audio>.json  -> segmentos con inicio, fin, texto y confianza
    <audio>.txt   -> texto legible, con [mm:ss] al inicio de cada segmento y los tramos
                     sin voz marcados como [SIN VOZ mm:ss-mm:ss] (música, silencio o ruido)

El filtro de voz (VAD) de Whisper salta los tramos sin habla; esos huecos se anotan
porque suelen ser música o ruido.

Uso (desde la carpeta del proyecto):
    .venv\\Scripts\\python.exe scripts\\transcribir_audios.py              # modelo small
    .venv\\Scripts\\python.exe scripts\\transcribir_audios.py --modelo base  # más rápido, menos preciso
"""
import argparse
import csv
import json
import os
import time
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
# Nota: si un programa usa también PaddleOCR, faster_whisper debe importarse antes.
from faster_whisper import WhisperModel  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_AUDIO = RAIZ / "audio"
SALIDA = RAIZ / "datos" / "transcripciones"
HUECO_MINIMO = 8  # segundos sin voz que se anotan como tramo aparte


def mmss(s):
    return f"{int(s // 60):02d}:{int(s % 60):02d}"


def leer_registro():
    """{archivo: {medio, provincia}} desde audio/registro_grabacion.csv, si existe."""
    reg = CARPETA_AUDIO / "registro_grabacion.csv"
    if not reg.exists():
        return {}
    with open(reg, encoding="utf-8-sig") as f:
        return {r["archivo"]: r for r in csv.DictReader(f) if r["archivo"]}


def transcribir(modelo, ruta, info):
    inicio = time.time()
    segmentos, datos = modelo.transcribe(
        str(ruta), language="es", beam_size=5, vad_filter=True,
        vad_parameters=dict(min_silence_duration_ms=700), condition_on_previous_text=False)
    segs = [dict(inicio=round(s.start, 1), fin=round(s.end, 1), texto=s.text.strip(),
                 confianza_log=round(s.avg_logprob, 3), prob_sin_voz=round(s.no_speech_prob, 3))
            for s in segmentos]

    lineas, anterior = [], 0.0
    for s in segs:
        if s["inicio"] - anterior >= HUECO_MINIMO:
            lineas.append(f"[SIN VOZ {mmss(anterior)}-{mmss(s['inicio'])}]")
        lineas.append(f"[{mmss(s['inicio'])}] {s['texto']}")
        anterior = s["fin"]
    if datos.duration - anterior >= HUECO_MINIMO:
        lineas.append(f"[SIN VOZ {mmss(anterior)}-{mmss(datos.duration)}]")

    SALIDA.mkdir(parents=True, exist_ok=True)
    encabezado = {"audio": ruta.name, "radio": info.get("medio", ""), "provincia": info.get("provincia", ""),
                  "duracion_s": round(datos.duration, 1), "idioma": datos.language}
    (SALIDA / f"{ruta.stem}.json").write_text(
        json.dumps({**encabezado, "segmentos": segs}, ensure_ascii=False, indent=1), encoding="utf-8")
    (SALIDA / f"{ruta.stem}.txt").write_text(
        f"# {encabezado['radio']} ({encabezado['provincia']}) - {ruta.name}\n" + "\n".join(lineas) + "\n",
        encoding="utf-8")
    return len(segs), datos.duration, time.time() - inicio


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--modelo", default="small", help="tiny, base, small (def.), medium")
    p.add_argument("--rehacer", action="store_true", help="volver a transcribir audios ya hechos")
    args = p.parse_args()

    audios = sorted(a for a in CARPETA_AUDIO.iterdir() if a.suffix in (".mp3", ".aac", ".ogg", ".wav", ".m4a"))
    if not audios:
        raise SystemExit("No hay audios en audio/.")
    registro = leer_registro()
    print(f"Cargando Whisper '{args.modelo}' (CPU, int8)...")
    modelo = WhisperModel(args.modelo, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4)
    for a in audios:
        if (SALIDA / f"{a.stem}.json").exists() and not args.rehacer:
            print(f"  {a.name}: ya transcrito, se salta")
            continue
        n, dur, seg = transcribir(modelo, a, registro.get(a.name, {}))
        print(f"  {a.name}: {n} segmentos, {dur:.0f} s de audio en {seg:.0f} s")
    print(f"Listo. Transcripciones en {SALIDA}")


if __name__ == "__main__":
    main()
