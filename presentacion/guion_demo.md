# Guion de la demostración (5 minutos)

**Demo académica con datos ficticios.** Los números de este guion salen de la API local con los
modelos entrenados con corte 2026-04-23. Si reentrena, los viajes del modelo pueden variar un poco.
Preparación previa: ver la lista de verificación al final.

## Recorrido de 5 minutos

### Minuto 0:00 a 0:45. Contexto y rótulo

- **Clic**: abrir http://localhost:5173. Señalar el rótulo «Demo académica con datos ficticios» de la barra superior y las tres pestañas (Caso por escenario, Simulación de turno, Indicadores) y el botón «Modelos IA».
- **Decir**: «Esta es una torre de despacho de móviles. La solicitud llega ya clasificada: el sistema no clasifica. Recomienda y explica; quien decide es la persona. Todo es local, con datos ficticios y presupuesto cero.»
- Dejar la modalidad en ASISTIDA (selector de la barra superior).

### Minuto 0:45 a 2:00. ESC-01-S01 asistido

- **Clic**: en la cola, abrir **ESC-01-S01** (código 03, consulta, objetivo 90 min).
- **Decir**: «Aquí hay mapa, flota y tablas. La recomendación es la MOV-005, una VMD, que llega en 12,1 min contra un objetivo de 90: cumple con 77,9 min de margen. La explicación está en una frase: de dónde sale, cuánto viaja, cuánto llega. Cada móvil trae su compatibilidad con el código (aquí «Preferida») y la tarifa con la que se calculó el costo; si hubiera posible traslado, el encabezado lo marca.»
- Mostrar que en MANUAL no aparecen preferencias ni ranking (no se revela la recomendación).
- **Clic**: abrir los descartes. **Decir**: «Las TAM (001, 006, 013, 019) no están permitidas para un código 03, y las 012 y 024 están inactivas (R05). Nada desaparece sin motivo.»
- **Clic**: «Elegir alternativa 1» y «Confirmar decisión». **Decir**: «La decisión se registra con el tiempo que tardé y si coincide con lo sugerido.»
- **Clic**: «Ver revisión». **Decir**: «Solo ahora se muestra la decisión de referencia del despachador, y se compara. La referencia no se ve antes para no sesgar el ensayo.»

### Minuto 2:00 a 3:00. ESC-02-S01: efecto del tráfico e insignia IA

- **Clic**: abrir **ESC-02-S01** (código 02, objetivo 20 min, hora pico).
- **Decir**: «La primera alternativa es la TAB MOV-025: llega en 15,1 min y cumple con 4,9 min de margen. Fíjense en la insignia IA junto al viaje: el modelo estima 14,1 min, y la fórmula, que es tiempo en valle × factor de tráfico, daría 15,3 × 1,60 = 24,48, o sea 24,5 min. Con la fórmula no cumpliría el objetivo de 20.»
- **Decir**: «Debajo del margen la tarjeta dice “Con la fórmula: llegada 25,5 min (excede en 5,5 min)”: el modelo cambia el resultado y la fórmula queda visible. Esa diferencia es una propiedad de los datos ficticios.» Para esta parte de criterios, sin IA, arranque la API con `EMI_ESTIMADOR_VIAJE=formula`.
- **Clic**: pasar el cursor sobre la insignia IA (tooltip: «Viaje estimado por modelo IA; fórmula: X min»).
- **Decir**: «La IA solo estima el tiempo de viaje. No clasifica, no cambia quién es elegible y no decide. Puede cambiar qué regla se activa o el costo, pero nunca los umbrales.» Confirmar la decisión si se quiere dejar un ensayo con modelo.

### Minuto 3:00 a 4:00. ESC-04-S01: plan R04

- **Clic**: abrir **ESC-04-S01** (código 01, objetivo 15 min).
- **Decir**: «Ninguna ambulancia llega a tiempo. La regla R04 propone un plan de dos móviles en una sola alternativa: la VMD MOV-016 llega en 5,7 min para estabilizar (rol primer respondiente) y la TAM MOV-013 llega en 30,1 min, tras liberarse en 21 min, para atención y traslado. Ventaja de 24,4 min, por encima del umbral de 12.»
- **Clic**: «Elegir alternativa 1» y «Confirmar decisión». **Decir**: «Se guarda una sola fila con dos móviles y dos roles; la primera llegada se mide con la VMD.»
- **Clic**: «Continuar al punto 2». **Decir**: «El segundo punto es la ambulancia del plan. Se decide con el estado que dejó la decisión del primero.» (Opcional: «Ver revisión» al terminar.)

### Minuto 4:00 a 5:00. Indicadores

- **Clic**: pestaña **Indicadores** (si hay un caso abierto, termínelo o ciérrelo; la pestaña explica en su `title` por qué está bloqueada). Pulsar «Actualizar».
- **Decir**: «Aquí están los ensayos: cuántas decisiones, mediana de tiempo y por modalidad, ASISTIDA frente a MANUAL. El cumplimiento se muestra como `n/den (pct)`: solo cuentan las decisiones medibles y el denominador va siempre visible. Las PENDIENTE y los puntos no medibles van aparte.»
- **Decir** (R02): «En los códigos 01 y 02 el cronómetro avisa “R02: más de 2 min” si tardo más de 2 minutos en decidir; Indicadores lo cuenta como R02 (≤2 min) en 01/02, solo con los casos por escenario.»
- **Clic**: abrir «Sus ensayos frente a la referencia» (5b, plegada). **Decir**: «Aquí se compara lo que yo decidí en esta sesión con la referencia en el mismo estado y con el mismo estimador: misma móvil, llegada, km y costo, con denominadores. Solo salen los puntos que ya decidí.»
- **Clic**: abrir «Comparación con la referencia» (plegada por defecto, con su aviso). **Decir**: «Es el banco de 14 escenarios: la referencia cumple 47 de 58 solicitudes y el motor 49 de 58. Son estimaciones sobre datos ficticios; no es un ahorro real.»
- **Clic**: bajar a «Línea base ficticia». **Decir**: «Esto viene de otro archivo y está separado y rotulado a propósito: no se mezcla con los ensayos ni afirma mejoras.»
- Cierre: «El sistema recomienda, explica y registra; la persona decide.»

## Extensión opcional (5 minutos)

### Simulación de turno

1. **Clic**: pestaña «Simulación de turno». Elegir foto **ESC-02**, **200 llamadas** y una **semilla fija** (por ejemplo 2026) para poder repetir el turno. Clic en «Iniciar turno».
2. **Decir**: «200 llamadas en 4 h son unas 4 veces el histórico de la franja: es un escenario de estrés. Las llamadas son sintéticas, muestreadas del histórico ficticio. Con la misma semilla se repite el turno.»
3. **Clic**: avanzar con `+5 min` o `+15 min` (o «Reproducir»). Mostrar que el reloj no avanza mientras hay una llamada abierta.
4. **Decir**: «La cola respeta R01: primero los 01, luego los 02, y por orden de llegada dentro de cada código. R02 mide que se pase a despacho en 2 minutos o menos.»
5. **Clic**: abrir una llamada de la cola, elegir y «Confirmar decisión». **Decir**: «Es el mismo panel de decisión; la móvil queda ocupada y vuelve a quedar libre por la duración operativa, que usa la mediana histórica porque el modelo de duración no mejoró la referencia.»
6. **Decir**, mirando las métricas: «Sin sesgo de supervivencia: el cumplimiento cuenta también las pendientes que ya excedieron el objetivo en el denominador. La espera de las despachadas y la de las pendientes van en columnas separadas.»
7. **Clic**: filtros de la flota (tipo, estado, código). **Decir**: «Afectan al mapa y a la tabla de flota.»

### Panel Modelos IA

- **Clic**: botón «Modelos IA».
- **Decir**: «Viaje: el modelo híbrido se usa en 01 y 02 y la fórmula en el resto. En validación temporal con corte 2026-04-23, el error medio absoluto es 2,32 min frente a 3,71 de la fórmula. Pero la referencia fuerte, una tabla de cociente por código, saca 2,37: el bosque gana por poco. Duración operativa: está inactiva, porque 13,53 min no mejora los 13,31 de la mediana. Prefiero mostrarlo así a esconderlo.»

## Preguntas probables del jurado

- **¿Por qué la IA no decide?** Porque es una decisión con consecuencias sobre una persona y la responsabilidad debe ser humana. La IA solo estima dos cantidades (tiempo de viaje y duración) y no toca el código clínico ni la elegibilidad. Además, el sistema registra si la persona siguió la sugerencia.
- **¿Por qué el modelo cambia tanto el viaje en 01/02?** Porque con datos ficticios los viajes observados de las urgencias son mucho menores que valle × factor en hora pico (error de la fórmula 7,6 y 8,4 min en 01 y 02 contra 2,0 y 1,7 del modelo). En ESC-02-S01: 24,5 contra 14,1 min. En 07, 03 y 06 no mejora y se usa la fórmula. Es una propiedad de los datos ficticios, no una afirmación sobre la operación real.
- **¿Qué pasa sin internet?** Todo funciona porque la API, los datos y los modelos son locales. Solo se pierde el fondo del mapa (teselas de OpenStreetMap); la información sigue en las tablas de flota.
- **¿Qué tan reales son los datos?** Son ficticios: históricos, móviles, zonas y escenarios inventados para el ejercicio. Las ubicaciones usan centroides de zona y el tráfico es un factor horario, no tráfico en vivo. Sirve para demostrar el método, no para medir el desempeño real.
- **¿Por qué 200 llamadas?** El histórico ficticio da unas 53 a 55 llamadas por día en la franja, así que 200 en 4 h es unas 4 veces esa carga: un escenario de estrés que hace visible la cola. Es configurable de 1 a 400 y la semilla permite repetirlo.
- **¿El motor es mejor que el despachador?** No se afirma: en el banco el motor cumple 49 de 58 y la referencia 47 de 58, sobre datos ficticios y con la fórmula de viaje; es una comparación, no una prueba de mejora.

## Lista de verificación previa a la demo

- [ ] API arriba en el puerto 8000: `GET http://127.0.0.1:8000/api/salud`.
- [ ] Web arriba en http://localhost:5173 (puerto fijo; si está ocupado, Vite falla).
- [ ] Datos preparados (`datos\entrada\*.csv`, ver el README) y modelos entrenados (`datos\modelos\metricas.json`); `GET /api/modelos` debe mostrar el viaje activo con segmentos 01 y 02. Si reentrenó, reinicie la API.
- [ ] Registro limpio o temporal: no hay precarga, pero el `datos\registro\decisiones.csv` puede traer decisiones de ensayos previos. Para empezar de cero, respáldelo o arranque la API con `EMI_REGISTRO` apuntando a un archivo temporal; Indicadores mostrará solo las decisiones nuevas.
- [ ] Navegador con internet para el mapa base (o avisar que sin conexión el mapa sale sin fondo).
- [ ] Modalidad ASISTIDA; pestaña nueva (cada pestaña tiene su propia sesión).
- [ ] Ensayar los tres casos (ESC-01-S01, ESC-02-S01, ESC-04-S01) y la semilla del turno.
- [ ] Rótulo «Demo académica con datos ficticios» visible en todas las vistas.
