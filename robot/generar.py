"""Crea los carruseles del día y los deja en la cola, listos para publicar.

Uso:
  python -m robot.generar                 # crea los que falten para hoy
  python -m robot.generar --fecha 2026-12-20
  python -m robot.generar --prueba top5 afondo conductas   # pruebas en prueba/salida, sin tocar nada
"""
import argparse
import datetime as dt
import json
import re
import shutil
import sys
import traceback
import unicodedata

from . import fotos, ia
from .comun import (COLA, HORAS, MADRID, PRUEBA, PUBLICADAS, REEL_DIAS, REEL_HORA, ROBOT, ahora, escribir,
                    formato_de, guardar_historial, historial, leer)
from .render import render

TEMAS = leer(ROBOT / "temas.json")
EJEMPLOS = {f: (ROBOT / "ejemplos" / f"{f}.json").read_text(encoding="utf-8") for f in ("top5", "conductas", "afondo")}

# ---------------------------------------------------------------- textos para la IA

ESTILO = """Escribes carruseles para @faunaimposible (Fauna Imposible), una cuenta de Instagram en español de España
sobre animales raros y conductas animales sorprendentes, para público general.

Estilo (lo más importante: que enganche y den ganas de seguir deslizando):
- Cuenta, no enumeres. Cada diapositiva abre con un GANCHO: una frase corta que sorprende, choca o plantea un
  misterio ("Escucha a su comida a través de la madera."). Luego el texto lo resuelve con un dato concreto.
- Cada gancho lleva un DATO QUE DESTAQUE: una cifra que impresione ("a 100 °C", "10 meses", "1,5 metros") o, si no
  hay cifra, la palabra más fuerte. Márcalo entre asteriscos (*así*): sale en color. Uno por frase, máx 4 palabras.
  Los ganchos de los elementos, máx 48 caracteres: la foto tiene que verse.
- Haz los datos visuales con comparaciones cotidianas ("golpea tan rápido como una bala de pistola",
  "pesa lo mismo que un clip").
- Crea curiosidad: insinúa antes de explicar, deja pequeñas preguntas abiertas y guarda lo mejor para el final.
- Prohibido el relleno y lo obvio ("es un animal muy curioso", "vive en la naturaleza", "es único").
- Frases cortas, tono cercano y con chispa, sin tecnicismos ni tono académico. Tutea.
- Intriga: la portada promete algo y el carrusel lo cumple; lo más fuerte va al final.
- Solo datos verificados y aceptados por la ciencia. Si una cifra varía, da la prudente ("hasta", "unos").
  Nada de mitos virales sin confirmar. Si no estás seguro de algo, no lo digas.
- Ortografía perfecta. Números en formato español (1,40 m; 25.000).
- Sin emojis en las diapositivas. En el pie de foto, como mucho uno o dos.
- Fuentes: cita solo instituciones o estudios reales que hayas comprobado.
Respondes solo con JSON válido."""

REGLAS = {
    "top5": """Formato TOP 5 (exactamente 7 diapositivas):
1. {"tipo":"portada","titulo": máx 55 caracteres, empieza por "5 ...","sub": máx 75 caracteres y TERMINA con "El número 1 te va a sorprender.","foto": clave}
   La foto de portada NO puede ser del animal número 1 (no destripes la sorpresa).
   La portada y el número 1 son lo que más se ve: usa para ellos las fotos de más calidad (8/10 o más si las hay).
2-6. {"tipo":"item","num":"5".."1","nombre": nombre común (máx 26),"latin": nombre científico,"gancho": frase que sorprenda o intrigue (máx 55 caracteres),"cuerpo": 70-115 caracteres que lo explica,"foto": clave}
   Orden del 5 al 1; el 1 es el más sorprendente. El texto debe ser corto: la foto es la protagonista.
7. {"tipo":"cierre","titulo": pregunta que invite a comentar (máx 32),"items":[["5","nombre corto"],...,["1","..."]],"cta": invitación a guardar o compartir (máx 70)}""",
    "conductas": """Formato CONDUCTAS (exactamente 7 diapositivas):
1. {"tipo":"portada","titulo": máx 55 caracteres, empieza por "5 ...","sub": máx 75 caracteres y TERMINA con "La número 1 te va a sorprender." o "El número 1 te va a sorprender.","foto": clave}
   La foto de portada NO puede ser del animal número 1.
   La portada y el número 1 son lo que más se ve: usa para ellos las fotos de más calidad (8/10 o más si las hay).
2-6. {"tipo":"item","num":"5".."1","nombre": el animal (máx 26),"latin": nombre científico,"gancho": la conducta contada como algo que cuesta creer (máx 55 caracteres),"cuerpo": 70-115 caracteres que la explica,"foto": clave}
   Orden del 5 al 1; la 1 es la más sorprendente. El texto debe ser corto: la foto es la protagonista.
7. {"tipo":"cierre","titulo": pregunta que invite a comentar (máx 32),"items":[["5","resumen de la conducta en 2-5 palabras"],...],"cta": máx 70}""",
    "afondo": """Formato UN ANIMAL A FONDO (de 6 a 8 diapositivas, según las fotos que haya):
1. {"tipo":"portada","titulo": gancho intrigante de máx 40 caracteres,"sub": máx 90 caracteres,"foto": clave}
2. {"tipo":"foto","titulo": gancho que presente al animal (máx 40 caracteres),"cuerpo": 80-130 caracteres,"foto": clave}
3-6. Mezcla de:
   {"tipo":"foto","titulo": gancho que sorprenda o intrigue (máx 40 caracteres),"cuerpo": 80-130 caracteres que lo resuelve,"foto": clave}
   {"tipo":"dato","cifra": número corto (máx 6 caracteres, p. ej. "8", "120", "1,40"),"etiqueta": máx 32,"cuerpo": máx 170,"miniatura": clave opcional}
   (1 o 2 diapositivas "dato"; las "dato" no llevan foto de fondo. Con pocas fotos, usa 2 "dato".)
Última. {"tipo":"cierre","titulo":"En resumen","items":[["dato corto","explicación breve"]] (3 items, el primer elemento máx 12 caracteres),"cta": máx 70}
Cada diapositiva con foto usa una foto distinta, y su texto debe cuadrar con lo que se ve en ella.""",
}

PIE = """El pie de foto ("caption") sigue la estructura del ejemplo. La primera línea es lo único que se ve antes del
"más": tiene que enganchar (una pregunta o un dato que choque). Luego cuenta cada punto con más detalle y algún
dato extra que no esté en las diapositivas (premia al que lee), una pregunta o invitación final y una
línea "Fuentes: ..." con 2 a 4 fuentes reales. Máx 1600 caracteres. NO pongas hashtags ni créditos de fotos en el
caption: los hashtags van aparte en "hashtags" (entre 4 y 6, en minúsculas, sin tildes)."""


def _fotos_para_prompt(disponibles):
    lineas = []
    for clave, f in disponibles.items():
        lineas.append(f'- "{clave}": {f["especie"]} — {f["describe"]} (calidad {f.get("nota", "?")}/10)')
    return "\n".join(lineas)


def escribir_carrusel(formato, tema, disponibles):
    contenido = f"""Tema: {tema}
{REGLAS[formato]}

Fotos disponibles (usa estas claves exactas en "foto"/"miniatura"; cada foto solo una vez como fondo):
{_fotos_para_prompt(disponibles)}

{PIE}

Ejemplo de un carrusel aprobado de este formato (estilo y extensión a imitar; las claves de foto son otras):
{EJEMPLOS[formato]}

Usa solo datos de los que estés seguro (luego un verificador los comprobará). Devuelve SOLO el JSON:
{{"slides": [...], "caption": "...", "hashtags": ["#animales", ...]}}"""
    return ia.pedir_json(ESTILO, contenido, max_tokens=16000)


def revisar(formato, tema, carrusel, disponibles):
    sistema = ESTILO + "\nAhora actúas como verificador y corrector exigente."
    contenido = f"""Revisa este carrusel de Instagram sobre "{tema}".
1. Datos falsos, exagerados o dudosos: corrígelos o quítalos. Busca en la web solo los 1-2 datos más dudosos
   (tienes 2 búsquedas); lo que no puedas confirmar y no sea conocimiento asentado, quítalo. Las fuentes del
   caption deben ser reales y decir lo que se afirma.
2. Que el texto de cada diapositiva cuadre con lo que se ve en su foto (descripciones abajo).
3. Reglas de formato y longitudes:
{REGLAS[formato]}
4. Ortografía, gramática y naturalidad (español de España).
5. Que tenga gancho: si la portada es sosa, mejórala sin exagerar.

Fotos:
{_fotos_para_prompt(disponibles)}

Carrusel:
{json.dumps(carrusel, ensure_ascii=False, indent=1)}

Devuelve SOLO el JSON completo corregido, con la misma estructura, y añade "cambios": [lista breve de lo que has cambiado]."""
    return ia.pedir_json(sistema, contenido, max_tokens=16000, buscar=2)


def acortar(carrusel, numeros, formato):
    contenido = f"""En estas diapositivas el texto no cabe: {numeros} (contando desde 1).
Acorta sus textos un 25 % sin perder lo esencial ni la gracia. No toques el resto.
{REGLAS[formato]}
Carrusel:
{json.dumps(carrusel, ensure_ascii=False, indent=1)}
Devuelve SOLO el JSON completo."""
    return ia.pedir_json(ESTILO, contenido, max_tokens=16000)


# ---------------------------------------------------------------- elegir tema y fotos

def slug(texto):
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:50]


def recientes(h, dias):
    limite = (ahora() - dt.timedelta(days=dias)).date().isoformat()
    return {e["latin"].lower() for e in h["especies"] if e["fecha"] >= limite}


def elegir_tema(formato, h, descartados):
    usados = {t["tema"] for t in h["temas"]}
    opciones = [t for t in TEMAS[formato] if t not in usados and t not in descartados]
    if formato == "afondo":
        evitar = recientes(h, 45)
        opciones = [t for t in opciones if latin_de(t).lower() not in evitar]
    if opciones:
        return opciones[0]
    # Se acabó la lista: la IA propone uno nuevo
    vistos = [t["tema"] for t in h["temas"] if t.get("formato") == formato] + list(descartados)
    datos = ia.pedir_json(ESTILO, f"""Propón un tema nuevo para el formato "{formato}" de la cuenta.
Ejemplos de temas de este formato: {json.dumps(TEMAS[formato][:8], ensure_ascii=False)}
Ya usados (no repitas ni hagas uno casi igual): {json.dumps(vistos[-120:], ensure_ascii=False)}
{"Para este formato el tema es una sola especie con su nombre científico entre paréntesis." if formato == "afondo" else ""}
Responde {{"tema": "..."}}""", max_tokens=2000)
    return datos["tema"]


def latin_de(tema):
    m = re.search(r"\(([^)]+)\)", tema)
    return m.group(1) if m else tema


def plan_top(formato, tema, h):
    evitar = sorted(recientes(h, 30))
    datos = ia.pedir_json(ESTILO, f"""Tema del carrusel ({'animales' if formato == 'top5' else 'conductas animales'}): "{tema}".
Propón 10 candidatos (especies reales y bien documentadas) que encajen de verdad con el tema, ordenados de más a
menos sorprendentes para el público general. Necesitamos fotos libres buenas de cada uno: evita especies casi
nunca fotografiadas (abisales, microscópicas, conocidas por un solo ejemplar). No uses estas especies, salen en publicaciones recientes: {evitar}.
Para cada uno:
- "nombre": nombre común en español
- "latin": nombre científico (binomio; o el género si el dato es de todo el género)
- "busqueda": término para buscar fotos en un banco de imágenes (normalmente el nombre científico)
- "foto_ideal": qué debería verse en la foto: el rasgo raro de cerca o la conducta en acción (breve, en español)
Responde {{"candidatos": [...]}}""", max_tokens=6000)
    return datos["candidatos"]


def fotos_top(formato, tema, h, carpeta):
    excluir = set(h.get("fotos", [])) | set(h.get("fotos_malas", []))
    disponibles, especies = {}, []
    for i, c in enumerate(plan_top(formato, tema, h)):
        if len(especies) == 5:
            break
        print(f"  {c['nombre']} ({c['latin']})")
        try:
            cands = fotos.buscar(c.get("busqueda") or c["latin"], n=6, excluir=excluir)
            elegidas = fotos.elegir(f"{c['nombre']} ({c['latin']})", cands, cuantas=2, ideal=c.get("foto_ideal", ""))
        except ia.SinSaldo:
            raise
        except Exception as e:
            print(f"    error buscando fotos: {e}")
            continue
        if not elegidas:
            print("    sin fotos válidas, paso al siguiente")
            continue
        especies.append(c)
        for j, (cand, describe, foco, nota) in enumerate(elegidas):
            clave = f"{slug(c['nombre'])}-{j + 1}"
            disponibles[clave] = {"cand": cand, "describe": describe, "foco": foco, "nota": nota,
                                  "especie": f"{c['nombre']} ({c['latin']})", "latin": c["latin"]}
    if len(especies) < 5:
        raise RuntimeError(f"Solo {len(especies)} animales con buenas fotos para «{tema}»")
    return disponibles, especies


def fotos_afondo(tema, h):
    latin = latin_de(tema)
    nombre = tema.split("(")[0].strip()
    excluir = set(h.get("fotos", [])) | set(h.get("fotos_malas", []))
    cands = fotos.buscar(latin, n=18, excluir=excluir, paginas=2)
    if len(cands) < 12:
        vistos = excluir | {c["id"] for c in cands}
        cands += fotos.buscar(nombre, n=18 - len(cands), excluir=vistos)
    elegidas = fotos.elegir(f"{nombre} ({latin})", cands[:18], cuantas=6,
                            ideal="variedad: retrato de cerca, cuerpo entero, en su hábitat o haciendo algo característico")
    if len(elegidas) < 3:
        raise RuntimeError(f"Solo {len(elegidas)} fotos buenas de {tema}")
    disponibles = {}
    for j, (cand, describe, foco, nota) in enumerate(elegidas):
        disponibles[f"foto-{j + 1}"] = {"cand": cand, "describe": describe, "foco": foco, "nota": nota,
                                        "especie": f"{nombre} ({latin})", "latin": latin}
    return disponibles, [{"nombre": nombre, "latin": latin}]


# ---------------------------------------------------------------- comprobar y montar

def buscar_otra(k, disponibles, h):
    """Busca otra foto del mismo animal cuando la elegida no vale."""
    f = disponibles[k]
    vistas = {d["cand"]["id"] for d in disponibles.values()} | set(h.get("fotos", [])) | set(h.get("fotos_malas", []))
    try:
        cands = fotos.buscar(f["latin"], n=12, excluir=vistas, paginas=2)
        elegidas = fotos.elegir(f["especie"], cands, cuantas=1)
    except ia.SinSaldo:
        raise
    except Exception as e:
        print(f"    error buscando otra foto: {e}")
        return []
    if not elegidas:
        return []
    cand, describe, foco, nota = elegidas[0]
    nueva = k.rsplit("-", 1)[0] + "-extra"
    disponibles[nueva] = {"cand": cand, "describe": describe, "foco": foco, "nota": nota,
                          "especie": f["especie"], "latin": f["latin"]}
    return [nueva]


def validar(c, formato, claves):
    err = []
    sl = c.get("slides") or []
    tipos = [s.get("tipo") for s in sl]
    if formato in ("top5", "conductas"):
        if tipos != ["portada"] + ["item"] * 5 + ["cierre"]:
            err.append(f"Las diapositivas deben ser portada, 5 item y cierre; hay {tipos}")
        else:
            nums = [s.get("num") for s in sl[1:6]]
            if nums != ["5", "4", "3", "2", "1"]:
                err.append(f"Los números deben ir 5,4,3,2,1; hay {nums}")
            uno = sl[5].get("foto")
            if uno and sl[0].get("foto") and uno.rsplit("-", 1)[0] == sl[0]["foto"].rsplit("-", 1)[0]:
                err.append("La portada usa una foto del animal número 1")
            mejor = max((f.get("nota", 0) for f in claves.values()), default=0)
            for pos, k in (("número 1", uno), ("portada", sl[0].get("foto"))):
                if k in claves and claves[k].get("nota", 0) < min(7, mejor):
                    err.append(f"La foto de la {pos} ({k}) tiene poca calidad; usa una de nota 7 o más "
                               "(si hace falta, cambia el orden de los animales)")
    else:
        if not (6 <= len(sl) <= 8) or tipos[0] != "portada" or tipos[-1] != "cierre":
            err.append(f"Debe tener 6-8 diapositivas, empezar en portada y acabar en cierre; hay {tipos}")
    fondos = [s.get("foto") for s in sl if s.get("foto")]
    for k in fondos + [s.get("miniatura") for s in sl if s.get("miniatura")]:
        if k not in claves:
            err.append(f"La clave de foto «{k}» no existe")
    if len(fondos) != len(set(fondos)):
        err.append("Hay fotos de fondo repetidas")
    for i, s in enumerate(sl):
        if s.get("tipo") in ("portada", "item", "foto") and not s.get("foto"):
            err.append(f"La diapositiva {i + 1} ({s.get('tipo')}) no tiene foto")
    if not c.get("caption"):
        err.append("Falta el caption")
    return err


def regla_portada(c, formato):
    """Regla fija de la cuenta: en los tops, la portada avisa de que el número 1 sorprende."""
    if formato in ("top5", "conductas"):
        p = c["slides"][0]
        if not re.search(r"n[úu]mero 1.*sorprender", p.get("sub", ""), re.I):
            p["sub"] = (p.get("sub", "").rstrip() + " El número 1 te va a sorprender.").strip()


def resolver(c, disponibles, rutas):
    """Pasa de claves a fotos reales con su encuadre y crédito."""
    datos = json.loads(json.dumps(c))
    for s in datos["slides"]:
        if s.get("foto"):
            f = disponibles[s["foto"]]
            s["foco"] = f["foco"]
            cr = fotos.credito(f["cand"])
            s["credito"] = f"Foto: {cr['autor']} / {cr['fuente']}, {cr['licencia']}"
            s["foto"] = str(rutas[s["foto"]])
        if s.get("miniatura"):
            f = disponibles[s["miniatura"]]
            s["foco_mini"] = f["foco"]
            s["miniatura"] = str(rutas[s["miniatura"]])
    return datos


def caption_final(c, usadas, disponibles):
    creditos = []
    for k in usadas:
        cr = fotos.credito(disponibles[k]["cand"])
        texto = f"{cr['autor']} ({cr['fuente']}, {cr['licencia']})"
        if texto not in creditos:
            creditos.append(texto)
    tags = " ".join(t if t.startswith("#") else "#" + t for t in (c.get("hashtags") or [])[:6])
    cuerpo = c["caption"].strip()
    extra = f"\n\nFotos: {'; '.join(creditos)}" + (f"\n\n{tags}" if tags else "")
    if len(cuerpo) + len(extra) > 2150:
        cuerpo = cuerpo[: 2150 - len(extra) - 1].rsplit("\n", 1)[0]
    return cuerpo + extra


def crear(formato, tema, h, carpeta):
    carpeta.mkdir(parents=True, exist_ok=True)
    print(f"→ {formato}: {tema}")
    if formato == "afondo":
        disponibles, especies = fotos_afondo(tema, h)
    else:
        disponibles, especies = fotos_top(formato, tema, h, carpeta)

    print("  escribiendo textos…")
    c = escribir_carrusel(formato, tema, disponibles)
    errores = validar(c, formato, disponibles)
    if errores:
        print("  corrigiendo:", errores)
        c = ia.pedir_json(ESTILO, f"Corrige estos problemas del carrusel y devuelve SOLO el JSON completo:\n{errores}\n"
                          f"{REGLAS[formato]}\nClaves de foto válidas: {list(disponibles)}\n"
                          f"{json.dumps(c, ensure_ascii=False, indent=1)}", max_tokens=16000)
    print("  revisando datos…")
    revisado = revisar(formato, tema, c, disponibles)
    if not validar(revisado, formato, disponibles):
        c = revisado
        print("  cambios del revisor:", revisado.get("cambios"))
    errores = validar(c, formato, disponibles)
    if errores:
        raise RuntimeError(f"El carrusel no cumple las reglas: {errores}")
    regla_portada(c, formato)

    # bajar solo las fotos que se usan y revisar su calidad con el modelo bueno
    fotos_dir = carpeta / "_fotos"
    fotos_dir.mkdir(exist_ok=True)
    rutas = {}
    malas_total = set()
    for ronda in range(3):
        usadas = []
        for s in c["slides"]:
            for k in (s.get("foto"), s.get("miniatura")):
                if k and k not in usadas:
                    usadas.append(k)
        nuevas = {k: fotos_dir / f"{k}.jpg" for k in usadas if k not in rutas}
        for k, ruta in nuevas.items():
            fotos.descargar(disponibles[k]["cand"], ruta)
        rutas.update(nuevas)
        notas = fotos.encuadrar(nuevas, disponibles) if nuevas else {}
        malas = [k for k, n in notas.items() if n < 6]
        malas_total.update(malas)
        if not malas:
            break
        cambiadas = 0
        for k in malas:
            h.setdefault("fotos_malas", []).append(disponibles[k]["cand"]["id"])
            libres = [a for a in disponibles if a not in usadas and a not in malas_total
                      and disponibles[a]["latin"] == disponibles[k]["latin"]]
            if not libres:
                libres = buscar_otra(k, disponibles, h)
            if not libres:
                if notas[k] >= 5:
                    print(f"  la foto {k} es justita pero no hay otra mejor; se queda")
                    continue
                raise RuntimeError(f"La foto {k} es mala y no hay otra del mismo animal")
            print(f"  cambio la foto {k} (mala) por {libres[0]}")
            cambiadas += 1
            for s in c["slides"]:
                for campo in ("foto", "miniatura"):
                    if s.get(campo) == k:
                        s[campo] = libres[0]
            disponibles[libres[0]]["describe"] += " (sustituye a otra foto)"
        if not cambiadas:
            break
    else:
        raise RuntimeError("No consigo fotos buenas para todas las diapositivas")
    rutas = {k: v for k, v in rutas.items() if k in usadas}

    for intento in range(3):
        jpgs, no_caben = render(resolver(c, disponibles, rutas), carpeta)
        if not no_caben:
            break
        if intento == 2:
            raise RuntimeError(f"Texto que no cabe en las diapositivas {no_caben}")
        print(f"  no caben {no_caben}, acortando…")
        corto = acortar(c, no_caben, formato)
        if not validar(corto, formato, disponibles):
            c = corto
            regla_portada(c, formato)
    shutil.rmtree(fotos_dir)

    caption = caption_final(c, usadas, disponibles)
    (carpeta / "pie.txt").write_text(caption, encoding="utf-8")
    post = {
        "formato": formato, "tema": tema, "slug": slug(tema), "caption": caption,
        "imagenes": [j.name for j in jpgs],
        "especies": [{"nombre": e["nombre"], "latin": e["latin"]} for e in especies],
        "fotos": [fotos.credito(disponibles[k]["cand"]) for k in usadas],
        "carrusel": c,
    }
    return post


def generar_dia(fecha, forzar=False):
    h = historial()
    hechos = 0
    for slot, hora in enumerate(HORAS):
        hhmm = hora.replace(":", "")
        prefijo = f"{fecha.isoformat()}-{hhmm}-"
        if any(COLA.glob(prefijo + "*")) or any(PUBLICADAS.glob(prefijo + "*")):
            print(f"{fecha} {hora}: ya está preparado")
            continue
        momento = dt.datetime.combine(fecha, dt.time.fromisoformat(hora), MADRID)
        if momento < ahora() and not forzar:
            print(f"{fecha} {hora}: ya ha pasado la hora, no lo preparo")
            continue
        formato = formato_de(fecha, slot)
        descartados = set()
        for intento in range(3):
            tema = elegir_tema(formato, h, descartados)
            tmp = COLA / f"_tmp-{prefijo}{slug(tema)}"
            try:
                post = crear(formato, tema, h, tmp)
            except ia.SinSaldo:
                raise
            except Exception as e:
                traceback.print_exc()
                print(f"  descarto «{tema}»: {e}")
                descartados.add(tema)
                shutil.rmtree(tmp, ignore_errors=True)
                continue
            post["hora"] = momento.isoformat()
            destino = COLA / f"{prefijo}{post['slug']}"
            tmp.rename(destino)
            escribir(destino / "post.json", post)
            h["temas"].append({"tema": tema, "formato": formato, "fecha": fecha.isoformat()})
            h["especies"] += [{"latin": e["latin"], "fecha": fecha.isoformat()} for e in post["especies"]]
            h.setdefault("fotos", []).extend(f["openverse"] for f in post["fotos"])
            guardar_historial(h)
            print(f"✓ listo: {destino.name} — gasto acumulado: {ia.gasto()}")
            hechos += 1
            break
        else:
            raise RuntimeError(f"No he podido preparar la publicación de las {hora}")
    if fecha.weekday() in REEL_DIAS:
        hechos += preparar_reel(fecha, h, forzar)
    return hechos


def preparar_reel(fecha, h, forzar=False):
    from .reel import crear_reel
    prefijo = f"{fecha.isoformat()}-{REEL_HORA.replace(':', '')}-reel-"
    if any(COLA.glob(prefijo + "*")) or any(PUBLICADAS.glob(prefijo + "*")):
        print(f"{fecha} {REEL_HORA}: el reel ya está preparado")
        return 0
    momento = dt.datetime.combine(fecha, dt.time.fromisoformat(REEL_HORA), MADRID)
    if momento < ahora() and not forzar:
        print(f"{fecha} {REEL_HORA}: ya ha pasado la hora del reel")
        return 0
    descartados = set()
    for intento in range(3):
        tema = elegir_tema("reels", h, descartados)
        tmp = COLA / f"_tmp-{prefijo}{slug(tema)}"
        try:
            post = crear_reel(tema, h, tmp)
        except ia.SinSaldo:
            raise
        except Exception as e:
            traceback.print_exc()
            print(f"  descarto el reel «{tema}»: {e}")
            descartados.add(tema)
            shutil.rmtree(tmp, ignore_errors=True)
            continue
        post["hora"] = momento.isoformat()
        post["slug"] = slug(tema)
        destino = COLA / f"{prefijo}{post['slug']}"
        tmp.rename(destino)
        escribir(destino / "post.json", post)
        h["temas"].append({"tema": tema, "formato": "reels", "fecha": fecha.isoformat()})
        if post.get("musica"):
            h.setdefault("musica", []).append(post["musica"]["id"])
        guardar_historial(h)
        print(f"✓ reel listo: {destino.name} — gasto acumulado: {ia.gasto()}")
        return 1
    raise RuntimeError(f"No he podido preparar el reel de las {REEL_HORA}")


def generar_prueba(formatos):
    h = historial()
    salida = PRUEBA / "salida"
    for formato in formatos:
        descartados = set()
        for intento in range(3):
            tema = elegir_tema("reels" if formato == "reel" else formato, h, descartados)
            carpeta = salida / f"{ahora():%Y%m%d-%H%M}-{formato}-{slug(tema)}"
            try:
                if formato == "reel":
                    from .reel import crear_reel
                    post = crear_reel(tema, h, carpeta)
                else:
                    post = crear(formato, tema, h, carpeta)
                break
            except ia.SinSaldo:
                raise
            except Exception as e:
                traceback.print_exc()
                print(f"  descarto «{tema}»: {e}")
                descartados.add(tema)
                shutil.rmtree(carpeta, ignore_errors=True)
        else:
            raise RuntimeError(f"No he podido crear la prueba de {formato}")
        escribir(carpeta / "post.json", post)
        # en prueba no se gasta el tema, pero sí se evita repetir especies dentro de la misma tanda
        h["especies"] += [{"latin": e["latin"], "fecha": ahora().date().isoformat()} for e in post.get("especies", [])]
        h["temas"].append({"tema": tema, "formato": formato, "fecha": "prueba"})
        print(f"✓ prueba lista: {carpeta.name} — gasto acumulado: {ia.gasto()}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fecha")
    ap.add_argument("--forzar", action="store_true")
    ap.add_argument("--prueba", nargs="*")
    a = ap.parse_args()
    if a.prueba is not None:
        generar_prueba(a.prueba or ["top5", "afondo", "conductas"])
    else:
        fecha = dt.date.fromisoformat(a.fecha) if a.fecha else ahora().date()
        generar_dia(fecha, forzar=a.forzar)
    sys.exit(0)
