"""Descarga las fuentes oficiales solo si cambiaron, y valida sus columnas.

Uso:  python -m etl.descargar [fuente ...]

Guarda en datos/crudo/ el CSV y en datos/crudo/manifiesto.json la fecha
"Last-Modified" que informa el servidor del MEF (la fecha de corte que verá el ciudadano).
"""
import csv
import io
import json
import shutil
import sys
import time
import urllib.request
from email.utils import parsedate_to_datetime
from pathlib import Path

from etl.fuentes import FUENTES

CRUDO = Path(__file__).resolve().parent.parent / "datos" / "crudo"
MANIFIESTO = CRUDO / "manifiesto.json"
UA = {"User-Agent": "visor-inversiones-etl/1.0"}


def _leer_manifiesto() -> dict:
    if MANIFIESTO.exists():
        return json.loads(MANIFIESTO.read_text(encoding="utf-8"))
    return {}


def _last_modified(url: str) -> str | None:
    req = urllib.request.Request(url, method="HEAD", headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        lm = r.headers.get("Last-Modified")
    return parsedate_to_datetime(lm).isoformat() if lm else None


def _validar_columnas(ruta: Path, esperadas: list[str]) -> None:
    with open(ruta, "rb") as f:
        cabecera = f.readline()
    texto = cabecera.decode("utf-8-sig", errors="replace")
    columnas = next(csv.reader(io.StringIO(texto)))
    faltan = [c for c in esperadas if c not in columnas]
    if faltan:
        raise RuntimeError(
            f"{ruta.name}: el MEF cambió el formato. Faltan columnas: {faltan}. "
            "No se procesará para no publicar datos erróneos."
        )


def descargar(clave: str, manifiesto: dict, reintentos: int = 3) -> bool:
    """Devuelve True si se descargó una versión nueva."""
    fuente = FUENTES[clave]
    destino = CRUDO / f"{clave}.csv"
    remoto = _last_modified(fuente["url"])
    previo = manifiesto.get(clave, {})
    if destino.exists() and remoto and previo.get("last_modified") == remoto:
        print(f"[{clave}] sin cambios (corte {remoto})")
        return False

    temporal = destino.with_suffix(".parcial")
    for intento in range(1, reintentos + 1):
        try:
            inicio = time.time()
            req = urllib.request.Request(fuente["url"], headers=UA)
            with urllib.request.urlopen(req, timeout=300) as r, open(temporal, "wb") as f:
                shutil.copyfileobj(r, f, length=1024 * 1024)
            break
        except Exception as e:  # red inestable de los portales: reintentar
            print(f"[{clave}] intento {intento} falló: {e}")
            if intento == reintentos:
                raise
            time.sleep(10 * intento)

    _validar_columnas(temporal, fuente["columnas"])
    temporal.replace(destino)
    mb = destino.stat().st_size / 1e6
    print(f"[{clave}] descargado {mb:,.0f} MB en {time.time() - inicio:,.0f}s (corte {remoto})")
    manifiesto[clave] = {
        "last_modified": remoto,
        "descargado": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "bytes": destino.stat().st_size,
    }
    return True


def main(claves: list[str]) -> None:
    CRUDO.mkdir(parents=True, exist_ok=True)
    manifiesto = _leer_manifiesto()
    for clave in claves or list(FUENTES):
        descargar(clave, manifiesto)
        MANIFIESTO.write_text(json.dumps(manifiesto, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:])
