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
- Los campos `temperaturaMinima12Horas`/`Maxima12Horas` se veían incoherentes con la temperatura actual: **no se exponen**.

## Estructura

- `custom_components/dmc/api.py`: parser puro (sin imports de HA), cubierto por `tests/test_api.py`.
- `coordinator.py`: poll cada 600 s (mín 300). `DmcAuthError` → `ConfigEntryAuthFailed` (dispara reauth). Observación de más de 6 h → `UpdateFailed` (unavailable, no dato viejo). Los mensajes de error **no incluyen la URL** (lleva las credenciales).
- `config_flow.py`: credenciales → selector de estación → valida con una consulta real. Incluye reauth y options flow.
- `sensor.py`: temperatura, punto de rocío, humedad, presión (estación y nivel del mar), lluvia 6 h/24 h, viento (nudos) y promedio 10 min, dirección, radiación solar, y timestamp de última observación.

## Decisiones (no revertir sin motivo)

- Valor ausente, o con unidad distinta a la esperada, → `unknown`. Nunca 0 ni conversión silenciosa (`api.FIELDS` fija la unidad esperada por campo).
- Viento en nudos tal como entrega la DMC; HA convierte según el sistema de unidades.

## Pendiente / sin verificar

- Pronóstico a 5 días y otros productos de la DMC: no implementados.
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
