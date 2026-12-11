# Visor ciudadano de inversiones públicas

Página web para que cualquier ciudadano elija su **departamento, provincia y distrito** y vea:

- el **presupuesto de su municipalidad** en el año: cuánto tiene, cuánto gastó y en qué;
- **todas las obras e inversiones públicas** ubicadas en su distrito, sea cual sea la entidad que las ejecuta: costo viable frente a costo actual, cuánto se pagó, avance físico, problemas reportados, expedientes técnicos, y contratista, residente y supervisor según INFOBRAS;
- un enlace a la **ficha oficial** de cada obra para verificar las cifras.

Ningún dato se inventa. Todo sale de datos abiertos oficiales y se actualiza automáticamente cada día.
Cuando una fuente no tiene un dato, la página muestra **"Sin dato"**.

## Fuentes

| Fuente | Qué aporta | Actualización |
|---|---|---|
| MEF – Detalle de inversiones | Ficha de cada inversión activa: ubicación, costos, pagos, avance físico | Diaria |
| MEF – Cierre de inversiones | Inversiones cerradas y su liquidación | Diaria |
| MEF – Formato 12B | Último problema reportado y pagos programados frente a ejecutados del año | Diaria |
| MEF – Estado situacional | Historial de la situación de cada inversión | Diaria |
| MEF – Expedientes técnicos | Monto del primer y del último expediente | Diaria |
| MEF – Presupuesto y ejecución de gasto (año vigente) | Presupuesto de cada municipalidad | Diaria |
| Contraloría – INFOBRAS | Obras, contratistas, residentes, supervisores, paralizaciones | Diaria |

Las URLs y las columnas esperadas están en [etl/fuentes.py](etl/fuentes.py), [etl/presupuesto.py](etl/presupuesto.py) e [etl/infobras.py](etl/infobras.py).
Si una fuente cambia de formato, el proceso **se detiene** en lugar de publicar datos erróneos.

## Cómo funciona

```
GitHub Actions (todos los días, 17:00 hora de Lima)
  etl.descargar    → baja los CSV de inversiones del MEF (solo si cambiaron)
  etl.presupuesto  → procesa el gasto del año (~10 GB) en streaming, sin guardarlo
  etl.infobras     → baja el Excel diario de la Contraloría
  etl.construir    → genera un archivo comprimido por distrito (~90 MB en total)
  etl.validar      → compara una muestra con las fichas oficiales del MEF
  etl.sitio        → arma web + datos
        ↓
GitHub Pages → el ciudadano descarga solo los datos de su distrito (unos KB)
```

Si una fuente está caída, la página sigue mostrando los últimos datos válidos, con la fecha de corte de cada fuente.

## Publicar en GitHub (una sola vez)

1. Crea un repositorio en GitHub y sube esta carpeta (rama `main`).
2. En el repositorio, ve a **Settings → Pages → Build and deployment → Source** y elige **GitHub Actions**.
3. Ve a **Actions → "Actualizar datos y publicar" → Run workflow** para la primera publicación.
   Tarda entre 30 y 60 minutos, sobre todo por el archivo de gasto de 10 GB.
4. La dirección de la página aparece en **Settings → Pages**. Desde ahí se actualiza sola cada día.

## Trabajar en tu PC

Requisitos: Python 3.11 o superior y Node 20 o superior (solo para las pruebas de la web).

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (Linux/Mac: source .venv/bin/activate)
pip install -r requirements.txt

python -m etl.descargar           # ~900 MB de CSV del MEF
python -m etl.presupuesto         # lee ~10 GB por internet, guarda un resumen de pocos MB
python -m etl.infobras            # ~57 MB
python -m etl.construir
python -m etl.validar 081302 10   # compara 10 obras de Chinchero con su ficha oficial
python -m etl.sitio --servir      # abre http://localhost:8000
```

Pruebas:

```bash
python -m unittest discover -s tests -t . -v
node --test web/lib.test.mjs
```

## Reglas de los datos

- **Sin dato no es cero.** Un valor ausente se publica como `null` y se muestra como "Sin dato".
- **Cálculos propios, identificados.** Solo calculamos el costo total actualizado (la misma suma que hace la ficha oficial), el total devengado, la variación frente al monto viable y el porcentaje pagado. Cada fórmula se muestra en la página.
- **No se inventan ubicaciones.** Las inversiones que el MEF registra sin distrito se muestran en su provincia o departamento.
- **INFOBRAS se enlaza por CUI.** Las obras sin CUI se ubican por el nombre exacto del lugar; las que no coinciden no se muestran y se cuentan en el registro del proceso.
- **INFOBRAS sin puntuación.** La Contraloría publica su Excel sin puntos ni comas: "4346021 24" significa 4,346,021.24. Los números se restauran con un patrón inequívoco; los textos se muestran tal cual.
- **Presupuesto municipal.** Solo se incluyen las ejecutoras de gobierno local (municipalidades) con sede en el distrito. Los ministerios con sede en un distrito no se incluyen, porque su presupuesto es nacional.
- **Señales, no acusaciones.** Que lo pagado supere al avance físico puede tener explicaciones legítimas, como los adelantos. La página lo muestra como un dato para hacer preguntas.

## Estructura

```
etl/        procesamiento (Python + DuckDB)
web/        página estática (HTML + JS sin dependencias)
tests/      pruebas del procesamiento
.github/    actualización diaria y publicación
```
