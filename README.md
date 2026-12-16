# Canal Estudio

Aplicación local para explorar un canal público de YouTube y convertir sus datos en un informe de contenido con Codex CLI. Combina el extractor de **YouTube Opportunity Finder** con las pautas de interpretación de **Social Content Analysis Skill**.

## Qué hace

1. Recopila metadatos de los vídeos de un canal mediante `yt-dlp`: título, URL, fecha, visualizaciones, duración, descripción y etiquetas cuando están disponibles.
2. Calcula la mediana y la media de visualizaciones. Marca como **destacados** los vídeos con al menos 3 veces la mediana y como **flojos** los que tienen como máximo la mitad.
3. Muestra los resultados en una interfaz web local, permite reabrir análisis anteriores y descargar los datos.
4. Bajo demanda, ejecuta `codex exec` sobre el resumen y la lista de vídeos. Guarda el informe como `codex_analysis.md`.

En **Explorar canal**, los resultados se reparten entre las pestañas **Destacados**, **Comparativas** y **Todos los vídeos**. La última permite buscar y filtrar por antigüedad y duración, ordenar por vistas, fecha o rendimiento respecto a su tramo de edad y recorrer la lista sin alargar toda la página. En **Análisis** aparecen tres ideas iniciales y el informe completo se abre cuando lo necesites.

Las pautas incorporadas al prompt piden separar observaciones de hipótesis, citar vídeos concretos, tener en cuenta la antigüedad y los datos ausentes, y proponer ideas originales.

## Requisitos

- Python 3.10 o posterior.
- [Codex CLI](https://github.com/openai/codex) instalado y con sesión iniciada, **solo si quieres generar informes con IA**. Compruébalo con `codex --version` y `codex login status`.
- Acceso a Internet para consultar YouTube y, al generar un informe, para usar Codex.

## Instalación y uso de la interfaz

```bash
cd youtube-opportunity-finder
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python web_app.py
```

Abre **http://127.0.0.1:8765**. En la pestaña **Explorar canal**, pega la URL de un canal público y pulsa **Explorar canal**. En **Análisis**, pulsa **Analizar con Codex** para generar o volver a leer el informe. Puedes limitar el número de vídeos para probar más rápido.

Cada ejecución se guarda en `output/`. La barra lateral muestra los 12 análisis más recientes; los anteriores siguen guardados y pueden consultarse en sus carpetas o archivos exportados. La selección de canal y pestaña se recuerda al recargar la página.

Los tramos de antigüedad se calculan respecto al día de la extracción: 0–30, 31–90 y más de 90 días. La columna «Vs. su tramo» divide las vistas por la mediana del grupo y solo aparece si hay al menos cinco vídeos comparables. **Shorts** se identifica únicamente cuando la URL lo indica; los demás vídeos se agrupan como breves (hasta 3 minutos) o largos según su duración. Un grupo de menos de cinco vídeos se marca como muestra pequeña.

Durante cada trabajo, la interfaz muestra la fase actual, una descripción y el tiempo transcurrido. La extracción pasa por conexión, lectura de vídeos, cálculo de métricas y exportación; Codex pasa por preparación, generación y guardado. No se muestra un porcentaje porque `yt-dlp` y Codex no informan del número total de pasos internos. Si recargas la página, la interfaz recupera el trabajo en curso mientras el servidor siga activo.

En ejecución directa, la web solo escucha en `127.0.0.1`; no queda expuesta en la red local. Detén el servidor con `Ctrl+C`.

La app ejecuta Codex en modo de solo lectura y sin cargar la configuración personal del CLI, para que un modelo configurado para otros proyectos no bloquee el informe. Si Codex indica que el modelo no está disponible, ejecuta `codex update`.

## Despliegue Docker local

Esta instalación también puede ejecutarse en Docker. En el equipo de desarrollo, la configuración privada está en `local-docker/` y se excluye de Git; **no forma parte del repositorio**. Los comandos locales son:

```bash
docker compose -f local-docker/compose.yaml up -d --build
docker compose -f local-docker/compose.yaml down
```

El contenedor publica únicamente `127.0.0.1:8765` en el equipo anfitrión y monta `output/` para conservar los análisis. Incluye Codex CLI, pero obtiene la sesión de un montaje de solo lectura del archivo de autenticación local. La imagen y el repositorio no contienen credenciales ni la configuración personal de Codex. Para usar Docker en otra máquina hay que preparar allí su propia configuración local y autenticarse con Codex CLI.

## Uso desde terminal

El comando original sigue disponible:

```bash
python analyze_channel.py "https://www.youtube.com/@canal" --limit 25
```

Cada ejecución crea una carpeta con fecha y hora dentro de `output/`. Contiene:

| Archivo | Contenido |
| --- | --- |
| `videos.csv` | Datos de los vídeos para otros programas. |
| `videos.xlsx` | Libro con datos, resumen, destacados y flojos. |
| `channel_analysis.json` | Canal, métricas y vídeos en formato estructurado. |
| `summary.txt` | Resumen legible de métricas y vídeos. |
| `prompt_analysis.txt` | Instrucciones y datos enviados a Codex al pedir el informe. |
| `codex_analysis.md` | Informe generado con Codex, si se solicita. |

La interfaz no borra análisis anteriores. `output/` está excluido de Git.

## Cómo interpretar las cifras

Los umbrales de 3× y 0,5× ayudan a encontrar casos para investigar; no demuestran por qué funcionó un vídeo. Un vídeo antiguo ha tenido más tiempo para acumular vistas, y pueden faltar visualizaciones, fechas u otros campos. El informe de Codex interpreta los datos disponibles y puede equivocarse: revisa los vídeos enlazados antes de usar sus conclusiones.

La app consulta contenido público mediante `yt-dlp`. No descarga los vídeos ni accede a cuentas privadas. Al pulsar **Analizar con Codex**, el prompt con metadatos del canal se envía al servicio configurado en Codex CLI. No pulses ese botón si no quieres enviar esos datos.

## Estructura

```text
analyze_channel.py       Entrada de la CLI original
src/analyze_channel.py   Extracción, métricas y exportación
web_app.py               Servidor local y ejecución de Codex
web/                     Interfaz HTML, CSS y JavaScript
output/                  Resultados locales (ignorados por Git)
```

Las pautas de análisis proceden del proyecto hermano `social-content-analysis-skill` (MIT, © 2026 Dario Carmona). Esta integración se centra en canales de YouTube; la skill original también sirve para otras redes y tipos de contenido.
