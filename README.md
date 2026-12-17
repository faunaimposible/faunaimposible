# Fauna Imposible

Robot que crea y publica cada día un carrusel (y tres reels a la semana) de curiosidades de animales en Instagram ([@faunaimposible](https://www.instagram.com/faunaimposible/)).

Las fotos son de licencia libre (CC0, dominio público o CC BY) y cada publicación lleva sus créditos.

## Cómo funciona

1. **Preparar** (cada mañana, `preparar.yml`): elige el tema del día rotando tres formatos (top 5 de animales, top 5 de conductas y un animal a fondo), busca fotos con licencia libre en Openverse, la IA descarta las malas, escribe los textos, los verifica y monta las diapositivas. Lo deja en `cola/`.
2. **Publicar** (alrededor de las 13:30 los carruseles y de las 20:30 los reels de lunes, miércoles y viernes, hora de Madrid, `publicar.yml`): sube a Instagram la publicación a la que le toca y lo mueve a `publicadas/`.
3. Si algo falla, el robot abre un aviso (issue) en este repositorio y GitHub lo manda por correo.

## Interruptores

- `estado/config.json` → `"publicar": true` para publicar de verdad; `false` para que solo prepare.
- Para generar pruebas sin publicar: cambia `prueba/pedir.txt` (una línea con los formatos: `top5 afondo conductas`). Salen en `prueba/salida/`.
- Temas: `robot/temas.json`. Cuando se acaben, la IA propone nuevos.

## Secretos (Settings → Secrets and variables → Actions)

- `ANTHROPIC_API_KEY`: clave de la API de Claude.
- `IG_ACCESS_TOKEN`: código de acceso de Instagram (Meta for Developers).
- `PIXABAY_API_KEY`: clave de Pixabay para los vídeos de los reels (lunes, miércoles y viernes a las 20:30).
