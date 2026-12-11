"""Presupuesto y ejecución del año en curso por unidad ejecutora (MEF - Consulta Amigable).

Uso:  python -m etl.presupuesto [--forzar]

El archivo de gasto del año pesa ~10 GB: se descarga en una sola conexión (reanudable) y se
procesa en bloques de ~256 MB que se borran al agregarse; solo se conserva un resumen en
datos/intermedio/gasto_<AÑO>.parquet, que luego usa etl.construir.

Cada fila del CSV es un movimiento (PIA, PIM, certificado, compromiso, devengado, girado)
de una ejecutora en un mes; los totales del año se obtienen sumando todas las filas.
Esto se verifica en las pruebas contra el PIM y devengado por proyecto del Banco de Inversiones.
"""
import csv
import http.client
import io
import json
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
from email.utils import parsedate_to_datetime
from pathlib import Path

import duckdb

RAIZ = Path(__file__).resolve().parent.parent
CRUDO = RAIZ / "datos" / "crudo"
INTERMEDIO = RAIZ / "datos" / "intermedio"
MANIFIESTO = CRUDO / "manifiesto.json"
API = "https://datosabiertos.mef.gob.pe/Rest/PortalWebDatasetDetalle/v1.0/getDatasetDetalle"
PAGINA = "https://datosabiertos.mef.gob.pe/dataset/presupuesto-y-ejecucion-de-gasto"
UA = {"User-Agent": "visor-inversiones-etl/1.0", "Content-Type": "application/json"}

COLUMNAS = [
    "ANO_EJE", "MES_EJE", "NIVEL_GOBIERNO", "NIVEL_GOBIERNO_NOMBRE", "PLIEGO_NOMBRE", "SEC_EJEC",
    "EJECUTORA_NOMBRE", "DEPARTAMENTO_EJECUTORA", "PROVINCIA_EJECUTORA", "DISTRITO_EJECUTORA",
    "TIPO_ACT_PROY", "PRODUCTO_PROYECTO", "FUNCION", "FUNCION_NOMBRE", "GENERICA",
    "GENERICA_NOMBRE", "CATEGORIA_GASTO", "MONTO_PIA", "MONTO_PIM", "MONTO_CERTIFICADO",
    "MONTO_COMPROMETIDO_ANUAL", "MONTO_DEVENGADO", "MONTO_GIRADO",
]


def url_anio_vigente() -> tuple[str, int]:
    """Busca en el catálogo del MEF el archivo diario del año más reciente."""
    req = urllib.request.Request(API, data=json.dumps({"dataset": "presupuesto-y-ejecucion-de-gasto"}).encode(),
                                 headers=UA, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        recursos = json.load(r).get("resources") or []
    candidatos = []
    for rec in recursos:
        url = rec.get("resource_url") or ""
        m = re.search(r"/(\d{4})-Gasto-Diario\.csv$", url)
        if m:
            candidatos.append((int(m.group(1)), url))
    if not candidatos:
        raise RuntimeError("El catálogo del MEF no lista ningún archivo *-Gasto-Diario.csv")
    anio, url = max(candidatos)
    return url, anio


def _cabecera(url: str) -> tuple[list[str], str | None]:
    req = urllib.request.Request(url, headers={"User-Agent": UA["User-Agent"], "Range": "bytes=0-8191"})
    with urllib.request.urlopen(req, timeout=60) as r:
        primera = r.read().decode("utf-8-sig", errors="replace").splitlines()[0]
        lm = r.headers.get("Last-Modified")
    return next(csv.reader(io.StringIO(primera))), (parsedate_to_datetime(lm).isoformat() if lm else None)


def procesar(forzar: bool = False) -> Path:
    url, anio = url_anio_vigente()
    columnas, corte = _cabecera(url)
    faltan = [c for c in COLUMNAS if c not in columnas]
    if faltan:
        raise RuntimeError(f"El MEF cambió el formato del gasto {anio}. Faltan columnas: {faltan}")

    INTERMEDIO.mkdir(parents=True, exist_ok=True)
    destino = INTERMEDIO / f"gasto_{anio}.parquet"
    manifiesto = json.loads(MANIFIESTO.read_text(encoding="utf-8")) if MANIFIESTO.exists() else {}
    previo = manifiesto.get("gasto", {})
    if not forzar and destino.exists() and previo.get("last_modified") == corte and previo.get("anio") == anio:
        print(f"[gasto {anio}] sin cambios (corte {corte})")
        return destino

    inicio = time.time()
    carpeta = Path(tempfile.mkdtemp(prefix="gasto_"))
    con = duckdb.connect()
    con.execute("SET preserve_insertion_order = false;")
    tipos = "{" + ", ".join(f"'{c}': 'VARCHAR'" for c in columnas) + "}"
    partes = []
    try:
        for i, bloque in enumerate(_bloques(url, carpeta)):
            parte = carpeta / f"parte_{i:04d}.parquet"
            origen = (f"read_csv('{bloque.as_posix()}', header=true, quote='\"', escape='\"', "
                      f"all_varchar=true, columns={tipos})")
            con.execute(f"COPY ({AGREGADO.format(origen=origen)}) TO '{parte.as_posix()}' (FORMAT PARQUET)")
            bloque.unlink()
            partes.append(parte)
            print(f"  bloque {i + 1}: {time.time() - inicio:,.0f}s", flush=True)

        lista = "[" + ", ".join(f"'{x.as_posix()}'" for x in partes) + "]"
        temporal = destino.with_suffix(".parcial")
        con.execute(f"""COPY (
            SELECT sec_ejec, ANY_VALUE(nivel) AS nivel, ANY_VALUE(pliego) AS pliego,
                   ANY_VALUE(ejecutora) AS ejecutora, ANY_VALUE(ubigeo) AS ubigeo, mes, generica,
                   ANY_VALUE(generica_nombre) AS generica_nombre, funcion,
                   ANY_VALUE(funcion_nombre) AS funcion_nombre, categoria, cui,
                   SUM(pia) AS pia, SUM(pim) AS pim, SUM(certificado) AS certificado,
                   SUM(comprometido_anual) AS comprometido_anual, SUM(devengado) AS devengado,
                   SUM(girado) AS girado, SUM(filas) AS filas
            FROM read_parquet({lista})
            GROUP BY sec_ejec, mes, generica, funcion, categoria, cui
        ) TO '{temporal.as_posix()}' (FORMAT PARQUET)""")
        temporal.replace(destino)
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)
    print(f"[gasto {anio}] procesado en {time.time() - inicio:,.0f}s")
    registrar(destino, anio, url, corte)
    return destino


# Agregación de un bloque del CSV. Cada fila es un movimiento; los totales del año son la suma.
AGREGADO = """
    SELECT
        TRIM(SEC_EJEC)                       AS sec_ejec,
        ANY_VALUE(TRIM(NIVEL_GOBIERNO))      AS nivel,
        ANY_VALUE(TRIM(PLIEGO_NOMBRE))       AS pliego,
        ANY_VALUE(TRIM(EJECUTORA_NOMBRE))    AS ejecutora,
        ANY_VALUE(TRIM(DEPARTAMENTO_EJECUTORA) || TRIM(PROVINCIA_EJECUTORA)
                  || TRIM(DISTRITO_EJECUTORA)) AS ubigeo,
        TRY_CAST(MES_EJE AS INTEGER)         AS mes,
        TRIM(GENERICA)                       AS generica,
        ANY_VALUE(TRIM(GENERICA_NOMBRE))     AS generica_nombre,
        TRIM(FUNCION)                        AS funcion,
        ANY_VALUE(TRIM(FUNCION_NOMBRE))      AS funcion_nombre,
        TRIM(CATEGORIA_GASTO)                AS categoria,
        CASE WHEN TRIM(TIPO_ACT_PROY) = '2' THEN TRIM(PRODUCTO_PROYECTO) END AS cui,
        SUM(TRY_CAST(MONTO_PIA AS DOUBLE))   AS pia,
        SUM(TRY_CAST(MONTO_PIM AS DOUBLE))   AS pim,
        SUM(TRY_CAST(MONTO_CERTIFICADO AS DOUBLE)) AS certificado,
        SUM(TRY_CAST(MONTO_COMPROMETIDO_ANUAL AS DOUBLE)) AS comprometido_anual,
        SUM(TRY_CAST(MONTO_DEVENGADO AS DOUBLE)) AS devengado,
        SUM(TRY_CAST(MONTO_GIRADO AS DOUBLE)) AS girado,
        COUNT(*) AS filas
    FROM {origen}
    GROUP BY sec_ejec, mes, generica, funcion, categoria, cui
"""


def _bloques(url: str, carpeta: Path, tamano: int = 256 * 1024 * 1024, max_reintentos: int = 10):
    """Descarga secuencial (una sola conexión), reanudable con Range, cortada en bloques CSV
    de ~256 MB que repiten la cabecera. Verifica que se reciban todos los bytes anunciados."""
    recibido, esperado, cabecera = 0, None, None
    pendiente = bytearray()
    n = reintentos = 0

    def volcar(datos: bytes) -> Path:
        nonlocal n
        ruta = carpeta / f"bloque_{n:04d}.csv"
        ruta.write_bytes(cabecera + datos)
        n += 1
        return ruta

    while True:
        try:
            cab = {"User-Agent": UA["User-Agent"]}
            if recibido:
                cab["Range"] = f"bytes={recibido}-"
            with urllib.request.urlopen(urllib.request.Request(url, headers=cab), timeout=120) as r:
                if recibido and r.status != 206:
                    raise RuntimeError("El servidor del MEF no permitió reanudar la descarga")
                if esperado is None:
                    esperado = int(r.headers.get("Content-Length") or 0) or None
                while True:
                    trozo = r.read(8 * 1024 * 1024)
                    if not trozo:
                        break
                    recibido += len(trozo)
                    pendiente += trozo
                    if cabecera is None and b"\n" in pendiente:
                        fin_cab = pendiente.index(b"\n") + 1
                        cabecera = bytes(pendiente[:fin_cab])
                        del pendiente[:fin_cab]
                    if cabecera is not None and len(pendiente) >= tamano:
                        corte = pendiente.rfind(b"\n") + 1
                        bloque = bytes(pendiente[:corte])
                        del pendiente[:corte]
                        yield volcar(bloque)
                if esperado is not None and recibido < esperado:
                    # El servidor cerró la conexión sin error: se reanuda desde lo recibido.
                    raise ConnectionError("el servidor cerró la conexión antes de terminar")
            break
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError, OSError) as e:
            reintentos += 1
            if reintentos > max_reintentos:
                raise
            print(f"  conexión interrumpida en {recibido / 1e9:,.2f} GB ({e}); reanudando…", flush=True)
            time.sleep(min(60, 5 * reintentos))

    if esperado is not None and recibido != esperado:
        raise RuntimeError(f"Descarga incompleta del gasto: {recibido} de {esperado} bytes")
    if pendiente.strip():
        yield volcar(bytes(pendiente))


def registrar(destino: Path, anio: int, url: str, corte: str | None) -> None:
    """Anota en el manifiesto la fecha de corte del archivo procesado."""
    filas = duckdb.connect().execute(f"SELECT SUM(filas) FROM '{destino.as_posix()}'").fetchone()[0]
    manifiesto = json.loads(MANIFIESTO.read_text(encoding="utf-8")) if MANIFIESTO.exists() else {}
    manifiesto["gasto"] = {"last_modified": corte, "anio": anio, "url": url, "pagina": PAGINA,
                           "filas": int(filas), "descargado": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    MANIFIESTO.write_text(json.dumps(manifiesto, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[gasto {anio}] {int(filas):,} filas originales (corte {corte})")


if __name__ == "__main__":
    procesar(forzar="--forzar" in sys.argv)
