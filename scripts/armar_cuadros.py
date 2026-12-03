"""Arma un CSV por cada cuadro que se repite en los diez reportes mensuales.

Lee las posiciones de texto que guardó scripts/ocr_pdfs.py (datos/ocr/*/pagina-XX.json)
y ubica cada número en su columna según su posición horizontal en la página. Así una
celda vacía no corre los demás valores a la izquierda.

Salida en datos/ (UTF-8 con BOM, para que Excel muestre bien las tildes):
    cuadro_conflictos_por_region.csv
    cuadro_conflictos_por_autoridad_tipo.csv
    cuadro_conflictos_nuevos_por_mes.csv
    cuadro_conflictos_por_tipo.csv
    cuadro_socioambientales_por_actividad.csv
    cuadro_muertos_heridos.csv

Todos llevan la columna "mes" (mes del reporte, AAAA-MM). La fila TOTAL del cuadro se
conserva. "-" o una celda vacía en un cuadro de conteos se guarda como 0.

Al final compara cada fila TOTAL con la suma de las demás filas y avisa si no cuadra
(señal de un número mal leído por el OCR).

Uso:  .venv\\Scripts\\python.exe scripts\\armar_cuadros.py
"""
import csv
import json
import re
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_OCR = RAIZ / "datos" / "ocr"
CARPETA_DATOS = RAIZ / "datos"

MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Set", "Oct", "Nov", "Dic"]
NUMERO = re.compile(r"^(-|–|\d[\d.,]*%?)$")


def sin_tildes(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").upper()


def es_numero(t):
    return bool(NUMERO.match(t.strip()))


def a_numero(t):
    t = t.strip().replace("%", "").replace(",", "")
    if t in ("", "-", "–"):
        return 0
    return float(t) if "." in t else int(t)


# Variantes del OCR que se unifican para que una misma fila se llame igual todos los meses.
CORRECCIONES = {"San Martin": "San Martín", "Multiregional": "Multirregional"}


def limpiar_etiqueta(t):
    t = re.sub(r"\s+[O0o]$", "", t.strip())  # un "0" leído como letra O pegado al nombre
    return CORRECCIONES.get(t, t)


def centro(b):
    return (b["x0"] + b["x1"]) / 2


def texto_renglon(r):
    return " ".join(b["texto"] for b in r)


# ---------------------------------------------------------------- lectura de páginas
def cargar_reportes():
    """{ '2025-08': [renglones de todas las páginas en orden], ... }"""
    reportes = {}
    for d in sorted(CARPETA_OCR.iterdir()):
        m = re.match(r"reporte-\d+-(\d{4})-(\d{2})", d.name)
        if not m:
            continue
        renglones = []
        for j in sorted(d.glob("pagina-*.json")):
            renglones += json.loads(j.read_text(encoding="utf-8"))["renglones"]
        reportes[f"{m.group(1)}-{m.group(2)}"] = renglones
    return reportes


def ubicar_cuadro(renglones, patron_titulo):
    """Devuelve los renglones entre el título del cuadro y la línea 'Fuente:'."""
    for i, r in enumerate(renglones):
        if re.search(patron_titulo, sin_tildes(texto_renglon(r))):
            fin = i + 1
            while fin < len(renglones) and not texto_renglon(renglones[fin]).startswith("Fuente"):
                fin += 1
            return renglones[i + 1:fin]
    return None


def asignar(cajas, centros):
    """Ubica cada caja numérica en la columna de centro más cercano."""
    valores = [None] * len(centros)
    for b in cajas:
        k = min(range(len(centros)), key=lambda c: abs(centros[c] - centro(b)))
        valores[k] = b["texto"] if valores[k] is None else valores[k] + " " + b["texto"]
    return valores


# ---------------------------------------------------------------- tipos de cuadro
def cuadro_simple(bloque, n_numeros):
    """Cuadros 'etiqueta + n números' cuya fila TOTAL viene completa.

    Los centros de columna se toman de la fila TOTAL."""
    inicio = next(i for i, r in enumerate(bloque) if r[0]["texto"].startswith("TOTAL"))
    nums_total = [b for b in bloque[inicio][1:] if es_numero(b["texto"])]
    if len(nums_total) != n_numeros:
        raise ValueError(f"fila TOTAL con {len(nums_total)} números, se esperaban {n_numeros}")
    centros = [centro(b) for b in nums_total]

    filas = []
    for r in bloque[inicio:]:
        etiqueta = " ".join(b["texto"] for b in r if not es_numero(b["texto"]))
        numeros = [b for b in r if es_numero(b["texto"])]
        if not numeros and filas:  # renglón de continuación de la etiqueta
            filas[-1][0] += " " + etiqueta
            continue
        filas.append([etiqueta] + [a_numero(v or "") for v in asignar(numeros, centros)])
    for f in filas:
        f[0] = limpiar_etiqueta(f[0])
    return filas


AUTORIDADES = {  # palabra del encabezado -> columna del CSV
    "NACIONAL": "gobierno_nacional", "REGIONAL": "gobierno_regional", "LOCAL": "gobierno_local",
    "JUDICIAL": "poder_judicial", "AUTONOMO": "org_const_autonomo", "LEGISLATIVO": "poder_legislativo",
}


def cuadro_autoridad(bloque, columnas):
    """Cuadro por autoridad competente. El orden de las columnas de autoridad cambia
    entre meses (desde 2026 'Poder Judicial' pasó al final), así que se lee del encabezado
    y los valores se reordenan al orden fijo del CSV."""
    inicio = next(i for i, r in enumerate(bloque) if r[0]["texto"].startswith("TOTAL"))
    posicion = {}
    for r in bloque[:inicio]:
        for b in r:
            clave = sin_tildes(b["texto"]).strip(". ")
            if clave in AUTORIDADES:
                posicion[AUTORIDADES[clave]] = centro(b)
    if len(posicion) != 6:
        raise ValueError(f"encabezado con {len(posicion)} autoridades reconocidas, se esperaban 6")
    orden_pdf = sorted(posicion, key=posicion.get)

    filas = cuadro_simple(bloque, 8)
    salida = []
    for f in filas:
        valor = dict(zip(orden_pdf, f[3:]))
        salida.append(f[:3] + [valor[c] for c in columnas[3:]])
    return salida


def cuadro_por_mes(bloque, mes_reporte):
    """Serie de 13 meses (cuadro de conflictos nuevos). Devuelve filas en formato largo."""
    i = next(i for i, r in enumerate(bloque)
             if sum(b["texto"] in MESES for b in r) >= 12)
    centros = [centro(b) for b in bloque[i] if b["texto"] in MESES]
    valores = asignar([b for b in bloque[i + 1] if es_numero(b["texto"])], centros)

    anio, mes = map(int, mes_reporte.split("-"))
    filas = []
    for k, v in enumerate(valores):  # el primer mes es el mismo mes del año anterior
        total = (anio - 1) * 12 + (mes - 1) + k
        filas.append([f"{total // 12}-{total % 12 + 1:02d}", a_numero(v or "")])
    return filas


def cuadro_muertos_heridos(bloque):
    """Cuadro con casos de varias líneas y muchas celdas vacías.

    Centros de columna: los encabezados Total / Civiles / PNP-FFAA (dos veces).
    Cada caso empieza en un renglón 'TOTAL' o 'CASO:'; los demás renglones se le suman.
    (La fila de datos es 'TOTAL' en mayúsculas; el encabezado de columna es 'Total'.)"""
    inicio = next(i for i, r in enumerate(bloque) if r[0]["texto"].startswith("TOTAL"))
    xs = sorted(centro(b) for r in bloque[:inicio] for b in r
                if b["texto"].strip().rstrip("/").upper() in ("TOTAL", "CIVILES", "PNP", "FFAA"))
    grupos = []
    for x in xs:
        if grupos and x - grupos[-1][-1] < 30:
            grupos[-1].append(x)
        else:
            grupos.append([x])
    centros = [sum(g) / len(g) for g in grupos]
    if len(centros) != 6:
        raise ValueError(f"encontré {len(centros)} columnas de encabezado, se esperaban 6")

    casos = []
    for r in bloque[inicio:]:
        etiqueta = " ".join(b["texto"] for b in r if not es_numero(b["texto"]))
        numeros = [b for b in r if es_numero(b["texto"])]
        if re.match(r"^(TOTAL|CASO)", etiqueta.upper()) or not casos:
            casos.append({"etiqueta": etiqueta, "numeros": []})
        elif etiqueta:
            casos[-1]["etiqueta"] += " " + etiqueta
        casos[-1]["numeros"] += numeros

    filas = []
    for c in casos:
        etiqueta = re.sub(r"^CASO\s*:\s*", "", c["etiqueta"], flags=re.I).strip()
        filas.append([etiqueta] + [a_numero(v or "") for v in asignar(c["numeros"], centros)])
    return filas


# ---------------------------------------------------------------- definición de cuadros
CUADROS = [
    dict(archivo="cuadro_conflictos_por_region.csv",
         titulo=r"CONFLICTOS SOCIALES POR ESTADO, SEGUN REGION",
         columnas=["region", "total", "porcentaje", "activo", "latente"],
         leer=lambda b, m: cuadro_simple(b, 4)),
    dict(archivo="cuadro_conflictos_por_autoridad_tipo.csv",
         titulo=r"CONFLICTOS SOCIALES POR AUTORIDAD COMPETENTE, SEGUN TIPO",
         columnas=["tipo", "total", "porcentaje", "gobierno_nacional", "gobierno_regional",
                   "gobierno_local", "poder_judicial", "org_const_autonomo", "poder_legislativo"],
         leer=lambda b, m: cuadro_autoridad(b, CUADROS[1]["columnas"])),
    dict(archivo="cuadro_conflictos_nuevos_por_mes.csv",
         titulo=r"CONFLICTOS SOCIALES NUEVOS REGISTRADOS, POR MES",
         columnas=["periodo", "casos_nuevos"],
         leer=cuadro_por_mes),
    dict(archivo="cuadro_conflictos_por_tipo.csv",
         titulo=r"PERU: CONFLICTOS SOCIALES, SEGUN TIPO",
         columnas=["tipo", "casos", "porcentaje"],
         leer=lambda b, m: cuadro_simple(b, 2)),
    dict(archivo="cuadro_socioambientales_por_actividad.csv",
         titulo=r"CONFLICTOS SOCIOAMBIENTALES, SEGUN ACTIVIDAD",
         columnas=["actividad", "casos", "porcentaje"],
         leer=lambda b, m: cuadro_simple(b, 2)),
    dict(archivo="cuadro_muertos_heridos.csv",
         titulo=r"MUERTOS Y/O HERIDOS EN CONFLICTOS SOCIALES",
         columnas=["lugar_caso", "muertos_total", "muertos_civiles", "muertos_pnp_ffaa",
                   "heridos_total", "heridos_civiles", "heridos_pnp_ffaa"],
         leer=lambda b, m: cuadro_muertos_heridos(b)),
]


# ---------------------------------------------------------------- controles
def revisar_totales(nombre, mes, columnas, filas):
    """Avisos cuando la fila TOTAL no coincide con la suma de las demás filas."""
    avisos = []
    total = next((f for f in filas if str(f[0]).upper().startswith("TOTAL")), None)
    resto = [f for f in filas if f is not total]
    if total is None or not resto:
        return avisos
    for k, col in enumerate(columnas[1:], start=1):
        if col == "porcentaje":
            continue
        suma = sum(f[k] for f in resto)
        if suma != total[k]:
            avisos.append(f"{nombre} {mes}: columna '{col}' suma {suma}, TOTAL dice {total[k]}")
    return avisos


def main():
    reportes = cargar_reportes()
    avisos, conteo = [], {}
    for c in CUADROS:
        salida = []
        for mes, renglones in reportes.items():
            bloque = ubicar_cuadro(renglones, c["titulo"])
            if bloque is None:
                avisos.append(f"{c['archivo']} {mes}: no encontré el cuadro")
                continue
            try:
                filas = c["leer"](bloque, mes)
            except (ValueError, StopIteration) as e:
                avisos.append(f"{c['archivo']} {mes}: no pude leerlo ({e})")
                continue
            if c["leer"] is not cuadro_por_mes:
                avisos += revisar_totales(c["archivo"], mes, c["columnas"], filas)
            conteo[(c["archivo"], mes)] = len(filas)
            salida += [[mes] + f for f in filas]

        with open(CARPETA_DATOS / c["archivo"], "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["mes"] + c["columnas"])
            w.writerows(salida)

    meses = list(reportes)
    print("Filas por CSV y mes (incluye la fila TOTAL del cuadro):\n")
    print(f"{'archivo':45}" + "".join(f"{m:>9}" for m in meses) + f"{'total':>8}")
    for c in CUADROS:
        fila = [conteo.get((c["archivo"], m), 0) for m in meses]
        print(f"{c['archivo']:45}" + "".join(f"{n:>9}" for n in fila) + f"{sum(fila):>8}")
    print("\nAvisos:" if avisos else "\nSin avisos: todos los TOTAL cuadran.")
    for a in avisos:
        print("  -", a)


if __name__ == "__main__":
    main()
