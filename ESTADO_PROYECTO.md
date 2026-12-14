# Encuesta de cierre y revisión de ventas e IVA

## Fecha, hora y autor

14 de diciembre de 2026, 18:05 en Bogotá. Codex para Alvino. Rama `feat/encuesta-piloto-20261214`, sobre `a3844d9`.

## Fase y actividad del F-DC-124

Objetivo 3. Obtener retroalimentación de usuarios del prototipo y comprobar el funcionamiento de las tareas sobre las que se solicita opinión.

## Cambios

El aviso inicial tiene una sola acción. El formulario requiere decidir cómo continuar. Quien participe debe consentir y contestar al menos una pregunta abierta. Quien no haya probado el producto puede conocerlo antes de opinar. Las personas que declinan quedan fuera de los resultados.

El catálogo, la caja y el informe de SuperAdmin emplean la condición efectiva de IVA. Las cuentas pendientes deben confirmarla antes de registrar ventas o importar ventas en un libro unificado. Se revisaron las tarifas en Excel, los descuentos, el redondeo por línea, las cantidades acumuladas en caja y los ingresos de artículos archivados en las gráficas. Los datos de práctica quedan fuera de los indicadores revisados.

## Pruebas y alcance

Los casos sintéticos de conciliación reproducen una venta de tres artículos con unidades fraccionadas y descuentos. Con una base de $20.000 y costo de $13.100 se esperan $6.900 de utilidad bruta y un margen del 34,5 %. Los totales cobrados son $20.000 sin IVA, $21.000 al 5 %, $23.800 al 19 % y $22.630 con tarifas por artículo. Se comparan caja, catálogo, indicadores, distribuciones, inventario y anulación.

Pasaron 127 pruebas de Python en el entorno local, las cinco de PostgreSQL 17 en una instancia temporal aparte y 20 pruebas de JavaScript. Ruff sin hallazgos. Starlette avisó sobre una dependencia del cliente de pruebas. En Chromium a 1280, 360 y 320 píxeles se comprobó la invitación, la decisión, el comentario obligatorio, el reintento tras fallo y el regreso al recorrido. No se ejecutó la suite histórica completa de navegador ni se accedió a datos de producción.

## Arranque y comprobaciones

Seguir la [guía del piloto](empresarial/docs/ENCUESTA_PILOTO.md). Revisar respaldo y exclusión del piloto interno, desplegar Empresarial y comprobar la versión en `/ready`. Para las empresas que usaron el importador anterior, revisar el motivo de la última confirmación en Mis Datos. La actualización conserva las ventas históricas.

## Siguiente paso

Juan Felipe despliega la rama o la integra antes de actualizar. Comprobar el aviso en una sesión autorizada. Tras la participación de al menos tres empresas distintas, el equipo podrá consultar el detalle en SuperAdmin y analizar los comentarios por tema. En el F-DC-125, distinguir estas opiniones de las evaluaciones observadas y de las entrevistas.

---

# Encuesta posterior al uso en Empresarial

## Fecha, hora y autor

14 de diciembre de 2026, jornada de la tarde en Bogotá. Codex para Alvino, con base en la revisión f424c37.

## Fase y actividad del F-DC-124

Objetivo 3. Recoger opiniones sobre la utilidad del prototipo y las funciones prioritarias. El instrumento es una encuesta voluntaria complementaria.

## Cambios

El tablero invita una vez por usuario de empresa y campaña. Las opciones permiten probar primero, participar con consentimiento o declinar. El informe privado de SuperAdmin separa el número de personas del de empresas y agrupa las respuestas por pregunta. Se mantiene separada la evaluación observada de Research Studio.

## Pruebas y alcance

Se aprobaron 119 pruebas locales de unidad, seguridad e integración, cinco adicionales en PostgreSQL 17 y 19 de JavaScript. Se comprobó el flujo de la encuesta en Chromium a 1280, 360 y 320 píxeles con usuarios sintéticos. Se verificaron el aviso, la postergación, el rechazo voluntario, el reintento, la persistencia, el umbral del CSV y el control de duplicados. Ruff pasó sin observaciones. Starlette avisó de una futura incompatibilidad del cliente de pruebas. No se actualizó producción ni se recogieron opiniones de participantes durante las pruebas.

## Arranque y comprobaciones

Seguir la [guía de despliegue y lectura](empresarial/docs/ENCUESTA_PILOTO.md). La encuesta se activa con el arranque de Empresarial, sin una migración manual. El equipo interno debe abstenerse de enviar evaluaciones de prueba a producción.

## Siguiente paso

El responsable del servidor debe desplegar Empresarial y verificar la versión publicada. Al cerrar la campaña, conservar en privado el informe y separar las opiniones del uso observado en el F-DC-125.

---

# Entrega al responsable del repositorio

## Fecha, hora y autor

14 de diciembre de 2026, 9:15 a. m. de Bogotá. Codex para Alvino.

## Fase y actividad del F-DC-124

Revisión del diagnóstico de mercado, del prototipo y de los escenarios financieros. [Material para el equipo](entrega_academica/F_DC_125/README.md).

## Cambios

La rama de entrega incorpora los cinco cambios de la rama principal hasta `2295d04`. Al abrir una venta normal, el carrito queda vacío para buscar el primer artículo. La venta rápida conserva la selección y la práctica toma el producto creado en el tutorial. Una prueba cubre los tres casos. Los documentos académicos están cifrados y excluidos de la imagen Docker.

## Pruebas y alcance

En bases locales de prueba pasaron 71 casos de Research Studio y 115 de unidad, seguridad e integración de Empresarial. Los cuatro casos adicionales de PostgreSQL 17 pasaron en una instancia temporal independiente. Cubrieron ventas simultáneas, anulaciones, restauración de respaldo con IVA e inventario, limpieza de práctica e históricos. La instancia se apagó al terminar. Pasaron 19 pruebas JavaScript y se verificaron 78 saldos en seis escenarios del modelo. El cliente de pruebas de Starlette emitió una advertencia de compatibilidad futura con httpx.

Esta revisión no incluyó un nuevo recorrido de extremo a extremo en navegador ni una comprobación en producción. La evidencia técnica no demuestra adopción por las empresas.

## Arranque y comprobaciones

Con cada entorno de pruebas activo, ejecutar `python -m pytest tests` desde la raíz para Research Studio y `python -m pytest tests/unit tests/security tests/integration` desde `empresarial` para la aplicación comercial. Los cuatro casos de PostgreSQL requieren la instancia sintética dedicada que describe `test_pilot_postgres.py`. Desde la raíz, ejecutar `node --test empresarial/tests/frontend/*.test.cjs` y `node entrega_academica/F_DC_125/test.cjs`.

## Siguiente paso

El responsable del servidor puede revisar la rama `docs/entrega-fdc125-20261212` frente a `main`, comprobar el respaldo y decidir la integración y el despliegue. Tras actualizar, verificar acceso, búsqueda, venta rápida, práctica y separación entre datos de campo y de demostración con una cuenta de prueba. Mantener el material académico fuera del servidor.

---

# Revisión del recorrido y las gráficas

## Fecha, hora y autor

12 de diciembre de 2026, jornada de la tarde en Bogotá. Codex para Alvino, sobre la revisión 8b54791 de JuanFe28/Datapyme.

## Fase y actividad del F-DC-124

Objetivos 1 y 3. Revisión del diagnóstico de mercado y del flujo asistido del prototipo.

## Cambios

El tutorial espera la confirmación del servidor al guardar el artículo y registrar la venta. Selecciona el artículo recién creado, actualiza los importes de ejemplo y permite abrir la ayuda de los indicadores con toque o teclado. Research Studio recupera su módulo principal si falta una dependencia del montaje comercial opcional. El filtro inicial separa de las encuestas de campo las empresas identificadas con la marca de demostración del generador. Se distingue el tamaño declarado según la población del F-DC-124. Las microempresas pueden responder y se conservan en la caracterización, fuera del conteo válido de PyMEs. La exportación PDF incluye también las distribuciones de IVA.

## Pruebas y alcance

Research Studio pasó 71 pruebas. Empresarial pasó 108 pruebas Python de unidad, integración y seguridad. Se omitieron cuatro de PostgreSQL. Los 15 casos de JavaScript pasaron. En el navegador se reprodujo el carrito vacío y se probó la corrección con dos artículos de práctica, confirmación de venta, conservación y limpieza. Se comprobó la ayuda en pantalla estrecha. Las ocho encuestas generadas para la prueba aparecieron al seleccionar la demostración y quedaron fuera del panel de campo. Todas estas comprobaciones utilizaron bases temporales.

## Arranque y comprobaciones

Ejecutar cada plataforma en su entorno y base dedicada. En Empresarial, abrir «Ver tutorial guiado», revisar los precios, pulsar «Guardar y seguir», verificar el código de artículo, continuar y confirmar la práctica. La decisión de conservar o borrar corresponde a los datos de práctica de la empresa. En Research Studio, verificar «Origen de los registros» en Análisis y en Reportes antes de exportar. Las hojas auxiliares de Canvas, escenarios y notas del Excel siguen siendo globales y requieren revisión manual de procedencia.

## Siguiente paso

Revisar con el equipo los tamaños históricos, ya que el registro anterior agrupaba micro y pequeña empresa. Validar el corte, los consentimientos y la procedencia de registros sin marca de demo. M21 informa interés y las pruebas de uso se documentan por separado. Pendientes el acceso autorizado al panel real, la revisión de los cambios en la rama compartida y el despliegue de la versión aprobada.

# Registro anterior — cierre del piloto acompañado

## Fecha, hora y autor/agente

17/11/2026, America/Bogota. Codex para Alvino; hora exacta no registrada.
Repositorio JuanFe28/Datapyme, revisión sobre c7d3731. Cambios de Juan Felipe
preservados. Carpeta local: `02_APLICATIVO_PYMES/.local/juanfe-demo-20261113`.

## Fase y actividad del F-DC-124

Preparación para uso y comentarios de empresas durante cinco días, actividades
3.6–3.8 y correcciones del núcleo comercial. No se declara terminada la
investigación ni su validación humana. Research Studio y F-DC-125 no se modificaron.

## Resumen técnico de cambios

Se corrigieron importación CSV/Excel, duplicados y previsualización, cantidades
por peso y redondeo, accesibilidad, texto/atributos importados interpretables como
HTML y cierre de práctica rechazado por el servidor. El historial conserva fecha,
referencia única por empresa, costo e IVA de origen; no modifica stock ni al
importarlo ni al anularlo. Tabla nueva aditiva `historical_sale_references`.

Se retiraron métricas/gráficos de ejemplo para cuentas sin historia. La proyección
requiere meses calendario completos consecutivos, conserva cero y describe R²
como ajuste histórico. No se reescriben registros antiguos automáticamente.

## Estado de pruebas y evidencia

**96 pruebas Python aprobadas**, incluidas cuatro PostgreSQL 17 local, y **once
JavaScript aprobadas**. Un aviso Starlette/httpx. PostgreSQL comprobó ventas y
anulaciones simultáneas, recuperación `pg_dump`/`pg_restore`, práctica e históricos.

Recorrido visible de los cuatro perfiles demo: propietario en tres prioridades
de interfaz y superadmin. Alta/edición, venta/comprobante/anulación, falta de stock,
IVA, importación y descarga CSV, histórico y venta de 0,25 kg, proyección y móvil
390×844. Reinicios locales conservaron datos. No afirmar cada botón o línea probada.
Detalle: `empresarial/docs/QA_PILOTO_2026_11_17.md`. Evidencias y bases privadas fuera
de Git. No hubo operación con participantes reales.

## Arranque y comprobaciones

Desde `empresarial`, con base sintética explícita y entorno independiente:

```text
python -m pip install -r requirements.txt
python -m pytest tests/unit tests/integration tests/security -o addopts=-ra -q
node --test tests/frontend/*.test.cjs
python -m uvicorn app.main:app --host 127.0.0.1 --port 8022
```

El comando normal omite cuatro pruebas PG si no se habilita expresamente su
instancia sintética dedicada. Nunca usar una base real para ejecutarlas.
Recorrido actual: aplicación 127.0.0.1:8022 y PostgreSQL 127.0.0.1:55439, solo demo.
No es el enlace de las empresas. Producción: Compose existente, APP_ENV=production,
SESSION_SECRET exclusiva y administrador privado; guía en
`empresarial/docs/ENTREGA_PILOTO_2026_11_17.md`.

## Siguiente paso exacto

Juan Felipe tiene acceso al servidor: descargar esta revisión, respaldar, arrancar
y confirmar `/ready`, HTTPS y conservación de un registro sintético tras reinicio.
El servidor y su contenedor no se actualizaron desde este equipo. No reutilizar
claves iniciales antiguas o cuentas demo públicas en producción. Revisar y conciliar
registros de importaciones antiguas sin borrar/recalcular información real a ciegas.

Con esa instalación comprobada, iniciar `empresarial/docs/PILOTO_CINCO_DIAS.md`:
registrar fechas reales, versión, tareas, incidencias y comentarios auténticos.
No se comprobó carga masiva sin límites, DIAN ni certificación contable. El cierre
académico depende del campo y del director.

---

# Registro anterior de la misma fecha — histórico

El corte siguiente se conserva como antecedente; el estado vigente es el anterior.

## Fecha, hora y autor/agente

17 de noviembre de 2026, America/Bogota. Codex para Alvino. Hora exacta no registrada.
Repositorio de trabajo: JuanFe28/Datapyme. Base revisada: 2e3a9a8.
Se preservaron los cambios de Juan Felipe y las correcciones anteriores de IVA.

## Fase y actividad del F-DC-124

Preparación técnica del piloto, actividades 3.6–3.8. No se declara validación con
empresarios, finalización académica ni conformidad tributaria. Research Studio
no se modificó en esta revisión. No se alteró la plantilla F-DC-125.

## Resumen de cambios

- Ventas: validación acumulada de artículos repetidos, bloqueo de productos
  inactivos y separación entre inventario real y práctica. Bloqueos transaccionales
  por empresa para ventas, movimientos y anulaciones en PostgreSQL.
- Precios: rechazo de importes negativos y texto inválido; presentación de
  centavos; ingresos por producto sin IVA y KPIs limitados al periodo solicitado.
- Proyección: meses calendario completos de Colombia; no usar transacciones como
  si fueran meses ni comprimir huecos en la serie. Semilla sintética consecutiva.
- Cuentas: claves iniciales aleatorias, entrega una vez, renovación administrativa
  con revocación de sesiones y bloqueo de la fórmula antigua. Credenciales demo
  públicas deshabilitadas en producción. Alta privada de administrador por consola.
- MFA: bloqueo tras intentos fallidos; configurar de nuevo no desactiva MFA vigente.
- Práctica: catálogo inicial identificado; sus cifras no se contabilizan como
  operación; limpieza rechazada si afectaría relaciones reales. Conservar una
  práctica no transforma sus cifras en información real.
- Exportación CSV real y JSON con líneas de venta; solicitud de supresión con
  autorización Bearer desde el formulario. Control de disponibilidad `/ready`.
- Retirados del código datos de participantes y fallback de empresas reales.
  No se reescribió el historial Git: los administradores deben revisar las copias
  históricas y renovar las claves iniciales previamente entregadas.

## Estado de pruebas

76 pruebas Python de unidad, integración y seguridad aprobadas el 17/11/2026;
1 advertencia Starlette/httpx. Cuatro pruebas JavaScript aprobadas.
Incluye registro/activación, IVA editable y conservación histórica, aislamiento,
importaciones, ventas/anulación, MFA, exportación y restauración SQLite sintética.
No equivale a probar cada botón, navegador o línea del código.

El navegador del chat falló al inicializar su entorno. No hubo revisión visual
nueva. Docker local está instalado pero su motor no está disponible: no se
ejecutó el contenedor ni se probó PostgreSQL en esta sesión. La URL Cloudflare
documentada respondió HTTP 200 en login; eso no acredita la versión ni la
persistencia remota. No se ingresó a cuentas reales ni se envió ningún mensaje.

## Arranque y comprobaciones

Desde `empresarial`, con un entorno Python independiente:

```text
python -m pip install -r requirements.txt
python -m pytest tests/unit tests/integration tests/security -o addopts=-ra -q
node --test tests/frontend/*.test.cjs
python -m uvicorn app.main:app --host 127.0.0.1 --port 8021
```

La ejecución debe usar una DATABASE_URL sintética para pruebas. No apuntar estos
recorridos a la base de participantes. En producción, usar PostgreSQL,
APP_ENV=production y SESSION_SECRET exclusiva, conforme al Compose existente.
Guía del servidor: `empresarial/docs/ENTREGA_PILOTO_2026_11_17.md`.

## Siguiente paso exacto

Juan Felipe, quien tiene acceso al servidor, debe respaldar, comprobar la
restauración en una base auxiliar y aplicar esta revisión. Crear/confirmar un
administrador privado y renovar claves iniciales antiguas; revisar coherencia de
stock preexistente y catálogos de ejemplo creados antes de esta corrección.
Luego verificar `/ready`, activación de una cuenta sintética, flujo de ventas,
exportaciones y persistencia tras reinicio en PostgreSQL. Solo después confirmar
el enlace y habilitar un piloto acompañado, empezando con una empresa.
Datos de campo, consentimiento, elegibilidad y revisión del director corresponden
a los autores; nunca sustituirlos por la demostración sintética.

## Apoyo al F-DC-125

**Fecha y autoría.** 12 de diciembre de 2026. Preparación con Codex para el equipo de Datapyme.

**Fase y objetivo.** Revisión de viabilidad y guía para sesiones de campo.

**Cambios.** Se incorporaron instrucciones sin diligenciar y un simulador local de flujo de caja a doce meses en entrega_academica/F_DC_125.

**Comprobación.** Se verificaron seis combinaciones de entrada y 78 saldos con Node. La prueba cubre el motor de cálculo, no el uso empresarial.

**Operación.** Descargar modelo.html y abrirlo directamente en el navegador. No modifica la aplicación, el despliegue ni los datos de los comercios.

**Siguiente paso.** Contrastar los supuestos con costos respaldados y revisar los soportes del piloto en el entorno privado.
