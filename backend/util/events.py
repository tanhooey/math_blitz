def lobby_event(event_type: str, payload: dict | None = None) -> dict:
    return {"type": event_type, "payload": payload or {}}
