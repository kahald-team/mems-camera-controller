from __future__ import annotations

import asyncio

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.services.events import event_hub
from app.services.manual_motion_preset_service import manual_motion_preset_service
from app.services.serial_service import serial_service
from app.services.shared_settings_service import capture_settings_service


app = FastAPI(title="MEMS Camera Controller", version="1.0.1")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://tauri.localhost", "https://tauri.localhost", "tauri://localhost", "http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)


@app.on_event("startup")
async def startup() -> None:
    event_hub.bind_loop(asyncio.get_running_loop())


@app.on_event("shutdown")
async def shutdown() -> None:
    serial_service.disconnect()
    from app.services.camera_service import camera_service
    camera_service.stop()


@app.websocket("/ws/events")
async def websocket_events(websocket: WebSocket) -> None:
    await websocket.accept()
    await websocket.send_json({"type": "state", "state": serial_service.state().model_dump()})
    await websocket.send_json({'type': 'saved_position', **serial_service.saved_position_status()})
    await websocket.send_json({"type": "manual_motion_preset", "preset": manual_motion_preset_service.state().model_dump()})
    await websocket.send_json({"type": "capture_settings", "settings": capture_settings_service.state().model_dump()})
    try:
        async for event in event_hub.subscribe():
            await websocket.send_json(event)
    except WebSocketDisconnect:
        return
