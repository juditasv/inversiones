"""Fuentes oficiales usadas por el ETL.

Cada fuente declara la URL de descarga directa, su página oficial (para citarla en la web)
y las columnas que el ETL necesita. Si el MEF cambia el formato, la validación falla
y no se publican datos erróneos.
"""

MEF_FILES = "https://fs.datosabiertos.mef.gob.pe/datastorefiles"
MEF_PORTAL = "https://datosabiertos.mef.gob.pe/dataset"

FUENTES = {
    "detalle": {
        "nombre": "Detalle de inversiones (MEF - Banco de Inversiones)",
        "url": f"{MEF_FILES}/DETALLE_INVERSIONES.csv",
        "pagina": f"{MEF_PORTAL}/detalle-de-inversiones",
        "columnas": [
            "NIVEL", "ENTIDAD", "CODIGO_UNICO", "NOMBRE_INVERSION", "NOMBRE_UEI", "SEC_EJEC",
            "NOMBRE_UEP", "ESTADO", "SITUACION", "MONTO_VIABLE", "COSTO_ACTUALIZADO",
            "CTRL_CONCURR", "MONTO_LAUDO", "MONTO_FIANZA", "FECHA_VIABILIDAD", "FUNCION", "PROGRAMA",
            "TIPO_INVERSION", "DES_MODALIDAD", "EXPEDIENTE_TECNICO", "PRIMER_DEVENGADO",
            "ULTIMO_DEVENGADO", "DEVEN_ACUMUL_ANIO_ANT", "DEV_ANIO_ACTUAL", "PIA_ANIO_ACTUAL",
            "PIM_ANIO_ACTUAL", "CERTIF_ANIO_ACTUAL", "ETAPA_F8", "TIENE_AVAN_FISICO",
            "AVANCE_FISICO", "AVANCE_EJECUCION", "ULT_FEC_DECLA_ESTIM", "DEPARTAMENTO",
            "PROVINCIA", "DISTRITO", "UBIGEO", "LATITUD", "LONGITUD", "FEC_INI_EJECUCION",
            "FEC_FIN_EJECUCION", "FEC_INI_EJEC_FISICA", "FEC_FIN_EJEC_FISICA",
            "NUM_HABITANTES_BENEF", "MONTO_ET_F8",
        ],
    },
    "cierre": {
        "nombre": "Cierre de inversiones (MEF - Banco de Inversiones)",
        "url": f"{MEF_FILES}/CIERRE_INVERSIONES.csv",
        "pagina": f"{MEF_PORTAL}/cierre-de-inversiones",
        "columnas": [
            "NIVEL", "ENTIDAD", "CODIGO_UNICO", "NOMBRE_INVERSION", "ESTADO", "MONTO_VIABLE",
            "COSTO_ACTUALIZADO", "MONTO_LAUDO", "FUNCION", "NOM_UEP", "FEC_CIERRE", "CULMINADA",
            "DEVEN_ACUMULADO", "DES_MODALIDAD", "TOTAL_LIQUIDACION", "FEC_LIQUIDACION",
            "DEPARTAMENTO", "PROVINCIA", "DISTRITO", "UBIGEO", "LATITUD", "LONGITUD",
        ],
    },
    "f12b": {
        "nombre": "Formato 12B - Seguimiento de la ejecución (MEF)",
        "url": f"{MEF_FILES}/FORMATO_12B.csv",
        "pagina": f"{MEF_PORTAL}/formato-12b-de-de-inversiones",
        "columnas": [
            "CODIGO_UNICO", "FECHA_ULT_ACT_F12B", "ULT_ESTADO_SITUACIONAL", "ULT_PROBLEMA",
            "ACC_PROBLEMA",
        ]
        + [f"DEV_{m}_AÑO_VIG" for m in
           ["ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SET", "OCT", "NOV", "DIC"]]
        + [f"MONTO_PROGRAMADO_{i}" for i in range(1, 13)]
        + [f"MONTO_ACTUALIZADO_{i}" for i in range(1, 13)],
    },
    "estado_situacional": {
        "nombre": "Estado situacional de inversiones (MEF)",
        "url": f"{MEF_FILES}/ESTADO_SITUACIONAL.csv",
        "pagina": f"{MEF_PORTAL}/estado-situacional-de-inversiones",
        "columnas": ["CODIGO_UNICO", "DESCRIPCION", "TIP_REGISTRO", "PERIODO", "FECHA_REGISTRO"],
    },
    "expedientes": {
        "nombre": "Expedientes técnicos de las inversiones (MEF)",
        "url": f"{MEF_FILES}/INVERSIONES_ET.csv",
        "pagina": f"{MEF_PORTAL}/expedientes-tcnicos-de-las-inversiones",
        "columnas": [
            "CODIGO_UNICO", "DES_EXP_TECNICO", "NUM_DOC_APROBACION", "FEC_APROBACION",
            "PRIM_MTO_ET", "ULT_MTO_ET",
        ],
    },
}

# Enlaces a las fichas oficiales de cada inversión (para que el ciudadano verifique).
FICHA_EJECUCION = "https://ofi5.mef.gob.pe/invierte/ejecucion/verFichaEjecucion/{cui}"  # Formato 8-A
FICHA_SSI = "https://ofi5.mef.gob.pe/ssi/Ssi/Index?codigo={cui}&tipo=2"  # Seguimiento de inversiones
