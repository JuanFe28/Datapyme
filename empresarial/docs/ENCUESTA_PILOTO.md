# Encuesta de experiencia en Datapyme Empresarial

La invitación se activa al desplegar Empresarial. Se muestra al cargar el tablero, a cualquier hora, para cada usuario de una empresa activa que terminó la activación. Una pestaña abierta con el código anterior requiere recargar el tablero. No se envían mensajes externos. No se consulta Research Studio.

## Despliegue para el responsable del servidor

1. Incorporar la rama `feat/encuesta-piloto-20261214` o desplegar su revisión desde el repositorio compartido. Conservar el archivo de entorno y el volumen de PostgreSQL. Verificar el respaldo reciente de la base comercial antes de actualizar.
2. Excluir la cuenta de piloto interno. Si se conoce el identificador de su empresa, añadirlo al archivo privado de entorno en `PILOT_EXCLUDED_TENANTS`. Se admiten varios identificadores separados por comas. Si no se configura, el equipo interno debe elegir «Prefiero no participar» y nunca enviar una evaluación. El sistema ya excluye al SuperAdmin y las empresas de demostración reconocidas por la plataforma.
3. Usar el procedimiento habitual de actualización de Empresarial con el archivo `empresarial/deploy/docker-compose.prod.yml` y el entorno privado del servidor. Basta con reconstruir y recrear el servicio `empresarial_app` con el identificador de versión correcto en `DATAPYME_RELEASE`. Mantener el túnel y la base en funcionamiento. El arranque normal crea las tablas adicionales `pilot_receipts` y `pilot_answers` con la conexión de Empresarial. No hay que ejecutar SQL manual ni importar datos.
4. Comprobar la revisión y la respuesta satisfactoria en `/ready`. Abrir SuperAdmin → Encuesta de experiencia. Verificar la invitación desde una cuenta operativa autorizada sin enviar datos de ensayo a producción. Para posponerla, elegir «Ir a calificar» y «Quiero probar primero».
5. Al cerrar el estudio, definir `PILOT_FEEDBACK=0` y recrear el servicio con el entorno actualizado. Esta opción detiene invitaciones y envíos, conserva las respuestas y mantiene el informe disponible. Con el valor predeterminado 1, la campaña no caduca a una hora concreta. No cambiar la versión de la campaña para simples despliegues.

## Experiencia del participante

El aviso inicial ofrece «Ir a calificar». El formulario permite enviar con consentimiento, probar primero o declinar. Al posponer, el usuario conserva un acceso al inicio del tablero durante la sesión de esa pestaña. Una nueva sesión vuelve a invitarlo. Si el navegador bloquea el almacenamiento de sesión, el aviso puede volver al recargar. Los borradores no se envían automáticamente. Al declinar se conserva solo la decisión y no vuelve a mostrarse la misma campaña. No se exige una opinión para usar el servicio.

El cuestionario recoge una tarea recordada, la ayuda recibida, el tipo de datos, facilidad y utilidad de 1 a 5 con opción de no valorar, función prioritaria e intención de volver. El pago mensual hipotético y los dos comentarios son opcionales. El cero significa que no pagaría. Un campo vacío queda sin dato. Una persona que solo vio una demostración puede declararlo. No deben escribirse nombres, datos de contacto ni información de clientes.

## Lectura para el F-DC-125

- Entrar como SuperAdmin en `/admin/impacto`. El primer bloque muestra el número de usuarios que respondieron y el de empresas distintas. Los rechazos y las invitaciones aplazadas quedan fuera de ambos totales.
- Al llegar a tres empresas distintas aparecen el detalle y el botón de descarga CSV. La mediana mensual solo se muestra con al menos tres valores y conserva los ceros. Los montos son intenciones individuales. No son pagos ni cotizaciones.
- La decisión se registra por usuario y campaña. La tabla de respuestas usa claves aleatorias y no contiene identificadores del usuario o la empresa. El informe presenta frecuencias y comentarios agrupados por pregunta. No permite reconstruir respuestas por participante. Revisar y desidentificar manualmente el texto libre antes de citar. Guardar la descarga en privado. No subirla a GitHub.
- Describir los resultados como **encuesta voluntaria posterior al uso**. Registrar el periodo, la versión, el número de usuarios y de empresas, incluida la limitación por autoselección. Separar lo que los usuarios dicen haber hecho de las tareas observadas directamente. No sumar estos formularios a las encuestas iniciales ni a las evaluaciones observadas de Research Studio. La relación con V04, V08, V09, V12 y V13 es temática. Las preguntas adaptadas no sustituyen el instrumento completo.
- Para analizar los comentarios, agrupar expresiones sobre ayuda, navegación, inventario, ventas y otras dificultades que aparezcan. Conservar críticas y casos que contradigan la tendencia. Mostrar cuántos comentarios sustentan cada tema y citar solo fragmentos sin datos personales. Consultar al director si se requieren además sesiones observadas.

## Pruebas aisladas

Desde `empresarial`, con las dependencias del proyecto, ejecutar `python -m pytest tests/integration/test_pilot_feedback.py`. El caso de reinicio de PostgreSQL usa la instancia local sintética de `test_pilot_postgres.py`. Para escritorio y móvil, `python tests/browser/pilot_browser.py` requiere Node con Playwright y Chromium. Si se usa un ejecutable local, indicar su ruta en `PILOT_CHROMIUM`. El guion inicia un servidor temporal en localhost, genera una base descartable y cierra ambos al finalizar.
