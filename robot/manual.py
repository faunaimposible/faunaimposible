"""Modo manual: carruseles y reels escritos y elegidos a mano (sin gastar saldo de la API).

Paso 1 (manual/pedido.json con "paso": "candidatos"): busca fotos (Openverse) y vídeos (Pixabay/Pexels) y deja
hojas de contacto numeradas en manual/salida/candidatos/ para elegir.
Paso 2 ("paso": "montar"): con los textos y las fotos/vídeos elegidos, monta los carruseles y reels en manual/salida/.
"""
import io
import json
import pathlib
import random
import shutil
import sys

from PIL import Image, ImageDraw, ImageFont

from . import fotos
from .comun import RAIZ, ROBOT, escribir, leer  # noqa: F401

MANUAL = RAIZ / "manual"
SALIDA = MANUAL / "salida"
FUENTE = ROBOT / "fuentes"


def _hoja(miniaturas, etiquetas, ruta, ancho=300):
    """Hoja de contacto: miniaturas numeradas (las tiras de vídeo van de 2 en 2, más anchas)."""
    cols = 4 if ancho <= 300 else 2
    ancho = ancho if ancho <= 300 else ancho * 3
    filas = (len(miniaturas) + cols - 1) // cols
    alto = int(ancho * 0.75) if cols == 4 else 270
    hoja = Image.new("RGB", (cols * (ancho + 8), filas * (alto + 40)), "white")
    d = ImageDraw.Draw(hoja)
    for i, (img, et) in enumerate(zip(miniaturas, etiquetas)):
        x, y = (i % cols) * (ancho + 8), (i // cols) * (alto + 40)
        try:
            im = Image.open(io.BytesIO(img)).convert("RGB")
            im.thumbnail((ancho, alto))
            hoja.paste(im, (x + (ancho - im.width) // 2, y))
        except Exception:
            d.rectangle([x, y, x + ancho, y + alto], fill="#ccc")
        d.text((x + 4, y + alto + 4), et, fill="black")
    hoja.save(ruta, "JPEG", quality=82)


def _tira(v):
    """Tres fotogramas (20 %, 50 % y 80 % del vídeo) en una tira, para ver de verdad qué sale."""
    import subprocess, tempfile
    from . import reel
    try:
        with tempfile.TemporaryDirectory() as tmp:
            mp4 = pathlib.Path(tmp) / "v.mp4"
            reel.bajar(v.get("previa") or v["archivo"], mp4)
            dur = max(float(v.get("duration") or 6), 1)
            tira = Image.new("RGB", (480 * 3, 270), "black")
            for j, f in enumerate((0.2, 0.5, 0.8)):
                png = pathlib.Path(tmp) / f"f{j}.jpg"
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{dur * f:.2f}", "-i", str(mp4),
                                "-frames:v", "1", "-vf", "scale=480:270:force_original_aspect_ratio=decrease", str(png)], check=True)
                im = Image.open(png)
                tira.paste(im, (480 * j + (480 - im.width) // 2, (270 - im.height) // 2))
            buf = io.BytesIO()
            tira.save(buf, "JPEG", quality=80)
            return buf.getvalue()
    except Exception as e:
        print(f"    sin fotogramas de {v['id']}: {e}")
        try:
            return reel._sesion.get(v["image"], timeout=60).content
        except Exception:
            return b""


def candidatos(pedido):
    dest = SALIDA / "candidatos"
    dest.mkdir(parents=True, exist_ok=True)
    resumen = {"fotos": {}, "videos": {}}
    for animal in pedido.get("fotos", []):
        cands, vistos = [], set()
        for q in animal["busquedas"]:
            try:
                for c in fotos.buscar(q, n=12, paginas=1):
                    if c["id"] not in vistos:
                        vistos.add(c["id"])
                        cands.append(c)
            except Exception as e:
                print(f"  {q}: {e}")
        cands = cands[:16]
        minis, etiquetas, guardados = [], [], []
        for i, c in enumerate(cands):
            try:
                minis.append(fotos.miniatura(c))
            except Exception:
                minis.append(b"")
            etiquetas.append(f"{i}  {c.get('width')}x{c.get('height')} {c.get('source')}")
            guardados.append(c)
        _hoja(minis, etiquetas, dest / f"foto-{animal['clave']}.jpg")
        resumen["fotos"][animal["clave"]] = guardados
        print(f"fotos {animal['clave']}: {len(guardados)}")
    if pedido.get("videos"):
        from . import reel
        for r in pedido["videos"]:
            cands, vistos = [], set()
            for q in r["busquedas"]:
                try:
                    for v in reel.buscar_videos(q):
                        if v["id"] not in vistos and v.get("duration", 0) >= 4:
                            vistos.add(v["id"])
                            cands.append(v)
                except Exception as e:
                    print(f"  {q}: {e}")
            cands = cands[:20]
            minis = [_tira(v) for v in cands]
            _hoja(minis, [f"{i}  {v['width']}x{v['height']} {v['duration']}s" for i, v in enumerate(cands)],
                  dest / f"video-{r['clave']}.jpg", ancho=480)
            resumen["videos"][r["clave"]] = cands
            print(f"vídeos {r['clave']}: {len(cands)}")
    escribir(dest / "candidatos.json", resumen)


def montar(pedido):
    from .render import render
    resumen = leer(SALIDA / "candidatos" / "candidatos.json")
    for car in pedido.get("carruseles", []):
        carpeta = SALIDA / car["id"]
        shutil.rmtree(carpeta, ignore_errors=True)
        (carpeta / "_fotos").mkdir(parents=True)
        datos = json.loads(json.dumps({"slides": car["slides"]}))
        creditos = []
        for n, s in enumerate(datos["slides"]):
            for campo in ("foto", "miniatura"):
                ref = s.get(campo)
                if not ref:
                    continue
                clave, indice = ref.rsplit(":", 1)
                c = resumen["fotos"][clave][int(indice)]
                ruta = carpeta / "_fotos" / f"{clave}-{indice}.jpg"
                if not ruta.exists():
                    fotos.descargar(c, ruta)
                s[campo] = str(ruta)
                cr = fotos.credito(c)
                if campo == "foto" or not s.get("foto"):
                    s["credito"] = f"Foto: {cr['autor']} / {cr['fuente']}, {cr['licencia']}"
                texto = f"{cr['autor']} ({cr['fuente']}, {cr['licencia']})"
                if texto not in creditos:
                    creditos.append(texto)
        jpgs, no_caben = render(datos, carpeta)
        shutil.rmtree(carpeta / "_fotos")
        caption = car["caption"].strip() + f"\n\nFotos: {'; '.join(creditos)}"
        if car.get("hashtags"):
            caption += "\n\n" + " ".join(car["hashtags"])
        (carpeta / "pie.txt").write_text(caption, encoding="utf-8")
        escribir(carpeta / "post.json", {"tipo": "carrusel", "formato": car.get("formato"), "tema": car.get("tema"),
                                          "caption": caption, "imagenes": [j.name for j in jpgs], "carrusel": car})
        print(f"carrusel {car['id']}: {len(jpgs)} diapositivas; no caben: {no_caben}")
    from . import reel
    musica = leer(ROBOT / "musica.json")["pistas"]
    for r in pedido.get("reels", []):
        carpeta = (SALIDA / r["id"]).resolve()
        shutil.rmtree(carpeta, ignore_errors=True)
        carpeta.mkdir(parents=True)
        clips, autores, bajados = [], [], {}
        for i, capa in enumerate(r["capas"]):
            refs = capa.pop("videos", None) or [capa.pop("video")]
            rutas, nombres = [], []
            for ref in refs:
                clave, indice = ref.rsplit(":", 1)
                v = resumen["videos"][clave][int(indice)]
                if ref not in bajados:
                    bajados[ref] = carpeta / f"_clip{len(bajados) + 1}.mp4"
                    reel.bajar(v["archivo"], bajados[ref])
                rutas.append(bajados[ref])
                if v["autor"] not in nombres:
                    nombres.append(v["autor"])
                if f"{v['autor']} ({v['fuente']})" not in autores:
                    autores.append(f"{v['autor']} ({v['fuente']})")
            clips.append(rutas)
            capa["credito"] = f"Vídeo: {', '.join(nombres)} / Pixabay"
        pista = next((p for p in musica if p["id"] == r.get("musica")), None) or random.choice(musica)
        mp3 = carpeta / "_musica.mp3"
        try:
            reel.bajar(pista["mp3"], mp3)
        except Exception as e:
            print(f"  sin música: {e}")
            mp3, pista = None, None
        if mp3 and r.get("musica_desde"):
            recorte = carpeta / "_musica2.mp3"
            reel.ffmpeg("-ss", r["musica_desde"], "-i", mp3, "-c", "copy", recorte)
            mp3 = recorte
        reel.montar(r["capas"], clips, carpeta, mp3)
        caption = r["caption"].strip() + f"\n\nVídeos: {', '.join(autores)}"
        if pista:
            caption += f"\nMúsica: «{pista['titulo']}», {pista['artista']} (Mixkit)"
        if r.get("hashtags"):
            caption += "\n\n" + " ".join(r["hashtags"])
        (carpeta / "pie.txt").write_text(caption, encoding="utf-8")
        escribir(carpeta / "post.json", {"tipo": "reel", "tema": r.get("tema"), "caption": caption, "video": "reel.mp4",
                                          "portada": "portada.jpg", "musica": pista})
        print(f"reel {r['id']} listo")


if __name__ == "__main__":
    pedido = leer(MANUAL / "pedido.json")
    {"candidatos": candidatos, "montar": montar}[pedido["paso"]](pedido)
    sys.exit(0)
