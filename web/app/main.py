import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import Config
from .estado import Estado, hw_id_valido
from .mqtt_client import Puente

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


class ComandoIn(BaseModel):
    payload: dict[str, Any]


def crear_app(config: Config | None = None, puente: Any | None = None) -> FastAPI:
    """Crea la app. Con `puente` se usa uno ya armado (pruebas); si no, se conecta a MQTT."""
    estado = Estado()
    conexiones: set[WebSocket] = set()
    loop_ref: dict[str, asyncio.AbstractEventLoop] = {}
    propio = puente is None

    async def difundir(mensaje: dict[str, Any]) -> None:
        for ws in list(conexiones):
            try:
                await ws.send_json(mensaje)
            except Exception:
                conexiones.discard(ws)

    def al_cambio(tipo: str, hw_id: str, nodo: dict[str, Any]) -> None:
        # Llamado desde el hilo de paho: se pasa al loop de FastAPI.
        loop = loop_ref.get("loop")
        if loop is None:
            return
        mensaje = {"tipo": tipo, "hw_id": hw_id, "nodo": nodo}
        asyncio.run_coroutine_threadsafe(difundir(mensaje), loop)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        loop_ref["loop"] = asyncio.get_running_loop()
        if propio:
            nuevo = Puente(config or Config.desde_entorno(), estado, on_cambio=al_cambio)
            nuevo.iniciar()
            app.state.puente = nuevo
        yield
        if propio:
            app.state.puente.detener()

    app = FastAPI(title="Aura Web", lifespan=lifespan)
    app.state.estado = estado
    app.state.puente = puente

    @app.get("/api/salud")
    def salud() -> dict[str, str]:
        return {"estado": "ok"}

    @app.get("/api/nodos")
    def listar_nodos() -> list[dict[str, Any]]:
        return estado.listar()

    @app.post("/api/nodos/{hw_id}/command", status_code=202)
    def enviar_comando(hw_id: str, cuerpo: ComandoIn) -> dict[str, str]:
        if not hw_id_valido(hw_id):
            raise HTTPException(status_code=400, detail="hw_id inválido")
        if app.state.puente is None:
            raise HTTPException(status_code=503, detail="MQTT no disponible")
        topico = app.state.puente.publicar_comando(hw_id, cuerpo.payload)
        return {"publicado": topico}

    @app.websocket("/ws")
    async def websocket(ws: WebSocket) -> None:
        await ws.accept()
        conexiones.add(ws)
        try:
            await ws.send_json({"tipo": "snapshot", "nodos": estado.listar()})
            while True:
                await ws.receive_text()  # el cliente no envía nada; esto detecta la desconexión
        except WebSocketDisconnect:
            pass
        finally:
            conexiones.discard(ws)

    if STATIC_DIR.exists():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")

    return app


app = crear_app()
