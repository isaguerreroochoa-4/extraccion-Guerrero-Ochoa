# Extracción de datos: conflictos sociales y radios de Cajamarca

Trabajo de la clase 2 del curso de IA (QLAB, PUCP). Se extraen datos de dos fuentes
difíciles de procesar —reportes escaneados de la Defensoría del Pueblo y radios en
vivo— y se resumen en un informe de dos páginas (`informe/informe.tex`).

**Pregunta:** ¿cómo evolucionaron los conflictos sociales registrados por la Defensoría
entre agosto de 2025 y julio de 2026, en particular en Cajamarca, y qué espacio les dan
las radios locales de ese departamento?

## Qué hice

1. **OCR de los reportes.** Leí con PaddleOCR las 50 páginas escaneadas de 10 reportes
   mensuales y guardé el texto de cada página, renglón por renglón (`datos/ocr/`).
2. **Cuadros a CSV.** De los 80 cuadros, seis aparecen en los diez meses. Los convertí en
   un CSV cada uno, con una columna `mes`, ubicando cada número en su columna según su
   posición en la página (`datos/cuadro_*.csv`).
3. **Control de calidad.** Comparé cada fila TOTAL con la suma de sus filas, revisé que
   estuvieran todas las categorías y que los nombres coincidieran entre meses. También
   sorteé 10 celdas para compararlas a mano con el escaneado (`datos/control_manual/`),
   pero esa comparación manual no la hice.
4. **Grabación de radios.** Elegí 8 radios de Cajamarca (una por provincia) y grabé
   5 minutos de todas a la vez; grabaron 6 (`audio/registro_grabacion.csv`).
5. **Transcripción.** Transcribí los audios con Whisper (`datos/transcripciones/`) y
   clasifiqué cada tramo: noticias y anuncios en `datos/radios.csv`; música, publicidad
   y ruido en `datos/radios_otros.csv`.
6. **Informe** en LaTeX con una tabla de cada fuente, un hallazgo y las limitaciones.

El código lo escribí con ayuda de Claude Code (asistente de IA). La clasificación de los
tramos de radio la hizo el asistente leyendo las transcripciones, no un programa.

## De dónde vienen los datos

| Fuente | Qué es | Dónde está |
|---|---|---|
| Defensoría del Pueblo del Perú | Reportes mensuales de conflictos sociales N.° 258–269 (ago. 2025 – jul. 2026, sin nov. 2025 ni ene. 2026), 5 páginas cada uno, escaneados | `insumos-clase2/pdfs-escaneados/` (no se sube a GitHub). Originales en <https://www.defensoria.gob.pe/categorias_de_documentos/reportes/> |
| Catálogo de radios | 348 radios del Perú con la dirección de su señal en vivo, del proyecto [Tremor](https://github.com/nicosil02/tremor) de Nicolás Silva Andújar (licencia MIT) | `insumos-clase2/radios.csv` |
| Grabación propia | 5 minutos de 6 radios de Cajamarca, 30/11/2026 a las 23:57 | `audio/` (los audios no se suben a GitHub) |

Los PDFs y los audios están excluidos en `.gitignore`. Para repetir el trabajo hay que
copiar los PDFs del material del curso en `insumos-clase2/pdfs-escaneados/`.

## Cómo repetirlo

Requisitos: Windows con Python 3.12 (probado en un Intel i5 de 11.ª gen., 8 GB de RAM,
sin GPU). Desde la carpeta del proyecto, en PowerShell:

```powershell
# 1. Entorno de Python
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\probar_entorno.py

# 2. Reportes escaneados -> texto -> CSV
.\.venv\Scripts\python.exe scripts\ocr_pdfs.py            # ~9 min, 2 procesos en paralelo
.\.venv\Scripts\python.exe scripts\armar_cuadros.py       # arma los 6 CSV y revisa los TOTAL
.\.venv\Scripts\python.exe scripts\sortear_celdas.py      # 10 celdas para el control manual

# 3. Radios -> audio -> texto
.\.venv\Scripts\python.exe scripts\grabar_radios.py --departamento Cajamarca   # 5 min
.\.venv\Scripts\python.exe scripts\transcribir_audios.py                       # Whisper small
```

`datos/radios.csv` y `datos/radios_otros.csv` se arman leyendo las transcripciones; no
hay un script para ese paso. El informe se compila con pdfLaTeX (por ejemplo, en Overleaf).

### Detalles técnicos que importan

- **paddlepaddle 3.2.2**, no 3.3: con 3.3 el acelerador oneDNN falla y el OCR es ~10 veces
  más lento. Se usan los modelos *mobile* de PaddleOCR (~15 s por página).
- **av 15.1.0**: con PyAV 19 faster-whisper no puede abrir los audios.
- Si un mismo programa usa Whisper y PaddleOCR, hay que importar `faster_whisper` antes
  que `paddleocr`; en el orden inverso falla con `WinError 127`.
- Algunas radios (Zeno.fm) rechazan clientes que se presentan como navegador; el script
  se identifica como `grabar-radios/1.0`.

## Estructura

```
insumos-clase2/        datos de partida (radios.csv, LEEME.md; PDFs fuera de Git)
scripts/
  probar_entorno.py      comprueba que Whisper y PaddleOCR cargan
  ocr_pdfs.py            OCR de los PDFs -> datos/ocr/
  armar_cuadros.py       6 cuadros repetidos -> datos/cuadro_*.csv
  sortear_celdas.py      control manual -> datos/control_manual/
  grabar_radios.py       grabación simultánea -> audio/
  transcribir_audios.py  Whisper -> datos/transcripciones/
datos/                 resultados (CSV, texto de OCR, transcripciones)
audio/                 registro de la grabación (audios fuera de Git)
informe/informe.tex    informe de dos páginas
```

## Limitaciones principales

Los reportes de la Defensoría tienen inconsistencias propias (por ejemplo, en agosto de
2025 las filas de socioambientales suman 100 y el TOTAL dice 98); se conservaron tal como
están impresas y se detallan en el informe. Las radios se grabaron a medianoche: en los
30 minutos grabados no hubo noticias, solo música, publicidad e identificación de las
emisoras.
