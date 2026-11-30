const contenedor = document.getElementById("nodos");
const estadoWs = document.getElementById("estado-ws");
const nodos = new Map();

function render() {
  contenedor.replaceChildren();
  if (nodos.size === 0) {
    const p = document.createElement("p");
    p.className = "vacio";
    p.textContent = "Sin nodos todavía. Esperando telemetría por MQTT.";
    contenedor.append(p);
    return;
  }
  for (const id of [...nodos.keys()].sort()) {
    contenedor.append(tarjeta(nodos.get(id)));
  }
}

function tarjeta(nodo) {
  const art = document.createElement("article");
  art.className = "nodo";

  const h2 = document.createElement("h2");
  h2.textContent = nodo.hw_id;
  art.append(h2);

  const dl = document.createElement("dl");
  for (const [clave, valor] of Object.entries(nodo.valores || {})) {
    const dt = document.createElement("dt");
    dt.textContent = clave;
    const dd = document.createElement("dd");
    dd.textContent = String(valor);
    dl.append(dt, dd);
  }
  art.append(dl);

  const area = document.createElement("textarea");
  area.rows = 3;
  area.value = '{"accion": "rele", "id": 1, "estado": true}';
  const boton = document.createElement("button");
  boton.textContent = "Enviar comando";
  boton.addEventListener("click", () => enviarComando(nodo.hw_id, area.value, boton));
  art.append(area, boton);

  if (nodo.ultimo_ack) {
    const ack = document.createElement("div");
    ack.className = "ack";
    ack.textContent = "ACK: " + JSON.stringify(nodo.ultimo_ack);
    art.append(ack);
  }
  return art;
}

async function enviarComando(hwId, texto, boton) {
  let payload;
  try {
    payload = JSON.parse(texto);
  } catch {
    alert("El comando no es JSON válido.");
    return;
  }
  boton.disabled = true;
  try {
    const r = await fetch(`/api/nodos/${encodeURIComponent(hwId)}/command`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ payload }),
    });
    if (!r.ok) alert("Error al enviar: " + (await r.text()));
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
