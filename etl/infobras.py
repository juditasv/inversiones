"""INFOBRAS (Contraloría General de la República): obras públicas y su último avance reportado.

Uso:  python -m etl.infobras [--forzar]

La Contraloría publica un Excel diario cuyo nombre incluye la fecha
("DataSet-Obras-Publicas DD-MM-AAAA.xlsx"); el enlace se toma de su página de datasets.

Particularidad del archivo oficial: la exportación reemplaza puntos y comas por espacios.
  - Números: "4346021 24" significa 4346021.24 y "93 86" significa 93.86 % (se restaura el decimal).
  - Textos: se publican tal cual (p. ej. "CONSORCIO S A C"); no se adivina la puntuación.
"""
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import duckdb

RAIZ = Path(__file__).resolve().parent.parent
CRUDO = RAIZ / "datos" / "crudo"
INTERMEDIO = RAIZ / "datos" / "intermedio"
MANIFIESTO = CRUDO / "manifiesto.json"
BASE = "https://infobras.contraloria.gob.pe"
PAGINA = f"{BASE}/InfobrasWeb/DataSets"
UA = {"User-Agent": "visor-inversiones-etl/1.0"}

# columna del Excel -> nombre en nuestros datos ("n" = número, "f" = fecha dd/mm/aaaa, "t" = texto)
CAMPOS = {
    "Código INFOBRAS": ("codigo_infobras", "t"),
    "Codigo unico de inversión": ("cui", "t"),
    "Entidad Pública": ("entidad", "t"),
    "Departamento": ("departamento", "t"),
    "Provincia": ("provincia", "t"),
    "Distrito": ("distrito", "t"),
    "Nombre de obra": ("nombre_obra", "t"),
    "Modalidad de ejecución de la obra": ("modalidad", "t"),
    "Estado de ejecución": ("estado_ejecucion", "t"),
    "N° de Veedurías Ciudadanas": ("veedurias_ciudadanas", "n"),
    "N° Informes de control": ("informes_control", "n"),
    "N° Comentarios ciudadanos": ("comentarios_ciudadanos", "n"),
    "Costo de obra en soles según ET en soles": ("costo_obra_expediente", "n"),
    "Moneda": ("moneda_expediente", "t"),
    "RUC (Ejecución)": ("contratista_ruc", "t"),
    "Nombre o razón social de la empresa o consorcio": ("contratista", "t"),
    "Monto del contrato  en soles": ("monto_contrato", "n"),
    "RUC (Supervisión)": ("supervisora_ruc", "t"),
    "Nombre o razón social de la empresa o consorcio:": ("supervisora", "t"),
    "Monto del contrato  en soles_1": ("monto_contrato_supervision", "n"),
    "Nombres Apellidos (Supervisión)": ("supervisor", "t"),
    "Nombres Apellidos (Residente)": ("residente", "t"),
    "Fecha de inicio de obra": ("fecha_inicio_obra", "f"),
    "Fecha finalización programada de obra": ("fecha_fin_programada", "f"),
    "Fecha finalización reprogramada de obra": ("fecha_fin_reprogramada", "f"),
    "Plazo de ejecución (en dias)": ("plazo_dias", "n"),
    "Nuevo Plazo de ejecución (en dias)": ("plazo_dias_vigente", "n"),
    "Año de avance": ("avance_anio", "n"),
    "Mes de avance": ("avance_mes", "n"),
    "Fecha de registro de avance": ("fecha_registro_avance", "f"),
    "Avance Físico Programado Acumulado (%)": ("avance_fisico_programado", "n"),
    "Avance Físico Real Acumulado (%)": ("avance_fisico_real", "n"),
    "Monto de valorización Programado Acumulado": ("valorizacion_programada", "n"),
    "Monto de valorización Ejecutado Acumulado": ("valorizacion_ejecutada", "n"),
    "Existe Paralización": ("existe_paralizacion", "t"),
    "Causal de paralización": ("causal_paralizacion", "t"),
    "Fecha de paralización": ("fecha_paralizacion", "f"),
    "Número de dias paralizado": ("dias_paralizado", "n"),
    "Comentarios": ("comentarios", "t"),
    "N° de controversias": ("controversias", "n"),
    "N° de adicionales de obra": ("adicionales_obra", "n"),
    "Monto de adicionales de obra en soles": ("monto_adicionales_obra", "n"),
    "N° de deductivos de obra": ("deductivos_obra", "n"),
    "Monto de deductivos de obra en soles": ("monto_deductivos_obra", "n"),
    "Fecha de finalización real": ("fecha_fin_real", "f"),
    "Motivo en caso no se llegue al 100%": ("motivo_no_100", "t"),
    "¿Tiene recepción total?": ("recepcion_total", "t"),
    "Fecha de recepción": ("fecha_recepcion", "f"),
    "¿Tiene liquidación de obra?": ("liquidacion", "t"),
    "Fecha de aprobación de liquidación de obra": ("fecha_liquidacion", "f"),
    "Costo de la obra en soles": ("costo_final_obra", "n"),
}


def numero_infobras(valor: str | None) -> float | None:
    """'4346021 24' -> 4346021.24 ; '300' -> 300.0 ; '' -> None ; texto inválido -> None."""
    if valor is None:
        return None
    v = valor.strip()
    if not v:
        return None
    m = re.fullmatch(r"(-?\d+)(?: (\d{1,2}))?", v)
    if not m:
        return None
    entero, decimales = m.groups()
    return float(f"{entero}.{decimales}") if decimales else float(entero)


def fecha_infobras(valor: str | None) -> str | None:
    """'22/01/2025' -> '2025-01-22'."""
    m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", (valor or "").strip())
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None


def enlace_dataset() -> tuple[str, str]:
    """Devuelve (url_descarga, fecha_corte 'AAAA-MM-DD') leyendo la página oficial."""
    req = urllib.request.Request(PAGINA, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        pagina = r.read().decode("utf-8", errors="replace")
    for href in re.findall(r'href="([^"]*DownloadFile[^"]*)"', pagina):
        href = html.unescape(href)
        nombre = urllib.parse.parse_qs(urllib.parse.urlparse(href).query).get("filename", [""])[0]
        m = re.fullmatch(r"DataSet-Obras-Publicas (\d{2})-(\d{2})-(\d{4})", nombre)
        if m:
            return urllib.parse.urljoin(BASE, href), f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    raise RuntimeError("No se encontró el enlace 'DataSet-Obras-Publicas' en la página de INFOBRAS")


def procesar(forzar: bool = False) -> Path:
    INTERMEDIO.mkdir(parents=True, exist_ok=True)
    CRUDO.mkdir(parents=True, exist_ok=True)
    destino = INTERMEDIO / "infobras.parquet"
    manifiesto = json.loads(MANIFIESTO.read_text(encoding="utf-8")) if MANIFIESTO.exists() else {}

    url, corte = enlace_dataset()
    if not forzar and destino.exists() and manifiesto.get("infobras", {}).get("corte") == corte:
        print(f"[infobras] sin cambios (corte {corte})")
        return destino

    inicio = time.time()
    xlsx = CRUDO / "infobras.xlsx"
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=600) as r:
        xlsx.write_bytes(r.read())

    con = duckdb.connect()
    con.execute("INSTALL excel; LOAD excel;")
    con.execute(f"""CREATE TABLE ib AS SELECT * FROM read_xlsx('{xlsx.as_posix()}', all_varchar=true,
                    header=true, range='A4:CS2000000', stop_at_empty=true)""")
    columnas = [c[0] for c in con.execute("DESCRIBE ib").fetchall()]
    faltan = [c for c in CAMPOS if c not in columnas]
    if faltan:
        raise RuntimeError(f"INFOBRAS cambió el formato. Faltan columnas: {faltan}")

    filas = con.execute("SELECT " + ", ".join(f'"{c}"' for c in CAMPOS) + " FROM ib").fetchall()
    registros = []
    for fila in filas:
        reg = {}
        for (_, (nombre, tipo)), valor in zip(CAMPOS.items(), fila):
            if tipo == "n":
                reg[nombre] = numero_infobras(valor)
            elif tipo == "f":
                reg[nombre] = fecha_infobras(valor)
            else:
                reg[nombre] = (valor or "").strip() or None
        cui = reg["cui"]
        reg["cui"] = cui if cui and re.fullmatch(r"\d{4,8}", cui) and cui != "0" else None
        registros.append(reg)

    ndjson = INTERMEDIO / "infobras.ndjson"
    with open(ndjson, "w", encoding="utf-8") as f:
        for reg in registros:
            f.write(json.dumps(reg, ensure_ascii=False) + "\n")
    tipos = {nombre: ("DOUBLE" if tipo == "n" else "VARCHAR") for nombre, tipo in CAMPOS.values()}
    columnas_sql = "{" + ", ".join(f"'{k}': '{v}'" for k, v in tipos.items()) + "}"
    temporal = destino.with_suffix(".parcial")
    con.execute(f"""COPY (SELECT * FROM read_json('{ndjson.as_posix()}', format='newline_delimited',
                    columns={columnas_sql})) TO '{temporal.as_posix()}' (FORMAT PARQUET)""")
    temporal.replace(destino)
    ndjson.unlink()

    con_cui = sum(r["cui"] is not None for r in registros)
    manifiesto["infobras"] = {"corte": corte, "url": url, "pagina": PAGINA, "obras": len(registros),
                              "obras_con_cui": con_cui, "descargado": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    MANIFIESTO.write_text(json.dumps(manifiesto, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[infobras] {len(registros):,} obras ({con_cui:,} con CUI) en {time.time() - inicio:,.0f}s "
          f"(corte {corte})")
    return destino


if __name__ == "__main__":
    procesar(forzar="--forzar" in sys.argv)
