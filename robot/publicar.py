"""Publica en Instagram el carrusel de la cola al que le toca.

Uso:
  python -m robot.publicar             # publica si toca (y si la publicación está activada)
  python -m robot.publicar --comprobar # solo comprueba que el token de Instagram funciona
"""
import argparse
import datetime as dt
import shutil
import subprocess
import time

import requests

from . import token_ig
from .comun import COLA, PUBLICADAS, RAIZ, REPO, ahora, config, escribir, guardar_historial, historial, leer

RETRASO_MAX = dt.timedelta(hours=6)


def _post(url, **datos):
    r = requests.post(url, data=datos, timeout=120)
    if not r.ok:
        raise RuntimeError(f"Instagram respondió {r.status_code}: {r.text[:500]}")
    return r.json()


def _esperar(contenedor, token, host, intentos=40, pausa=6):
    for _ in range(intentos):
        r = requests.get(f"{host}/{contenedor}", params={"fields": "status_code", "access_token": token}, timeout=60)
        estado = r.json().get("status_code") if r.ok else None
        if estado == "FINISHED":
            return
        if estado in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram no pudo procesar el contenedor {contenedor}: {r.text[:300]}")
        time.sleep(pausa)
    raise RuntimeError(f"Instagram tarda demasiado en procesar {contenedor}")


def urls(carpeta, imagenes):
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=RAIZ, capture_output=True, text=True, check=True).stdout.strip()
    ruta = carpeta.relative_to(RAIZ).as_posix()
    bases = [f"https://raw.githubusercontent.com/{REPO}/{sha}/{ruta}",
             f"https://cdn.jsdelivr.net/gh/{REPO}@{sha}/{ruta}"]
    for base in bases:
        lista = [f"{base}/{im}" for im in imagenes]
        r = requests.get(lista[0], timeout=60)
        if r.ok and r.headers.get("content-type", "").startswith("image/"):
            return lista, bases
    raise RuntimeError("Las imágenes no están accesibles en internet (¿se subieron al repositorio?)")


def publicar_carrusel(carpeta, post, token, cuenta):
    host, ig_id = cuenta["host"], cuenta["ig_id"]
    lista, bases = urls(carpeta, post["imagenes"])
    hijos = []
    for i, url in enumerate(lista):
        try:
            hijos.append(_post(f"{host}/{ig_id}/media", image_url=url, is_carousel_item="true", access_token=token)["id"])
        except RuntimeError:
            if len(bases) > 1:  # segundo intento desde otro servidor
                url = url.replace(bases[0], bases[1])
                hijos.append(_post(f"{host}/{ig_id}/media", image_url=url, is_carousel_item="true", access_token=token)["id"])
            else:
                raise
    for h in hijos:
        _esperar(h, token, host)
    carrusel = _post(f"{host}/{ig_id}/media", media_type="CAROUSEL", children=",".join(hijos),
                     caption=post["caption"], access_token=token)["id"]
    _esperar(carrusel, token, host)
    media = _post(f"{host}/{ig_id}/media_publish", creation_id=carrusel, access_token=token)["id"]
    r = requests.get(f"{host}/{media}", params={"fields": "permalink", "access_token": token}, timeout=60)
    return media, (r.json().get("permalink") if r.ok else None)


def publicar_reel(carpeta, post, token, cuenta):
    host, ig_id = cuenta["host"], cuenta["ig_id"]
    (portada, video), bases = urls(carpeta, [post["portada"], post["video"]])
    # para el vídeo, mejor un servidor que lo sirva como video/mp4
    for base in reversed(bases):
        intento = f"{base}/{post['video']}"
        try:
            r = requests.get(intento, timeout=120, stream=True)
            if r.ok and r.headers.get("content-type", "").startswith("video/"):
                video = intento
                break
        except requests.RequestException:
            pass
    print(f"  vídeo: {video}")
    contenedor = _post(f"{host}/{ig_id}/media", media_type="REELS", video_url=video, cover_url=portada,
                       caption=post["caption"], share_to_feed="true", access_token=token)["id"]
    _esperar(contenedor, token, host, intentos=80, pausa=10)
    media = _post(f"{host}/{ig_id}/media_publish", creation_id=contenedor, access_token=token)["id"]
    r = requests.get(f"{host}/{media}", params={"fields": "permalink", "access_token": token}, timeout=60)
    return media, (r.json().get("permalink") if r.ok else None)


def pendientes():
    lista = []
    for carpeta in sorted(COLA.iterdir() if COLA.exists() else []):
        post = leer(carpeta / "post.json")
        if carpeta.is_dir() and post and not carpeta.name.startswith("_"):
            lista.append((dt.datetime.fromisoformat(post["hora"]), carpeta, post))
    return lista


def mover(carpeta, post, **extra):
    post.update(extra)
    destino = PUBLICADAS / carpeta.name
    PUBLICADAS.mkdir(exist_ok=True)
    shutil.move(str(carpeta), destino)
    escribir(destino / "post.json", post)
    return destino


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--comprobar", action="store_true")
    ap.add_argument("--esperar", type=int, default=0,
                    help="si falta poco (minutos) para la siguiente publicación, espera y la publica a su hora")
    a = ap.parse_args()

    token, cuenta = token_ig.obtener()
    print(f"Instagram conectado: @{cuenta.get('username')} ({cuenta['tipo']})")
    if a.comprobar:
        return
    if not config().get("publicar"):
        print("La publicación automática está desactivada (estado/config.json). No publico nada.")
        return

    vencidas = [p for p in pendientes() if p[0] <= ahora()]
    if not vencidas and a.esperar:
        proximas = [p for p in pendientes() if p[0] - ahora() <= dt.timedelta(minutes=a.esperar)]
        if proximas:
            espera = (proximas[0][0] - ahora()).total_seconds()
            print(f"Toca a las {proximas[0][0]:%H:%M}; espero {espera / 60:.0f} minutos")
            time.sleep(max(0, espera) + 5)
            vencidas = [p for p in pendientes() if p[0] <= ahora()]
    if not vencidas:
        print("No toca publicar nada ahora.")
        return
    # Si se acumularon (p. ej. GitHub no lanzó el robot a su hora), solo sale la más reciente
    for hora, carpeta, post in vencidas[:-1]:
        print(f"Me salto {carpeta.name}: se pasó su hora")
        mover(carpeta, post, estado="saltada")
    hora, carpeta, post = vencidas[-1]
    if ahora() - hora > RETRASO_MAX:
        print(f"Me salto {carpeta.name}: lleva más de 6 horas de retraso")
        mover(carpeta, post, estado="saltada")
        return

    print(f"Publicando {carpeta.name}…")
    if post.get("tipo") == "reel":
        media, enlace = publicar_reel(carpeta, post, token, cuenta)
    else:
        media, enlace = publicar_carrusel(carpeta, post, token, cuenta)
    mover(carpeta, post, estado="publicada", media_id=media, enlace=enlace, publicada=ahora().isoformat())
    h = historial()
    h["publicadas"].append({"carpeta": carpeta.name, "fecha": ahora().isoformat(), "enlace": enlace})
    guardar_historial(h)
    print(f"✓ Publicada: {enlace}")


if __name__ == "__main__":
    main()
