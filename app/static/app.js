"use strict";

const API = "/api/v1";
const ZONA = "America/Santiago";
const MAX_ACTIVIDAD = 20;

const $ = (id) => document.getElementById(id);

const estado = {
  viajes: [],
  viaje: null,
  cantidad: 1,
  asientos: [],
  elegidos: new Map(), // id de asiento -> { nombre, documento }
  datosLibres: [], // datos de asientos soltados, para reutilizarlos en el siguiente
  reserva: null,
  pasajeConsultado: null,
};

// --- Utilidades ---

/** Crea un elemento. El contenido siempre se inserta como texto, nunca como HTML. */
function el(etiqueta, props = {}, ...hijos) {
  const nodo = document.createElement(etiqueta);
  for (const [clave, valor] of Object.entries(props)) {
    if (clave.startsWith("aria-")) nodo.setAttribute(clave, valor);
    else nodo[clave] = valor;
  }
  nodo.append(...hijos);
  return nodo;
}

const dinero = (monto, moneda) =>
  new Intl.NumberFormat("es-CL", { style: "currency", currency: moneda }).format(monto);

// Las fechas llegan en hora de Chile: se leen del texto, sin pasar por la zona del navegador.
const hora = (iso) => iso.slice(11, 16);
const dia = (iso) =>
  new Intl.DateTimeFormat("es-CL", {
    weekday: "long",
    day: "numeric",
    month: "long",
    timeZone: "UTC",
  }).format(new Date(`${iso.slice(0, 10)}T00:00:00Z`));

function mostrar(seccion, titulo) {
  $(seccion).hidden = false;
  $(titulo).focus({ preventScroll: true });
  $(seccion).scrollIntoView({ block: "nearest" });
}

function avisar(mensaje, { error = false, detalles = [] } = {}) {
  const texto = el("div", {}, mensaje);
  if (detalles.length) {
    const lineas = detalles.map((d) => `${d.campo.replace(/^\w+\./, "")}: ${d.mensaje}`);
    texto.append(el("ul", {}, ...lineas.map((l) => el("li", {}, l))));
  }
  const cerrar = el(
    "button",
    { type: "button", onclick: limpiarAviso, "aria-label": "Cerrar aviso" },
    "×",
  );
  $("aviso").replaceChildren(el("div", { className: error ? "error" : "" }, texto, cerrar));
}

function limpiarAviso() {
  $("aviso").replaceChildren();
}

// --- Llamadas a la API ---

class ErrorApi extends Error {
  constructor(status, { codigo, mensaje, detalles = [] }) {
    super(mensaje);
    this.status = status; // 0: no hubo respuesta
    this.codigo = codigo;
    this.detalles = detalles;
  }
}

let desfaseReloj = 0; // hora del servidor menos hora del navegador

async function llamar(metodo, ruta, cuerpo, cabeceras = {}) {
  const opciones = { method: metodo, headers: { ...cabeceras } };
  if (cuerpo) {
    opciones.headers["Content-Type"] = "application/json";
    opciones.body = JSON.stringify(cuerpo);
  }
  const llamada = { metodo, ruta, cuerpo, cabeceras, inicio: performance.now() };
  let respuesta;
  let texto;
  try {
    respuesta = await fetch(API + ruta, opciones);
    texto = await respuesta.text();
  } catch {
    const mensaje = "No hubo respuesta del servidor. Comprueba que esté en marcha y reintenta.";
    registrar({ ...llamada, status: 0, datos: mensaje });
    throw new ErrorApi(0, { codigo: "SIN_RESPUESTA", mensaje });
  }
  const fechaServidor = Date.parse(respuesta.headers.get("Date"));
  if (fechaServidor) desfaseReloj = fechaServidor - Date.now();

  let datos = null;
  try {
    datos = texto ? JSON.parse(texto) : null;
  } catch {
    datos = texto;
  }
  registrar({ ...llamada, status: respuesta.status, datos });
  if (!respuesta.ok) {
    const generico = { codigo: "ERROR", mensaje: `Error ${respuesta.status} del servidor` };
    throw new ErrorApi(respuesta.status, datos?.error ?? generico);
  }
  return datos;
}

function registrar({ metodo, ruta, status, inicio, cuerpo, cabeceras, datos }) {
  const bien = status >= 200 && status < 300;
  const entrada = el(
    "details",
    {},
    el(
      "summary",
      {},
      el("span", { className: bien ? "http" : "http fallo" }, status ? `${status}` : "Sin respuesta"),
      ` ${metodo} ${ruta} `,
      el("span", { className: "suave" }, `${Math.round(performance.now() - inicio)} ms`),
    ),
  );
  const bloque = (titulo, valor) => {
    const contenido = typeof valor === "string" ? valor : JSON.stringify(valor, null, 2);
    entrada.append(titulo, el("pre", { tabIndex: 0 }, contenido));
  };
  if (Object.keys(cabeceras).length) bloque("Cabeceras", cabeceras);
  if (cuerpo) bloque("Envío", cuerpo);
  bloque("Respuesta", datos ?? "(sin contenido)");
  $("actividad").prepend(entrada);
  while ($("actividad").children.length > MAX_ACTIVIDAD) $("actividad").lastChild.remove();
}

let ocupado = false;

/** Ejecuta una acción a la vez, con los botones desactivados, y muestra sus errores. */
async function accion(tarea) {
  if (ocupado) return;
  ocupado = true;
  limpiarAviso();
  const foco = document.activeElement;
  const botones = [...document.querySelectorAll("button:not(:disabled)")];
  botones.forEach((b) => (b.disabled = true));
  try {
    await tarea();
  } catch (e) {
    avisar(e.message, { error: true, detalles: e.detalles });
  } finally {
    botones.forEach((b) => (b.disabled = false));
    ocupado = false;
    const perdido = document.activeElement === document.body;
    if (perdido && foco?.isConnected) foco.focus({ preventScroll: true });
  }
}

// --- Búsqueda ---

async function cargarCiudades() {
  const ciudades = await llamar("GET", "/ciudades");
  if (!ciudades.length) {
    throw new Error("No hay datos. Ejecuta «python -m app.seed» y recarga la página.");
  }
  for (const id of ["origen", "destino"]) {
    $(id).replaceChildren(...ciudades.map((c) => el("option", { value: c.id }, c.nombre)));
  }
  // En los datos de ejemplo todas las rutas pasan por Santiago.
  const origen = ciudades.find((c) => c.nombre === "Santiago") ?? ciudades[0];
  $("origen").value = origen.id;
  $("destino").value = (ciudades.find((c) => c !== origen) ?? origen).id;
}

async function buscar() {
  const cantidad = Number($("cantidad").value);
  const filtros = new URLSearchParams({
    origen_id: $("origen").value,
    destino_id: $("destino").value,
    fecha: $("fecha").value,
    pasajeros: cantidad,
  });
  const viajes = await llamar("GET", `/viajes?${filtros}`);
  cerrarReserva();
  soltarAsientos();
  Object.assign(estado, { viajes, cantidad, viaje: null });
  $("s-asientos").hidden = true;
  pintarViajes();
  mostrar("s-viajes", "t-viajes");
}

function pintarViajes() {
  if (!estado.viajes.length) {
    const mensaje =
      "No hay viajes con esos datos. Prueba otra fecha o ruta; " +
      "en los datos de ejemplo todas pasan por Santiago.";
    $("viajes").replaceChildren(el("p", {}, mensaje));
    return;
  }
  $("viajes").replaceChildren(
    ...estado.viajes.map((v) =>
      el(
        "button",
        {
          type: "button",
          className: "viaje",
          "aria-pressed": v.id === estado.viaje?.id,
          onclick: () => accion(() => elegirViaje(v)),
        },
        el("span", { className: "horario" }, `${hora(v.salida)} → ${hora(v.llegada)}`),
        el("span", {}, `${v.origen.nombre} a ${v.destino.nombre}`),
        el("span", {}, `Desde ${dinero(Math.min(...Object.values(v.precios)), v.moneda)}`),
        el("span", { className: "suave" }, `${v.asientos_libres} asientos libres`),
      ),
    ),
  );
}

// --- Asientos y pasajeros ---

async function elegirViaje(viaje) {
  const asientos = await llamar("GET", `/viajes/${viaje.id}/asientos`);
  soltarAsientos();
  Object.assign(estado, { viaje, asientos });
  pintarViajes();
  pintarAsientos();
  mostrar("s-asientos", "t-asientos");
}

function soltar(id) {
  const datos = estado.elegidos.get(id);
  if (datos.nombre || datos.documento) estado.datosLibres.push(datos);
  estado.elegidos.delete(id);
}

function soltarAsientos() {
  for (const id of [...estado.elegidos.keys()]) soltar(id);
}

function pintarAsientos() {
  const { viaje } = estado;
  $("resumen-viaje").textContent =
    `${viaje.origen.nombre} a ${viaje.destino.nombre}, ${dia(viaje.salida)} a las ${hora(viaje.salida)}`;
  $("precio-semicama").textContent = `Semicama ${dinero(viaje.precios.semicama, viaje.moneda)}`;
  $("precio-cama").textContent = `Cama ${dinero(viaje.precios.cama, viaje.moneda)}`;
  $("bus").replaceChildren(
    ...estado.asientos.map((a) => {
      const descripcion = `Asiento ${a.numero}, ${a.tipo}, ${dinero(a.precio, viaje.moneda)}`;
      const boton = el(
        "button",
        {
          type: "button",
          className: `asiento ${a.tipo}${a.disponible ? "" : " ocupado"}`,
          disabled: !a.disponible,
          title: descripcion,
          "aria-label": a.disponible ? descripcion : `${descripcion}, ocupado`,
          "aria-pressed": estado.elegidos.has(a.id),
          onclick: () => alternarAsiento(a.id),
        },
        `${a.numero}`,
      );
      boton.dataset.id = a.id;
      return boton;
    }),
  );
  pintarPasajeros();
}

function alternarAsiento(id) {
  if (ocupado) return;
  limpiarAviso();
  if (estado.elegidos.has(id)) {
    soltar(id);
  } else {
    if (estado.elegidos.size >= estado.cantidad) {
      if (estado.cantidad > 1) {
        avisar(`Ya elegiste ${estado.cantidad} asientos. Suelta uno o busca con más pasajeros.`);
        return;
      }
      soltarAsientos(); // con un solo pasajero, elegir otro asiento lo cambia
    }
    estado.elegidos.set(id, estado.datosLibres.shift() ?? { nombre: "", documento: "" });
  }
  for (const boton of $("bus").children) {
    boton.setAttribute("aria-pressed", estado.elegidos.has(Number(boton.dataset.id)));
  }
  pintarPasajeros();
}

const asientosElegidos = () => estado.asientos.filter((a) => estado.elegidos.has(a.id));

function pintarPasajeros() {
  const elegidos = asientosElegidos();
  const faltan = estado.cantidad - elegidos.length;
  const asientos = faltan === 1 ? "asiento" : "asientos";
  const cierre = elegidos.length ? "más, o reserva solo estos" : "en el mapa";
  $("sin-asientos").textContent = faltan ? `Elige ${faltan} ${asientos} ${cierre}.` : "";
  $("form-reserva").hidden = !elegidos.length;

  const campo = (etiqueta, datos, clave) => {
    const entrada = el("input", {
      value: datos[clave],
      required: true,
      maxLength: 100,
      autocomplete: "off",
      oninput: (e) => (datos[clave] = e.target.value),
    });
    return el("label", {}, etiqueta, entrada);
  };
  $("pasajeros").replaceChildren(
    ...elegidos.map((a) => {
      const datos = estado.elegidos.get(a.id);
      return el(
        "fieldset",
        {},
        el("legend", {}, `Asiento ${a.numero} (${a.tipo})`),
        campo("Nombre", datos, "nombre"),
        campo("Documento", datos, "documento"),
      );
    }),
  );
  const total = elegidos.reduce((suma, a) => suma + a.precio, 0);
  $("total").textContent = dinero(total, estado.viaje.moneda);
}

function rellenar() {
  const nombres = ["Ana Soto", "Luis Rojas", "Marta Díaz", "Pedro Vera", "Julia Mora", "Iván Reyes"];
  if (!$("email").value) $("email").value = "prueba@example.com";
  asientosElegidos().forEach((a, i) => {
    const datos = estado.elegidos.get(a.id);
    datos.nombre ||= nombres[i % nombres.length];
    datos.documento ||= `PRUEBA-${i + 1}`;
  });
  pintarPasajeros();
}

async function reservar() {
  const cuerpo = {
    viaje_id: estado.viaje.id,
    email: $("email").value,
    pasajeros: asientosElegidos().map((a) => ({ asiento_id: a.id, ...estado.elegidos.get(a.id) })),
  };
  let reserva;
  try {
    reserva = await llamar("POST", "/reservas", cuerpo);
  } catch (e) {
    if (e.codigo === "ASIENTO_NO_DISPONIBLE") await recargarAsientos();
    throw e;
  }
  estado.elegidos.clear();
  estado.datosLibres = [];
  abrirReserva(reserva);
}

/** Otro comprador se adelantó: se sueltan solo los asientos perdidos. */
async function recargarAsientos() {
  estado.asientos = await llamar("GET", `/viajes/${estado.viaje.id}/asientos`);
  for (const a of estado.asientos) {
    if (!a.disponible && estado.elegidos.has(a.id)) soltar(a.id);
  }
  pintarAsientos();
}

// --- Reserva, pago y anulación ---

const rutaReserva = (codigo) => `/reservas/${codigo}`;
const codigoEnUrl = () => new URLSearchParams(location.hash.slice(1)).get("reserva");

function abrirReserva(reserva, pasajeConsultado = null) {
  Object.assign(estado, { reserva, pasajeConsultado });
  if (codigoEnUrl() !== reserva.codigo) history.pushState(null, "", `#reserva=${reserva.codigo}`);
  $("s-viajes").hidden = true;
  $("s-asientos").hidden = true;
  pintarReserva();
  mostrar("s-reserva", "t-reserva");
}

function cerrarReserva() {
  estado.reserva = null;
  $("s-reserva").hidden = true;
  if (location.hash) history.pushState(null, "", location.pathname);
}

async function refrescarReserva() {
  estado.reserva = await llamar("GET", rutaReserva(estado.reserva.codigo));
  pintarReserva();
}

const boton = (texto, tarea, className = "") =>
  el("button", { type: "button", className, onclick: () => accion(tarea) }, texto);

const etiquetaEstado = (valor) => el("span", { className: `estado ${valor}` }, valor);

function pintarReserva() {
  const r = estado.reserva;
  const viaje = r.pasajes[0];
  $("t-reserva").replaceChildren(
    "Reserva ",
    el("span", { className: "codigo" }, r.codigo),
    " ",
    etiquetaEstado(r.estado),
  );

  const dato = (titulo, valor) => el("div", {}, el("dt", {}, titulo), el("dd", {}, valor));
  const datos = el(
    "dl",
    { className: "datos" },
    dato("Viaje", `${viaje.origen} a ${viaje.destino}`),
    dato("Salida", `${dia(viaje.salida)}, ${hora(viaje.salida)}`),
    dato("Total", dinero(r.total, r.moneda)),
    dato("Email", r.email),
  );
  const acciones = el("div", { className: "acciones" });
  if (r.estado === "PENDIENTE") {
    datos.append(dato("Tiempo para pagar", el("span", { id: "cuenta" })));
    acciones.append(
      boton("Pagar (aprobado)", () => pagar("tok_aprobado"), "principal"),
      boton("Pagar (rechazado)", () => pagar("tok_rechazado")),
      boton("Cancelar reserva", cancelar),
    );
  } else {
    acciones.append(boton("Buscar otro viaje", nuevaBusqueda));
  }
  $("reserva").replaceChildren(datos, acciones, ...r.pasajes.map(filaPasaje));
  actualizarCuenta();
}

function filaPasaje(p) {
  const asiento = `Asiento ${p.asiento} (${p.tipo_asiento}) · ${dinero(p.precio, p.moneda)}`;
  const info = el(
    "div",
    {},
    el("p", {}, el("strong", {}, p.nombre), ` · ${p.documento}`),
    el("p", { className: "suave" }, asiento),
    el("p", {}, el("span", { className: "codigo" }, p.codigo), " ", etiquetaEstado(p.estado)),
  );
  if (p.reembolso) info.append(el("p", {}, `Reembolso: ${dinero(p.reembolso.monto, p.moneda)}`));
  const fila = el("div", { className: "pasaje" }, info);
  if (p.codigo === estado.pasajeConsultado) fila.classList.add("consultado");
  if (p.estado === "EMITIDO") {
    const anularlo = boton("Anular", () => anular(p));
    anularlo.setAttribute("aria-label", `Anular pasaje de ${p.nombre}, asiento ${p.asiento}`);
    fila.append(anularlo);
  }
  return fila;
}

const claves = new Map(); // pagos sin respuesta: se reintentan con la misma clave

// crypto.randomUUID solo existe en localhost o HTTPS; getRandomValues, siempre.
const nuevaClave = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");

async function pagar(token) {
  const { codigo } = estado.reserva;
  const intento = `${codigo}:${token}`;
  if (!claves.has(intento)) claves.set(intento, nuevaClave());
  const cabeceras = { "Idempotency-Key": claves.get(intento) };
  try {
    await llamar("POST", `${rutaReserva(codigo)}/pagos`, { token_pago: token }, cabeceras);
  } catch (e) {
    // Sin respuesta o con un error 5xx no se sabe si se cobró: se conserva la clave.
    if (e.status >= 400 && e.status < 500) {
      claves.delete(intento);
      await refrescarReserva();
    }
    if (e.codigo === "PAGO_RECHAZADO") throw new Error("Pago rechazado. Puedes volver a intentarlo.");
    throw e;
  }
  claves.delete(intento);
  await refrescarReserva();
  avisar("Pago aprobado. Los pasajes están emitidos.");
}

async function cancelar() {
  try {
    await llamar("DELETE", rutaReserva(estado.reserva.codigo));
  } catch (e) {
    if (e.status === 409) await refrescarReserva();
    throw e;
  }
  await refrescarReserva();
  avisar("Reserva cancelada. Los asientos quedaron libres.");
}

async function anular(pasaje) {
  let anulado;
  try {
    anulado = await llamar("POST", `/pasajes/${pasaje.codigo}/anulacion`);
  } catch (e) {
    if (e.status === 409) await refrescarReserva();
    throw e;
  }
  await refrescarReserva();
  avisar(`Pasaje anulado. Reembolso: ${dinero(anulado.reembolso.monto, anulado.moneda)}`);
}

async function nuevaBusqueda() {
  cerrarReserva();
  $("origen").focus();
}

async function consultar(codigo) {
  if (!/^[A-Z0-9]+$/.test(codigo)) throw new Error("El código solo lleva letras y números.");
  const buscarEn = async (ruta) => {
    try {
      return await llamar("GET", ruta);
    } catch (e) {
      if (e.status === 404) return null;
      throw e;
    }
  };
  const reserva = await buscarEn(rutaReserva(codigo));
  if (reserva) return abrirReserva(reserva);
  const pasaje = await buscarEn(`/pasajes/${codigo}`);
  if (!pasaje) throw new Error(`No hay ninguna reserva ni pasaje con el código ${codigo}.`);
  abrirReserva(await llamar("GET", rutaReserva(pasaje.reserva_codigo)), pasaje.codigo);
}

// --- Cuenta regresiva ---

let proximaConsulta = 0;

function actualizarCuenta() {
  if (estado.reserva?.estado !== "PENDIENTE") return;
  const restante = Date.parse(estado.reserva.expira_en) - (Date.now() + desfaseReloj);
  const segundos = Math.max(0, Math.ceil(restante / 1000));
  const resto = `${segundos % 60}`.padStart(2, "0");
  $("cuenta").textContent = `${Math.floor(segundos / 60)}:${resto}`;
  // El servidor decide si venció; aquí solo se le vuelve a preguntar.
  if (segundos === 0 && !ocupado && Date.now() >= proximaConsulta) {
    proximaConsulta = Date.now() + 3000;
    accion(async () => {
      await refrescarReserva();
      if (estado.reserva.estado === "EXPIRADA") {
        avisar("La reserva venció y sus asientos se liberaron.");
      }
    });
  }
}

// --- Inicio ---

function alEnviar(id, tarea) {
  $(id).addEventListener("submit", (e) => {
    e.preventDefault();
    accion(tarea);
  });
}

async function abrirDesdeUrl() {
  const codigo = codigoEnUrl();
  if (codigo === (estado.reserva?.codigo ?? null)) return;
  if (codigo) await consultar(codigo.toUpperCase());
  else cerrarReserva();
}

alEnviar("form-buscar", buscar);
alEnviar("form-reserva", reservar);
alEnviar("form-consulta", () => consultar($("codigo").value.trim().toUpperCase()));
$("rellenar").addEventListener("click", rellenar);
// popstate cubre atrás, adelante y los cambios manuales del hash.
window.addEventListener("popstate", () => accion(abrirDesdeUrl));
setInterval(actualizarCuenta, 1000);

// «sv-SE» da el formato AAAA-MM-DD que usa el campo de fecha.
const formatoFecha = new Intl.DateTimeFormat("sv-SE", { timeZone: ZONA });
$("fecha").value = formatoFecha.format(Date.now() + 86_400_000);
accion(async () => {
  await cargarCiudades();
  await abrirDesdeUrl();
});
