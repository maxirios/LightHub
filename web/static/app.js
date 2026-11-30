const contenedor = document.getElementById("nodos");
const estadoWs = document.getElementById("estado-ws");
const inputToken = document.getElementById("token");
const nodos = new Map();

// El token solo se recuerda en este navegador; si el almacenamiento falla, se pide de nuevo.
try { inputToken.value = localStorage.getItem("aura-token") || ""; } catch {}
inputToken.addEventListener("change", () => {
  try { localStorage.setItem("aura-token", inputToken.value); } catch {}
});

function el(tag, clase, texto) {
  const e = document.createElement(tag);
  if (clase) e.className = clase;
  if (texto !== undefined) e.textContent = texto;
  return e;
}

function hora(segundos) {
  return segundos ? new Date(segundos * 1000).toLocaleTimeString() : "—";
}

function render() {
  contenedor.replaceChildren();
  if (nodos.size === 0) {
    contenedor.append(el("p", "vacio", "Sin nodos todavía. Esperando datos del Root por MQTT."));
    return;
  }
  for (const id of [...nodos.keys()].sort()) contenedor.append(tarjeta(nodos.get(id)));
}

function tarjeta(nodo) {
  const art = el("article", "nodo");

  const cab = el("div", "cabecera");
  const status = nodo.status || "desconocido";
  const clase = status === "online" || status === "offline" ? status : "desconocido";
  cab.append(el("h2", "", nodo.hw_id), el("span", "badge " + clase, status));
  art.append(cab);

  const dl = el("dl");
  const valores = Object.entries(nodo.valores || {});
  if (valores.length === 0) dl.append(el("dt", "", "datos"), el("dd", "", "—"));
  for (const [k, v] of valores) dl.append(el("dt", "", k), el("dd", "", typeof v === "object" ? JSON.stringify(v) : String(v)));
  art.append(dl);

  art.append(el("div", "meta", `Medido: ${nodo.ts || "sin hora"} · Visto: ${hora(nodo.visto_en)}`));

  const c = nodo.ultimo_comando;
  if (c) {
    const motivo = c.details && c.details.motivo ? ` (${c.details.motivo})` : "";
    art.append(el("div", "meta", `Último comando: ${c.command} → ${c.estado}${motivo}`));
  }
  const a = nodo.ultima_alerta;
  if (a) {
    const msg = (a.payload && a.payload.message) || "";
    art.append(el("div", "meta alerta", `Alerta ${a.tipo}: ${msg} (${hora(a.recibido_en)})`));
  }

  art.append(formulario(nodo.hw_id));
  return art;
}

function formulario(hwId) {
  const form = el("form");
  const command = el("input");
  command.placeholder = "command (ej. set_config)";
  command.required = true;
  command.pattern = "[a-z0-9_]+";
  const params = el("textarea");
  params.rows = 2;
  params.placeholder = '{"aula": "a101"}';
  const boton = el("button", "", "Enviar comando");
  boton.type = "submit";
  form.append(command, params, boton);
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    enviarComando(hwId, command.value.trim(), params.value.trim(), boton);
  });
  return form;
}

async function enviarComando(hwId, command, textoParams, boton) {
  let params = {};
  if (textoParams) {
    try {
      params = JSON.parse(textoParams);
    } catch {
      alert("params no es JSON válido.");
      return;
    }
  }
  boton.disabled = true;
  try {
    const r = await fetch(`/api/nodos/${encodeURIComponent(hwId)}/command`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: "Bearer " + inputToken.value },
      body: JSON.stringify({ command, params }),
    });
    if (!r.ok) {
      const cuerpo = await r.json().catch(() => ({}));
      alert(`Error ${r.status}: ${cuerpo.detail ? JSON.stringify(cuerpo.detail) : "sin detalle"}`);
    }
  } finally {
    boton.disabled = false;
  }
}

function conectar() {
  const url = (location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws";
  const ws = new WebSocket(url);
  ws.onopen = () => (estadoWs.textContent = "En vivo");
  ws.onclose = () => {
    estadoWs.textContent = "Desconectado, reintentando…";
    setTimeout(conectar, 2000);
  };
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.tipo === "snapshot") {
      nodos.clear();
      for (const n of m.nodos) nodos.set(n.hw_id, n);
    } else if (m.nodo) {
      nodos.set(m.hw_id, m.nodo);
    }
    render();
  };
}

render();
conectar();
