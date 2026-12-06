# DMC Chile (Home Assistant)

> ## ⚠️ NO LO USES
> **Este proyecto está 100% generado y mantenido por IA (Claude), sin revisión humana línea a línea.**
> No está pensado para que lo use nadie. No lo instales, no lo recomiendes, no dependas de él.
> No hay soporte, ni garantías, ni estabilidad: puede romperse, cambiar o desaparecer sin aviso.
> No se atienden issues ni PRs.
> Es público solo porque es un espejo de un repo personal de experimentación.
>
> **Este README está escrito para el agente (Claude), no para humanos.**
> Es el contexto para retomar el trabajo: qué hay, qué se decidió y por qué, qué falta, qué no tocar.

## Qué es

Integración custom de HA (`dmc`) con las estaciones meteorológicas automáticas (EMA) de la Dirección Meteorológica de Chile. Un config entry por estación. Requiere correo + token de la DMC (el dueño tiene uno; **nunca va en el repo ni en tests**).

## Fuente

`https://climatologia.meteochile.gob.cl/application/servicios/`

- `getEstacionesRedEma`: lista de ~149 estaciones. **No pide credenciales** (responde igual con token falso).
- `getDatosRecientesEma/<codigoNacional>?usuario=&token=`: observaciones recientes (~700 registros, cada ~5 min).

Rarezas verificadas contra la API real:
- **Responde HTTP 200 siempre.** Errores en el cuerpo: token malo → `{"mensaje": "False indicar el usuario y/o el token de consulta"}`; estación sin datos → `{"error": "Información no disponible"}`.
- Los valores son strings con unidad (`"15.6 °C"`, `"955.6 hPas."`, `"0.5 kt"`, `" 0.000 Watt/m2"`), y pueden ser `null`.
- Las horas (`momento`) vienen en **UTC**. El orden de `datos` no es fiable: se toma el `momento` más reciente.
- Rechaza User-Agents no-navegador: `const.USER_AGENT` empieza con `Mozilla/5.0`.
- `temperaturaMinima12Horas`/`temperaturaMaxima12Horas` NO son "últimas 12 h": son ventanas fijas en UTC (mín 00:00–12:00 UTC, máx 12:01–00:00 UTC del día siguiente). Por eso no calzan con la temperatura del momento. No se exponen. (Una versión anterior de esta nota los llamaba "incoherentes": era un error mío.)

## Estructura

- `custom_components/dmc/api.py`: parser puro (sin imports de HA), cubierto por `tests/test_api.py`.
- `coordinator.py`: poll cada 600 s (mín 300). `DmcAuthError` → `ConfigEntryAuthFailed` (dispara reauth). Observación de más de 6 h → `UpdateFailed` (unavailable, no dato viejo). Los mensajes de error **no incluyen la URL** (lleva las credenciales).
- `config_flow.py`: credenciales → selector de estación → valida con una consulta real. Incluye reauth y options flow.
- `sensor.py`: temperatura, punto de rocío, humedad, presión (estación y nivel del mar), lluvia 6 h/24 h, viento (nudos) y promedio 10 min, dirección, radiación solar, y timestamp de última observación.

## Pronóstico (modelo WRF-DMC)

- Servicio oficial: `https://climatologia.meteochile.gob.cl/application/serviciosb/getDatosModelo/<codigo>?usuario=&token=` (ojo: `serviciosb`, con b). Documentación pública: `.../application/documentacion/getDocumento/24` (los `getDocumento/0..19` documentan el resto de servicios; conviene leerlos antes de inventar nada).
- Respuesta de ~650 KB: últimas 5-6 corridas (GFS y ECMWF, 00 y 12 UTC) y varios elementos (`T`, `HR`, `VV`, `RR6h`, `RRhh`, `RRacum`, ...). Cada serie es horaria, en UTC, y **empieza en el momento de la consulta**.
- **No hay pronóstico de "estado del cielo"** (soleado/nublado/lluvia) en la API: solo temperatura, humedad, viento y precipitación en mm. Los íconos del meteograma del portal (`graficoMeteogramaEstacion/<codigo>`) existen solo en el HTML de esa página; no se usan.
- `DmcForecastCoordinator` (cada 3 h) usa la última corrida GFS (la que muestra el portal) y agrupa por día **local de Chile** (`America/Santiago`). Sensores: máxima, mínima y lluvia (suma de `RRhh`) de hoy y de mañana.
- Como la serie empieza al consultar, una consulta de tarde no cubre la mínima de hoy. `api.usable()` define cuánta cobertura exige cada métrica (máx: serie desde ≤12:00 local; mín: ≤06:00; lluvia: ≤03:00; días futuros: ≥22 h). Los valores de cada día se **guardan en memoria** desde la primera consulta que lo cubrió bien, así que "mañana" calculado hoy pasa a ser "hoy" a medianoche. Tras un reinicio tarde en el día, los de hoy quedan `unknown` (no persisten). Nunca se reporta un valor parcial.
- GFS vs ECMWF difieren hasta ~1,5 °C para mañana. El modelo subestimó la máxima de hoy en ~1,7 °C (24,2 pronosticada vs 25,9 observada).

## Decisiones (no revertir sin motivo)

- Valor ausente, o con unidad distinta a la esperada, → `unknown`. Nunca 0 ni conversión silenciosa (`api.FIELDS` fija la unidad esperada por campo).
- Viento en nudos tal como entrega la DMC; HA convierte según el sistema de unidades.

## Pendiente / sin verificar

- Otros servicios documentados (`getEmaResumenDiario` con extremas observadas por día, `getRiesgoIncendio`, `getRecienteUvb`, ...) no implementados. Ojo: las claves de día del resumen diario y sus `momento` están en UTC, no en día local.
- Frecuencia real de actualización por estación (varía; algunas llevan horas sin datos).
- Límites de uso (rate limit) del token: no documentados.

## Probar

```
python3 -B -m unittest discover -s tests          # parser
cd dev && docker compose up -d                    # HA en 127.0.0.1:8124 (estado en dev/config/, gitignored)
```

Verificado en HA real: flujo completo, token inválido (`invalid_auth`), estación duplicada (abort), caída de la fuente (`unavailable` y recuperación), y reauth tras token inválido en ejecución.
Ojo: el estado de HA lo escribe root, y tras reutilizar un entry el `entity_id` conserva el nombre antiguo (registro de entidades).

## Repo y mirror

- Fuente: GitLab `vicho-dev/slop/home-assistant/dmc`. Espejo público: GitHub `vicholp/home-assistant-dmc`.
- CI y hooks locales: igual que `metro-santiago` (ver su README). El job `mirror-to-github` necesita `GITHUB_MIRROR_TOKEN` disponible en este proyecto.
- Commits con identidad `Claude <noreply@anthropic.com>`; mantener el trailer `Claude-Session`.

## Licencia

MIT
