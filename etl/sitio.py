"""Arma el sitio estático (web + datos) en la carpeta sitio/, listo para GitHub Pages.

Uso:  python -m etl.sitio            arma sitio/
      python -m etl.sitio --servir   además lo sirve en http://localhost:8000 para revisarlo
"""
import functools
import http.server
import shutil
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
WEB = RAIZ / "web"
DATOS = RAIZ / "salida" / "datos"
SITIO = RAIZ / "sitio"
ARCHIVOS_WEB = ["index.html", "app.js", "lib.js", "estilos.css"]


def armar() -> Path:
    if not (DATOS / "ubigeos.json").exists():
        raise FileNotFoundError("No hay datos. Ejecuta primero: python -m etl.construir")
    if SITIO.exists():
        shutil.rmtree(SITIO)
    SITIO.mkdir()
    for nombre in ARCHIVOS_WEB:
        shutil.copy2(WEB / nombre, SITIO / nombre)
    shutil.copytree(DATOS, SITIO / "datos")
    (SITIO / ".nojekyll").write_text("", encoding="utf-8")  # GitHub Pages: servir tal cual
    (SITIO / "robots.txt").write_text("User-agent: *\nAllow: /\n", encoding="utf-8")
    total = sum(f.stat().st_size for f in SITIO.rglob("*") if f.is_file())
    print(f"Sitio armado en {SITIO} ({total / 1e6:,.0f} MB)")
    if total > 900e6:
        raise RuntimeError("El sitio supera 900 MB; GitHub Pages admite hasta 1 GB.")
    return SITIO


def servir(puerto: int = 8000) -> None:
    manejador = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(SITIO))
    print(f"Abre http://localhost:{puerto}  (Ctrl+C para terminar)")
    http.server.ThreadingHTTPServer(("127.0.0.1", puerto), manejador).serve_forever()


if __name__ == "__main__":
    armar()
    if "--servir" in sys.argv:
        servir()
