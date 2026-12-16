"""Guarda y renueva el token de Instagram.

El token de Instagram caduca a los 60 días. Cada pocos días se renueva y el
nuevo se guarda cifrado en estado/token.json (el repositorio es público, así
que nunca va en claro). La clave de cifrado sale de un secreto de GitHub, de
modo que solo el robot puede leerlo.
"""
import base64
import datetime as dt
import hashlib
import os

import requests
from cryptography.fernet import Fernet, InvalidToken

from .comun import ESTADO, ahora, escribir, leer

GRAPH = "https://graph.instagram.com"          # token de "inicio de sesión de Instagram"
GRAPH_FB = "https://graph.facebook.com/v27.0"  # token de "inicio de sesión unificado" (porfolio empresarial)
ARCHIVO = ESTADO / "token.json"
RENOVAR_CADA = dt.timedelta(days=7)


def _fernet():
    secreto = os.environ.get("TOKEN_KEY") or os.environ["ANTHROPIC_API_KEY"]
    clave = hashlib.sha256(("faunaimposible-token-v1:" + secreto).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(clave))


def _valido(token):
    """Averigua qué tipo de token es y a qué cuenta de Instagram da acceso."""
    r = requests.get(f"{GRAPH}/me", params={"fields": "user_id,username", "access_token": token}, timeout=30)
    if r.ok:
        j = r.json()
        return {"host": GRAPH, "ig_id": j.get("user_id") or j.get("id"), "username": j.get("username"), "tipo": "instagram"}
    r = requests.get(f"{GRAPH_FB}/me/assigned_instagram_accounts", params={"access_token": token}, timeout=30)
    if r.ok and r.json().get("data"):
        cuenta = r.json()["data"][0]
        ig_id = cuenta["id"]
        nombre = cuenta.get("username")
        if not nombre:
            r2 = requests.get(f"{GRAPH_FB}/{ig_id}", params={"fields": "username", "access_token": token}, timeout=30)
            nombre = r2.json().get("username") if r2.ok else None
        return {"host": GRAPH_FB, "ig_id": ig_id, "username": nombre, "tipo": "unificado"}
    print(f"  respuesta de Meta: {r.text[:300]}")
    return None


def _guardar(token, renovado):
    escribir(ARCHIVO, {"cifrado": _fernet().encrypt(token.encode()).decode(), "renovado": renovado.isoformat()})


def obtener():
    """Devuelve (token, cuenta) con un token que funciona, renovándolo si toca."""
    guardado = leer(ARCHIVO)
    candidatos = []
    if guardado:
        try:
            candidatos.append(("archivo", _fernet().decrypt(guardado["cifrado"].encode()).decode(),
                               dt.datetime.fromisoformat(guardado["renovado"])))
        except (InvalidToken, KeyError, ValueError):
            print("  el token guardado no se puede leer (¿ha cambiado la clave?); uso el del secreto")
    if os.environ.get("IG_ACCESS_TOKEN"):
        candidatos.append(("secreto", os.environ["IG_ACCESS_TOKEN"].strip(), None))
    for origen, token, renovado in candidatos:
        cuenta = _valido(token)
        if not cuenta:
            print(f"  el token del {origen} no funciona")
            continue
        if cuenta["tipo"] == "instagram" and (renovado is None or ahora() - renovado > RENOVAR_CADA):
            r = requests.get(f"{GRAPH}/refresh_access_token",
                             params={"grant_type": "ig_refresh_token", "access_token": token}, timeout=30)
            if r.ok and r.json().get("access_token"):
                token = r.json()["access_token"]
                print(f"  token renovado (válido {r.json().get('expires_in', 0) // 86400} días)")
                _guardar(token, ahora())
            else:
                print(f"  no se pudo renovar el token todavía: {r.text[:200]}")
                if origen == "secreto":
                    _guardar(token, ahora() - RENOVAR_CADA + dt.timedelta(days=1))
        if cuenta["tipo"] != "instagram" and origen == "secreto" and not guardado:
            _guardar(token, ahora())
        return token, cuenta
    raise RuntimeError(
        "Ningún token de Instagram funciona. Hay que generar uno nuevo en Meta for Developers "
        "(Instagram → Configuración de la API → Generar identificador) y pegarlo en el secreto IG_ACCESS_TOKEN.")
