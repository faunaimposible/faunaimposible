"""Llamadas a la API de Claude."""
import json
import os
import re
import time

import anthropic

ESCRITOR = os.environ.get("MODELO_ESCRITOR", "claude-sonnet-5-5")
VISTA = os.environ.get("MODELO_FOTOS", "claude-haiku-5-5")
BUSQUEDA = ["web_search_20260209", "web_search_20250305"]

_cliente = None
_busqueda_ok = None


def cliente():
    global _cliente
    if _cliente is None:
        _cliente = anthropic.Anthropic(max_retries=4, timeout=600)
    return _cliente


def _texto(resp):
    return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")


def llamar(sistema, contenido, modelo=ESCRITOR, max_tokens=6000, buscar=0):
    """Devuelve el texto de la respuesta. buscar=n permite hasta n búsquedas web."""
    global _busqueda_ok
    mensajes = [{"role": "user", "content": contenido}]
    versiones = BUSQUEDA if _busqueda_ok is None else [_busqueda_ok]
    for intento in range(4):
        try:
            for version in (versiones if buscar else [None]):
                herramientas = [{"type": version, "name": "web_search", "max_uses": buscar}] if version else None
                try:
                    msgs = list(mensajes)
                    for _ in range(6):  # pause_turn: la búsqueda puede pausar el turno
                        kw = dict(model=modelo, max_tokens=max_tokens, system=sistema, messages=msgs)
                        if herramientas:
                            kw["tools"] = herramientas
                        resp = cliente().messages.create(**kw)
                        if resp.stop_reason != "pause_turn":
                            break
                        msgs = msgs + [{"role": "assistant", "content": resp.content}]
                    if version:
                        _busqueda_ok = version
                    texto = _texto(resp)
                    if not texto.strip():
                        print(f"  respuesta vacía (stop_reason={resp.stop_reason}, uso={resp.usage})")
                    return texto
                except anthropic.BadRequestError as e:
                    if version and version != versiones[-1]:
                        print(f"  búsqueda {version} no disponible ({e}); pruebo otra versión")
                        continue
                    raise
        except (anthropic.APIConnectionError, anthropic.InternalServerError, anthropic.RateLimitError) as e:
            espera = 30 * (intento + 1)
            print(f"  API ocupada ({type(e).__name__}); reintento en {espera}s")
            time.sleep(espera)
    raise RuntimeError("La API de Claude no responde")


def json_de(texto):
    """Saca el primer objeto JSON de una respuesta."""
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", texto, re.S)
    bruto = m.group(1) if m else texto[texto.find("{"): texto.rfind("}") + 1]
    try:
        return json.loads(bruto)
    except json.JSONDecodeError as e:
        raise ValueError(f"Respuesta sin JSON válido: {e}\n{texto[:800]}")


def pedir_json(sistema, contenido, **kw):
    ultimo = None
    for _ in range(2):
        try:
            return json_de(llamar(sistema, contenido, **kw))
        except ValueError as e:
            ultimo = e
            print("  JSON inválido, repito la petición")
    raise ultimo
