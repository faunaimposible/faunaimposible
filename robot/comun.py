"""Rutas, zona horaria y utilidades compartidas."""
import datetime as dt
import json
import pathlib
from zoneinfo import ZoneInfo

RAIZ = pathlib.Path(__file__).resolve().parent.parent
ROBOT = RAIZ / "robot"
ESTADO = RAIZ / "estado"
COLA = RAIZ / "cola"
PUBLICADAS = RAIZ / "publicadas"
PRUEBA = RAIZ / "prueba"

MADRID = ZoneInfo("Europe/Madrid")
HORAS = ["13:30"]                   # 1 carrusel al día (hora de Madrid)
REEL_DIAS = [0, 2, 4]               # reels: lunes, miércoles y viernes
REEL_HORA = "20:30"                 # reels: a las 20:30
FORMATOS = ["top5", "afondo", "conductas"]
REPO = "faunaimposible/faunaimposible"
CUENTA = "@faunaimposible"


def ahora():
    return dt.datetime.now(MADRID)


def leer(ruta, defecto=None):
    ruta = pathlib.Path(ruta)
    if not ruta.exists():
        return defecto
    return json.loads(ruta.read_text(encoding="utf-8"))


def escribir(ruta, datos):
    ruta = pathlib.Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def config():
    return leer(ESTADO / "config.json", {"publicar": False})


def historial():
    return leer(ESTADO / "historial.json", {"temas": [], "especies": [], "publicadas": []})


def guardar_historial(h):
    escribir(ESTADO / "historial.json", h)


def formato_de(fecha, slot):
    """Rota los tres formatos: cada publicación usa el siguiente."""
    n = fecha.toordinal() * len(HORAS) + slot
    return FORMATOS[n % len(FORMATOS)]
