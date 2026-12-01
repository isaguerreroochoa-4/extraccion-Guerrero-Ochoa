"""Lee con PaddleOCR los PDFs escaneados y guarda el texto de cada página.

Entrada:  insumos-clase2/pdfs-escaneados/*.pdf
Salida:   datos/ocr/<nombre-del-pdf>/pagina-01.txt   (texto, un renglón por línea)
          datos/ocr/<nombre-del-pdf>/pagina-01.json  (cada texto con su caja y su confianza)

En el .txt, cuando un mismo renglón tiene varios bloques de texto separados
(por ejemplo, las celdas de una tabla), se unen con " | ".

Uso (desde la carpeta del proyecto):
    .venv\\Scripts\\python.exe scripts\\ocr_pdfs.py                  # todos los PDFs
    .venv\\Scripts\\python.exe scripts\\ocr_pdfs.py --solo 258       # solo los que contengan "258"
    .venv\\Scripts\\python.exe scripts\\ocr_pdfs.py --trabajadores 3 # más procesos en paralelo
    .venv\\Scripts\\python.exe scripts\\ocr_pdfs.py --modelos preciso # modelos grandes (lento)

Cada "trabajador" es un proceso con su propia copia de PaddleOCR (~1 GB de RAM).
Con 8 GB de RAM conviene usar 2 (valor por defecto) o, como mucho, 3.
"""
import argparse
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_PDFS = RAIZ / "insumos-clase2" / "pdfs-escaneados"
CARPETA_SALIDA = RAIZ / "datos" / "ocr"

_ocr = None  # una instancia de PaddleOCR por proceso


# "rapido": modelos mobile, ~15 s por página en un i5 de 11ª gen. sin GPU.
# "preciso": modelos medium por defecto de PaddleOCR para español, ~10 veces más lentos.
MODELOS = {
    "rapido": dict(text_detection_model_name="PP-OCRv5_mobile_det",
                   text_recognition_model_name="latin_PP-OCRv5_mobile_rec"),
    "preciso": dict(lang="es"),
}


def iniciar_trabajador(hilos, modelos):
    """Se ejecuta una vez en cada proceso: carga PaddleOCR."""
    global _ocr
    os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
    from paddleocr import PaddleOCR

    # Nota: requiere paddlepaddle 3.2.2. Con 3.3.x el acelerador oneDNN falla
    # ("ConvertPirAttribute2RuntimeAttribute not support") y sin él va ~10x más lento.
    _ocr = PaddleOCR(
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        cpu_threads=hilos,
        **MODELOS[modelos],
    )


def agrupar_en_renglones(textos, cajas, puntajes):
    """Junta los bloques de texto que están a la misma altura en un solo renglón."""
    bloques = []
    for texto, caja, puntaje in zip(textos, cajas, puntajes):
        x0, y0, x1, y1 = (float(v) for v in caja)
        bloques.append({"texto": texto, "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                        "yc": (y0 + y1) / 2, "alto": y1 - y0, "confianza": float(puntaje)})
    if not bloques:
        return []

    alturas = sorted(b["alto"] for b in bloques)
    tolerancia = alturas[len(alturas) // 2] * 0.5  # media altura típica de letra

    bloques.sort(key=lambda b: b["yc"])
    renglones, actual = [], [bloques[0]]
    for b in bloques[1:]:
        centro_actual = sum(x["yc"] for x in actual) / len(actual)
        if abs(b["yc"] - centro_actual) <= tolerancia:
            actual.append(b)
        else:
            renglones.append(actual)
            actual = [b]
    renglones.append(actual)
    return [sorted(r, key=lambda b: b["x0"]) for r in renglones]


def procesar_pdf(ruta_pdf, dpi, sobrescribir):
    """OCR de todas las páginas de un PDF. Devuelve (nombre, páginas, segundos)."""
    import numpy as np
    import pypdfium2 as pdfium

    inicio = time.time()
    ruta_pdf = Path(ruta_pdf)
    salida = CARPETA_SALIDA / ruta_pdf.stem.replace("-escaneado", "")
    salida.mkdir(parents=True, exist_ok=True)

    pdf = pdfium.PdfDocument(str(ruta_pdf))
    hechas = 0
    for i in range(len(pdf)):
        txt = salida / f"pagina-{i + 1:02d}.txt"
        if txt.exists() and not sobrescribir:
            continue
        imagen = pdf[i].render(scale=dpi / 72).to_pil().convert("RGB")
        bgr = np.array(imagen)[:, :, ::-1].copy()  # PaddleOCR espera BGR

        resultado = _ocr.predict(bgr)[0]
        renglones = agrupar_en_renglones(
            resultado["rec_texts"], resultado["rec_boxes"], resultado["rec_scores"])

        txt.write_text(
            "\n".join(" | ".join(b["texto"] for b in r) for r in renglones) + "\n",
            encoding="utf-8")
        detalle = [[{k: (round(v, 3) if isinstance(v, float) else v)
                     for k, v in b.items() if k not in ("yc", "alto")} for b in r]
                   for r in renglones]
        (salida / f"pagina-{i + 1:02d}.json").write_text(
            json.dumps({"pdf": ruta_pdf.name, "pagina": i + 1, "dpi": dpi,
                        "renglones": detalle}, ensure_ascii=False, indent=1),
            encoding="utf-8")
        hechas += 1
    pdf.close()
    return ruta_pdf.name, hechas, time.time() - inicio


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--solo", help="procesar solo los PDFs cuyo nombre contenga este texto")
    p.add_argument("--trabajadores", type=int, default=2, help="procesos en paralelo (def. 2)")
    p.add_argument("--dpi", type=int, default=200, help="resolución al convertir a imagen (def. 200)")
    p.add_argument("--modelos", choices=MODELOS, default="rapido",
                   help="rapido (mobile, def.) o preciso (medium, ~10x más lento)")
    p.add_argument("--sobrescribir", action="store_true", help="rehacer páginas ya procesadas")
    args = p.parse_args()

    pdfs = sorted(CARPETA_PDFS.glob("*.pdf"))
    if args.solo:
        pdfs = [f for f in pdfs if args.solo in f.name]
    if not pdfs:
        raise SystemExit("No encontré PDFs que procesar.")

    trabajadores = max(1, min(args.trabajadores, len(pdfs)))
    hilos = max(1, (os.cpu_count() or 2) // trabajadores)
    print(f"{len(pdfs)} PDF(s) | {trabajadores} trabajador(es) x {hilos} hilos | "
          f"{args.dpi} dpi | modelos {args.modelos}")

    inicio = time.time()
    with ProcessPoolExecutor(trabajadores, initializer=iniciar_trabajador,
                             initargs=(hilos, args.modelos)) as pool:
        tareas = [pool.submit(procesar_pdf, str(f), args.dpi, args.sobrescribir) for f in pdfs]
        for t in as_completed(tareas):
            nombre, paginas, seg = t.result()
            print(f"  listo {nombre}: {paginas} página(s) nuevas en {seg:.0f} s")
    print(f"Terminado en {time.time() - inicio:.0f} s. Resultados en {CARPETA_SALIDA}")


if __name__ == "__main__":
    main()
