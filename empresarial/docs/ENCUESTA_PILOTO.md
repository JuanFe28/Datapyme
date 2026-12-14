# Encuesta de experiencia en Datapyme Empresarial

La invitación se activa al desplegar Empresarial. Se muestra al cargar el tablero, a cualquier hora, para cada usuario de una empresa activa que terminó la activación. Una pestaña abierta con el código anterior requiere recargar el tablero. No se envían mensajes externos. No se consulta Research Studio.

## Despliegue para el responsable del servidor

1. Incorporar la rama `feat/encuesta-piloto-20261214` o desplegar su revisión desde el repositorio compartido. Conservar el archivo de entorno y el volumen de PostgreSQL. Verificar el respaldo reciente de la base comercial antes de actualizar.
2. Excluir la cuenta de piloto interno. Si se conoce el identificador de su empresa, añadirlo al archivo privado de entorno en `PILOT_EXCLUDED_TENANTS`. Se admiten varios identificadores separados por comas. Si no se configura, el equipo interno debe elegir «Prefiero no participar» y nunca enviar una evaluación. El sistema ya excluye al SuperAdmin y las empresas de demostración reconocidas por la plataforma.
3. Usar el procedimiento habitual de actualización de Empresarial con el archivo `empresarial/deploy/docker-compose.prod.yml` y el entorno privado del servidor. Basta con reconstruir y recrear el servicio `empresarial_app` con el identificador de versión correcto en `DATAPYME_RELEASE`. Mantener el túnel y la base en funcionamiento. El arranque normal crea las tablas adicionales `pilot_receipts` y `pilot_answers` con la conexión de Empresarial. No hay que ejecutar SQL manual ni importar datos.
4. Comprobar la revisión y la respuesta satisfactoria en `/ready`. Abrir SuperAdmin → Encuesta de experiencia. Verificar que aparezca el aviso al cargar el tablero con una cuenta operativa autorizada. Dejar que el participante elija su respuesta. Nunca enviar datos de ensayo a producción.
5. Al cerrar el estudio, definir `PILOT_FEEDBACK=0` y recrear el servicio con el entorno actualizado. Esta opción detiene invitaciones y envíos, conserva las respuestas y mantiene el informe disponible. Con el valor predeterminado 1, la campaña no caduca a una hora concreta. No cambiar la versión de la campaña para simples despliegues.

## Experiencia del participante

El aviso inicial muestra únicamente «Aceptar y continuar». Este botón abre el formulario. No otorga consentimiento. Para regresar al tablero hay que seleccionar una opción y confirmarla. El aviso no se cierra al pulsar Escape ni al tocar fuera.

- «Quiero calificar mi experiencia» abre las preguntas. Para enviar hay que aceptar el uso académico de las respuestas. Si falla la conexión, el formulario conserva lo escrito mientras la página siga abierta.
- «Aún no he probado Datapyme» permite conocer la aplicación y deja «Calificar mi experiencia» en el tablero. La invitación vuelve al iniciar otra sesión o al recargar si cambió el estado del recorrido o el número de productos o ventas recientes visibles. Si se bloquea el almacenamiento de la pestaña puede reaparecer al recargar. No registra una opinión.
- «Prefiero no participar» guarda solo la decisión. La misma campaña no vuelve a solicitar una respuesta. Así se respeta el carácter voluntario previsto en el F-DC-124.

El cuestionario recoge una tarea recordada, la ayuda recibida, el tipo de datos, facilidad y utilidad de 1 a 5 con opción de no valorar, función prioritaria e intención de volver. Quien solo vio una demostración puede indicarlo. El pago mensual hipotético es opcional. Cero significa que no pagaría y un campo vacío queda sin dato.

Quien participe debe responder con sus palabras al menos una pregunta abierta. «¿Qué te sirvió o qué te costó hacer?» recoge la experiencia concreta y «Si pudieras cambiar una cosa, ¿cuál sería?» recoge propuestas de mejora. Evitar nombres, contactos e información de clientes.

## Comprobaciones de IVA antes de operar

En Mis Datos, el propietario debe confirmar la condición de la empresa y revisar las tarifas de los productos si utiliza IVA mixto. Revisar especialmente las cuentas con el motivo «Condición inicial asignada al importar Excel unificado». Una versión anterior podía marcar esas empresas como no responsables de forma automática. La actualización avisa al propietario y conserva los registros históricos. Cualquier diferencia histórica requiere revisión individual con el comercio.

La importación unificada con ventas exige una condición confirmada antes de guardar el lote. Con IVA por producto se exige una tarifa explícita para los artículos nuevos. Escribir cero si corresponde. Para el 19 % usar 19, «19 %» o una celda de Excel con formato porcentual. El número decimal 0,19 sin formato porcentual significa 0,19 %. El lote se detiene si al redondear la base y sumar el impuesto cambia el importe original.

Verificar cantidades, importes y tarifas en la vista previa y el catálogo antes de operar. Para perfiles pendientes, sin IVA o de tarifa general, conviene incluir también la tarifa propia de cada artículo. Si se omite, la carga unificada guarda 0 y el importador de productos usa 19. Al cambiar a IVA por producto se deben revisar esas tarifas. Para ventas de otra época con tarifas diferentes, usar la importación histórica con la tarifa efectiva de origen.

## Lectura para el F-DC-125

- Entrar como SuperAdmin en `/admin/impacto`. El primer bloque muestra el número de usuarios que respondieron y el de empresas distintas. Se excluyen quienes declinaron o aún no han probado la aplicación.
- Al llegar a tres empresas distintas aparecen el detalle y el botón de descarga CSV. La mediana mensual solo se muestra con al menos tres valores y conserva los ceros. Los montos son intenciones individuales. No son pagos ni cotizaciones.
- La decisión se registra por usuario y campaña. La tabla de respuestas usa claves aleatorias y no contiene identificadores del usuario o la empresa. El informe presenta frecuencias y comentarios agrupados por pregunta. No permite reconstruir respuestas por participante. Revisar y desidentificar manualmente el texto libre antes de citar. Guardar la descarga en privado. No subirla a GitHub.
- Describir los resultados como **encuesta voluntaria posterior al uso**. Registrar el periodo, la versión, el número de usuarios y de empresas, incluida la limitación por autoselección. Separar lo que los usuarios dicen haber hecho de las tareas observadas directamente. No sumar estos formularios a las encuestas iniciales ni a las evaluaciones observadas de Research Studio. La relación con V04, V08, V09, V12 y V13 es temática. Las preguntas adaptadas no sustituyen el instrumento completo.
- Para analizar los comentarios, agrupar expresiones sobre ayuda, navegación, inventario, ventas y otras dificultades que aparezcan. Conservar críticas y casos que contradigan la tendencia. Mostrar cuántos comentarios sustentan cada tema y citar solo fragmentos sin datos personales. Consultar al director si se requieren además sesiones observadas.

## Pruebas aisladas

Desde `empresarial`, con las dependencias del proyecto, ejecutar `python -m pytest tests/integration/test_pilot_feedback.py`. El caso de reinicio de PostgreSQL usa la instancia local sintética de `test_pilot_postgres.py`. Para escritorio y móvil, `python tests/browser/pilot_browser.py` requiere Node con Playwright y Chromium. Si se usa un ejecutable local, indicar su ruta en `PILOT_CHROMIUM`. El guion inicia un servidor temporal en localhost, genera una base descartable y cierra ambos al finalizar.
