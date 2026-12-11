import {
  ambitosSuperiores, crudo, decodificarJSON, fecha, h, html, nombreMes, normalizar, numero,
  parsearRuta, pct, periodo, porcentaje, soles, solesCorto, vacio,
} from "./lib.js";

const DATOS = "datos";
const POR_PAGINA = 25;
const app = document.getElementById("app");
const cache = new Map();

// ---------------------------------------------------------------- datos

async function cargar(ruta, opcional = false) {
  if (cache.has(ruta)) return cache.get(ruta);
  const promesa = (async () => {
    const r = await fetch(`${DATOS}/${ruta}`, { cache: "no-cache" });
    if (!r.ok) {
      if (opcional && r.status === 404) return null;
      throw new Error(`No se pudo cargar ${ruta} (HTTP ${r.status})`);
    }
    return decodificarJSON(await r.arrayBuffer());
  })();
  cache.set(ruta, promesa);
  promesa.catch(() => cache.delete(ruta));
  return promesa;
}

const catalogo = () => cargar("ubigeos.json");
const fuentes = () => cargar("fuentes.json");
const ambito = (codigo) => cargar(`ambitos/${codigo}.json.gz`, true);
const detalle = (codigo) => cargar(`detalle/${codigo}.json.gz`, true);

// ---------------------------------------------------------------- utilidades de vista

function pintar(fragmento) {
  app.innerHTML = crudo(fragmento);
  app.focus({ preventScroll: true });
}

function titulo(texto) {
  document.title = texto ? `${texto} · Visor ciudadano de inversiones` : "Visor ciudadano de inversiones públicas";
}

const dato = (etiqueta, valor, nota) => h`
  <div class="dato"><dt>${etiqueta}</dt><dd>${valor}${nota ? h`<small>${nota}</small>` : ""}</dd></div>`;

const calculado = (formula) => h`<span class="calc" title="${formula}">calculado ⓘ</span>`;

function barra(valor, max, clase = "") {
  if (vacio(valor) || !max) return h`<progress class="barra ${clase} sin-dato" max="100" aria-label="Sin dato"></progress>`;
  const ancho = Math.max(0, Math.min(100, (valor / max) * 100));
  return h`<progress class="barra ${clase}" max="100" value="${ancho.toFixed(1)}">${ancho.toFixed(1)} %</progress>`;
}

function estadoInfobras(obras) {
  if (!obras || !obras.length) return "";
  return obras.map((o) => {
    const clase = o.estado_ejecucion === "Paralizada" ? "alerta" : o.estado_ejecucion === "Finalizado" ? "ok" : "";
    return h`<span class="etiqueta ${clase}">INFOBRAS: ${o.estado_ejecucion || "sin estado"}</span>`;
  });
}

/** Gráfico de barras mensual en SVG (sin librerías). series: [{nombre, valores[12], clase}] */
function graficoMensual(series, etiqueta) {
  const max = Math.max(1, ...series.flatMap((s) => s.valores.map((v) => v || 0)));
  const ancho = 640, alto = 180, margen = 24, grupo = (ancho - margen) / 12;
  const barraAncho = (grupo - 6) / series.length;
  const barras = [];
  series.forEach((s, si) => s.valores.forEach((v, i) => {
    if (vacio(v) || v <= 0) return;
    const hgt = (v / max) * (alto - margen);
    const x = margen + i * grupo + 3 + si * barraAncho;
    barras.push(`<rect class="${s.clase}" x="${x.toFixed(1)}" y="${(alto - margen - hgt).toFixed(1)}"
      width="${barraAncho.toFixed(1)}" height="${hgt.toFixed(1)}"><title>${nombreMes(i)}: ${soles(v)}</title></rect>`);
  }));
  const meses = Array.from({ length: 12 }, (_, i) =>
    `<text x="${(margen + i * grupo + grupo / 2).toFixed(1)}" y="${alto - 6}">${nombreMes(i)}</text>`).join("");
  return h`
    <figure class="grafico">
      <svg viewBox="0 0 ${ancho} ${alto}" role="img" aria-label="${etiqueta}">${html(barras.join(""))}${html(meses)}</svg>
      <figcaption>${series.map((s) => h`<span class="leyenda ${s.clase}">${s.nombre}</span>`)}
        <span class="nota">Máximo mensual: ${soles(max)}</span></figcaption>
    </figure>`;
}

function fuenteYCorte(f) {
  if (!f) return "";
  return h`<p class="fuente">Fuente: <a href="${f.pagina}" target="_blank" rel="noopener">${f.nombre}</a>
    · datos al ${fecha(f.corte)}</p>`;
}

// ---------------------------------------------------------------- inicio: selector

async function vistaInicio() {
  titulo("");
  const cat = await catalogo();
  const deps = [...new Set(cat.distritos.map((d) => d[1]))].sort();
  pintar(h`
    <section class="portada">
      <h1>¿En qué se gasta el dinero público de tu distrito?</h1>
      <p>Elige tu distrito para ver el presupuesto de tu municipalidad y todas las obras públicas que se
         ejecutan ahí — sean de la municipalidad, del gobierno regional o de un ministerio — con datos
         oficiales del MEF y la Contraloría, actualizados a diario.</p>
      <form id="selector" class="selector">
        <label>Departamento <select id="dep" required><option value="">Elige…</option>
          ${deps.map((d) => h`<option>${d}</option>`)}</select></label>
        <label>Provincia <select id="prov" required disabled><option value="">Elige…</option></select></label>
        <label>Distrito <select id="dist" required disabled><option value="">Elige…</option></select></label>
        <button type="submit" disabled id="ir">Ver mi distrito</button>
      </form>
      <p class="nota">Datos al ${fecha(cat.generado)} · ${numero(cat.distritos.length)} distritos.
        <a href="#/fuentes">¿De dónde salen los datos?</a></p>
    </section>`);

  const $ = (id) => document.getElementById(id);
  const opciones = (sel, valores, texto = (v) => v) => {
    sel.innerHTML = crudo(h`<option value="">Elige…</option>${valores.map((v) =>
      h`<option value="${v[0] ?? v}">${texto(v)}</option>`)}`);
    sel.disabled = !valores.length;
  };
  $("dep").addEventListener("change", () => {
    const provs = [...new Set(cat.distritos.filter((d) => d[1] === $("dep").value).map((d) => d[2]))].sort();
    opciones($("prov"), provs.map((p) => [p]), (p) => p[0]);
    opciones($("dist"), []);
    $("ir").disabled = true;
  });
  $("prov").addEventListener("change", () => {
    const dists = cat.distritos.filter((d) => d[1] === $("dep").value && d[2] === $("prov").value)
      .sort((a, b) => a[3].localeCompare(b[3]));
    opciones($("dist"), dists, (d) => d[3]);
    $("ir").disabled = true;
  });
  $("dist").addEventListener("change", () => { $("ir").disabled = !$("dist").value; });
  $("selector").addEventListener("submit", (e) => {
    e.preventDefault();
    if ($("dist").value) location.hash = `#/d/${$("dist").value}`;
  });
}

// ---------------------------------------------------------------- distrito

function tarjetaObra(o, codigo) {
  const c = o.calculado || {};
  const pagado = c.pct_pagado;
  return h`
    <li class="obra">
      <a href="#/d/${codigo}/o/${o.cui}">
        <span class="obra-nombre">${o.nombre}</span>
        <span class="obra-entidad">${o.entidad} · CUI ${o.cui}</span>
      </a>
      <dl class="obra-cifras">
        ${dato("Costo actualizado", solesCorto(o.costo_actualizado))}
        ${o.cerrada ? dato("Devengado total", solesCorto(o.devengado_total))
                    : dato("Pagado", pct(pagado), vacio(pagado) ? "" : "del costo")}
        ${o.cerrada ? dato("Cierre", fecha(o.fecha_cierre)) : dato("Avance físico", pct(o.avance_fisico),
          vacio(o.fecha_ultimo_avance) ? "" : `al ${fecha(o.fecha_ultimo_avance)}`)}
      </dl>
      ${o.cerrada ? "" : h`<div class="avances">
        <span>Pagado</span>${barra(pagado, 100, "pagado")}
        <span>Avance físico</span>${barra(o.avance_fisico, 100, "fisico")}</div>`}
      <div class="etiquetas">
        ${(o.monto_controversias || 0) > 0 ? h`<span class="etiqueta">Con controversias: ${solesCorto(o.monto_controversias)}</span>` : ""}
        ${(c.variacion_costo_pct || 0) >= 50 ? h`<span class="etiqueta">Costo +${pct(c.variacion_costo_pct)} vs. viable</span>` : ""}
        ${estadoInfobras(o.infobras)}
      </div>
      ${o.ultimo_problema && o.ultimo_problema.texto ? h`<p class="problema"><strong>Último problema reportado
        (${fecha(o.ultimo_problema.fecha)}):</strong> ${o.ultimo_problema.texto}</p>` : ""}
    </li>`;
}

function listaObras(id, obras, codigo, vacioTexto) {
  if (!obras.length) return h`<p class="nota">${vacioTexto}</p>`;
  return h`
    <div class="lista-controles">
      <label>Buscar <input type="search" data-lista="${id}" placeholder="Nombre, entidad o CUI"></label>
      <label>Ordenar <select data-orden="${id}">
        <option value="costo">Mayor costo</option>
        <option value="variacion">Mayor aumento de costo</option>
        <option value="brecha">Más pagado que avanzado</option>
        <option value="nombre">Nombre</option>
      </select></label>
    </div>
    <ul class="obras" id="${id}" data-codigo="${codigo}"></ul>
    <button class="mas" data-mas="${id}" hidden>Ver más</button>`;
}

const ORDEN = {
  costo: (a, b) => (b.costo_actualizado || 0) - (a.costo_actualizado || 0),
  variacion: (a, b) => (b.calculado?.variacion_costo_pct ?? -Infinity) - (a.calculado?.variacion_costo_pct ?? -Infinity),
  // Solo obras con ambos datos; las demás al final. Es una comparación, no una acusación.
  brecha: (a, b) => brecha(b) - brecha(a),
  nombre: (a, b) => (a.nombre || "").localeCompare(b.nombre || ""),
};
function brecha(o) {
  const p = o.calculado?.pct_pagado, f = o.avance_fisico;
  return vacio(p) || vacio(f) ? -Infinity : p - f;
}

function activarLista(id, obras, codigo) {
  const ul = document.getElementById(id);
  if (!ul) return;
  const buscar = document.querySelector(`[data-lista="${id}"]`);
  const orden = document.querySelector(`[data-orden="${id}"]`);
  const mas = document.querySelector(`[data-mas="${id}"]`);
  let visibles = POR_PAGINA;
  const render = () => {
    const q = normalizar(buscar.value);
    const filtradas = obras.filter((o) => !q || normalizar(`${o.nombre} ${o.entidad} ${o.cui}`).includes(q))
      .sort(ORDEN[orden.value]);
    ul.innerHTML = filtradas.slice(0, visibles).map((o) => crudo(tarjetaObra(o, codigo))).join("");
    mas.hidden = filtradas.length <= visibles;
    mas.textContent = `Ver más (${filtradas.length - visibles} restantes)`;
  };
  buscar.addEventListener("input", () => { visibles = POR_PAGINA; render(); });
  orden.addEventListener("change", render);
  mas.addEventListener("click", () => { visibles += POR_PAGINA; render(); });
  render();
}

function seccionPresupuesto(p, f) {
  if (!p) return "";
  if (!p.ejecutoras.length) {
    return h`<section><h2>Presupuesto municipal ${p.anio}</h2>
      <p class="nota">No hay una municipalidad con sede registrada en este distrito en el archivo de gasto del MEF.</p></section>`;
  }
  return h`<section><h2>Presupuesto municipal ${p.anio}</h2>
    ${p.ejecutoras.map((e) => {
      const avance = porcentaje(e.devengado, e.pim);
      const maxGen = Math.max(...e.por_generica.map((g) => g.pim), 1);
      return h`<article class="tarjeta">
        <h3>${e.ejecutora}</h3>
        <dl class="cifras">
          ${dato("Presupuesto inicial (PIA)", solesCorto(e.pia))}
          ${dato("Presupuesto actual (PIM)", solesCorto(e.pim))}
          ${dato("Gastado (devengado)", solesCorto(e.devengado))}
          ${dato("Avance del gasto", pct(avance), "devengado ÷ PIM")}
        </dl>
        ${barra(avance, 100, "pagado")}
        ${e.inversiones ? h`<p>De ese presupuesto, <strong>${solesCorto(e.inversiones.pim)}</strong> es para
          inversiones (obras y proyectos); se ha gastado <strong>${pct(porcentaje(e.inversiones.devengado, e.inversiones.pim))}</strong>.</p>` : ""}
        <h4>¿En qué se gasta?</h4>
        <table class="tabla"><thead><tr><th>Tipo de gasto</th><th>PIM</th><th>Devengado</th><th>Avance</th></tr></thead>
          <tbody>${e.por_generica.filter((g) => g.pim || g.devengado).map((g) => h`<tr>
            <td>${g.nombre}${barra(g.pim, maxGen)}</td><td>${soles(g.pim)}</td><td>${soles(g.devengado)}</td>
            <td>${pct(porcentaje(g.devengado, g.pim))}</td></tr>`)}</tbody></table>
        <details><summary>Por función (salud, transporte, saneamiento…)</summary>
          <table class="tabla"><thead><tr><th>Función</th><th>PIM</th><th>Devengado</th><th>Avance</th></tr></thead>
          <tbody>${e.por_funcion.filter((g) => g.pim || g.devengado).map((g) => h`<tr>
            <td>${g.nombre}</td><td>${soles(g.pim)}</td><td>${soles(g.devengado)}</td>
            <td>${pct(porcentaje(g.devengado, g.pim))}</td></tr>`)}</tbody></table></details>
        <h4>Gasto mes a mes</h4>
        ${graficoMensual([{ nombre: "Devengado", valores: e.devengado_mensual, clase: "s1" }], `Devengado mensual ${e.ejecutora}`)}
      </article>`;
    })}
    ${fuenteYCorte(f)}</section>`;
}

async function vistaDistrito(codigo) {
  const [d, fts, cat] = await Promise.all([ambito(codigo), fuentes(), catalogo()]);
  if (!d) return vistaNoEncontrado();
  const lugar = [d.distrito, d.provincia, d.departamento].filter(Boolean).join(", ");
  titulo(d.distrito || d.provincia || d.departamento);
  const superiores = (await Promise.all(ambitosSuperiores(codigo).map(ambito))).filter(Boolean);
  const r = d.resumen;
  const cerradas = d.cerradas.map((c) => ({ ...c, cerrada: true }));
  const fMef = fts.fuentes.detalle;

  pintar(h`
    <nav class="migas"><a href="#/">Inicio</a> › ${lugar}</nav>
    <header class="cabecera"><h1>${d.distrito || d.provincia || d.departamento}</h1>
      <p>${d.nivel === "distrito" ? `Distrito de la provincia de ${d.provincia}, ${d.departamento}` : `Ámbito: ${d.nivel}`}</p></header>

    ${seccionPresupuesto(d.presupuesto_municipal, fts.fuentes.presupuesto)}

    <section><h2>Obras e inversiones públicas</h2>
      <p>Todas las inversiones ubicadas en ${d.distrito || d.provincia}, sin importar qué entidad las ejecute.</p>
      <dl class="cifras">
        ${dato("En ejecución o por ejecutar", numero(r.activas))}
        ${dato("Cerradas", numero(r.cerradas))}
        ${dato("Costo de las activas", solesCorto(r.costo_actualizado_activas))}
        ${dato("Pagado en las activas", solesCorto(r.devengado_total_activas))}
        ${dato("Con avance físico reportado", `${numero(r.activas_con_avance_fisico)} de ${numero(r.activas)}`)}
        ${dato("Paralizadas según INFOBRAS", numero(r.obras_infobras_paralizadas))}
      </dl>
      ${fuenteYCorte(fMef)}
      <h3>Activas (${numero(r.activas)})</h3>
      ${listaObras("l-activas", d.activas, codigo, "No hay inversiones activas registradas en este distrito.")}
      <details><summary><h3>Cerradas (${numero(r.cerradas)})</h3></summary>
        ${listaObras("l-cerradas", cerradas, codigo, "No hay inversiones cerradas registradas.")}</details>
    </section>

    ${d.infobras_sin_inversion.length ? h`<section><h2>Otras obras registradas en INFOBRAS (${numero(d.infobras_sin_inversion.length)})</h2>
      <p class="nota">Obras que la Contraloría ubica en este distrito pero cuyo código de inversión no figura en los
        archivos actuales del MEF (por ejemplo, inversiones desactivadas o muy antiguas).</p>
      <ul class="obras">${d.infobras_sin_inversion.slice(0, 50).map((o) => h`<li class="obra">
        <a href="#/d/${codigo}/o/IB-${o.codigo_infobras}"><span class="obra-nombre">${o.nombre_obra}</span>
        <span class="obra-entidad">${o.entidad} · INFOBRAS ${o.codigo_infobras}</span></a>
        <dl class="obra-cifras">${dato("Contrato", solesCorto(o.monto_contrato))}
          ${dato("Avance físico real", pct(o.avance_fisico_real))}${dato("Estado", o.estado_ejecucion || "Sin dato")}</dl>
        </li>`)}</ul>${fuenteYCorte(fts.fuentes.infobras)}</section>` : ""}

    ${superiores.map((s) => h`<section><h2>Obras registradas solo a nivel de ${s.nivel}: ${s.provincia || s.departamento}
      (${numero(s.resumen.activas)} activas)</h2>
      <p class="nota">El MEF registra estas inversiones sin un distrito específico; pueden incluir a ${d.distrito}.</p>
      ${listaObras(`l-sup-${s.codigo}`, s.activas, s.codigo, "Ninguna.")}</section>`)}
  `);
  activarLista("l-activas", d.activas, codigo);
  activarLista("l-cerradas", cerradas, codigo);
  superiores.forEach((s) => activarLista(`l-sup-${s.codigo}`, s.activas, s.codigo));
  void cat;
}

// ---------------------------------------------------------------- obra

function seccionInfobras(obras, fuente) {
  if (!obras || !obras.length) {
    return h`<section><h2>Contraloría (INFOBRAS)</h2>
      <p class="nota">Esta inversión no tiene obras registradas en INFOBRAS con su código. Toda entidad que ejecuta
        una obra debe registrarla allí (Directiva de la Contraloría sobre INFOBRAS).</p></section>`;
  }
  return h`<section><h2>Contraloría (INFOBRAS)</h2>
    ${obras.map((o) => h`<article class="tarjeta ${o.estado_ejecucion === "Paralizada" ? "tarjeta-alerta" : ""}">
      <h3>${o.nombre_obra} <small>· INFOBRAS ${o.codigo_infobras}</small></h3>
      <dl class="cifras">
        ${dato("Estado", o.estado_ejecucion || "Sin dato")}
        ${dato("Avance físico real", pct(o.avance_fisico_real), o.avance_anio ? `reporte ${o.avance_mes}/${o.avance_anio}` : "")}
        ${dato("Avance físico programado", pct(o.avance_fisico_programado))}
        ${dato("Monto del contrato", soles(o.monto_contrato))}
        ${dato("Inicio de obra", fecha(o.fecha_inicio_obra))}
        ${dato("Fin programado", fecha(o.fecha_fin_programada))}
        ${dato("Fin reprogramado", fecha(o.fecha_fin_reprogramada))}
        ${dato("Fin real", fecha(o.fecha_fin_real))}
        ${dato("Adicionales de obra", `${numero(o.adicionales_obra)} · ${soles(o.monto_adicionales_obra)}`)}
        ${dato("Deductivos de obra", `${numero(o.deductivos_obra)} · ${soles(o.monto_deductivos_obra)}`)}
        ${dato("Controversias", numero(o.controversias))}
        ${dato("Informes de control", numero(o.informes_control))}
      </dl>
      ${o.existe_paralizacion === "Si" ? h`<p class="problema"><strong>Paralizada</strong> desde ${fecha(o.fecha_paralizacion)}
        (${numero(o.dias_paralizado)} días). Causa registrada: ${o.causal_paralizacion || "Sin dato"}.</p>` : ""}
      <dl class="cifras">
        ${dato("Contratista", o.contratista || "Sin dato", o.contratista_ruc ? `RUC ${o.contratista_ruc}` : "")}
        ${dato("Empresa supervisora", o.supervisora || "Sin dato", o.supervisora_ruc ? `RUC ${o.supervisora_ruc}` : "")}
        ${dato("Residente de obra", o.residente || "Sin dato")}
        ${dato("Supervisor / inspector", o.supervisor || "Sin dato")}
      </dl>
      ${o.comentarios ? h`<p><strong>Comentario registrado:</strong> ${o.comentarios}</p>` : ""}
      ${o.motivo_no_100 ? h`<p><strong>Motivo por el que no llegó al 100 %:</strong> ${o.motivo_no_100}</p>` : ""}
    </article>`)}
    ${fuenteYCorte(fuente)}
    ${fuente?.nota ? h`<p class="nota">${fuente.nota}</p>` : ""}</section>`;
}

async function vistaObra(codigo, cui) {
  const [d, det, fts] = await Promise.all([ambito(codigo), detalle(codigo), fuentes()]);
  if (!d) return vistaNoEncontrado();
  const extra = (det && det[cui]) || {};

  if (cui.startsWith("IB-")) {
    const ib = (extra.infobras || [])[0];
    if (!ib) return vistaNoEncontrado();
    titulo(ib.nombre_obra);
    return pintar(h`<nav class="migas"><a href="#/">Inicio</a> › <a href="#/d/${codigo}">${d.distrito}</a> › Obra</nav>
      <header class="cabecera"><h1>${ib.nombre_obra}</h1><p>${ib.entidad}</p></header>
      ${seccionInfobras([ib], fts.fuentes.infobras)}`);
  }

  const o = d.activas.find((x) => x.cui === cui) || d.cerradas.find((x) => x.cui === cui);
  if (!o) return vistaNoEncontrado();
  const cerrada = !d.activas.includes(o);
  const c = o.calculado || {};
  const F = fts.formulas;
  titulo(o.nombre);
  const f12 = extra.formato_12b;

  pintar(h`
    <nav class="migas"><a href="#/">Inicio</a> › <a href="#/d/${codigo}">${d.distrito || d.provincia || d.departamento}</a> › CUI ${o.cui}</nav>
    <header class="cabecera"><h1>${o.nombre}</h1>
      <p>CUI ${o.cui} · ${o.entidad}${o.ejecutora && o.ejecutora !== o.entidad ? ` · Ejecuta: ${o.ejecutora}` : ""}</p>
      <p class="enlaces-oficiales">Verifica en la fuente oficial:
        <a href="${fts.fichas.ejecucion.replace("{cui}", o.cui)}" target="_blank" rel="noopener">Ficha de ejecución (MEF)</a> ·
        <a href="${fts.fichas.seguimiento.replace("{cui}", o.cui)}" target="_blank" rel="noopener">Seguimiento de la inversión (MEF)</a></p>
    </header>

    <section><h2>Costo</h2><dl class="cifras">
      ${dato("Monto viable (aprobado)", soles(o.monto_viable, true), o.fecha_viabilidad ? `el ${fecha(o.fecha_viabilidad)}` : "")}
      ${dato("Costo actualizado", soles(o.costo_actualizado, true))}
      ${cerrada ? "" : dato("Costo total actualizado", soles(c.costo_total_actualizado, true), "calculado (ver nota)")}
      ${cerrada ? "" : dato("Variación frente al monto viable", pct(c.variacion_costo_pct), "calculado (ver nota)")}
      ${dato("Control concurrente (Contraloría)", soles(o.monto_control_concurrente, true))}
      ${dato("Controversias (arbitrajes, etc.)", soles(o.monto_controversias, true))}
      ${cerrada ? dato("Monto de liquidación", soles(o.monto_liquidacion, true), o.fecha_liquidacion ? `el ${fecha(o.fecha_liquidacion)}` : "") : ""}
    </dl>
    ${cerrada ? "" : h`<p class="nota">${calculado(F.costo_total_actualizado)} Costo total = ${F.costo_total_actualizado}
      ${calculado(F.variacion_costo_pct)} Variación = ${F.variacion_costo_pct}</p>`}</section>

    <section><h2>Pagos y avance</h2><dl class="cifras">
      ${cerrada ? dato("Devengado total", soles(o.devengado_total, true)) : h`
        ${dato("Pagado en total (devengado)", soles(c.devengado_total, true))}
        ${dato("Pagado respecto del costo", pct(c.pct_pagado))}
        ${dato("Presupuesto de este año (PIM)", soles(o.pim_anio_actual))}
        ${dato("Pagado este año", soles(o.devengado_anio_actual))}
        ${dato("Avance físico (declarado al MEF)", pct(o.avance_fisico), o.fecha_ultimo_avance ? `al ${fecha(o.fecha_ultimo_avance)}` : "")}
        ${dato("Avance de ejecución (indicador del MEF)", pct(o.avance_ejecucion_mef))}
        ${dato("Primer y último pago", `${periodo(o.primer_devengado)} – ${periodo(o.ultimo_devengado)}`)}
        ${dato("Etapa", o.etapa || "Sin dato")}`}
    </dl>
    ${cerrada ? "" : h`<div class="avances grande"><span>Pagado</span>${barra(c.pct_pagado, 100, "pagado")}
      <span>Avance físico</span>${barra(o.avance_fisico, 100, "fisico")}</div>
      <p class="nota">${calculado(F.pct_pagado)} ${F.pct_pagado}
        Un pago mayor que el avance físico puede deberse a adelantos al contratista u otras causas; sirve para hacer
        preguntas, no prueba por sí solo una irregularidad.</p>`}
    ${f12 && f12.devengado_mes ? h`<h3>Pagos de este año: programado vs. pagado</h3>${graficoMensual([
      { nombre: "Programado (actualizado)", valores: f12.programado_actualizado_mes, clase: "s2" },
      { nombre: "Pagado (devengado)", valores: f12.devengado_mes, clase: "s1" },
    ], "Programado y pagado por mes")}` : ""}
    </section>

    ${o.ultimo_problema || (extra.historial || []).length ? h`<section><h2>Situación reportada por la entidad</h2>
      ${o.ultimo_problema ? h`<p class="problema"><strong>Último problema (${fecha(o.ultimo_problema.fecha)}):</strong>
        ${o.ultimo_problema.texto}</p>` : ""}
      ${f12 && f12.acciones ? h`<p><strong>Próximos pasos registrados:</strong> ${f12.acciones}</p>` : ""}
      ${(extra.historial || []).length ? h`<details><summary>Historial (${extra.historial.length} registros más recientes)</summary>
        <ol class="historial">${extra.historial.map((x) => h`<li><time>${fecha(x.fecha)}</time> ${x.texto}</li>`)}</ol></details>` : ""}
      ${fuenteYCorte(fts.fuentes.estado_situacional)}</section>` : ""}

    ${(extra.expedientes || []).length ? h`<section><h2>Expedientes técnicos</h2>
      <table class="tabla"><thead><tr><th>Documento</th><th>Aprobado</th><th>Monto del primer expediente</th><th>Monto del último</th></tr></thead>
      <tbody>${extra.expedientes.map((e) => h`<tr><td>${e.expediente} ${e.documento_aprobacion ? h`<small>${e.documento_aprobacion}</small>` : ""}</td>
        <td>${fecha(e.fecha_aprobacion)}</td><td>${soles(e.monto_primer_expediente)}</td><td>${soles(e.monto_ultimo_expediente)}</td></tr>`)}</tbody></table>
      ${fuenteYCorte(fts.fuentes.expedientes)}</section>` : ""}

    ${seccionInfobras(extra.infobras, fts.fuentes.infobras)}

    <section><h2>Datos generales</h2><dl class="cifras">
      ${dato("Función", o.funcion || "Sin dato")}${dato("Programa", o.programa || "Sin dato")}
      ${dato("Tipo", o.tipo || "Sin dato")}${dato("Modalidad", o.modalidad || "Sin dato")}
      ${dato("Situación", o.situacion || "Sin dato")}${dato("Beneficiarios", numero(o.beneficiarios))}
      ${dato("Inicio de ejecución (F8)", fecha(o.inicio_ejecucion_f8))}${dato("Fin de ejecución (F8)", fecha(o.fin_ejecucion_f8))}
      ${dato("Inicio de obra (F12B)", fecha(o.inicio_obra_f12b))}${dato("Fin de obra (F12B)", fecha(o.fin_obra_f12b))}
      ${!vacio(o.lat) && !vacio(o.lon) ? dato("Ubicación", html(`<a href="https://www.openstreetmap.org/?mlat=${o.lat}&mlon=${o.lon}#map=15/${o.lat}/${o.lon}" target="_blank" rel="noopener">Ver en el mapa</a>`)) : ""}
    </dl>${fuenteYCorte(cerrada ? fts.fuentes.cierre : fts.fuentes.detalle)}</section>
  `);
}

// ---------------------------------------------------------------- fuentes

async function vistaFuentes() {
  titulo("Fuentes y metodología");
  const f = await fuentes();
  pintar(h`<nav class="migas"><a href="#/">Inicio</a> › Fuentes</nav>
    <header class="cabecera"><h1>Fuentes y metodología</h1></header>
    <section><h2>De dónde salen los datos</h2><ul class="fuentes">
      ${Object.values(f.fuentes).map((x) => h`<li><a href="${x.pagina}" target="_blank" rel="noopener">${x.nombre}</a>
        — datos al ${fecha(x.corte)}${x.nota ? h`<br><small>${x.nota}</small>` : ""}</li>`)}</ul>
      <p>Todos son datos abiertos publicados por el Estado peruano (Ley N.° 27806, de Transparencia y Acceso a la
        Información Pública). Se descargan automáticamente cada día y se publican sin modificar su contenido.</p></section>
    <section><h2>Qué calculamos nosotros</h2><p>Solo estas cifras son cálculos propios; todas las demás se muestran tal como
      las publica la fuente:</p><dl class="cifras">${Object.entries(f.formulas).map(([k, v]) =>
      dato(k.replaceAll("_", " "), v))}</dl></section>
    <section><h2>Reglas</h2><ul>
      <li>Si una fuente no tiene un dato, mostramos <strong>"Sin dato"</strong>; nunca lo reemplazamos por cero ni lo estimamos.</li>
      <li>Cada obra enlaza a su ficha oficial en el MEF para que puedas verificar las cifras.</li>
      <li>Las obras que el MEF no ubica en un distrito se muestran en su provincia o departamento, sin asignarles uno.</li>
      <li>La relación entre obras de INFOBRAS e inversiones del MEF se hace por el Código Único de Inversión (CUI).</li>
      <li>Las diferencias entre lo pagado y lo construido son una señal para preguntar, no una prueba de irregularidad.</li>
    </ul></section>
    <p class="nota">Página generada el ${fecha(f.generado)}.</p>`);
}

function vistaNoEncontrado() {
  titulo("No encontrado");
  pintar(h`<section><h1>No encontramos esa página</h1><p><a href="#/">Volver al inicio</a></p></section>`);
}

// ---------------------------------------------------------------- enrutador

async function enrutar() {
  const ruta = parsearRuta(location.hash);
  app.setAttribute("aria-busy", "true");
  try {
    if (ruta.vista === "distrito") await vistaDistrito(ruta.ambito);
    else if (ruta.vista === "obra") await vistaObra(ruta.ambito, ruta.obra);
    else if (ruta.vista === "fuentes") await vistaFuentes();
    else await vistaInicio();
    window.scrollTo(0, 0);
  } catch (e) {
    console.error(e);
    pintar(h`<section class="error"><h1>No se pudieron cargar los datos</h1><p>${e.message}</p>
      <p>Revisa tu conexión e inténtalo de nuevo.</p><p><a href="#/">Volver al inicio</a></p></section>`);
  } finally {
    app.removeAttribute("aria-busy");
  }
}

window.addEventListener("hashchange", enrutar);
enrutar();
