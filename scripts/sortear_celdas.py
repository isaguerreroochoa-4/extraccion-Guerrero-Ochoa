"""Sortea celdas de los CSV de datos/ para compararlas a mano con el escaneado.

Para cada celda guarda el recorte del cuadro original con la fila marcada en rojo
y arma una hoja de comparación:

    datos/control_manual/celdas_sorteadas.csv   (llenar: valor_escaneado, coincide, nota)
    datos/control_manual/hoja_comparacion.html  (para mirar las imágenes)
    datos/control_manual/celda-XX.png

El sorteo usa una semilla fija, así que se puede repetir y da las mismas celdas.

Uso:  .venv\\Scripts\\python.exe scripts\\sortear_celdas.py [--n 10] [--semilla 2026]
"""
import argparse
import base64
import csv
import io
import json
import random
import re
import unicodedata
from pathlib import Path

import pypdfium2 as pdfium
from PIL import ImageDraw

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / "datos"
OCR = DATOS / "ocr"
PDFS = RAIZ / "insumos-clase2" / "pdfs-escaneados"
SALIDA = DATOS / "control_manual"
DPI = 200  # misma resolución que usó ocr_pdfs.py, para que coincidan las coordenadas

TABLAS = {
    "cuadro_conflictos_por_region.csv": "CONFLICTOS SOCIALES POR ESTADO, SEGUN REGION",
    "cuadro_conflictos_por_autoridad_tipo.csv": "CONFLICTOS SOCIALES POR AUTORIDAD COMPETENTE",
    "cuadro_conflictos_nuevos_por_mes.csv": "CONFLICTOS SOCIALES NUEVOS REGISTRADOS",
    "cuadro_conflictos_por_tipo.csv": "PERU: CONFLICTOS SOCIALES, SEGUN TIPO",
    "cuadro_socioambientales_por_actividad.csv": "CONFLICTOS SOCIOAMBIENTALES, SEGUN ACTIVIDAD",
    "cuadro_muertos_heridos.csv": "MUERTOS Y/O HERIDOS EN CONFLICTOS",
}
MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Set", "Oct", "Nov", "Dic"]


def norm(s):
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^A-Z0-9]", "", s.upper())


def todas_las_celdas():
    celdas = []
    for arch in TABLAS:
        with open(DATOS / arch, encoding="utf-8-sig") as f:
            filas = list(csv.DictReader(f))
        cols = list(filas[0].keys())
        for f in filas:
            for c in cols[2:]:
                celdas.append(dict(csv=arch, mes=f["mes"], fila=f[cols[1]], columna=c, valor_csv=f[c]))
    return celdas


def ubicar(celda):
    """Devuelve (carpeta_ocr, n_pagina, renglones_del_cuadro, cuadro_n)."""
    carpeta = next(d for d in OCR.iterdir() if d.name[12:19] == celda["mes"])
    for j in sorted(carpeta.glob("pagina-*.json")):
        rs = json.loads(j.read_text(encoding="utf-8"))["renglones"]
        for i, r in enumerate(rs):
            if norm(TABLAS[celda["csv"]]) in norm(" ".join(b["texto"] for b in r)):
                fin = i
                while fin < len(rs) and not rs[fin][0]["texto"].startswith("Fuente"):
                    fin += 1
                previo = " ".join(b["texto"] for b in rs[i - 1]) if i else ""
                m = re.search(r"(\d+)", previo)
                return carpeta, int(j.stem[-2:]), rs[max(0, i - 1):fin + 1], (m.group(1) if m else "?")
    raise LookupError(f"no encontré el cuadro de {celda}")


def marco_fila(celda, renglones):
    """Rectángulo (x0, y0, x1, y1) de la fila o celda a resaltar."""
    if celda["csv"] == "cuadro_conflictos_nuevos_por_mes.csv":
        anio, mes = map(int, celda["fila"].split("-"))
        i = next(k for k, r in enumerate(renglones) if sum(b["texto"] in MESES for b in r) >= 12)
        meses = [b for b in renglones[i] if b["texto"] in MESES]
        # el primer mes de la serie es el mismo mes del año anterior al reporte
        ra, rm = map(int, celda["mes"].split("-"))
        k = (anio * 12 + mes) - ((ra - 1) * 12 + rm)
        b = meses[k]
        abajo = renglones[i + 1] if i + 1 < len(renglones) else renglones[i]
        return b["x0"] - 12, b["y0"] - 6, b["x1"] + 12, max(x["y1"] for x in abajo) + 6
    clave = norm(celda["fila"])[:14]
    x0 = min(b["x0"] for r in renglones for b in r)
    x1 = max(b["x1"] for r in renglones for b in r)
    for k, r in enumerate(renglones):
        etiqueta = norm(" ".join(b["texto"] for b in r))
        if clave and (etiqueta.startswith(clave) or etiqueta.startswith("CASO" + clave)):
            y0 = min(b["y0"] for b in r)
            y1 = max(b["y1"] for b in r)
            return x0 - 8, y0 - 5, x1 + 8, y1 + 5
    return None


def recortar(celda, carpeta, pagina, renglones):
    pdf = pdfium.PdfDocument(str(PDFS / f"{carpeta.name}-escaneado.pdf"))
    img = pdf[pagina - 1].render(scale=DPI / 72).to_pil().convert("RGB")
    pdf.close()
    y0 = max(0, min(b["y0"] for b in renglones[0]) - 20)
    y1 = min(img.height, max(b["y1"] for b in renglones[-1]) + 20)
    marco = marco_fila(celda, renglones)
    if marco:
        d = ImageDraw.Draw(img)
        d.rectangle(marco, outline=(220, 0, 0), width=5)
    return img.crop((0, y0, img.width, y1))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--n", type=int, default=10)
    p.add_argument("--semilla", type=int, default=2026)
    args = p.parse_args()

    celdas = todas_las_celdas()
    elegidas = random.Random(args.semilla).sample(celdas, args.n)
    SALIDA.mkdir(parents=True, exist_ok=True)

    tarjetas = []
    for k, c in enumerate(elegidas, start=1):
        carpeta, pagina, renglones, cuadro_n = ubicar(c)
        img = recortar(c, carpeta, pagina, renglones)
        img.save(SALIDA / f"celda-{k:02d}.png")
        c.update(id=k, pdf=f"{carpeta.name}-escaneado.pdf", pagina=pagina, cuadro=f"N° {cuadro_n}",
                 valor_escaneado="", coincide="", nota="")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        tarjetas.append((c, base64.b64encode(buf.getvalue()).decode()))

    campos = ["id", "csv", "mes", "fila", "columna", "valor_csv", "pdf", "pagina", "cuadro",
              "valor_escaneado", "coincide", "nota"]
    with open(SALIDA / "celdas_sorteadas.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        w.writerows(c for c, _ in tarjetas)

    html = [f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Control manual de celdas</title><style>
:root{{--bg:#fff;--fg:#1a1a1a;--muted:#666;--line:#ddd;--card:#fafafa}}
@media (prefers-color-scheme:dark){{:root{{--bg:#1b1b1b;--fg:#eee;--muted:#aaa;--line:#444;--card:#242424}}}}
body{{background:var(--bg);color:var(--fg);font-family:system-ui,sans-serif;margin:0;padding:16px;max-width:1000px;margin:auto}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin:16px 0}}
.v{{font-size:1.6em;font-weight:700}} .m{{color:var(--muted);font-size:.9em}}
img{{width:100%;height:auto;border:1px solid var(--line);border-radius:6px;margin-top:10px;background:#fff}}
table{{border-collapse:collapse}} td{{padding:2px 12px 2px 0;vertical-align:top}}
</style></head><body><h1>Control manual: {args.n} celdas al azar</h1>
<p class="m">Semilla del sorteo: {args.semilla}. La fila (o el mes) está marcada en rojo en el recorte.
Anota lo que ves en el escaneado en <code>datos/control_manual/celdas_sorteadas.csv</code>
(columnas <b>valor_escaneado</b> y <b>coincide</b>: sí/no).</p>"""]
    for c, b64 in tarjetas:
        html.append(f"""<div class="card"><h2>Celda {c['id']}</h2><table>
<tr><td class="m">Cuadro</td><td>{c['cuadro']} · {c['csv']}</td></tr>
<tr><td class="m">Mes del reporte</td><td>{c['mes']}</td></tr>
<tr><td class="m">Fila</td><td><b>{c['fila']}</b></td></tr>
<tr><td class="m">Columna</td><td><b>{c['columna']}</b></td></tr>
<tr><td class="m">PDF</td><td>{c['pdf']}, página {c['pagina']}</td></tr>
<tr><td class="m">Valor en el CSV</td><td class="v">{c['valor_csv']}</td></tr>
</table><img alt="Recorte del cuadro" src="data:image/png;base64,{b64}"></div>""")
    html.append("</body></html>")
    (SALIDA / "hoja_comparacion.html").write_text("\n".join(html), encoding="utf-8")

    for c, _ in tarjetas:
        print(f"{c['id']:>2}. {c['csv']:42} {c['mes']}  {c['fila'][:38]:38} {c['columna']:20} = {c['valor_csv']:>6}"
              f"   ({c['pdf'][:19]}, pág. {c['pagina']}, Cuadro {c['cuadro']})")


if __name__ == "__main__":
    main()
