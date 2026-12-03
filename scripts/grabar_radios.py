"""Graba a la vez varias radios en vivo del catálogo insumos-clase2/radios.csv.

Elige hasta N radios del departamento que respondieron en la prueba
(respondio_30nov = si), una por provincia primero y, si sobran cupos, completa
con otras. Graba todas al mismo tiempo (un hilo por radio) durante los minutos
indicados y guarda el audio tal como lo emite la radio (mp3/aac), sin recodificar.

Salida en audio/:
    <departamento>_<radio>.mp3 (o .aac / .ogg)
    registro_grabacion.csv  -> qué radios grabaron, cuántos segundos y por qué fallaron

Si la señal se corta, el programa reintenta conectarse hasta completar el tiempo.

Uso (desde la carpeta del proyecto):
    .venv\\Scripts\\python.exe scripts\\grabar_radios.py --departamento Cajamarca
    .venv\\Scripts\\python.exe scripts\\grabar_radios.py --departamento Cusco --max 5 --minutos 2
"""
import argparse
import csv
import re
import threading
import time
import unicodedata
import urllib.request
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CATALOGO = RAIZ / "insumos-clase2" / "radios.csv"
CARPETA_AUDIO = RAIZ / "audio"
USER_AGENT = "grabar-radios/1.0"
EXTENSIONES = {"audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/aac": ".aac", "audio/aacp": ".aac",
               "audio/x-aac": ".aac", "audio/ogg": ".ogg", "application/ogg": ".ogg"}


def slug(s):
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40]


def elegir(departamento, maximo):
    with open(CATALOGO, encoding="utf-8") as f:
        radios = [r for r in csv.DictReader(f)
                  if slug(r["departamento"]) == slug(departamento) and r["respondio_30nov"] == "si"]
    elegidas, provincias = [], set()
    for r in radios:  # primero una por provincia
        if r["provincia"] not in provincias and len(elegidas) < maximo:
            elegidas.append(r)
            provincias.add(r["provincia"])
    for r in radios:  # luego completa los cupos
        if r not in elegidas and len(elegidas) < maximo:
            elegidas.append(r)
    return elegidas


def grabar(radio, segundos, resultado):
    """Graba una radio hasta completar `segundos`, reconectando si se corta."""
    base = CARPETA_AUDIO / f"{slug(radio['departamento'])}_{slug(radio['medio'])}"
    fin = time.time() + segundos
    bytes_totales, conexiones, error, archivo = 0, 0, "", None
    salida = None
    while time.time() < fin:
        try:
            # Zeno.fm responde 401 si el cliente se identifica como navegador ("Mozilla/...").
            req = urllib.request.Request(radio["stream"], headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=15) as resp:
                conexiones += 1
                if salida is None:
                    tipo = resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
                    if tipo.startswith(("text/", "application/vnd.apple", "audio/x-mpegurl")):
                        raise ValueError(f"no es audio directo (Content-Type: {tipo})")
                    archivo = base.with_suffix(EXTENSIONES.get(tipo, ".mp3"))
                    salida = open(archivo, "wb")
                while time.time() < fin:
                    bloque = resp.read(16384)
                    if not bloque:
                        break
                    salida.write(bloque)
                    bytes_totales += len(bloque)
        except Exception as e:  # anotar y reintentar si queda tiempo
            error = f"{type(e).__name__}: {e}"[:200]
            if salida is None and conexiones == 0 and time.time() > fin - segundos + 60:
                break  # un minuto sin lograr conectar: se da por perdida
            time.sleep(3)
    if salida:
        salida.close()
    resultado.update(archivo=archivo.name if archivo else "", bytes=bytes_totales,
                     conexiones=conexiones, ultimo_error=error)


def duracion(archivo):
    """Segundos de audio reales del archivo (con PyAV, que viene con faster-whisper)."""
    try:
        import av
        with av.open(str(archivo)) as c:
            s = c.streams.audio[0]
            ultimo = 0
            for paquete in c.demux(s):
                if paquete.pts is not None:
                    ultimo = max(ultimo, float((paquete.pts + (paquete.duration or 0)) * s.time_base))
            return round(ultimo, 1)
    except Exception:
        return 0.0


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--departamento", required=True)
    p.add_argument("--max", type=int, default=8)
    p.add_argument("--minutos", type=float, default=5)
    args = p.parse_args()

    radios = elegir(args.departamento, args.max)
    if not radios:
        raise SystemExit(f"No hay radios que respondieron en {args.departamento}.")
    CARPETA_AUDIO.mkdir(exist_ok=True)
    segundos = args.minutos * 60
    inicio = datetime.now()
    print(f"{inicio:%H:%M:%S} Grabando {len(radios)} radios de {args.departamento} "
          f"durante {args.minutos:g} min...")

    resultados = [dict(medio=r["medio"], provincia=r["provincia"], stream=r["stream"]) for r in radios]
    hilos = [threading.Thread(target=grabar, args=(r, segundos, res)) for r, res in zip(radios, resultados)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    for res in resultados:
        seg = duracion(CARPETA_AUDIO / res["archivo"]) if res["archivo"] else 0.0
        res["segundos_audio"] = seg
        res["grabo"] = "si" if seg >= 0.9 * segundos else ("parcial" if seg > 0 else "no")
        res["inicio"] = f"{inicio:%Y-%m-%d %H:%M:%S}"

    campos = ["inicio", "medio", "provincia", "grabo", "segundos_audio", "bytes", "conexiones",
              "archivo", "ultimo_error", "stream"]
    with open(CARPETA_AUDIO / "registro_grabacion.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        w.writerows(resultados)

    print(f"{datetime.now():%H:%M:%S} Listo.\n")
    for res in resultados:
        print(f"  [{res['grabo']:>7}] {res['medio'][:38]:38} {res['provincia']:12} "
              f"{res['segundos_audio']:>6.0f} s  {res['bytes'] / 1e6:5.1f} MB  {res['ultimo_error'][:70]}")


if __name__ == "__main__":
    main()
