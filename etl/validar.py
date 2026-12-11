"""Compara lo que generó el ETL con la ficha oficial (Formato 8-A) publicada por el MEF.

Uso:  python -m etl.validar <UBIGEO> [cantidad]
Ej.:  python -m etl.validar 081302 10        (Chinchero)

Para cada inversión del distrito descarga su ficha oficial y compara:
  costo de inversión actualizado, control concurrente, controversias y costo total.
La ficha muestra primero el costo original y al final el vigente; se compara el último.
"""
import gzip
import html
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from etl.fuentes import FICHA_EJECUCION

SALIDA = Path(__file__).resolve().parent.parent / "salida" / "datos"
UA = {"User-Agent": "visor-inversiones-etl/1.0"}

ETIQUETAS = {
    "costo_actualizado": r"Costo de inversi[oó]n actualizado:\s*S/\.?\s*([\d,]+\.\d{2})",
    "monto_control_concurrente": r"Costo de control concurrente \(CCC\):\s*S/\.?\s*([\d,]+\.\d{2})",
    "monto_controversias": r"Costo de controversias:\s*S/\.?\s*([\d,]+\.\d{2})",
    "costo_total_actualizado": r"Costo total de (?:la )?inversi[oó]n actualizado:\s*S/\.?\s*([\d,]+\.\d{2})",
}


def _texto_ficha(cui: str) -> str | None:
    req = urllib.request.Request(FICHA_EJECUCION.format(cui=cui), headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            crudo = r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError:
        # El MEF responde 500 cuando la inversión no tiene Formato 8-A (p. ej. algunas IOARR).
        return None
    crudo = re.sub(r"<script.*?</script>|<style.*?</style>", "", crudo, flags=re.S)
    texto = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", crudo)))
    return texto if cui in texto else None


def _bloque_vigente(texto: str) -> dict | None:
    """La ficha repite el bloque de costos en cada etapa (expediente, ejecución física...).
    El vigente es el último bloque con costo registrado: en el Formato 08-C (IOARR)
    la sección final queda en S/ 0.00 cuando no hubo modificaciones.
    Devuelve los 4 montos de ese mismo bloque, o None si la ficha no tiene montos."""
    inicios = [m.start() for m in re.finditer(r"Costo de inversi[oó]n actualizado:", texto)]
    bloques = []
    for i, ini in enumerate(inicios):
        fin = inicios[i + 1] if i + 1 < len(inicios) else len(texto)
        trozo = texto[ini:fin]
        bloque = {}
        for campo, patron in ETIQUETAS.items():
            m = re.search(patron, trozo)
            bloque[campo] = float(m.group(1).replace(",", "")) if m else None
        bloques.append(bloque)
    con_costo = [b for b in bloques if b["costo_actualizado"]]
    return con_costo[-1] if con_costo else None


def validar(ubigeo: str, cantidad: int) -> int:
    datos = json.loads(gzip.decompress((SALIDA / "ambitos" / f"{ubigeo}.json.gz").read_bytes()))
    print(f"{datos['distrito']} ({datos['provincia']}, {datos['departamento']}) — "
          f"{datos['resumen']['activas']} activas, {datos['resumen']['cerradas']} cerradas\n")

    # Las de mayor costo y algunas más pequeñas, para cubrir casos distintos.
    activas = datos["activas"]
    muestra = activas[: cantidad // 2] + activas[-(cantidad - cantidad // 2):]
    diferencias = sin_ficha = sin_montos = 0
    for obra in muestra:
        cui = obra["cui"]
        texto = _texto_ficha(cui)
        time.sleep(1)  # no saturar el servidor del MEF
        print(f"CUI {cui} | {obra['nombre'][:70]}")
        if texto is None:
            sin_ficha += 1
            print("   ficha Formato 8-A no disponible (inversión sin registro en fase de ejecución)\n")
            continue
        vigente = _bloque_vigente(texto)
        if vigente is None:
            sin_montos += 1
            print("   la ficha aún no registra montos (sin expediente técnico). "
                  f"El MEF informa costo = monto viable: {obra['costo_actualizado']}\n")
            continue
        for campo in ETIQUETAS:
            nuestro = obra["calculado"][campo] if campo == "costo_total_actualizado" else obra[campo]
            oficial = vigente[campo]
            if oficial is None:
                estado = "no aparece en la ficha"
            elif nuestro is not None and abs(nuestro - oficial) < 0.02:
                estado = "OK"
            else:
                estado = "DIFERENTE"
                diferencias += 1
            print(f"   {campo:27} nuestro={nuestro!s:>18}  oficial={oficial!s:>18}  {estado}")
        print()

    print(f"Resultado: {len(muestra)} revisadas, {diferencias} diferencias, "
          f"{sin_ficha} sin ficha de ejecución, {sin_montos} con ficha aún sin montos.")
    return diferencias


if __name__ == "__main__":
    ub = sys.argv[1] if len(sys.argv) > 1 else "081302"
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 10
    sys.exit(1 if validar(ub, n) else 0)
