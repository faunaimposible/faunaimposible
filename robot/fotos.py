"""Busca fotos con licencia libre en Openverse, deja que la IA elija las
buenas y las descarga con sus créditos."""
import base64
import re
import io
import time
import urllib.parse

import requests
from PIL import Image

from . import ia

API = "https://api.openverse.org/v1/images/"
UA = "FaunaImposible/1.0 (+https://github.com/faunaimposible/faunaimposible; faunaimposible@outlook.es)"
FUENTES = {"flickr": "Flickr", "inaturalist": "iNaturalist", "wikimedia": "Wikimedia Commons"}
_sesion = requests.Session()
_sesion.headers["User-Agent"] = UA


def _get(url, **kw):
    for i in range(5):
        r = _sesion.get(url, timeout=60, **kw)
        if r.status_code in (429, 502, 503, 504):
            time.sleep(15 * (i + 1))
            continue
        r.raise_for_status()
        time.sleep(0.7)  # sin prisas: Openverse es un servicio gratuito
        return r
    raise RuntimeError(f"No responde: {url}")


def buscar(consulta, n=6, excluir=(), paginas=1):
    """Fotos candidatas, de más a menos relevantes, con tamaño decente."""
    res = []
    for pagina in range(1, paginas + 1):
        params = {"q": consulta, "license": "by,cc0,pdm", "page_size": "20", "mature": "false", "page": str(pagina)}
        datos = _get(API + "?" + urllib.parse.urlencode(params)).json()
        res += datos.get("results", [])
        if pagina >= (datos.get("page_count") or 1):
            break
    buenas = []
    for r in res:
        w, h = r.get("width") or 0, r.get("height") or 0
        if r.get("source") == "wikimedia" or r["id"] in excluir:  # el proxy de miniaturas falla con Wikimedia
            continue
        if min(w, h) < 600 and (w or h):
            continue
        buenas.append(r)
    return buenas[:n]


def _pequena(url):
    """Versión pequeña de la foto directamente en su web (no gasta peticiones de Openverse)."""
    if not url:
        return None
    if "staticflickr.com" in url:
        return re.sub(r"(_[a-z])?\.(jpg|jpeg|png)$", r"_z.\2", url)       # 640 px
    if "inaturalist" in url and "/original." in url:
        return url.replace("/original.", "/medium.")                        # 500 px
    return None


def _imagen(url):
    r = _sesion.get(url, timeout=60)
    r.raise_for_status()
    im = Image.open(io.BytesIO(r.content))
    im.load()
    return im


def miniatura(c):
    """JPEG pequeño (máx. 640 px) para que la IA vea la foto."""
    intentos = [_pequena(c.get("url")), c.get("url"), f"{API}{c['id']}/thumb/"]
    ultimo = None
    for url in intentos:
        if not url:
            continue
        try:
            im = _imagen(url).convert("RGB")
            im.thumbnail((640, 640))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=85)
            return buf.getvalue()
        except ia.SinSaldo:
            raise
        except Exception as e:
            ultimo = e
    raise RuntimeError(f"ninguna versión de la foto se puede abrir ({ultimo})")


def licencia(c):
    lic, ver = (c.get("license") or "").lower(), c.get("license_version") or ""
    if lic == "cc0":
        return "CC0"
    if lic == "pdm":
        return "dominio público"
    return f"CC {lic.upper()} {ver}".strip()


def credito(c):
    autor = " ".join((c.get("creator") or "autor desconocido").split())[:60]
    return {"autor": autor, "licencia": licencia(c),
            "fuente": FUENTES.get(c.get("source") or c.get("provider"), (c.get("source") or "").title()),
            "pagina": c.get("foreign_landing_url") or "", "titulo": c.get("title") or "", "openverse": c["id"]}


SISTEMA_FOTOS = """Eres el editor gráfico de una cuenta de Instagram de curiosidades de animales.
Eliges fotos reales para carruseles verticales (1080x1350). Solo apruebas una foto si:
- Se ve con claridad el animal pedido y es el protagonista (no diminuto en un rincón).
- Está vivo: nada de animales disecados, en museo, en frascos, muertos o despiezados.
  (Una micrografía vale si el animal es microscópico.)
- Es una fotografía real y nítida, bien expuesta. Nada de dibujos, montajes, collages, capturas,
  textos, logos o marcas de agua.
- No salen personas en primer plano ni manos sujetando al animal (salvo que sea inevitable por su tamaño
  y quede bien).
- Puede recortarse a vertical 4:5 sin perder al animal.
Prefiere las fotos que enseñan de cerca lo raro o sorprendente del animal (sus colmillos, su dedo, sus ojos,
lo que hace) y que impactan a primera vista: esas son las de nota alta.
No apruebes fotos borrosas, muy oscuras o con el animal lejos o tapado.
Respondes solo con JSON."""


def elegir(especie, candidatos, cuantas=1, ideal=""):
    """Devuelve [(candidato, descripcion, foco, nota)] con las mejores fotos aprobadas."""
    if not candidatos:
        return []
    contenido = [{"type": "text", "text": f"Animal: {especie}.\n"
                  + (f"Foto ideal: {ideal}.\n" if ideal else "")
                  + f"Elige hasta {cuantas} foto(s) aprobadas, de mejor a peor"
                  + (", lo más variadas posible entre sí (no casi iguales)" if cuantas > 1 else "")
                  + ". Si ninguna cumple, devuelve la lista vacía.\n"}]
    usados = []
    for i, c in enumerate(candidatos):
        try:
            img = miniatura(c)
        except ia.SinSaldo:
            raise
        except Exception as e:
            print(f"    sin miniatura {c['id']}: {e}")
            continue
        usados.append(i)
        contenido.append({"type": "text", "text": f"Foto {i}: «{(c.get('title') or '')[:80]}» ({c.get('width')}x{c.get('height')} px)"})
        contenido.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                       "data": base64.b64encode(img).decode()}})
    if not usados:
        return []
    contenido.append({"type": "text", "text":
        'Responde con JSON así: {"elegidas": [{"foto": 3, "nota": 8, "describe": "qué se ve, en una frase en español", '
        '"foco": [50, 40]}]}. "nota" es la calidad de 1 a 10 como foto de Instagram (10 = espectacular; por debajo '
        'de 5 no la elijas). "foco" es el punto de interés (normalmente la cabeza u ojos) en % de ancho y alto '
        'de la foto, para encuadrarla.'})
    datos = ia.pedir_json(SISTEMA_FOTOS, contenido, modelo=ia.VISTA, max_tokens=4000)
    salida = []
    elegidas = datos.get("elegidas", [])
    print(f"    la IA aprueba {len(elegidas)}: " + ", ".join(f"foto {e.get('foto')} nota {e.get('nota')}" for e in elegidas))
    for e in elegidas[:cuantas]:
        i = e.get("foto")
        try:
            i = int(i)
            nota = float(str(e.get("nota", 7)).split("/")[0].replace(",", "."))
        except (TypeError, ValueError):
            continue
        if i in usados and nota >= 5:
            foco = e.get("foco") or [50, 45]
            salida.append((candidatos[i], e.get("describe", ""), [int(foco[0]), int(foco[1])], round(nota)))
    return salida


def descargar(c, destino):
    """Guarda la foto a tamaño completo como JPEG. Devuelve (ancho, alto)."""
    intentos = [c.get("url"), f"{API}{c['id']}/thumb/?full_size=true"]
    for url in intentos:
        if not url:
            continue
        try:
            datos = _get(url).content
            im = Image.open(io.BytesIO(datos))
            im.load()
            im = im.convert("RGB")
            if max(im.size) > 2400:
                im.thumbnail((2400, 2400))
            if min(im.size) < 500:
                continue
            im.save(destino, "JPEG", quality=92)
            return im.size
        except ia.SinSaldo:
            raise
        except Exception as e:
            print(f"    no se pudo bajar {url}: {e}")
    raise RuntimeError(f"No se pudo descargar la foto {c['id']}")


def encuadrar(rutas, disponibles):
    """Revisión final con el modelo bueno: dónde está la cabeza del animal en cada foto elegida."""
    contenido = [{"type": "text", "text": "Para cada foto, localiza al animal y su cabeza (u ojos)."}]
    claves = list(rutas)
    for i, k in enumerate(claves):
        im = Image.open(rutas[k]).convert("RGB")
        im.thumbnail((900, 900))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
        contenido.append({"type": "text", "text": f"Foto {i} ({disponibles[k]['especie']}):"})
        contenido.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                       "data": base64.b64encode(buf.getvalue()).decode()}})
    contenido.append({"type": "text", "text":
        'Responde solo con JSON: {"fotos": [{"foto": 0, "cabeza": [x, y], "nota": 8}]}, donde "cabeza" es la '
        'posición de la cabeza u ojos del animal en % del ancho y del alto de la foto (0,0 = arriba a la '
        'izquierda), y "nota" su calidad de 1 a 10 como foto de Instagram: menos de 6 si no se reconoce bien al '
        'animal (solo se ve pelo, una parte suelta, está lejos, borroso u oscuro).'})
    notas = {}
    try:
        datos = ia.pedir_json("Eres editor gráfico exigente. Respondes solo con JSON.", contenido, max_tokens=3000)
    except ia.SinSaldo:
        raise
    except Exception as e:
        print(f"  no se pudo revisar el encuadre: {e}")
        return notas
    for f in datos.get("fotos", []):
        try:
            k = claves[int(f["foto"])]
            x, y = (max(0, min(100, int(round(float(v))))) for v in f["cabeza"])
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        disponibles[k]["foco"] = [x, y]
        try:
            notas[k] = float(f.get("nota"))
        except (TypeError, ValueError):
            pass
        print(f"  encuadre {k}: cabeza en {x}%,{y}% (nota {f.get('nota')})")
    return notas
