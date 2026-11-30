import asyncio
import logging
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .almacen import Almacen, hw_id_valido
from .config import Config
from .mqtt_client import Puente, SinConexion

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


class ComandoIn(BaseModel):
    command: str = Field(min_length=1, max_length=48, pattern=r"^[a-z0-9_]+$")
    params: dict[str, Any] = Field(default_factory=dict)


def crear_app(
    config: Config | None = None,
    almacen: Almacen | None = None,
    puente: Puente | None = None,
) -> FastAPI:
    """Fábrica de la app. Con `puente` ya armado (pruebas) no se conecta a ningún broker."""
    config = config or Config.desde_entorno()
    almacen = almacen or Almacen(config.db)
    propio = puente is None
    puente = puente or Puente(config, almacen)

    conexiones: set[WebSocket] = set()
    loop_ref: dict[str, asyncio.AbstractEventLoop] = {}

    async def difundir(mensaje: dict[str, Any]) -> None:
        for ws in list(conexiones):
            try:
                await ws.send_json(mensaje)
            except Exception:
                conexiones.discard(ws)

    def al_evento(tipo: str, hw_id: str) -> None:
        # Llamado desde el hilo de paho: se pasa al loop de FastAPI.
        loop = loop_ref.get("loop")
        if loop is None or loop.is_closed():
            return
        mensaje = {"tipo": tipo, "hw_id": hw_id, "nodo": almacen.nodo(hw_id)}
        asyncio.run_coroutine_threadsafe(difundir(mensaje), loop)

    puente.on_evento = al_evento

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        loop_ref["loop"] = asyncio.get_running_loop()
        if propio:
            puente.iniciar()
        yield
        loop_ref.clear()
        if propio:
            puente.detener()
            almacen.cerrar()

    app = FastAPI(title="Aura Web", lifespan=lifespan)
    app.state.almacen = almacen
    app.state.puente = puente

    def exigir_token(authorization: str | None = Header(default=None)) -> None:
        if not config.web_token:
            raise HTTPException(status_code=503, detail="Comandos deshabilitados: falta WEB_TOKEN")
        esperado = f"Bearer {config.web_token}".encode()
        if authorization is None or not secrets.compare_digest(authorization.encode(), esperado):
            raise HTTPException(status_code=401, detail="Token inválido")

    def validar_hw_id(hw_id: str) -> str:
        if not hw_id_valido(hw_id):
            raise HTTPException(status_code=400, detail="hw_id inválido")
        return hw_id

    @app.get("/api/salud")
    def salud() -> dict[str, Any]:
        return {"estado": "ok", "mqtt": puente.conectado(), "comandos": bool(config.web_token)}

    @app.get("/api/nodos")
    def listar_nodos() -> list[dict[str, Any]]:
        return almacen.nodos()

    @app.get("/api/nodos/{hw_id}/muestras")
    def listar_muestras(hw_id: str, limite: int = Query(50, ge=1, le=1000)) -> list[dict[str, Any]]:
        return almacen.muestras(validar_hw_id(hw_id), limite)

    @app.get("/api/comandos")
    def listar_comandos(
        hw_id: str | None = None, limite: int = Query(50, ge=1, le=1000)
    ) -> list[dict[str, Any]]:
        if hw_id is not None:
            validar_hw_id(hw_id)
        return almacen.comandos(hw_id, limite)

    @app.get("/api/alertas")
    def listar_alertas(limite: int = Query(50, ge=1, le=1000)) -> list[dict[str, Any]]:
        return almacen.alertas(limite)

    @app.post("/api/nodos/{hw_id}/command", status_code=202, dependencies=[Depends(exigir_token)])
    def enviar_comando(hw_id: str, cuerpo: ComandoIn) -> dict[str, str]:
        validar_hw_id(hw_id)
        try:
            command_id = puente.publicar_comando(hw_id, cuerpo.command, cuerpo.params)
        except SinConexion:
            raise HTTPException(status_code=503, detail="MQTT no disponible")
        return {"command_id": command_id, "topico": f"hw/{hw_id}/command"}

    @app.websocket("/ws")
    async def websocket(ws: WebSocket) -> None:
        await ws.accept()
        conexiones.add(ws)
        try:
            await ws.send_json({"tipo": "snapshot", "nodos": almacen.nodos()})
            while True:
                await ws.receive_text()  # el cliente no envía nada; esto detecta la desconexión
        except WebSocketDisconnect:
            pass
        finally:
            conexiones.discard(ws)

    if STATIC_DIR.exists():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")

    return app
