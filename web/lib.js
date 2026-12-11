// Funciones puras (sin DOM), probadas con `node --test`.

const SIN_DATO = "Sin dato";

const fmtSoles = new Intl.NumberFormat("es-PE", {
  style: "currency", currency: "PEN", maximumFractionDigits: 0,
});
const fmtSolesExacto = new Intl.NumberFormat("es-PE", {
  style: "currency", currency: "PEN", minimumFractionDigits: 2, maximumFractionDigits: 2,
});
const fmtNumero = new Intl.NumberFormat("es-PE", { maximumFractionDigits: 0 });
const fmtPct = new Intl.NumberFormat("es-PE", { maximumFractionDigits: 1, minimumFractionDigits: 1 });

export const vacio = (v) => v === null || v === undefined || (typeof v === "number" && Number.isNaN(v));

export function soles(v, exacto = false) {
  if (vacio(v)) return SIN_DATO;
  return (exacto ? fmtSolesExacto : fmtSoles).format(v);
}

/** S/ 4,482.8 millones — para cifras grandes en tarjetas. */
export function solesCorto(v) {
  if (vacio(v)) return SIN_DATO;
  const abs = Math.abs(v);
  if (abs >= 1e9) return `S/ ${fmtPct.format(v / 1e9)} mil millones`;
  if (abs >= 1e6) return `S/ ${fmtPct.format(v / 1e6)} millones`;
  return fmtSoles.format(v);
}

export function numero(v) {
  return vacio(v) ? SIN_DATO : fmtNumero.format(v);
}

export function pct(v) {
  return vacio(v) ? SIN_DATO : `${fmtPct.format(v)} %`;
}

/** "2026-12-07" -> "07/12/2026" (sin pasar por Date para no correr el día por zona horaria). */
export function fecha(v) {
  if (vacio(v) || typeof v !== "string") return SIN_DATO;
  const m = v.match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : v;
}

/** "2026-11" -> "nov. 2026" */
const MESES = ["ene.", "feb.", "mar.", "abr.", "may.", "jun.", "jul.", "ago.", "set.", "oct.", "nov.", "dic."];
export function periodo(v) {
  if (vacio(v)) return SIN_DATO;
  const m = String(v).match(/^(\d{4})-(\d{2})$/);
  return m ? `${MESES[Number(m[2]) - 1]} ${m[1]}` : String(v);
}
export const nombreMes = (i) => MESES[i];

/** Escapa texto para insertarlo en HTML. Todo dato de las fuentes pasa por aquí. */
export function esc(v) {
  if (vacio(v)) return "";
  return String(v)
    .replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;").replaceAll("'", "&#39;");
}

/** Plantilla etiquetada: interpola escapando, salvo valores marcados con html(). */
const CRUDO = Symbol("html-crudo");
export const html = (cadena) => ({ [CRUDO]: String(cadena) });
export function h(partes, ...valores) {
  let out = partes[0];
  valores.forEach((v, i) => {
    if (Array.isArray(v)) out += v.map((x) => (x && x[CRUDO] !== undefined ? x[CRUDO] : esc(x))).join("");
    else if (v && v[CRUDO] !== undefined) out += v[CRUDO];
    else out += esc(v);
    out += partes[i + 1];
  });
  return html(out);
}
export const crudo = (fragmento) => fragmento[CRUDO];

/** Los archivos .json.gz llegan comprimidos (GitHub Pages no agrega Content-Encoding).
 *  Si un servidor ya los descomprimió, se usan tal cual. */
export function esGzip(bytes) {
  return bytes.length > 2 && bytes[0] === 0x1f && bytes[1] === 0x8b;
}

export async function decodificarJSON(buffer) {
  const bytes = new Uint8Array(buffer);
  if (!esGzip(bytes)) return JSON.parse(new TextDecoder().decode(bytes));
  const flujo = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  return JSON.parse(await new Response(flujo).text());
}

/** Rutas: #/d/081302 · #/d/081302/o/2292521 · #/fuentes */
export function parsearRuta(hash) {
  const partes = (hash || "").replace(/^#\/?/, "").split("/").filter(Boolean);
  if (partes[0] === "d" && /^\d{2,6}$/.test(partes[1] || "")) {
    if (partes[2] === "o" && partes[3]) return { vista: "obra", ambito: partes[1], obra: decodeURIComponent(partes[3]) };
    return { vista: "distrito", ambito: partes[1] };
  }
  if (partes[0] === "fuentes") return { vista: "fuentes" };
  return { vista: "inicio" };
}

/** Normaliza para buscar: minúsculas y sin tildes. */
export function normalizar(t) {
  return String(t ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
}

/** Ámbitos superiores (provincia "0813" y departamento "08") de un distrito "081302". */
export function ambitosSuperiores(codigo) {
  return codigo.length === 6 ? [codigo.slice(0, 4), codigo.slice(0, 2)] : [];
}

export function porcentaje(parte, total) {
  if (vacio(parte) || vacio(total) || total === 0) return null;
  return (parte / total) * 100;
}
