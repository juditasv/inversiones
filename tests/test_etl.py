"""Pruebas del ETL con datos de ejemplo (no requieren internet).

Uso:  python -m unittest discover -s tests -v
"""
import csv
import gzip
import json
import tempfile
import unittest
from pathlib import Path

import duckdb

from etl import construir, descargar, infobras
from etl.fuentes import FUENTES


def escribir_csv(ruta: Path, columnas: list[str], filas: list[dict]) -> None:
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columnas, quoting=csv.QUOTE_ALL)
        w.writeheader()
        for fila in filas:
            w.writerow({c: fila.get(c, "") for c in columnas})


DETALLE_EXTRA = ["CODIGO_SNIP", "NOMBRE_OPMI", "NOMBRE_UF", "ALTERNATIVA", "FECHA_REGISTRO", "SUBPROGRAMA",
                 "MARCO", "ANIO_PROCESO"]


class TestFunciones(unittest.TestCase):
    def test_numeros_infobras_sin_punto_decimal(self):
        self.assertEqual(infobras.numero_infobras("4346021 24"), 4346021.24)
        self.assertEqual(infobras.numero_infobras("93 86"), 93.86)
        self.assertEqual(infobras.numero_infobras("71 3"), 71.3)
        self.assertEqual(infobras.numero_infobras("300"), 300.0)
        self.assertEqual(infobras.numero_infobras("0"), 0.0)
        self.assertIsNone(infobras.numero_infobras(""))
        self.assertIsNone(infobras.numero_infobras(None))
        self.assertIsNone(infobras.numero_infobras("no aplica"))
        self.assertIsNone(infobras.numero_infobras("1 234 567"))  # ambiguo: no se adivina

    def test_fechas_infobras(self):
        self.assertEqual(infobras.fecha_infobras("22/01/2025"), "2025-01-22")
        self.assertIsNone(infobras.fecha_infobras(""))
        self.assertIsNone(infobras.fecha_infobras("2025"))

    def test_problema_con_fecha(self):
        self.assertEqual(construir._fecha_y_texto("[21/01/2026] En proceso de liquidacion"),
                         {"fecha": "2026-01-21", "texto": "En proceso de liquidacion"})
        self.assertEqual(construir._fecha_y_texto("Sin fecha"), {"fecha": None, "texto": "Sin fecha"})
        self.assertIsNone(construir._fecha_y_texto("   "))
        self.assertIsNone(construir._fecha_y_texto(None))

    def test_normalizar_lugares(self):
        self.assertEqual(construir.normalizar("  Apurímac  "), "APURIMAC")
        self.assertEqual(construir.normalizar("SAN  JUAN"), "SAN JUAN")

    def test_validar_columnas_detecta_cambio_de_formato(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp) / "x.csv"
            ruta.write_text('"A","B"\n"1","2"\n', encoding="utf-8")
            descargar._validar_columnas(ruta, ["A", "B"])
            with self.assertRaises(RuntimeError):
                descargar._validar_columnas(ruta, ["A", "C"])


class TestConstruir(unittest.TestCase):
    """Construye la salida completa a partir de archivos de ejemplo y verifica las reglas."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        raiz = Path(cls.tmp.name)
        crudo, intermedio, salida = raiz / "crudo", raiz / "intermedio", raiz / "salida"
        crudo.mkdir()
        intermedio.mkdir()
        cls._orig = (construir.CRUDO, construir.INTERMEDIO, construir.SALIDA)
        construir.CRUDO, construir.INTERMEDIO, construir.SALIDA = crudo, intermedio, salida

        base = {"NIVEL": "GL", "ENTIDAD": "MUNICIPALIDAD DISTRITAL DE CHINCHERO", "ESTADO": "ACTIVO",
                "SITUACION": "VIABLE", "DEPARTAMENTO": "CUSCO", "PROVINCIA": "URUBAMBA",
                "DISTRITO": "CHINCHERO", "UBIGEO": "081302", "FUNCION": "TRANSPORTE"}
        escribir_csv(crudo / "detalle.csv", FUENTES["detalle"]["columnas"] + DETALLE_EXTRA, [
            {**base, "CODIGO_UNICO": "1000001", "NOMBRE_INVERSION": "CAMINO VECINAL",
             "MONTO_VIABLE": "100.0", "COSTO_ACTUALIZADO": "200.0", "CTRL_CONCURR": "10.0",
             "MONTO_LAUDO": "5.0", "MONTO_FIANZA": "0.0", "DEVEN_ACUMUL_ANIO_ANT": "50.0",
             "DEV_ANIO_ACTUAL": "30.0", "PIM_ANIO_ACTUAL": "40", "TIENE_AVAN_FISICO": "SI",
             "AVANCE_FISICO": "25.5", "LATITUD": "-13.41", "LONGITUD": "-72.06",
             "ULT_FEC_DECLA_ESTIM": "2026-12-07 14:13:45"},
            # sin avance físico reportado: debe quedar null aunque la columna traiga un número
            {**base, "CODIGO_UNICO": "1000002", "NOMBRE_INVERSION": "RESERVORIO",
             "MONTO_VIABLE": "0.0", "COSTO_ACTUALIZADO": "80.0", "TIENE_AVAN_FISICO": "NO",
             "AVANCE_FISICO": "0.0", "LATITUD": "0.0", "LONGITUD": "0.0"},
            # registrada solo a nivel provincia
            {**base, "CODIGO_UNICO": "1000003", "NOMBRE_INVERSION": "PROYECTO PROVINCIAL",
             "UBIGEO": "081300", "DISTRITO": "- TODOS -", "COSTO_ACTUALIZADO": "999.0"},
        ])
        escribir_csv(crudo / "cierre.csv", FUENTES["cierre"]["columnas"], [
            {**base, "CODIGO_UNICO": "2000001", "NOMBRE_INVERSION": "LOSA DEPORTIVA", "ESTADO": "CERRADO",
             "FEC_CIERRE": "2026-10-29 00:00:00", "DEVEN_ACUMULADO": "70.0"},
            {**base, "CODIGO_UNICO": "1000001", "NOMBRE_INVERSION": "DUPLICADO", "ESTADO": "CERRADO"},
        ])
        meses = ["ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SET", "OCT", "NOV", "DIC"]
        escribir_csv(crudo / "f12b.csv", FUENTES["f12b"]["columnas"], [
            {"CODIGO_UNICO": "1000001", "FECHA_ULT_ACT_F12B": "2026-12-07 10:00:00",
             "ULT_PROBLEMA": "[07/12/2026] Valorizaciones observadas", "ACC_PROBLEMA": "Levantar observaciones",
             **{f"DEV_{m}_AÑO_VIG": "1.0" for m in meses}},
        ])
        escribir_csv(crudo / "estado_situacional.csv", FUENTES["estado_situacional"]["columnas"], [
            {"CODIGO_UNICO": "1000001", "DESCRIPCION": "Avance normal", "TIP_REGISTRO": "SITUACION",
             "PERIODO": "202611", "FECHA_REGISTRO": "2026-11-30 10:00:00"},
        ])
        escribir_csv(crudo / "expedientes.csv", FUENTES["expedientes"]["columnas"], [
            {"CODIGO_UNICO": "1000001", "DES_EXP_TECNICO": "ET 01", "FEC_APROBACION": "2022-05-25 00:00:00",
             "PRIM_MTO_ET": "150.0", "ULT_MTO_ET": "190.0"},
        ])
        (crudo / "manifiesto.json").write_text(json.dumps({
            "detalle": {"last_modified": "2026-12-11T19:02:26+00:00"},
            "gasto": {"last_modified": "2026-12-10T13:36:56+00:00", "anio": 2026, "pagina": "https://x"},
        }), encoding="utf-8")

        con = duckdb.connect()
        # INFOBRAS: una obra enlazada por CUI y otra sin CUI ubicada por nombre de lugar
        con.execute(f"""COPY (SELECT * FROM (VALUES
            ('500126', '1000001', 'ENTIDAD X', 'CUSCO', 'URUBAMBA', 'CHINCHERO', 'OBRA A', 'Paralizada', 27.98, 71.3, 'Si'),
            ('600001', NULL, 'ENTIDAD Y', 'Cusco', 'Urubamba', 'Chinchero', 'OBRA B', 'Finalizado', 100.0, 100.0, 'No'),
            ('600002', NULL, 'ENTIDAD Z', 'LIMA', 'LIMA', 'NO EXISTE', 'OBRA C', 'Finalizado', 100.0, 100.0, 'No')
          ) t(codigo_infobras, cui, entidad, departamento, provincia, distrito, nombre_obra, estado_ejecucion,
              avance_fisico_real, avance_fisico_programado, existe_paralizacion))
          TO '{(intermedio / "base.parquet").as_posix()}' (FORMAT PARQUET)""")
        extra = ", ".join(f"NULL::{'DOUBLE' if t == 'n' else 'VARCHAR'} AS {n}"
                          for n, t in infobras.CAMPOS.values()
                          if n not in ("codigo_infobras", "cui", "entidad", "departamento", "provincia",
                                       "distrito", "nombre_obra", "estado_ejecucion", "avance_fisico_real",
                                       "avance_fisico_programado", "existe_paralizacion"))
        con.execute(f"""COPY (SELECT *, {extra} FROM '{(intermedio / "base.parquet").as_posix()}')
                        TO '{(intermedio / "infobras.parquet").as_posix()}' (FORMAT PARQUET)""")
        # Presupuesto: municipalidad (M) en Chinchero y un ministerio (E) que no debe aparecer
        con.execute(f"""COPY (SELECT * FROM (VALUES
            ('300790', 'M', 'MUNICIPALIDAD DISTRITAL DE CHINCHERO', 'MUNICIPALIDAD DISTRITAL DE CHINCHERO', '081302', 1, '2.3', 'BIENES Y SERVICIOS', '03', 'PLANEAMIENTO', '5', NULL, 100.0, 120.0, 90.0, 80.0, 30.0, 25.0, 10),
            ('300790', 'M', 'MUNICIPALIDAD DISTRITAL DE CHINCHERO', 'MUNICIPALIDAD DISTRITAL DE CHINCHERO', '081302', 2, '2.6', 'ACTIVOS NO FINANCIEROS', '15', 'TRANSPORTE', '6', '1000001', 0.0, 40.0, 35.0, 33.0, 30.0, 28.0, 5),
            ('001072', 'E', 'MTC', 'MTC ADMINISTRACION GENERAL', '081302', 1, '2.6', 'ACTIVOS NO FINANCIEROS', '15', 'TRANSPORTE', '6', NULL, 999.0, 999.0, 0.0, 0.0, 0.0, 0.0, 1)
          ) t(sec_ejec, nivel, pliego, ejecutora, ubigeo, mes, generica, generica_nombre, funcion, funcion_nombre,
              categoria, cui, pia, pim, certificado, comprometido_anual, devengado, girado, filas))
          TO '{(intermedio / "gasto_2026.parquet").as_posix()}' (FORMAT PARQUET)""")

        construir.construir()
        leer = lambda r: json.loads(gzip.decompress((salida / r).read_bytes()))  # noqa: E731
        cls.distrito = leer("ambitos/081302.json.gz")
        cls.provincia = leer("ambitos/0813.json.gz")
        cls.detalle = leer("detalle/081302.json.gz")
        cls.ubigeos = json.loads((salida / "ubigeos.json").read_text(encoding="utf-8"))
        cls.fuentes = json.loads((salida / "fuentes.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        construir.CRUDO, construir.INTERMEDIO, construir.SALIDA = cls._orig
        cls.tmp.cleanup()

    def obra(self, cui):
        return next(o for o in self.distrito["activas"] + self.distrito["cerradas"] if o["cui"] == cui)

    def test_calculos_y_formula_oficial_de_costo_total(self):
        c = self.obra("1000001")["calculado"]
        self.assertEqual(c["costo_total_actualizado"], 215.0)  # 200 + 10 + 5 + 0
        self.assertEqual(c["devengado_total"], 80.0)  # 50 + 30
        self.assertEqual(c["variacion_costo_pct"], 100.0)
        self.assertEqual(c["pct_pagado"], 40.0)
        self.assertIn("costo_total_actualizado", self.fuentes["formulas"])

    def test_datos_ausentes_son_null_no_cero(self):
        o = self.obra("1000002")
        self.assertIsNone(o["avance_fisico"])  # TIENE_AVAN_FISICO = NO
        self.assertIsNone(o["lat"])  # 0.0 no es una coordenada
        self.assertIsNone(o["calculado"]["variacion_costo_pct"])  # monto viable 0: no se divide
        self.assertIsNone(o["calculado"]["devengado_total"])
        self.assertIsNone(o["ultimo_problema"])

    def test_no_se_inventa_distrito(self):
        self.assertEqual([o["cui"] for o in self.provincia["activas"]], ["1000003"])
        self.assertNotIn("1000003", [o["cui"] for o in self.distrito["activas"]])
        self.assertEqual(self.provincia["nivel"], "provincia")
        self.assertEqual([d[0] for d in self.ubigeos["distritos"]], ["081302"])

    def test_sin_duplicados_entre_activas_y_cerradas(self):
        self.assertEqual([o["cui"] for o in self.distrito["cerradas"]], ["2000001"])

    def test_problema_y_detalle(self):
        o = self.obra("1000001")
        self.assertEqual(o["ultimo_problema"], {"fecha": "2026-12-07", "texto": "Valorizaciones observadas"})
        d = self.detalle["1000001"]
        self.assertEqual(d["expedientes"][0]["monto_ultimo_expediente"], 190.0)
        self.assertEqual(d["historial"][0]["texto"], "Avance normal")
        self.assertEqual(d["formato_12b"]["devengado_mes"], [1.0] * 12)

    def test_infobras_enlazado_por_cui_y_por_lugar(self):
        self.assertEqual(self.obra("1000001")["infobras"][0]["estado_ejecucion"], "Paralizada")
        self.assertEqual(self.detalle["1000001"]["infobras"][0]["nombre_obra"], "OBRA A")
        sin = self.distrito["infobras_sin_inversion"]
        self.assertEqual([o["codigo_infobras"] for o in sin], ["600001"])  # 'Chinchero' con otra capitalización
        self.assertEqual(self.distrito["resumen"]["obras_infobras_paralizadas"], 1)
        self.assertIn("IB-600001", self.detalle)

    def test_presupuesto_solo_municipalidades(self):
        p = self.distrito["presupuesto_municipal"]
        self.assertEqual(p["anio"], 2026)
        self.assertEqual([e["sec_ejec"] for e in p["ejecutoras"]], ["300790"])
        e = p["ejecutoras"][0]
        self.assertEqual((e["pia"], e["pim"], e["devengado"]), (100.0, 160.0, 60.0))
        self.assertEqual(e["devengado_mensual"][:2], [30.0, 30.0])
        self.assertEqual(e["inversiones"]["pim"], 40.0)
        self.assertIsNone(self.provincia["presupuesto_municipal"])


if __name__ == "__main__":
    unittest.main()
