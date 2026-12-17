"""Crea un reel vertical (1080x1920, ~23 s) con vídeos libres de Pixabay (o Pexels), textos con gancho y música de Mixkit."""
import base64
import io
import json
import os
import pathlib
import random
import shutil
import subprocess

import requests
from PIL import Image
from playwright.sync_api import sync_playwright

from . import ia
from .comun import ROBOT, leer

PEXELS = "https://api.pexels.com/v1/videos/search"
MUSICA = leer(ROBOT / "musica.json")
DURACIONES = {"gancho": 2.4, "paso": 2.8, "cierre": 2.8}   # ritmo rápido: reels de 12-15 s retienen más
_sesion = requests.Session()
_sesion.headers["User-Agent"] = "FaunaImposible/1.0 (+https://github.com/faunaimposible/faunaimposible)"


# ---------------------------------------------------------------- guion

GUION = """Escribes reels de 13-15 segundos para @faunaimposible (Fauna Imposible), cuenta de Instagram en español de
España sobre animales sorprendentes, para público general. El vídeo enseña al animal y los textos aparecen encima,
palabra a palabra, con cortes rápidos.

Reglas:
- El GANCHO (primeros 2 segundos) decide si la gente se queda: una frase corta que choca, intriga o reta
  ("Es un animal muy curioso" NO; "Su corazón late 1.200 veces por minuto" SÍ). Máx 45 caracteres.
- UNA SOLA IDEA por reel: los 3 pasos y el cierre desarrollan lo que promete el gancho y van a más, como una historia.
  Nada de datos sueltos sobre otros temas del animal (si el gancho habla del color, todo va del color).
- 3 PASOS, cada uno un dato sorprendente y verificado, contado con chispa. Máx 50 caracteres cada uno: se leen en
  menos de 3 segundos. Guarda el más fuerte para el último.
- CIERRE: un último dato que remate o dé la vuelta a todo ("Y aun así vive solo 1 o 2 años.", máx 55 caracteres)
  y un "cta" corto (máx 32), p. ej. "Síguenos para más rarezas".
- En el gancho, cada paso y el cierre, marca entre asteriscos (*así*) el dato que más destaca: una cifra o la palabra
  más fuerte, máx 4 palabras. Sale en color.
- Solo datos aceptados por la ciencia; si una cifra varía, la prudente. Nada de relleno.
- Para cada paso, "busqueda": 2-4 palabras en INGLÉS para buscar un vídeo de stock que lo ilustre
  (p. ej. "octopus camouflage", "octopus close up"). El animal siempre en la búsqueda.
- "busquedas": 3 búsquedas generales en inglés del animal para tener más vídeos.
- Caption para Instagram: primera línea con gancho, luego los datos con algo más de detalle, una pregunta y
  "Fuentes: ..." con 2-3 fuentes reales. Máx 1200 caracteres, sin hashtags (van en "hashtags", 4-6, sin tildes).
Respondes solo con JSON válido."""


def guion(tema):
    return ia.pedir_json(GUION, f"""Animal del reel: {tema}
Devuelve SOLO este JSON:
{{"gancho": "...", "pasos": [{{"texto": "...", "busqueda": "..."}}, x3], "cierre": "...", "cta": "...",
 "busquedas": ["...", "...", "..."], "caption": "...", "hashtags": ["#..."]}}""", max_tokens=8000, buscar=1)


# ---------------------------------------------------------------- vídeos

PIXABAY = "https://pixabay.com/api/videos/"


def pexels(consulta, orientacion=None, n=15):
    params = {"query": consulta, "per_page": n, "size": "medium"}
    if orientacion:
        params["orientation"] = orientacion
    r = _sesion.get(PEXELS, params=params, headers={"Authorization": os.environ["PEXELS_API_KEY"]}, timeout=60)
    r.raise_for_status()
    salida = []
    for v in r.json().get("videos", []):
        f = archivo_pexels(v)
        if f:
            salida.append({"id": f"pexels-{v['id']}", "width": f["width"], "height": f["height"], "duration": v.get("duration", 0),
                           "image": v["image"], "autor": v["user"]["name"], "fuente": "Pexels", "url": v["url"], "archivo": f["link"]})
    return salida


def archivo_pexels(v):
    """El MP4 más ligero que siga siendo nítido en vertical."""
    mp4 = [f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4" and f.get("width") and f.get("height")]
    validos = [f for f in mp4 if (f["height"] >= 1700 if f["height"] > f["width"] else f["height"] >= 1080)]
    return min(validos, key=lambda f: f["width"] * f["height"]) if validos else None


def pixabay(consulta, orientacion=None, n=20):
    if orientacion:  # Pixabay no filtra por orientación: una sola búsqueda basta
        return []
    r = _sesion.get(PIXABAY, params={"key": os.environ["PIXABAY_API_KEY"], "q": consulta, "per_page": n,
                                    "safesearch": "true", "video_type": "film"}, timeout=60)
    r.raise_for_status()
    salida = []
    for v in r.json().get("hits", []):
        tamanos = [t for t in (v.get("videos") or {}).values() if t.get("url") and t.get("height")]
        validos = [t for t in tamanos if (t["height"] >= 1700 if t["height"] > t["width"] else t["height"] >= 1080)]
        if not validos:
            continue
        f = min(validos, key=lambda t: t["width"] * t["height"])
        imagen = next((t.get("thumbnail") for t in tamanos if t.get("thumbnail")), None) \
            or (f"https://i.vimeocdn.com/video/{v['picture_id']}_640x360.jpg" if v.get("picture_id") else None)
        if not imagen:
            continue
        previa = min(tamanos, key=lambda t: t["width"] * t["height"])["url"]
        salida.append({"id": f"pixabay-{v['id']}", "width": f["width"], "height": f["height"], "duration": v.get("duration", 0),
                       "image": imagen, "autor": v.get("user", "Pixabay"), "fuente": "Pixabay", "url": v.get("pageURL"),
                       "archivo": f["url"], "previa": previa})
    return salida


def buscar_videos(consulta, orientacion=None):
    if os.environ.get("PIXABAY_API_KEY"):
        return pixabay(consulta, orientacion)
    return pexels(consulta, orientacion, n=10)


def candidatos(g):
    vistos, lista = set(), []
    consultas = [p["busqueda"] for p in g["pasos"]] + g.get("busquedas", [])
    for q in consultas:
        for orient in ("portrait", None):
            try:
                for v in buscar_videos(q, orient):
                    if v["id"] in vistos or v.get("duration", 0) < 5:
                        continue
                    vistos.add(v["id"])
                    lista.append(v)
            except ia.SinSaldo:
                raise
            except Exception as e:
                print(f"    la búsqueda de vídeos falló con «{q}»: {e}")
    return lista


def miniatura(v):
    r = _sesion.get(v["image"], timeout=60)
    r.raise_for_status()
    im = Image.open(io.BytesIO(r.content)).convert("RGB")
    im.thumbnail((480, 480))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=80)
    return buf.getvalue()


def elegir_clips(tema, g, cands):
    """La IA elige 2 planos por momento (cortes rápidos) y dónde está el animal en cada vídeo.
    Devuelve, por momento, una lista de (vídeo, x) donde x es la posición horizontal del animal (0-1)."""
    momentos = [("gancho", g["gancho"])] + [(f"paso {i + 1}", p["texto"]) for i, p in enumerate(g["pasos"])] + [("cierre", g["cierre"])]
    contenido = [{"type": "text", "text": f"Reel sobre: {tema}. Estos son vídeos candidatos (fotograma de cada uno)."}]
    usados = []
    for i, v in enumerate(cands[:20]):
        try:
            img = miniatura(v)
        except Exception:
            continue
        usados.append(i)
        contenido.append({"type": "text", "text": f"Vídeo {i} ({v['width']}x{v['height']}, {v['duration']} s):"})
        contenido.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(img).decode()}})
    lineas = "\n".join(f"- {m}: «{t}»" for m, t in momentos)
    contenido.append({"type": "text", "text": f"""Elige 2 planos para cada momento (el reel corta cada segundo y medio):
{lineas}
Reglas: el animal correcto tiene que verse claro y bonito; nada de personas en primer plano, textos ni marcas de
agua; si un vídeo no es del animal pedido, no lo uses. Usa vídeos distintos siempre que puedas; los dos del gancho, los
más espectaculares. El vídeo se recorta en vertical: indica en "x" dónde está el animal en horizontal
(0 = borde izquierdo, 0.5 = centro, 1 = borde derecho).
Responde solo con JSON: {{"planos": [[{{"video": i, "x": 0.5}}, {{"video": j, "x": 0.4}}], ... un par por momento, en orden]}}"""})
    datos = ia.pedir_json("Eres editor de vídeo de una cuenta de naturaleza. Respondes solo con JSON.", contenido,
                          modelo=ia.ESCRITOR, max_tokens=3000)
    salida, todos = [], set()
    for par in (datos.get("planos") or [])[:len(momentos)]:
        buenos = [(cands[p["video"]], min(max(float(p.get("x", 0.5)), 0), 1)) for p in (par or [])
                  if isinstance(p, dict) and p.get("video") in usados]
        if buenos:
            salida.append(buenos[:2])
            todos.update(v["id"] for v, _ in buenos)
    if len(todos) < 4 or not salida:
        raise RuntimeError(f"No hay vídeos buenos suficientes de {tema}")
    while len(salida) < len(momentos):   # si faltan, se repiten los primeros
        salida.append(salida[len(salida) % len(salida)])
    return salida


def bajar(url, destino):
    with _sesion.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(destino, "wb") as f:
            for trozo in r.iter_content(1 << 20):
                f.write(trozo)


# ---------------------------------------------------------------- montaje

def capas_png(capas, carpeta):
    """Pinta los textos como PNG transparentes. Devuelve, por cada capa, la lista de estados
    (el texto aparece palabra a palabra; el gancho, entero desde el primer fotograma)."""
    html = ((ROBOT / "reel.html").read_text(encoding="utf-8")
            .replace("{{FONTS}}", (ROBOT / "fuentes").as_uri())
            .replace("{{DATA}}", json.dumps({"capas": capas}, ensure_ascii=False)))
    tmp = carpeta / "_capas.html"
    tmp.write_text(html, encoding="utf-8")
    por_capa = [[] for _ in capas]
    with sync_playwright() as p:
        opciones = {"executable_path": os.environ["CHROME_PATH"]} if os.environ.get("CHROME_PATH") else {}
        nav = p.chromium.launch(**opciones)
        pag = nav.new_page(viewport={"width": 1080, "height": 1920})
        pag.goto(tmp.as_uri())
        pag.wait_for_selector("body[data-listo='1']", timeout=60000)
        for j, e in enumerate(pag.evaluate("window.ESTADOS")):
            ruta = carpeta / f"_capa{e['capa'] + 1}-{e['visibles']:02d}.png"
            pag.locator(f"#e{j}").screenshot(path=str(ruta), omit_background=True)
            por_capa[e["capa"]].append(ruta)
        nav.close()
    tmp.unlink()
    return por_capa


def ffmpeg(*args):
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *map(str, args)], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"ffmpeg falló: {r.stderr[-800:]}")


def _plano(n, x, z0, z1, frames):
    """Encuadre vertical con un zoom lento (se amplía antes para que el zoom no tiemble)."""
    return (f"[{n}:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920:(iw-1080)*{x}:(ih-1920)/2,"
            f"setsar=1,fps=30,scale=2160:3840:flags=bilinear,"
            f"zoompan=z='{z0}+({z1 - z0:.3f})*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30,"
            f"setsar=1,format=yuv420p")


def montar(capas, clips, carpeta, musica=None):
    """capas: textos (gancho, pasos, cierre). clips: por cada capa, un vídeo o una lista de vídeos (planos).
    Cada capa puede llevar "planos": [{"x": 0-1, "inicio": s}, ...] con el encuadre de cada vídeo."""
    carpeta = pathlib.Path(carpeta).resolve()
    estados = capas_png(capas, carpeta)
    tramos, zoom_n = [], 0
    for i, (capa, clip, pngs) in enumerate(zip(capas, clips, estados)):
        dur = capa.get("dur") or DURACIONES[capa["tipo"]]
        rutas = list(clip) if isinstance(clip, (list, tuple)) else [clip]
        planos = capa.get("planos") or [{"x": capa.get("x", 0.5), "inicio": capa.get("inicio")}]
        planos = (planos * len(rutas))[:len(rutas)]
        d_plano = dur / len(rutas)
        frames = round(d_plano * 30)
        entradas, filtros = [], []
        for n, (ruta, pl) in enumerate(zip(rutas, planos)):
            total = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(ruta)],
                                         capture_output=True, text=True).stdout.strip() or 0)
            inicio = pl.get("inicio")
            if inicio is None:
                inicio = 0.4 if total > d_plano + 1 else 0
            if total and inicio + d_plano > total - 0.1:   # que no se salga del vídeo
                inicio = max(0, total - d_plano - 0.2)
            entradas += ["-ss", inicio, "-t", f"{d_plano + 0.2:.2f}", "-i", ruta]
            z0, z1 = (1.0, 1.12) if zoom_n % 2 == 0 else (1.12, 1.0)   # un plano se acerca, el siguiente se aleja
            zoom_n += 1
            filtros.append(_plano(n, pl.get("x", 0.5), z0, z1, frames) + f",trim=end_frame={frames},setpts=PTS-STARTPTS[p{n}]")
        filtros.append("".join(f"[p{n}]" for n in range(len(rutas))) + f"concat=n={len(rutas)}:v=1:a=0[f0]")
        # el texto: un estado por palabra que aparece
        k = len(pngs)
        paso = min(0.15, 0.45 * dur / max(k, 1))
        tiempos = [0.0] if capa["tipo"] == "gancho" else [0.06 + j * paso for j in range(k)]
        base = len(rutas)
        for j, png in enumerate(pngs):
            entradas += ["-loop", "1", "-t", f"{dur:.2f}", "-i", png]
            hasta = f"*lt(t,{tiempos[j + 1]:.3f})" if j + 1 < k else ""
            filtros.append(f"[{base + j}:v]format=rgba[o{j}];[f{j}][o{j}]overlay=0:0:enable='gte(t,{tiempos[j]:.3f}){hasta}'[f{j + 1}]")
        filtros.append(f"[f{k}]format=yuv420p[s]")
        tramo = carpeta / f"_tramo{i + 1}.mp4"
        ffmpeg(*entradas, "-filter_complex", ";".join(filtros), "-map", "[s]", "-an", "-t", f"{dur:.2f}",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", "30", tramo)
        tramos.append(tramo)
    lista = carpeta / "_lista.txt"
    lista.write_text("".join(f"file '{t.name}'\n" for t in tramos))
    mudo = carpeta / "_mudo.mp4"
    ffmpeg("-f", "concat", "-safe", "0", "-i", lista, "-c", "copy", mudo)
    total = sum(c.get("dur") or DURACIONES[c["tipo"]] for c in capas)
    salida = carpeta / "reel.mp4"
    video = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-maxrate", "7M", "-bufsize", "14M",
             "-pix_fmt", "yuv420p", "-profile:v", "high"]
    if musica:
        ffmpeg("-i", mudo, "-i", musica, "-filter_complex",
               f"[1:a]atrim=0:{total},asetpts=PTS-STARTPTS,afade=t=in:d=0.5,afade=t=out:st={total - 1.8:.2f}:d=1.8,volume=0.9[a]",
               "-map", "0:v", "-map", "[a]", *video, "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
               "-t", total, "-movflags", "+faststart", salida)
    else:
        ffmpeg("-i", mudo, "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v", "-map", "1:a", *video,
               "-c:a", "aac", "-b:a", "128k", "-t", total, "-movflags", "+faststart", salida)
    # portada: un fotograma del gancho con su texto
    ffmpeg("-ss", 1.2, "-i", tramos[0], "-frames:v", "1", "-q:v", "3", carpeta / "portada.jpg")
    for f in carpeta.glob("_*"):
        f.unlink()
    return salida


def elegir_musica(usadas):
    pistas = [p for p in MUSICA["pistas"] if p["id"] not in usadas] or MUSICA["pistas"]
    return random.choice(pistas)


# ---------------------------------------------------------------- todo junto

def crear_reel(tema, h, carpeta):
    carpeta.mkdir(parents=True, exist_ok=True)
    print(f"→ reel: {tema}")
    g = guion(tema)
    cands = candidatos(g)
    print(f"  {len(cands)} vídeos candidatos")
    elegidos = elegir_clips(tema, g, cands)
    clips, bajados = [], {}
    for planos in elegidos:
        rutas = []
        for v, _ in planos:
            if v["id"] not in bajados:
                bajados[v["id"]] = carpeta / f"_clip{len(bajados) + 1}.mp4"
                bajar(v["archivo"], bajados[v["id"]])
            rutas.append(bajados[v["id"]])
        clips.append(rutas)
    n = len(g["pasos"])
    capas = [{"tipo": "gancho", "texto": g["gancho"]}]
    capas += [{"tipo": "paso", "texto": p["texto"], "num": f"{i + 1}/{n}"} for i, p in enumerate(g["pasos"])]
    capas += [{"tipo": "cierre", "texto": g["cierre"], "cta": g.get("cta") or "Síguenos para más rarezas"}]
    vistos = {}
    for c, planos in zip(capas, elegidos):
        c["planos"] = []
        for v, x in planos:
            # si un vídeo se repite, el segundo plano empieza más adelante para que no se vea igual
            vistos[v["id"]] = vistos.get(v["id"], -1) + 1
            c["planos"].append({"x": x, "inicio": 0.4 + (vistos[v["id"]] % 3) * float(v.get("duration") or 0) / 3})
        nombres = list(dict.fromkeys(v["autor"] for v, _ in planos))
        c["credito"] = f"Vídeo: {', '.join(nombres)} / {planos[0][0]['fuente']}"
    pista = elegir_musica(set(h.get("musica", [])))
    musica = carpeta / "_musica.mp3"
    try:
        bajar(pista["mp3"], musica)
    except ia.SinSaldo:
        raise
    except Exception as e:
        print(f"  sin música ({e})")
        musica, pista = None, None
    montar(capas, clips, carpeta, musica)
    autores = []
    for planos in elegidos:
        for v, _ in planos:
            if f"{v['autor']} ({v['fuente']})" not in autores:
                autores.append(f"{v['autor']} ({v['fuente']})")
    tags = " ".join(t if t.startswith("#") else "#" + t for t in (g.get("hashtags") or [])[:6])
    caption = g["caption"].strip() + f"\n\nVídeos: {', '.join(autores)}"
    if pista:
        caption += f"\nMúsica: «{pista['titulo']}», {pista['artista']} (Mixkit)"
    caption += f"\n\n{tags}" if tags else ""
    (carpeta / "pie.txt").write_text(caption, encoding="utf-8")
    return {"tipo": "reel", "formato": "reel", "tema": tema, "caption": caption, "video": "reel.mp4",
            "portada": "portada.jpg", "guion": g, "musica": pista,
            "videos": [{"id": v["id"], "autor": v["autor"], "fuente": v["fuente"], "url": v["url"]} for planos in elegidos for v, _ in planos]}
