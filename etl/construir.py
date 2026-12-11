"""Construye los archivos JSON por distrito a partir de los CSV oficiales descargados.

Uso:  python -m etl.construir

Salida (salida/datos/):
  ubigeos.json                 catálogo Departamento > Provincia > Distrito
  ambitos/<CODIGO>.json.gz     inversiones activas y cerradas de un distrito (6 dígitos), o las
                               registradas solo a nivel provincia (4) o departamento (2; "99" = varios)
  detalle/<CODIGO>.json.gz     historial por inversión (problemas, Formato 12B, expedientes)
  fuentes.json                 fuentes, fechas de corte, fórmulas y enlaces a fichas oficiales

Reglas:
  - Un dato ausente se publica como null, nunca como 0.
  - Los valores calculados por nosotros van en "calculado" y su fórmula se documenta en fuentes.json.
"""
import gzip
import json
import re
import shutil
import time
import unicodedata
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb

from etl.fuentes import FICHA_EJECUCION, FICHA_SSI, FUENTES

RAIZ = Path(__file__).resolve().parent.parent
CRUDO = RAIZ / "datos" / "crudo"
INTERMEDIO = RAIZ / "datos" / "intermedio"
SALIDA = RAIZ / "salida" / "datos"

MESES = ["ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SET", "OCT", "NOV", "DIC"]

FORMULAS = {
    "costo_total_actualizado": "Costo de inversión actualizado + control concurrente + controversias + carta fianza "
                               "(misma suma que muestra la ficha oficial Formato 8-A).",
    "devengado_total": "Devengado acumulado hasta el año anterior + devengado del año actual (MEF).",
    "variacion_costo_pct": "(Costo actualizado − Monto viable) ÷ Monto viable × 100.",
    "pct_pagado": "Devengado total ÷ Costo actualizado × 100. Mide dinero pagado, no obra construida.",
}


def _csv(clave: str) -> str:
    ruta = CRUDO / f"{clave}.csv"
    if not ruta.exists():
        raise FileNotFoundError(f"Falta {ruta}. Ejecuta primero: python -m etl.descargar")
    return f"read_csv('{ruta.as_posix()}', all_varchar=true, header=true, quote='\"')"


def num(col: str) -> str:
    """Número o NULL (cadena vacía / texto inválido → NULL)."""
    return f"TRY_CAST(NULLIF(TRIM({col}), '') AS DOUBLE)"


def fecha(col: str) -> str:
    return f"CAST(TRY_CAST(NULLIF(TRIM({col}), '') AS TIMESTAMP) AS DATE)"


def periodo(col: str) -> str:
    """'202611' → '2026-11'."""
    return (f"CASE WHEN regexp_matches(TRIM({col}), '^[0-9]{{6}}') "
            f"THEN substr(TRIM({col}),1,4) || '-' || substr(TRIM({col}),5,2) END")


def coord(col: str, minimo: float, maximo: float) -> str:
    """Coordenada dentro del territorio peruano; 0.0 o fuera de rango → NULL."""
    return f"CASE WHEN {num(col)} BETWEEN {minimo} AND {maximo} AND {num(col)} <> 0 THEN {num(col)} END"


LAT = (-18.5, 0.1)
LON = (-81.5, -68.5)


def txt(col: str) -> str:
    return f"NULLIF(TRIM({col}), '')"


def _fecha_y_texto(valor: str | None) -> dict | None:
    """El MEF antepone la fecha: '[21/01/2026] En proceso de liquidacion'."""
    if not valor or not valor.strip():
        return None
    m = re.match(r"\s*\[(\d{2})/(\d{2})/(\d{4})\]\s*(.*)", valor, re.S)
    if m:
        d, mth, y, resto = m.groups()
        return {"fecha": f"{y}-{mth}-{d}", "texto": resto.strip() or None}
    return {"fecha": None, "texto": valor.strip()}


def _valor_json(v):
    if isinstance(v, Decimal):
        return float(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    if isinstance(v, list):
        return [_valor_json(x) for x in v]
    return v


def _limpio(d: dict) -> dict:
    return {k: _valor_json(v) for k, v in d.items()}


def _filas(con, sql: str) -> list[dict]:
    rel = con.sql(sql)
    cols = rel.columns
    return [_limpio(dict(zip(cols, r))) for r in rel.fetchall()]


def normalizar(texto: str | None) -> str:
    """Para comparar nombres de lugares: mayúsculas, sin tildes ni espacios repetidos."""
    t = unicodedata.normalize("NFKD", (texto or "").upper())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t).strip()


RESUMEN_INFOBRAS = ["codigo_infobras", "estado_ejecucion", "avance_fisico_real", "avance_fisico_programado",
                    "avance_anio", "avance_mes", "existe_paralizacion", "dias_paralizado", "informes_control"]


def cargar_infobras(con) -> list[dict]:
    ruta = INTERMEDIO / "infobras.parquet"
    if not ruta.exists():
        print("AVISO: no hay datos de INFOBRAS (ejecuta python -m etl.infobras)")
        return []
    return _filas(con, f"SELECT * FROM '{ruta.as_posix()}'")


def cargar_presupuesto(con, manifiesto: dict) -> tuple[dict, dict | None]:
    """Presupuesto del año por municipalidad (nivel de gobierno M), agrupado por UBIGEO de su sede."""
    info = manifiesto.get("gasto")
    if not info:
        print("AVISO: no hay datos de presupuesto (ejecuta python -m etl.presupuesto)")
        return {}, None
    ruta = (INTERMEDIO / f"gasto_{info['anio']}.parquet").as_posix()
    montos = ("SUM(pia) AS pia, SUM(pim) AS pim, SUM(certificado) AS certificado, "
              "SUM(comprometido_anual) AS comprometido_anual, SUM(devengado) AS devengado, SUM(girado) AS girado")
    base = f"(SELECT * FROM '{ruta}' WHERE nivel = 'M')"
    ejecutoras = {r["sec_ejec"]: {**r, "por_generica": [], "por_funcion": [], "devengado_mensual": [0.0] * 12,
                                  "inversiones": None}
                  for r in _filas(con, f"""SELECT sec_ejec, ANY_VALUE(ejecutora) AS ejecutora,
                                          ANY_VALUE(pliego) AS pliego, ANY_VALUE(ubigeo) AS ubigeo, {montos}
                                          FROM {base} GROUP BY sec_ejec""")}
    for r in _filas(con, f"""SELECT sec_ejec, generica, ANY_VALUE(generica_nombre) AS nombre, {montos}
                            FROM {base} GROUP BY ALL ORDER BY pim DESC"""):
        ejecutoras[r.pop("sec_ejec")]["por_generica"].append(r)
    for r in _filas(con, f"""SELECT sec_ejec, funcion, ANY_VALUE(funcion_nombre) AS nombre, {montos}
                            FROM {base} GROUP BY ALL ORDER BY pim DESC"""):
        ejecutoras[r.pop("sec_ejec")]["por_funcion"].append(r)
    for r in _filas(con, f"""SELECT sec_ejec, mes, SUM(devengado) AS devengado FROM {base}
                            WHERE mes BETWEEN 1 AND 12 GROUP BY ALL"""):
        ejecutoras[r["sec_ejec"]]["devengado_mensual"][r["mes"] - 1] = round(r["devengado"] or 0, 2)
    for r in _filas(con, f"""SELECT sec_ejec, {montos} FROM {base} WHERE categoria = '6' GROUP BY ALL"""):
        sec = r.pop("sec_ejec")
        ejecutoras[sec]["inversiones"] = {k: round(v or 0, 2) for k, v in r.items()}
    por_ubigeo = defaultdict(list)
    for e in ejecutoras.values():
        for k in ("pia", "pim", "certificado", "comprometido_anual", "devengado", "girado"):
            e[k] = round(e[k] or 0, 2)
        for grupo in ("por_generica", "por_funcion"):
            for g in e[grupo]:
                for k in ("pia", "pim", "certificado", "comprometido_anual", "devengado", "girado"):
                    g[k] = round(g[k] or 0, 2)
        por_ubigeo[e.pop("ubigeo")].append(e)
    for lista in por_ubigeo.values():
        lista.sort(key=lambda e: -e["pim"])
    return por_ubigeo, {"anio": info["anio"], "corte": info["last_modified"], "pagina": info["pagina"]}


def construir() -> None:
    inicio = time.time()
    manifiesto = json.loads((CRUDO / "manifiesto.json").read_text(encoding="utf-8"))
    con = duckdb.connect()

    # ---------- Inversiones activas ----------
    activas = _filas(con, f"""
        SELECT
            TRIM(CODIGO_UNICO)                AS cui,
            {txt('NOMBRE_INVERSION')}         AS nombre,
            {txt('NIVEL')}                    AS nivel,
            {txt('ENTIDAD')}                  AS entidad,
            {txt('NOMBRE_UEP')}               AS ejecutora,
            {txt('NOMBRE_UEI')}               AS unidad_ejecutora_inversiones,
            {txt('SITUACION')}                AS situacion,
            {txt('ETAPA_F8')}                 AS etapa,
            {txt('FUNCION')}                  AS funcion,
            {txt('PROGRAMA')}                 AS programa,
            {txt('TIPO_INVERSION')}           AS tipo,
            {txt('DES_MODALIDAD')}            AS modalidad,
            {fecha('FECHA_VIABILIDAD')}       AS fecha_viabilidad,
            {num('MONTO_VIABLE')}             AS monto_viable,
            {num('COSTO_ACTUALIZADO')}        AS costo_actualizado,
            {num('MONTO_ET_F8')}              AS monto_expediente_f8,
            {num('DEVEN_ACUMUL_ANIO_ANT')}    AS devengado_hasta_anio_anterior,
            {num('DEV_ANIO_ACTUAL')}          AS devengado_anio_actual,
            {num('PIA_ANIO_ACTUAL')}          AS pia_anio_actual,
            {num('PIM_ANIO_ACTUAL')}          AS pim_anio_actual,
            {num('CERTIF_ANIO_ACTUAL')}       AS certificado_anio_actual,
            {periodo('PRIMER_DEVENGADO')}     AS primer_devengado,
            {periodo('ULTIMO_DEVENGADO')}     AS ultimo_devengado,
            CASE WHEN TRIM(TIENE_AVAN_FISICO) = 'SI' THEN {num('AVANCE_FISICO')} END AS avance_fisico,
            {num('AVANCE_EJECUCION')}         AS avance_ejecucion_mef,
            {fecha('ULT_FEC_DECLA_ESTIM')}    AS fecha_ultimo_avance,
            {num('MONTO_LAUDO')}              AS monto_controversias,
            {num('CTRL_CONCURR')}             AS monto_control_concurrente,
            {num('MONTO_FIANZA')}             AS monto_carta_fianza,
            {fecha('FEC_INI_EJECUCION')}      AS inicio_ejecucion_f8,
            {fecha('FEC_FIN_EJECUCION')}      AS fin_ejecucion_f8,
            {fecha('FEC_INI_EJEC_FISICA')}    AS inicio_obra_f12b,
            {fecha('FEC_FIN_EJEC_FISICA')}    AS fin_obra_f12b,
            TRY_CAST({num('NUM_HABITANTES_BENEF')} AS BIGINT) AS beneficiarios,
            {coord('LATITUD', *LAT)}                AS lat,
            {coord('LONGITUD', *LON)}               AS lon,
            TRIM(UBIGEO) AS ubigeo, {txt('DEPARTAMENTO')} AS departamento,
            {txt('PROVINCIA')} AS provincia, {txt('DISTRITO')} AS distrito
        FROM {_csv('detalle')}
        WHERE TRIM(ESTADO) = 'ACTIVO'
    """)
    cuis_activos = {a["cui"] for a in activas}

    # ---------- Inversiones cerradas (que no estén activas) ----------
    cerradas = [c for c in _filas(con, f"""
        SELECT
            TRIM(CODIGO_UNICO)             AS cui,
            {txt('NOMBRE_INVERSION')}      AS nombre,
            {txt('NIVEL')}                 AS nivel,
            {txt('ENTIDAD')}               AS entidad,
            {txt('NOM_UEP')}               AS ejecutora,
            {txt('FUNCION')}               AS funcion,
            {txt('DES_MODALIDAD')}         AS modalidad,
            {num('MONTO_VIABLE')}          AS monto_viable,
            {num('COSTO_ACTUALIZADO')}     AS costo_actualizado,
            {num('DEVEN_ACUMULADO')}       AS devengado_total,
            {num('TOTAL_LIQUIDACION')}     AS monto_liquidacion,
            {fecha('FEC_LIQUIDACION')}     AS fecha_liquidacion,
            {fecha('FEC_CIERRE')}          AS fecha_cierre,
            {txt('CULMINADA')}             AS culminada,
            {num('MONTO_LAUDO')}           AS monto_controversias,
            {coord('LATITUD', *LAT)} AS lat, {coord('LONGITUD', *LON)} AS lon,
            TRIM(UBIGEO) AS ubigeo, {txt('DEPARTAMENTO')} AS departamento,
            {txt('PROVINCIA')} AS provincia, {txt('DISTRITO')} AS distrito
        FROM {_csv('cierre')}
    """) if c["cui"] not in cuis_activos]

    # ---------- Formato 12B (último problema y curva del año) ----------
    dev = ", ".join(f"{num(f'DEV_{m}_AÑO_VIG')}" for m in MESES)
    prog = ", ".join(f"{num(f'MONTO_PROGRAMADO_{i}')}" for i in range(1, 13))
    act = ", ".join(f"{num(f'MONTO_ACTUALIZADO_{i}')}" for i in range(1, 13))
    f12b = {r["cui"]: r for r in _filas(con, f"""
        SELECT TRIM(CODIGO_UNICO) AS cui,
               CAST(TRY_CAST(FECHA_ULT_ACT_F12B AS TIMESTAMP) AS DATE) AS fecha_actualizacion,
               ULT_ESTADO_SITUACIONAL AS estado, ULT_PROBLEMA AS problema, ACC_PROBLEMA AS acciones,
               [{dev}] AS devengado_mes, [{prog}] AS programado_inicial_mes,
               [{act}] AS programado_actualizado_mes
        FROM {_csv('f12b')}
        QUALIFY ROW_NUMBER() OVER (PARTITION BY TRIM(CODIGO_UNICO)
                                   ORDER BY TRY_CAST(FECHA_ULT_ACT_F12B AS TIMESTAMP) DESC NULLS LAST) = 1
    """)}

    # ---------- Historial de estado situacional (últimos 20 por inversión) ----------
    historial = defaultdict(list)
    for r in _filas(con, f"""
        SELECT TRIM(CODIGO_UNICO) AS cui, {txt('TIP_REGISTRO')} AS tipo,
               {txt('DESCRIPCION')} AS texto,
               CAST(TRY_CAST(FECHA_REGISTRO AS TIMESTAMP) AS DATE) AS fecha
        FROM {_csv('estado_situacional')}
        WHERE {txt('DESCRIPCION')} IS NOT NULL
        QUALIFY ROW_NUMBER() OVER (PARTITION BY TRIM(CODIGO_UNICO)
                                   ORDER BY TRY_CAST(FECHA_REGISTRO AS TIMESTAMP) DESC NULLS LAST) <= 20
    """):
        historial[r.pop("cui")].append(r)

    # ---------- Expedientes técnicos ----------
    expedientes = defaultdict(list)
    for r in _filas(con, f"""
        SELECT TRIM(CODIGO_UNICO) AS cui, {txt('DES_EXP_TECNICO')} AS expediente,
               {txt('NUM_DOC_APROBACION')} AS documento_aprobacion,
               {fecha('FEC_APROBACION')} AS fecha_aprobacion,
               {num('PRIM_MTO_ET')} AS monto_primer_expediente,
               {num('ULT_MTO_ET')} AS monto_ultimo_expediente
        FROM {_csv('expedientes')}
        ORDER BY fecha_aprobacion
    """):
        expedientes[r.pop("cui")].append(r)

    # ---------- INFOBRAS: enlazar por CUI ----------
    infobras = cargar_infobras(con)
    ib_por_cui = defaultdict(list)
    ib_sin_enlace = []
    cuis_mef = cuis_activos | {c["cui"] for c in cerradas}
    for o in infobras:
        if o["cui"] and o["cui"] in cuis_mef:
            ib_por_cui[o["cui"]].append(o)
        else:
            ib_sin_enlace.append(o)

    def resumen_infobras(obras: list[dict]) -> list[dict]:
        return [{k: o[k] for k in RESUMEN_INFOBRAS} for o in obras]

    def sin_ubicacion(o: dict) -> dict:
        return {k: v for k, v in o.items() if k not in ("departamento", "provincia", "distrito")}

    presupuesto, info_presupuesto = cargar_presupuesto(con, manifiesto)

    # ---------- Agrupar por ámbito (distrito, provincia o departamento) ----------
    # El MEF registra algunas inversiones sin distrito: a nivel provincia (UBIGEO "081300")
    # o departamento/multi-departamento ("08", "99"). No se les inventa un distrito:
    # se publican en el ámbito superior y la web las muestra como "obras de tu provincia".
    por_ambito = defaultdict(lambda: {"activas": [], "cerradas": []})
    nombres = defaultdict(lambda: defaultdict(int))

    def ambito(ub: str, dist: str | None) -> str:
        if re.fullmatch(r"\d{6}", ub):
            if ub[2:4] != "00" and ub[4:] != "00" and dist and not dist.startswith("-"):
                return ub
            if ub[2:4] != "00":
                return ub[:4]
        return ub[:2] if re.fullmatch(r"\d{2}", ub[:2]) and ub[:2] != "00" else "99"

    def ubicar(reg: dict, grupo: str) -> None:
        ub = (reg.pop("ubigeo") or "").strip()
        dep, prov, dist = reg.pop("departamento"), reg.pop("provincia"), reg.pop("distrito")
        cod = ambito(ub, dist)
        por_ambito[cod][grupo].append(reg)
        nombre = {6: (dep, prov, dist), 4: (dep, prov, None), 2: (dep, None, None)}[len(cod)]
        if cod == "99":
            nombre = ("VARIOS DEPARTAMENTOS", None, None)
        nombres[cod][nombre] += 1

    for a in activas:
        dt = (a["devengado_hasta_anio_anterior"] or 0) + (a["devengado_anio_actual"] or 0)
        hay_dev = a["devengado_hasta_anio_anterior"] is not None or a["devengado_anio_actual"] is not None
        via, costo = a["monto_viable"], a["costo_actualizado"]
        partes = [costo, a["monto_control_concurrente"], a["monto_controversias"], a["monto_carta_fianza"]]
        a["calculado"] = {
            "costo_total_actualizado": round(sum(x or 0 for x in partes), 2) if costo is not None else None,
            "devengado_total": round(dt, 2) if hay_dev else None,
            "variacion_costo_pct": round((costo - via) / via * 100, 1) if via and costo is not None else None,
            "pct_pagado": round(dt / costo * 100, 1) if hay_dev and costo else None,
        }
        p = f12b.get(a["cui"])
        a["ultimo_problema"] = _fecha_y_texto(p["problema"]) if p else None
        a["infobras"] = resumen_infobras(ib_por_cui.get(a["cui"], []))
        ubicar(a, "activas")
    for c in cerradas:
        c["infobras"] = resumen_infobras(ib_por_cui.get(c["cui"], []))
        ubicar(c, "cerradas")

    # Obras de INFOBRAS sin inversión del MEF enlazada: se ubican por nombre exacto del lugar.
    lugar_a_ubigeo = {}
    for cod, cuenta in nombres.items():
        if len(cod) == 6:
            dep, prov, dist = max(cuenta.items(), key=lambda kv: kv[1])[0]
            lugar_a_ubigeo[(normalizar(dep), normalizar(prov), normalizar(dist))] = cod
    ib_por_ambito = defaultdict(list)
    ib_no_ubicadas = 0
    for o in ib_sin_enlace:
        cod = lugar_a_ubigeo.get((normalizar(o["departamento"]), normalizar(o["provincia"]),
                                  normalizar(o["distrito"])))
        if cod:
            ib_por_ambito[cod].append(sin_ubicacion(o))
        else:
            ib_no_ubicadas += 1

    fuentes = {
        clave: {"nombre": f["nombre"], "pagina": f["pagina"],
                "corte": manifiesto.get(clave, {}).get("last_modified")}
        for clave, f in FUENTES.items()
    }
    if "infobras" in manifiesto:
        fuentes["infobras"] = {"nombre": "INFOBRAS - Obras públicas (Contraloría General de la República)",
                               "pagina": manifiesto["infobras"]["pagina"], "corte": manifiesto["infobras"]["corte"],
                               "nota": "La Contraloría publica los textos sin signos de puntuación."}
    if info_presupuesto:
        fuentes["presupuesto"] = {"nombre": f"Presupuesto y ejecución de gasto {info_presupuesto['anio']} "
                                            "(MEF - Consulta Amigable)",
                                  "pagina": info_presupuesto["pagina"], "corte": info_presupuesto["corte"]}
    generado = time.strftime("%Y-%m-%dT%H:%M:%S%z")

    # ---------- Escribir (comprimido: GitHub Pages admite hasta 1 GB) ----------
    if SALIDA.exists():
        shutil.rmtree(SALIDA)
    (SALIDA / "ambitos").mkdir(parents=True)
    (SALIDA / "detalle").mkdir(parents=True)

    def escribir(ruta: Path, obj, comprimir: bool = True) -> None:
        datos = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if comprimir:
            ruta.with_name(ruta.name + ".gz").write_bytes(gzip.compress(datos, 9, mtime=0))
        else:
            ruta.write_bytes(datos)

    for cod in list(ib_por_ambito) + [u for u in presupuesto if u in lugar_a_ubigeo.values()]:
        por_ambito[cod]  # crea la entrada si no existe (defaultdict)
    catalogo, superiores = [], []
    for cod, grupos in sorted(por_ambito.items()):
        dep, prov, dist = max(nombres[cod].items(), key=lambda kv: kv[1])[0]
        act, cer = grupos["activas"], grupos["cerradas"]
        act.sort(key=lambda x: -(x["costo_actualizado"] or 0))
        cer.sort(key=lambda x: str(x["fecha_cierre"] or ""), reverse=True)
        resumen = {
            "activas": len(act),
            "cerradas": len(cer),
            "costo_actualizado_activas": round(sum(x["costo_actualizado"] or 0 for x in act), 2),
            "devengado_total_activas": round(sum(x["calculado"]["devengado_total"] or 0 for x in act), 2),
            "pim_anio_actual": round(sum(x["pim_anio_actual"] or 0 for x in act), 2),
            "devengado_anio_actual": round(sum(x["devengado_anio_actual"] or 0 for x in act), 2),
            "activas_con_avance_fisico": sum(x["avance_fisico"] is not None for x in act),
            "activas_con_controversias": sum((x["monto_controversias"] or 0) > 0 for x in act),
            "obras_infobras": sum(len(x["infobras"]) for x in act + cer) + len(ib_por_ambito.get(cod, [])),
            "obras_infobras_paralizadas": sum(
                o["estado_ejecucion"] == "Paralizada"
                for o in [i for x in act + cer for i in x["infobras"]] + ib_por_ambito.get(cod, [])),
        }
        nivel = {6: "distrito", 4: "provincia", 2: "departamento"}[len(cod)]
        escribir(SALIDA / "ambitos" / f"{cod}.json", {
            "codigo": cod, "nivel": nivel, "departamento": dep, "provincia": prov, "distrito": dist,
            "generado": generado, "resumen": resumen, "activas": act, "cerradas": cer,
            "infobras_sin_inversion": [
                {k: o[k] for k in RESUMEN_INFOBRAS + ["nombre_obra", "entidad", "cui", "contratista",
                                                      "monto_contrato", "fecha_inicio_obra"]}
                for o in sorted(ib_por_ambito.get(cod, []),
                                key=lambda o: (o["estado_ejecucion"] != "Paralizada", -(o["monto_contrato"] or 0)))
            ],
            "presupuesto_municipal": ({**info_presupuesto, "ejecutoras": presupuesto.get(cod, [])}
                                      if info_presupuesto and nivel == "distrito" else None),
        })
        escribir(SALIDA / "detalle" / f"{cod}.json", {
            x["cui"]: {
                "formato_12b": f12b.get(x["cui"]),
                "historial": historial.get(x["cui"], []),
                "expedientes": expedientes.get(x["cui"], []),
                "infobras": [sin_ubicacion(o) for o in ib_por_cui.get(x["cui"], [])],
            } for x in act + cer
        } | {f"IB-{o['codigo_infobras']}": {"infobras": [o]} for o in ib_por_ambito.get(cod, [])})
        fila = [cod, dep, prov, dist, len(act), len(cer)]
        (catalogo if nivel == "distrito" else superiores).append(fila)

    escribir(SALIDA / "ubigeos.json", {
        "generado": generado,
        "columnas": ["codigo", "departamento", "provincia", "distrito", "activas", "cerradas"],
        "distritos": catalogo,
        "ambitos_superiores": superiores,
    }, comprimir=False)
    escribir(SALIDA / "fuentes.json", {
        "generado": generado, "fuentes": fuentes, "formulas": FORMULAS,
        "fichas": {"ejecucion": FICHA_EJECUCION, "seguimiento": FICHA_SSI},
    }, comprimir=False)

    print(f"Distritos: {len(catalogo)} | ámbitos provincia/departamento: {len(superiores)} | "
          f"activas: {len(activas)} | cerradas: {len(cerradas)} | INFOBRAS: {len(infobras)} "
          f"({len(infobras) - len(ib_sin_enlace)} por CUI, {len(ib_sin_enlace) - ib_no_ubicadas} por lugar, "
          f"{ib_no_ubicadas} sin ubicar) | municipalidades con presupuesto: "
          f"{sum(len(v) for v in presupuesto.values())} | {time.time() - inicio:,.0f}s")


if __name__ == "__main__":
    construir()
