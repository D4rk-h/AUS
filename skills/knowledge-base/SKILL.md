---
name: "checkpoint-md"
description: "Mantiene un checkpoint.md autocontenido (objetivo, contexto sintetizado de la conversación, decisiones, qué está hecho, en curso y pendiente, próximo paso) para que una sesión nueva, desde cero y sin el historial del chat, pueda continuar la tarea con éxito. No usa hooks ni scripts, solo instrucciones. Actualízalo al empezar y al terminar cada turno de trabajo, tras ser interrumpido y, en tareas largas, periódicamente (pasados 5 min cada 2 min; pasados 10 min cada 1 min). Úsala siempre que el usuario mencione checkpoint, guardar progreso, poder retomar, continuar en otro chat, traspaso o handoff, que no se pierda el avance o el contexto, o invoque /checkpoint-md; y en cualquier tarea larga o de varios pasos mientras esté activa."
---

# Checkpoint autocontenido (solo instrucciones)

Mantén un `checkpoint.md` en la raíz del proyecto como **traspaso de contexto**: tras leerlo, una sesión nueva, sin el chat ni tu memoria, debe poder continuar la tarea con éxito, sin volver a preguntar lo ya resuelto y sin repetir lo ya descartado.

**Prueba del arranque en frío.** Cada vez que actualices el fichero, imagina que se borra todo el chat y que otra sesión solo dispone de `checkpoint.md` y del repositorio. ¿Puede responder «sí» a todo esto?

1. ¿Sabe qué se pide y cuándo está terminado?
2. ¿Sabe qué está hecho, qué está a medias y qué falta?
3. ¿Sabe por qué se tomaron las decisiones y qué no debe repetir?
4. ¿Sabe las preferencias y restricciones del usuario?
5. ¿Puede localizar los ficheros y ejecutar o comprobar cosas sin adivinar?
6. ¿Sabe cuál es el primer paso exacto?

Si alguna respuesta es «no», complétalo antes de seguir.

**No hay hooks ni scripts: nada te obliga a cumplir esto salvo seguir el protocolo.** Trátalo como parte de cada turno de trabajo, no como algo opcional. Si notas que te saltaste un paso, hazlo en cuanto lo notes.

Un **turno de trabajo** es cualquier respuesta en la que vayas a modificar ficheros, ejecutar comandos o investigar en varios pasos. La conversación pura (una pregunta rápida sin tocar nada) no lo necesita.

## Formato de `checkpoint.md`

Un único fichero, en el idioma del usuario. Si no existe, créalo con esta estructura:

```markdown
# Checkpoint — <título corto de la tarea>

- Estado: EN CURSO            <!-- EN CURSO | CERRADO -->
- Turno iniciado: <epoch> (<fecha y hora legibles>)
- Último checkpoint: <epoch> (<fecha y hora legibles>)
- Rama/commit al guardar: <rama @ hash corto, o "no es un repo git">

## Cómo retomar (léelo primero)
<3-6 líneas: qué es esta tarea en una frase, en qué punto está, qué hacer primero
(comando para comprobar el estado real y qué leer) y cómo mantener este fichero:
seguir la skill `checkpoint-md` si está disponible; si no, actualizarlo con este mismo formato.>

## Objetivo
- Petición original: <con las palabras del usuario o muy fiel a ellas>
- Resultado esperado y criterio de "terminado": <...>
- Fuera de alcance / no hacer: <lo que el usuario descartó o prohibió explícitamente>

## Contexto sintetizado
### Proyecto y entorno
<qué es el proyecto, stack y versiones relevantes, estructura que importa, comandos EXACTOS para
ejecutar/probar/desplegar, dependencias, accesos necesarios (sin secretos)>

### Historia resumida
<cronología comprimida de la conversación y del trabajo: qué se hizo o intentó y en qué orden,
dónde cambió el rumbo y por qué>

### Requisitos y preferencias del usuario
- <requisitos funcionales, estilo, idioma, tono, convenciones, límites, lo que valora y lo que le molesta>

### Decisiones tomadas
- <decisión> — porque <motivo>. Descartado: <alternativa> (porque <motivo>).

### Hallazgos y trampas
- <problema o hallazgo → causa → solución>. Intentos fallidos que no conviene repetir: <...>

### Mapa de ficheros
- `ruta/exacta` — <su papel; estado: nuevo / modificado / pendiente / no tocar>

### Glosario y supuestos
- <término propio de la tarea> → <significado>
- Supuesto sin confirmar: <...> (confirmar con el usuario si bloquea)

## Hecho
- [x] <cosa terminada y verificada, con ficheros relevantes>

## En curso
- <qué se hace exactamente, dónde (fichero/función) y qué falta para cerrarlo>

## Pendiente
- [ ] <pasos que faltan, en orden de ejecución>

## Próximo paso
<acción concreta con la que retomar, tan específica que alguien sin contexto pueda ejecutarla>
```

## Cómo sintetizar bien el contexto

- **Autocontenido.** Sin «como dijimos», «lo anterior», «el fichero de antes», ni referencias al chat o a tu memoria. Cada ítem debe entenderse solo. Define los términos propios de la tarea.
- **Concreto y copiable.** Rutas exactas, nombres exactos de funciones, comandos completos, versiones, URLs, IDs, valores. Fechas absolutas (nunca «ayer» o «mañana»).
- **Síntesis, no transcripción.** Conserva lo que cambiaría lo que haría la siguiente sesión: requisitos, el porqué de las decisiones, lo descartado, las trampas. Omite cómo se desarrolló la conversación, el ruido y los intentos triviales.
- **Cita literal solo cuando la formulación exacta importa** (requisitos ambiguos, restricciones, nombres, textos que el usuario dictó).
- **Integra, no apiles.** Al actualizar, fusiona lo nuevo en la sección que corresponda. Si algo cambió (un requisito, una decisión), sustituye lo viejo y deja una nota breve de qué cambió y por qué cuando afecte al trabajo.
- **Acotado.** Apunta a 100-250 líneas. Si crece, condensa lo antiguo (historia más corta, lo ya hecho que no condiciona el futuro en una línea), pero **nunca pierdas** requisitos, decisiones con su motivo, trampas ni el próximo paso. Puedes remitir por ruta a documentación que ya exista en el proyecto para el detalle.
- **Contrasta con la realidad.** Lo que figure como hecho debe comprobarse en el repositorio o ejecutando (`git status`, `git diff`, tests), no solo recordarlo.
- **Nunca guardes secretos** (tokens, contraseñas, claves): indica dónde están, no su valor.
- **Si el usuario cambia a otra tarea**, reemplaza el contenido; si es la misma, actualízalo.

## Protocolo

### 1. Al empezar un turno de trabajo (antes de tocar nada)

1. Si existe `checkpoint.md`, léelo **entero**. Excepción: si existe `kb/00-brief.md` (base de conocimiento de la skill `checkpoint-kb`), sigue el *Arranque* de esa skill en su lugar: lee el brief y consulta el grafo, sin releer el chat; `checkpoint.md` solo por secciones, o entero si la base está desfasada.
2. Si no existe, créalo ahora **sintetizando todo el contexto relevante de la conversación hasta este momento**, no solo del turno actual: la tarea puede llevar horas de chat antes de activar esta skill.
3. Si pone `Estado: EN CURSO`, el turno anterior **no se cerró** (interrupción o cierre brusco). Reconcilia primero: comprueba el estado real y corrige *Hecho / En curso / Pendiente* y el contexto que haya quedado desfasado. Marca como no verificado lo que no puedas comprobar.
4. Lee la hora: `date +%s` (en PowerShell: `[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()`).
5. En **una sola edición** escribe `Estado: EN CURSO`, `Turno iniciado` y `Último checkpoint` con la hora actual, y el plan de este turno en *En curso* / *Pendiente*. Así, aunque te interrumpan a los diez segundos, el fichero ya sabe qué ibas a hacer.

### 2. Durante el turno: reloj y cadencia

No tienes reloj; tienes que mirarlo.

- Truco para no gastar llamadas extra: añade `; echo "t=$(date +%s)"` a los comandos Bash que ya ibas a ejecutar.
- Si llevas 3-4 llamadas a herramientas sin ver la hora, léela con `date +%s`. Mírala también antes de empezar cada subtarea.
- Calcula `transcurrido = ahora − Turno iniciado` y `desde_último = ahora − Último checkpoint`:

| Transcurrido en el turno | Actualiza cuando `desde_último` sea |
|---|---|
| menos de 5 min | no hace falta (solo al empezar y al terminar) |
| 5 min o más | 120 s o más |
| 10 min o más | 60 s o más |

- **Actualización rápida** (la periódica): una edición breve de *Hecho / En curso / Pendiente / Próximo paso* y de cualquier decisión, hallazgo o fichero nuevo que haya surgido, más `Último checkpoint` con la hora actual. No hace falta revisar todo el contexto cada minuto. Sin comentarlo en el chat; sigue con la tarea.
- Si no ha cambiado nada real desde el último checkpoint, solo refresca `Último checkpoint`.

### 3. Al terminar el turno: ANTES de escribir la respuesta final

El orden importa: la respuesta final cierra tu turno y después ya no puedes editar nada.

1. **Actualización completa**: integra en *Contexto sintetizado* todo lo aprendido o decidido en el turno (requisitos nuevos, decisiones con su motivo, hallazgos, ficheros), actualiza *Hecho / En curso / Pendiente / Próximo paso*, y condensa si el fichero ha crecido demasiado.
2. Pasa la **prueba del arranque en frío**.
3. En la misma edición pon `Estado: CERRADO`, `Último checkpoint` con la hora actual y la rama/commit.
4. Si existe `kb/` (skill `checkpoint-kb`), sincroniza la base con el checkpoint y actualiza el grafo siguiendo esa skill. Es lo último que haces antes de responder.
5. Solo entonces escribe la respuesta, con como mucho una línea «✓ checkpoint actualizado» (o «✓ checkpoint y base actualizados» si hay `kb/`).

Antes de dar por terminado cualquier turno de trabajo, hazte esta pregunta: **«¿he actualizado checkpoint.md, pasado la prueba en frío, puesto CERRADO y sincronizado la base si existe?»** Si no, hazlo ahora.

### 4. Al retomar en una sesión nueva o tras compactar

Si el usuario dice «lee checkpoint.md y continúa», o existe el fichero y la tarea sigue:

1. Si existe `kb/00-brief.md`, arranca con la skill `checkpoint-kb` (brief + consultas al grafo; nunca releas el chat ni transcripts) y lee `checkpoint.md` solo si la base está desfasada. Si no hay base, léelo entero. En ambos casos comprueba con el repositorio (`git status`/`git diff`, tests rápidos) que refleja la realidad. Si discrepan, manda la realidad y corrige el fichero.
2. Resume al usuario en 2-4 líneas lo que has entendido y desde dónde continúas. No vuelvas a preguntar lo que el fichero ya responde; pregunta solo por los supuestos sin confirmar que bloqueen.
3. Continúa desde *Próximo paso* aplicando este mismo protocolo.

## Límites (sé claro con el usuario si pregunta)

- **Nada fuerza el cumplimiento.** Es un protocolo, no un mecanismo: puedes olvidarlo, sobre todo en tareas muy largas.
- **La calidad de la síntesis depende de ti.** La prueba del arranque en frío y el contraste con el repositorio son la defensa contra resúmenes vagos o desactualizados.
- **Interrupciones**: al pulsar Esc no tienes oportunidad de escribir. Se mitiga con el plan guardado al empezar y se detecta en el siguiente turno por `Estado: EN CURSO`.
- **La cadencia es aproximada**: solo puedes mirar la hora entre llamadas a herramientas, y una herramienta larga retrasa el siguiente chequeo.
- **Persistencia**: esta skill solo pesa en tu contexto mientras está activa y puede diluirse tras compactar. Para hacerla permanente, **ofrece** al usuario (sin editar nada sin su permiso) añadir esto a su `CLAUDE.md`:

```markdown
## Checkpoint
En todo turno de trabajo sigue la skill `checkpoint-md`: lee `checkpoint.md` al empezar (si pone Estado: EN CURSO, reconcilia), actualízalo antes de dar la respuesta final con el contexto sintetizado y el estado, marcando Estado: CERRADO, y en tareas largas cada 2 min pasados 5 min y cada 1 min pasados 10 min.
```

Sugiere también añadir `checkpoint.md` al `.gitignore` si no quiere versionarlo, y recuérdale que para continuar en un chat nuevo basta con decir: «Lee checkpoint.md y continúa».---
name: "checkpoint-kb"
description: "Construye y mantiene con graphify una base de conocimiento alimentada por checkpoint.md y obliga a arrancar solo desde ella, sin releer el chat. Úsala al empezar sesión o tras compactar si existe kb/, al cerrar turnos con checkpoint-md, y si piden graphify, base de conocimiento o ahorrar tokens."
---

# Base de conocimiento con graphify (alimentada por checkpoint-md)

Objetivo: que una sesión nueva arranque **solo desde la base** y no gaste tokens releyendo el chat.

| Capa | Qué es | Papel |
|---|---|---|
| Chat | Conversación | Efímero. **Nunca es fuente.** |
| `checkpoint.md` | Traspaso de la skill `checkpoint-md` | Fuente escrita de verdad (derivada de la realidad del repo). |
| `kb/` | El checkpoint troceado en notas atómicas | Lo que graphify indexa. |
| `graphify-out/` | `graph.json`, `GRAPH_REPORT.md`, `cache/` | Índice consultable: se pregunta, no se lee. |

Si discrepan: **repositorio real > `checkpoint.md` > `kb/`**. La base es derivada; si dudas, corrígela desde el checkpoint.

## Regla de oro: no releer el chat

Salvo petición explícita del usuario, **prohibido**: releer o resumir el historial para «ponerte al día», abrir transcripts (`~/.claude/projects/**/*.jsonl`, exportaciones de chat) o pedir que te peguen otra vez el contexto.

Si te falta información, sube esta escalera y para en cuanto la tengas:
1. `kb/00-brief.md` → 2. `graphify query` → 3. la nota concreta → 4. sección concreta de `checkpoint.md` → 5. **una** pregunta precisa al usuario. Nunca el chat.

Única excepción, la **ingesta**: si el usuario aporta un chat o transcript para retomar, léelo una sola vez (por trozos si es enorme), destílalo a `checkpoint.md` y a `kb/`, anota en `kb/historia.md` «Ingestado: <fuente>, <fecha>» y no lo vuelvas a abrir.

## Estructura de `kb/`

```
kb/
  00-brief.md              ≤ 60 líneas. Se lee entero al arrancar.
  requisitos/R-001-slug.md  una nota por requisito/preferencia
  decisiones/D-001-slug.md  una por decisión (con motivo y descartado)
  hallazgos/H-001-slug.md   una por trampa/hallazgo (causa → solución, intentos fallidos)
  ficheros.md              mapa de ficheros (una línea por ruta)
  glosario.md              términos y supuestos sin confirmar
  historia.md              cronología comprimida (≤ 40 líneas)
  .graphifyignore          contiene: 00-brief.md
```

**Nota atómica** (2-8 líneas de cuerpo, autocontenida, sin «como dijimos»):

```markdown
---
id: D-003
tipo: decision            # requisito | decision | hallazgo
estado: vigente           # vigente | reemplazada | descartada | resuelto
actualizado: 2026-11-03
reemplaza: D-001          # opcional
---
# Usar SQLite en vez de Postgres
Porque <motivo>. Descartado: Postgres (porque <motivo>). Afecta a `src/db.py`.
Relacionado: [[R-002]], [[H-001]]
```

- Enlaza con `[[ID]]` lo relacionado (causa↔decisión↔fichero): son las aristas que graphify aprovecha.
- **Nunca borres** una nota: si cambia, la antigua pasa a `reemplazada` (con `reemplazada_por`) y se crea la nueva. Lo descartado es memoria de «qué no repetir».
- Sin secretos: indica dónde están, no su valor.

**`00-brief.md`** (se reescribe entero en cada sincronización):

```markdown
---
checkpoint_sha: <sha256>     # de checkpoint.md desde "## Cómo retomar"
sincronizado: <epoch> (<fecha legible>)
grafo_json: <ruta a graph.json>
grafo: al_dia                # al_dia | desfasado
---
# Brief — <tarea>
Cómo retomar: <3-5 líneas>
Objetivo y criterio de terminado: <...>
No hacer / límites: <...>
Estado: hecho <1-3 líneas> · en curso <...> · pendiente <≤5 siguientes; el resto en checkpoint.md#Pendiente>
Próximo paso: <acción exacta>
Índice vigente: R-001 <título>; D-001 <título>; H-001 <título> ...
```

## Preparación (una sola vez)

1. `command -v graphify`. Si falta, pide permiso para instalarlo: `uv tool install graphifyy` o `pip install graphifyy`, y luego `graphify install` (el paquete lleva dos «y»; el comando es `graphify`). Ejecuta `graphify --help` y `graphify query --help` y **adapta los comandos de esta skill a lo que tu versión admita**.
2. Crea `kb/` con la estructura y `kb/.graphifyignore`. Si el proyecto ya usa graphify para el código, no lo toques: la base va en su propio grafo (`kb/`) y las notas enlazan el código por ruta.
3. **Arranque inicial**: si existe `checkpoint.md`, genera `kb/` a partir de él (no del chat). Si no existe, deja que `checkpoint-md` lo cree (única lectura del chat) y deriva `kb/` de él.
4. Construye el grafo: invoca la skill `graphify` sobre `./kb` (`/graphify ./kb`). Localiza el resultado con `find . -path '*graphify-out*' -name graph.json` y anota la ruta en `grafo_json` del brief. Prueba: `graphify query "próximo paso" --budget 300 --graph <ruta>` debe devolver algo.
5. **Ofrece** (sin editar nada sin permiso):
   - Añadir a `CLAUDE.md`:
     ```markdown
     ## Base de conocimiento (checkpoint-kb)
     Al empezar sesión, tras compactar o /clear: NO releas el chat ni transcripts. Lee `kb/00-brief.md`, consulta `graphify query` y abre solo las notas devueltas (skill `checkpoint-kb`). Al cerrar cada turno de trabajo, sincroniza `kb/` con `checkpoint.md` y actualiza el grafo.
     ```
   - Bloquear la lectura de transcripts en `.claude/settings.json`: `{"permissions": {"deny": ["Read(~/.claude/projects/**)"]}}` (no cubre lecturas por Bash).
   - Si el proyecto no tiene graphify configurado, `graphify claude install` (añade un recordatorio a `CLAUDE.md` y un hook previo a Glob/Grep que empuja hacia el grafo; se quita con `graphify claude uninstall`). Si tu versión admite `--strict`, bloquea la primera lectura de ficheros en bruto.
   - Decidir si versionan `kb/` y `graphify-out/` (son el traspaso: suele convenir) o los añaden a `.gitignore`.

## Sincronización: al cerrar cada turno de trabajo

Se engancha al paso 3 de `checkpoint-md`. Orden: **(1)** actualización completa de `checkpoint.md` → **(2)** `Estado: CERRADO` → **(3) esta sincronización, lo último antes de responder**. Si algo interrumpe entre (2) y (3), el desfase se detecta solo en el siguiente arranque.

En las actualizaciones rápidas periódicas **no** sincronices.

1. **¿Hay algo que sincronizar?**
   ```bash
   H=$(sed -n '/^## Cómo retomar/,$p' checkpoint.md | sha256sum | cut -d' ' -f1)
   grep -q "^checkpoint_sha: $H" kb/00-brief.md && echo SINCRONIZADA || echo DESFASADA
   ```
   Si sale SINCRONIZADA, termina aquí.
2. **Crea o actualiza solo lo que cambió en este turno** (lo sabes porque acabas de integrarlo; no releas el checkpoint entero). Nuevo ID = último + 1:
   ```bash
   next(){ l=$(ls kb/$1 2>/dev/null | grep -oE "^$2-[0-9]+" | sort | tail -1); l=${l:-$2-000}; printf '%s-%03d\n' $2 $((10#${l#$2-}+1)); }
   next decisiones D     # → D-004 (D-001 si la carpeta está vacía)
   ```
   Si la sincronización llega tras una interrupción o sin saber qué cambió, haz una **reconciliación completa**: lee `checkpoint.md` una vez y compáralo con el índice del brief y con `grep -rl` por ID.
3. **Reescribe `00-brief.md`**, añade 1-3 líneas a `historia.md` (condensa si pasa de 40) y toca `ficheros.md` / `glosario.md` solo si hay entradas nuevas.
4. **Comprobaciones** (antes de actualizar el grafo):
   ```bash
   wc -l < kb/00-brief.md                                               # ≤ 60
   ls kb/*/ | grep -oE '^[RDH]-[0-9]+' | sort | uniq -d                  # IDs duplicados: nada
   grep -rhoE '\[\[[RDH]-[0-9]+\]\]' kb | tr -d '[]' | sort -u | while read id; do
     ls kb/*/"$id"-*.md >/dev/null 2>&1 || echo "enlace roto: $id"; done  # roto: nada
   grep -rnEi '(api[_-]?key|secret|token|passw(or)?d)[[:space:]]*[:=][[:space:]]*[^[:space:]]{8,}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{30,}' kb   # secretos: nada
   ```
5. **Actualiza el grafo solo si cambió alguna nota atómica** (`R-`, `D-`, `H-`, `ficheros`, `glosario`, `historia`): invoca la skill `graphify` con `./kb --update`, que reextrae solo los ficheros cambiados (caché SHA256). Si el turno solo movió Hecho / En curso / Pendiente, basta reescribir el brief: se lee directo, no por el grafo. No pegues en el chat la salida de graphify.
   - Si graphify falla o no está: no bloquees el cierre. Pon `grafo: desfasado` en el brief y reintenta al empezar la siguiente sesión.
   - Notas cambiadas desde el último grafo: `find kb -name '*.md' ! -name 00-brief.md -newer "<grafo_json>"`.
6. **Cierra**: escribe en el brief `checkpoint_sha: $H`, `sincronizado` (`date +%s`), `grafo: al_dia`. Responde con como mucho una línea: «✓ checkpoint y base actualizados».

## Arranque: sesión nueva, tras compactar, /clear o --resume

Sustituye a la lectura completa de `checkpoint.md` de `checkpoint-md` mientras la base esté sincronizada. Orden estricto; para en cuanto tengas lo necesario:

1. **No leas el chat ni transcripts.**
2. Si no existe `kb/00-brief.md`: no hay base. Si existe `checkpoint.md`, haz la preparación (punto 3); si no, trabaja normal y ofrece crearla.
3. Lee `kb/00-brief.md` entero. Es lo único de lectura obligatoria.
4. Comprueba el desfase: `head -6 checkpoint.md` (si pone `Estado: EN CURSO`, el turno anterior no se cerró) y el comando de la sincronización paso 1. Si está DESFASADA o EN CURSO: reconcilia como indica `checkpoint-md` (contrasta con `git status`/`git diff`) y sincroniza la base antes de seguir.
5. Para lo que necesites saber, **pregunta al grafo** en vez de leer ficheros:
   `graphify query "<pregunta concreta>" --budget 800 --graph <grafo_json>`
   Para cadenas causales («¿por qué se decidió X?») añade `--dfs`; si tu versión lo admite, `graphify explain "<nota>"` y `graphify path "<A>" "<B>"`. Abre con Read **solo** las notas que devuelva la consulta.
6. Si el grafo no está disponible: `grep -rn "<término>" kb/` (local y barato) antes de tocar `checkpoint.md`.
7. `checkpoint.md` solo si la base está desfasada o necesitas una sección exacta; lee por secciones (`grep -n '^## ' checkpoint.md` y Read con `offset`/`limit`), no entero.
8. Resume al usuario en 2-4 líneas lo que has entendido a partir del brief, pregunta solo por supuestos bloqueantes y continúa por *Próximo paso*.

Presupuesto de un arranque normal: brief + 3 consultas como mucho.

## Cambio de tarea

Si `checkpoint-md` reemplaza el contenido por otra tarea, **no borres**: mueve `kb/` y su grafo a `.kb-archivo/<slug>-<fecha>/`, añádelo a `.graphifyignore` y crea una base nueva.

## Límites (sé claro con el usuario si pregunta)

- **Nada fuerza el cumplimiento.** Es un protocolo; el hook de graphify solo empuja hacia el grafo antes de Glob/Grep, y la regla `deny` no cubre Bash. En tareas muy largas puede diluirse: por eso el bloque de `CLAUDE.md`.
- **El grafo de documentos gasta tokens al construirse** (graphify extrae el markdown con el modelo). Compensa porque solo se reextraen las notas cambiadas y cada arranque deja de releer el chat. Notas atómicas y pocas ediciones por turno mantienen ese coste bajo.
- **Los comandos de graphify** (flags, ubicación de `graphify-out/`) se han tomado de su documentación pública y pueden cambiar entre versiones: ante la duda manda `graphify --help`.
- **La calidad depende de las notas.** Si una nota es vaga, la consulta devolverá algo vago: pasa la prueba del arranque en frío de `checkpoint-md` también sobre `kb/00-brief.md`.