import { test } from "node:test";
import assert from "node:assert/strict";
import { gzipSync } from "node:zlib";
import {
  ambitosSuperiores, crudo, decodificarJSON, esc, esGzip, fecha, h, html, parsearRuta, pct,
  periodo, porcentaje, soles, solesCorto,
} from "./lib.js";

test("los datos ausentes se muestran como 'Sin dato', nunca como cero", () => {
  for (const f of [soles, solesCorto, pct, fecha, periodo]) {
    assert.equal(f(null), "Sin dato");
    assert.equal(f(undefined), "Sin dato");
  }
  assert.equal(porcentaje(10, 0), null);
  assert.equal(porcentaje(null, 10), null);
});

test("cero sí es un dato y se muestra", () => {
  assert.match(soles(0), /0/);
  assert.equal(pct(0), "0.0 %");
});

test("formatos en español de Perú", () => {
  assert.equal(fecha("2026-12-07"), "07/12/2026");
  assert.equal(fecha("2026-12-07T10:00:00"), "07/12/2026");
  assert.equal(periodo("2026-11"), "nov. 2026");
  assert.equal(solesCorto(4482800581.8), "S/ 4.5 mil millones");
  assert.equal(solesCorto(85942675.9), "S/ 85.9 millones");
  assert.equal(pct(38.46), "38.5 %");
});

test("escapa HTML de los datos de las fuentes", () => {
  assert.equal(esc(`<img src=x onerror="alert(1)">`), "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;");
  const nombre = "<script>robar()</script>";
  assert.equal(crudo(h`<p>${nombre}</p>`), "<p>&lt;script&gt;robar()&lt;/script&gt;</p>");
  assert.equal(crudo(h`<p>${html("<b>ok</b>")}</p>`), "<p><b>ok</b></p>");
  assert.equal(crudo(h`<ul>${["<a>", h`<li>${"&"}</li>`]}</ul>`), "<ul>&lt;a&gt;<li>&amp;</li></ul>");
});

test("lee JSON comprimido y sin comprimir", async () => {
  const obj = { distrito: "CHINCHERO", activas: [1, 2] };
  const gz = gzipSync(Buffer.from(JSON.stringify(obj)));
  assert.ok(esGzip(new Uint8Array(gz)));
  assert.deepEqual(await decodificarJSON(gz.buffer.slice(gz.byteOffset, gz.byteOffset + gz.length)), obj);
  const plano = Buffer.from(JSON.stringify(obj));
  assert.deepEqual(await decodificarJSON(plano.buffer.slice(plano.byteOffset, plano.byteOffset + plano.length)), obj);
});

test("rutas compartibles", () => {
  assert.deepEqual(parsearRuta("#/d/081302"), { vista: "distrito", ambito: "081302" });
  assert.deepEqual(parsearRuta("#/d/081302/o/2292521"), { vista: "obra", ambito: "081302", obra: "2292521" });
  assert.deepEqual(parsearRuta("#/d/081302/o/IB-500126"), { vista: "obra", ambito: "081302", obra: "IB-500126" });
  assert.deepEqual(parsearRuta("#/fuentes"), { vista: "fuentes" });
  assert.deepEqual(parsearRuta(""), { vista: "inicio" });
  assert.deepEqual(parsearRuta("#/d/<script>"), { vista: "inicio" });
});

test("ámbitos superiores de un distrito", () => {
  assert.deepEqual(ambitosSuperiores("081302"), ["0813", "08"]);
  assert.deepEqual(ambitosSuperiores("0813"), []);
});
