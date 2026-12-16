"""Convierte un carrusel en JPEG de 1080x1350 con la plantilla."""
import json
import os
import pathlib

from PIL import Image
from playwright.sync_api import sync_playwright

from .comun import ROBOT

PLANTILLA = (ROBOT / "plantilla.html").read_text(encoding="utf-8")


def render(datos, carpeta):
    """datos: {"slides": [...]} con rutas de foto absolutas.
    Devuelve (lista de JPEG, números de diapositiva que no caben)."""
    carpeta = pathlib.Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    copia = json.loads(json.dumps(datos))
    for sl in copia["slides"]:
        for k in ("foto", "miniatura"):
            if sl.get(k):
                sl[k] = pathlib.Path(sl[k]).resolve().as_uri()
    html = (PLANTILLA.replace("{{FONTS}}", (ROBOT / "fuentes").as_uri())
            .replace("{{DATA}}", json.dumps(copia, ensure_ascii=False)))
    tmp = carpeta / "_render.html"
    tmp.write_text(html, encoding="utf-8")
    jpgs, no_caben = [], []
    with sync_playwright() as p:
        opciones = {"args": ["--allow-file-access-from-files"]}
        if os.environ.get("CHROME_PATH"):
            opciones["executable_path"] = os.environ["CHROME_PATH"]
        nav = p.chromium.launch(**opciones)
        pag = nav.new_page(viewport={"width": 1200, "height": 1500}, device_scale_factor=1)
        pag.goto(tmp.as_uri())
        pag.wait_for_selector("body[data-listo='1']", timeout=60000)
        error = pag.evaluate("document.body.dataset.error || ''")
        if error:
            nav.close()
            raise RuntimeError(error)
        for i in range(len(copia["slides"])):
            el = pag.locator(f"#s{i + 1}")
            png = carpeta / f"_{i + 1:02d}.png"
            el.screenshot(path=str(png))
            if el.evaluate("e => e.dataset.desborda") == "1":
                no_caben.append(i + 1)
            jpg = carpeta / f"{i + 1:02d}.jpg"
            Image.open(png).convert("RGB").save(jpg, "JPEG", quality=92)
            png.unlink()
            jpgs.append(jpg)
        nav.close()
    tmp.unlink()
    return jpgs, no_caben
