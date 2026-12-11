"""Prueba la descarga secuencial en bloques del archivo de gasto con un servidor HTTP local."""
import functools
import http.server
import tempfile
import threading
import unittest
from unittest import mock
from pathlib import Path

from etl import presupuesto


class ServidorQueSeCorta(http.server.SimpleHTTPRequestHandler):
    """Corta la primera respuesta completa a la mitad para forzar una reanudación con Range."""
    cortes = {"pendientes": 1}

    def log_message(self, *args):
        pass

    def do_GET(self):
        ruta = Path(self.directory) / self.path.lstrip("/")
        datos = ruta.read_bytes()
        rango = self.headers.get("Range")
        if rango:
            inicio = int(rango.split("=")[1].split("-")[0])
            self.send_response(206)
            self.send_header("Content-Length", str(len(datos) - inicio))
            self.end_headers()
            self.wfile.write(datos[inicio:])
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(datos)))
        self.end_headers()
        if self.cortes["pendientes"]:
            self.cortes["pendientes"] -= 1
            self.wfile.write(datos[: len(datos) // 2])
            self.wfile.flush()
            self.connection.close()
            return
        self.wfile.write(datos)


class TestBloques(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        raiz = Path(self.tmp.name)
        self.servidas = raiz / "servidas"
        self.servidas.mkdir()
        filas = ['"A","B"'] + [f'"{i}","texto {i}"' for i in range(5000)]
        self.contenido = ("\n".join(filas) + "\n").encode()
        (self.servidas / "gasto.csv").write_bytes(self.contenido)
        manejador = functools.partial(ServidorQueSeCorta, directory=str(self.servidas))
        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), manejador)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.http.server_port}/gasto.csv"
        self.salida = raiz / "bloques"
        self.salida.mkdir()

    def tearDown(self):
        self.http.shutdown()
        self.tmp.cleanup()

    def test_bloques_reconstruyen_el_archivo_y_reanudan(self):
        ServidorQueSeCorta.cortes["pendientes"] = 1
        with mock.patch.object(presupuesto.time, "sleep"):  # sin esperas en la prueba
            bloques = list(presupuesto._bloques(self.url, self.salida, tamano=10_000))
        self.assertGreaterEqual(len(bloques), 2)  # hubo corte y reanudación
        cabecera = b'"A","B"\n'
        cuerpo = b""
        for b in bloques:
            datos = b.read_bytes()
            self.assertTrue(datos.startswith(cabecera))  # cada bloque repite la cabecera
            self.assertTrue(datos.endswith(b"\n"))  # y termina en una fila completa
            cuerpo += datos[len(cabecera):]
        self.assertEqual(cabecera + cuerpo, self.contenido)


if __name__ == "__main__":
    unittest.main()
