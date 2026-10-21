# Informe de auditoría y mejoras

**Proyecto:** Rifa Solidaria  
**Fecha de cierre:** 30 de septiembre de 2026  
**Alcance:** revisión del frontend, API, datos locales, migraciones, sesiones, roles, concurrencia, flujo público y administrativo, y preparación de despliegue.

## 1. Estado inicial encontrado

La aplicación ya tenía una base funcional razonablemente modular: React/Vite separa páginas, componentes visuales, estilos, tipos y un cliente HTTP; FastAPI separa rutas, schemas, modelos, servicios y dependencias. La identidad pública (colores, tipografía y tono visual) estaba trabajada y se conservó. Los flujos de reserva y pago público ya tenían servicios y algunas pruebas.

El catálogo conserva la rifa de 900 números (100–999), `$10.000 COP` por número, sorteo anunciado para el 12 de noviembre de 2026 por la Lotería de Bogotá y los premios cargados: `$1.000.000 COP`, vajilla Allure de 16 puestos, sandwichera Grill y exprimidor BELWER. Se conserva la regla de usar las últimas tres cifras; no se añadió una regla para un ganador no vendido.

Había cuatro diferencias importantes entre esa base y el uso solicitado:

- `backend/test.db` estaba en la migración inicial, mientras el código actual esperaba columnas incorporadas después. La consulta pública de números fallaba con HTTP 500.
- No existía el flujo completo para vender directamente en efectivo o por DaviPlata desde el panel ni para que el Super Admin gestionara cuentas ADMIN.
- La selección pública presentaba los 900 números juntos, lo que hacía incómodo encontrar números desde un celular.
- La autenticación administrativa anterior usaba un token guardado en `sessionStorage` y no aportaba la persistencia revocable que requiere el uso cotidiano del panel.

La carpeta contiene fotografías familiares y de la historia personal, pero estas no son necesarias para el sitio público. Se aislaron en `private_assets/`, carpeta ignorada por Git, y el build público no la copia. En `public/images/prizes/` solo permanecen imágenes de los premios.

## 2. Error 500

La causa fue **desfase de migraciones**, no una columna que debiera añadirse a mano. El modelo y `backend/app/services/orders.py` consultaban `orders.public_token_hash` y la relación actual de números, pero `backend/test.db` conservaba la revisión `24fd2ccaeadf`. La migración `5a6a8f72c19d_order_claims_and_constraints.py` ya añadía las columnas necesarias, pero esa revisión no se había aplicado a la base utilizada por la app.

Se ejecutó `alembic upgrade head` contra la base local existente; no se reconstruyó ni se borraron sus datos. La cadena final quedó así:

1. `24fd2ccaeadf` — esquema inicial.
2. `5a6a8f72c19d` — reservas, hash del token público y restricciones de órdenes/números.
3. `8c4d2e6f9a10` — sesiones persistentes, roles y ventas manuales.
4. `3f7a91c4d2e8` — restricciones de roles e índices de auditoría.

`alembic current` y `alembic heads` devuelven `3f7a91c4d2e8 (head)`. `alembic check` concluye que no hay cambios pendientes entre modelos y migraciones. El seed se ejecutó sin borrar las ventas ni reestablecer números; verifica el rango y completa los números que falten.

Verificación contra la base real local: `GET /api/raffles/1/numbers` respondió **200**, con 900 registros desde `100` hasta `999`. En esa base local los 900 están `AVAILABLE`. No se hizo ningún ajuste manual con `ALTER TABLE`.

## 3. Arquitectura final

**Frontend.** Las páginas orquestan el flujo: `HomePage`, `BuyPage` y páginas administrativas dedicadas (`AdminDashboard`, `AdminOrders`, `AdminOrderDetail`, `ManualSale`, `AdminSales`, `AdminAdmins`, `AdminAudit`). La UI reusable se conserva en `src/components/`, dividida entre compra, administración, secciones públicas y layout. `src/api.ts` centraliza Axios, cookies de sesión y CSRF; `src/types/` mantiene contratos de compra y `src/utils/` contiene funciones puras de presentación/estado. Las páginas se cargan por ruta para mantener reducido el paquete inicial.

El selector público y el de venta manual comparten navegación por bloques de 100, sin trasladar toda la compra a un único componente. `BuyPage` conserva la selección mientras se cambia de bloque.

**Backend.** Las rutas FastAPI reciben y validan peticiones; `schemas/` define entradas y respuestas; `services/orders.py` y `services/admin_sales.py` llevan las operaciones transaccionales; `services/receipt_storage.py` abstrae el almacenamiento local de desarrollo y el almacenamiento privado S3-compatible de producción. `models/` define las relaciones y restricciones; `core/dependencies.py` concentra autenticación, autorización, CSRF y cookies; Alembic versiona el esquema. No se añadió una capa de repositorios genérica porque el ORM y los servicios existentes bastan para este tamaño.

## 4. Compra pública

1. La persona consulta la rifa y los números disponibles. El selector muestra bloques de 100 (100–199, 200–299, …, 900–999) y permite localizar un número exacto de tres cifras.
2. Puede elegir uno o más números únicamente si aparecen disponibles. La selección se mantiene al cambiar de bloque y el total se calcula con el precio configurado, actualmente `$10.000 COP` por número.
3. Al enviar sus datos se crea una orden pública y se reservan sus números en una transacción. La vigencia usa `RESERVATION_EXPIRE_MINUTES` (15 por defecto). Un token aleatorio de carga se entrega al comprador; solo su hash queda almacenado.
4. El comprador realiza el pago por DaviPlata y sube el comprobante. El servidor valida tamaño/tipo, lo guarda en área privada y la orden pasa a `PENDING_REVIEW`.
5. Si la reserva vence antes de un comprobante válido, el proceso de expiración devuelve los números a `AVAILABLE`; una orden vencida no puede recibir comprobante ni aprobarse.
6. El Super Admin consulta los datos y el comprobante. Aprobar cambia la orden a `APPROVED` y los números a `SOLD`; rechazar cambia la orden a `REJECTED` y los números vuelven a `AVAILABLE`.

Máquina de estados efectiva: **orden pública** `PENDING_PAYMENT → PENDING_REVIEW → APPROVED | REJECTED`; si vence sin comprobante, `PENDING_PAYMENT → EXPIRED`. **Número** `AVAILABLE → RESERVED → SOLD` al aprobar, o `AVAILABLE → RESERVED → AVAILABLE` al rechazar/vencer. Una venta manual crea directamente una orden `MANUAL/APPROVED` y mueve `AVAILABLE → SOLD`. El esquema también acepta `CANCELLED`, pero actualmente no hay una acción o transición que lo establezca; no se usó en estos flujos. Las transiciones se verifican de nuevo en el servicio para evitar aprobaciones o rechazos repetidos. Las órdenes públicas no crean cuentas para compradores.

## 5. Administración

### Super Admin

Inicia sesión en `/admin/login` con la cuenta que crea el seed inicial. El panel presenta resumen, números disponibles/reservados/vendidos, recaudo aprobado, órdenes pendientes y actividad reciente. Puede consultar comprador, números, total y comprobante; aprobar o rechazar una orden; ver auditoría; crear cuentas ADMIN y activarlas/desactivarlas; vender números manualmente por efectivo o DaviPlata.

La venta manual sigue el flujo `/admin/sales/manual`: seleccionar números, registrar nombre, celular y correo opcional, confirmar método de pago y guardar. Se crea una orden `MANUAL` aprobada, se marca `SOLD` en la misma operación y se asocia al administrador que la registró. No requiere reserva ni comprobante.

### Admin normal

Puede iniciar sesión, consultar disponibilidad, registrar ventas manuales y consultar sus propias ventas. El dashboard omite los agregados financieros globales y el historial se limita a sus ventas. No puede consultar o resolver órdenes públicas, acceder a comprobantes, gestionar administradores ni consultar auditoría global. La restricción se aplica tanto en el router de la API como en la interfaz; escribir directamente una URL administrativa no evita el control.

Las acciones registradas incluyen inicio/cierre de sesión, creación/activación/desactivación de administradores, venta manual, aprobación y rechazo. El log no almacena contraseñas ni secretos.

## 6. Experiencia móvil

La acción **“Vender números”** aparece en la navegación y en el dashboard. La venta tiene dos pasos cortos, botones amplios, resumen visible del total y etiquetas humanas para disponible, seleccionado, reservado y vendido. Las órdenes se muestran como tarjetas en lugar de tablas anchas. El selector presenta solo 100 números a la vez; los botones de bloque tienen etiquetas claras y la selección persiste al ir y volver. El mismo flujo está disponible para ADMIN y Super Admin.

El CSS adapta la cuadrícula a pantallas estrechas (6 columnas hasta 430 px y 5 hasta 360 px). Se comprobó el flujo en navegador de escritorio con lector de accesibilidad; no se hizo una prueba física en Android/iPhone ni una validación visual automatizada con viewport móvil, por lo que conviene realizar esa última comprobación antes de publicarlo para uso real.

## 7. Sesión administrativa

La app ya no conserva un JWT en `sessionStorage`. Al iniciar sesión, el backend crea un secreto aleatorio opaco, guarda su hash en `admin_sessions` y lo envía en una cookie HttpOnly. La cookie dura 30 días y la actividad válida renueva su vencimiento 30 días más. La cookie es `Secure` en producción y usa `SameSite=Lax`.

Las operaciones que cambian datos requieren además el token CSRF de doble envío (cookie legible + cabecera `X-CSRF-Token`) y se comprueba el origen cuando viene informado. Cerrar sesión revoca la sesión en la base y limpia ambas cookies; desactivar una cuenta revoca sus sesiones activas. El servidor comprueba que la cuenta siga activa en cada petición protegida.

Las pruebas con SQLite encontraron un detalle adicional: SQLite devuelve `DateTime` sin zona horaria al reabrir una sesión. La dependencia ahora normaliza esos valores como UTC antes de comparar fechas y conserva los campos validados de ID/rol tras el commit para que una autorización no abra una transacción implícita antes de otra operación transaccional.

## 8. Selector de números

Los rangos son `100–199`, `200–299`, `300–399`, `400–499`, `500–599`, `600–699`, `700–799`, `800–899` y `900–999`. Se carga el inventario completo de 900 en la app, pero la cuadrícula monta y muestra solo el rango actual. La búsqueda de un número exacto salta a su bloque. Tanto la compra pública como la venta manual mantienen los números escogidos al cambiar y regresar de rango; esto se observó también durante la prueba manual de navegador.

## 9. Base de datos

El esquema contiene:

- `raffles` y `raffle_numbers`: sorteo, precio y números del 100 al 999; cada número pertenece a la rifa y conserva estado y referencia a la orden actual.
- `orders` y `order_items`: comprador, tipo (`PUBLIC`/`MANUAL`), método de pago, estados, vencimiento, total, referencia al administrador creador y números de la orden.
- `payment_receipts`: comprobantes privados asociados a órdenes.
- `admin_users` y `admin_sessions`: cuentas con rol `SUPER_ADMIN`/`ADMIN`, hash de contraseña y sesiones revocables con hash del secreto.
- `audit_logs`: quién, acción, entidad, entidad ID, fecha y metadata limitada no sensible.

Restricciones únicas y estados condicionales evitan que un número pertenezca simultáneamente a dos ventas activas. En PostgreSQL el código usa bloqueo de fila (`with_for_update`) junto con actualización condicional; en SQLite, que no implementa ese bloqueo, la prueba usa la condición de actualización como protección concurrente.

## 10. Seguridad

- Contraseñas hash con bcrypt; secretos de sesión aleatorios almacenados solo como hash.
- Cookie administrativa HttpOnly, HTTPS/Secure en producción, CSRF y validación de origen.
- Autorización por rol verificada en el servidor, además de rutas privadas en el cliente.
- CORS requiere orígenes explícitos; la configuración de producción rechaza comodines, URL no HTTPS, SQLite y almacenamiento de comprobantes local.
- Comprobantes con límite de 5 MiB, claves privadas no predecibles y descarga detrás de autenticación Super Admin; no se sirven desde `public/`.
- Variables de producción separadas del repositorio mediante `.env.example` y secretos de plataforma.
- `private_assets/` se excluye de Git y del directorio público del build. Se comprobó que `dist/private_assets` no existe.

No se comprobó un proveedor S3/PostgreSQL externo real en este entorno. El almacenamiento usa credenciales privadas del servidor; si se usa Supabase S3, sus claves tienen acceso amplio y nunca deben ir al frontend.

## 11. Tests y verificación

- Backend: `26 passed` con `backend/.venv/Scripts/python.exe -m pytest -q` desde `backend/`.
- Frontend: `npm run build` y `npm run lint` completaron correctamente. El bundle principal final es de ~263 kB; panel y compra están en chunks separados.
- Migraciones: `alembic current` y `alembic heads` coinciden en `3f7a91c4d2e8`; `alembic check` no detectó diferencias. También se creó desde cero una base SQLite temporal, se aplicó toda la cadena y el seed creó los 900 números.
- API local: `GET /api/raffles/1/numbers` contra la base de desarrollo devolvió 200 y los 900 registros.
- Navegador: login de Super Admin, carga del dashboard, navegación a venta manual, selección del 100, cambio de bloque y regreso sin perder selección, y registro/confirmación de venta de efectivo. Esta venta ocurrió únicamente en una base SQLite temporal creada para la prueba y descartada después; no se registró una venta en los datos reales.
- Concurrencia: el conjunto de tests cubre dos reservas del mismo número, dos ventas manuales en conflicto y dos decisiones de aprobación simultáneas; solo una transición gana y la otra recibe conflicto.
- PostgreSQL: **no probado**. No había instancia local, Docker ni `psql` disponibles. Las restricciones, locks y transacciones están preparadas para PostgreSQL, pero una prueba real de integración sigue pendiente.
- Cloudflare Pages Functions y proveedor S3: su configuración y código se revisaron, pero no se desplegaron contra cuentas reales.

No existe script de tests unitarios frontend; el recorrido de navegador verificó venta manual y la suite API cubre los flujos de negocio restantes.

## 12. Archivos principales modificados

- `backend/app/core/dependencies.py`, `backend/app/api/routes/auth.py`, `backend/app/core/security.py`: sesión persistente, cookies, CSRF, rol y expiración.
- `backend/app/api/routes/admin.py`, `backend/app/services/admin_sales.py`, `backend/app/services/orders.py`: permisos, administración, venta manual y transiciones de órdenes.
- `backend/app/models/`, `backend/app/schemas/schemas.py`, `backend/app/db/migrations/versions/`: entidades, contratos y cambios Alembic.
- `backend/app/db/seed.py`, `backend/.env.example`, `backend/requirements.txt`, `backend/requirements-dev.txt`: inicialización, configuración segura, storage S3-compatible y dependencias de pruebas.
- `backend/app/services/receipt_storage.py`: almacenamiento local de desarrollo y S3-compatible privado en producción.
- `src/pages/`, `src/components/admin/`, `src/components/purchase/NumberBlockNavigation.tsx`, `src/components/purchase/NumberGrid.tsx`, `src/api.ts`, `src/routes/`, `src/styles/`: flujo manual, roles, bloques, cookies/CSRF, mensajes y UX móvil.
- `functions/api/[[path]].ts`, `public/_routes.json`: proxy same-origin para el API de Cloudflare Pages, limitado a `/api/*`.
- `backend/tests/test_admin_api.py`, `backend/tests/test_order_flow.py`: cobertura de sesión, roles, ventas, comprobantes, transiciones y concurrencia.
- `.gitignore`, `README.md`: privacidad de medios personales e instrucciones de configuración local.

## 13. Pendientes reales

1. Definir qué ocurre cuando el resultado ganador corresponde a un número no vendido y documentar formalmente la regla de los premios. Esa regla no se implementó ni se asumió.
2. El estado `CANCELLED` está permitido por el esquema, pero no tiene transición implementada; decidir si se necesita una acción de cancelación antes de exponerla.
3. Probar la cadena completa con PostgreSQL real y ejecutar un deploy de ensayo de Pages/Render/S3 antes de recibir pagos reales.
4. Hacer una prueba del flujo de la mamá desde un teléfono real, incluidos teclado, scroll, legibilidad y red móvil.
5. Este directorio no tiene metadatos Git (`.git`); hay que crear un repositorio y subirlo a un proveedor Git para que Pages y Render puedan desplegar desde la rama.
6. Antes de usar dinero real, programar exportación y restauración de base y comprobantes, añadir protección contra intentos repetidos de login y decidir si se necesita cambio/recuperación de contraseña dentro del panel.
7. Los niveles gratuitos descritos abajo no dan garantías operativas ni copias descargables de base. No se recomiendan para una rifa con ventas reales sin una política de respaldo y un plan de pago/respuesta a incidentes.

## 14. Guía de despliegue gratuito (revisada el 30 de septiembre de 2026)

### Arquitectura propuesta

```text
Navegador
   │ HTTPS
   ▼
Cloudflare Pages (React estático, *.pages.dev)
   │ solo /api/* vía Pages Function
   ▼
Render Free (FastAPI, *.onrender.com)
   ├── Supabase Free Postgres (shared pooler, sesión)
   └── Supabase Storage S3 (bucket privado para comprobantes)
```

Es una opción de **$0 de arranque bajo cuota**, no una garantía de servicio gratuito permanente. Cloudflare Pages Free permite 500 builds al mes y hasta 20.000 archivos; las Pages Functions comparten la cuota Workers Free de 100.000 peticiones por día. La Function se limita a `/api/*` para que los assets estáticos no la invoquen. Referencias: [límites Pages](https://developers.cloudflare.com/pages/platform/limits/), [precios Workers/Pages Functions](https://developers.cloudflare.com/workers/platform/pricing/) y [guía Vite de Pages](https://developers.cloudflare.com/pages/framework-guides/deploy-a-vite3-project/).

Render Free duerme tras 15 minutos sin tráfico, puede tardar cerca de un minuto en despertar y su sistema de archivos es efímero. Su Postgres gratuito expira a los 30 días y no tiene backups; por eso no alojar SQLite ni comprobantes en Render y no usar el Postgres gratuito de Render como base permanente. [Límites Render Free](https://render.com/docs/free).

Supabase Free incluye actualmente dos proyectos activos, 500 MB de base de datos, 1 GB de archivos y 5 GB de egress; puede pausar proyectos con poca actividad durante una semana y los backups de base no se pueden descargar en Free. Es suficiente para probar una rifa pequeña, pero no es una política de respaldo ni continuidad. [Precios y cuotas Supabase](https://supabase.com/pricing), [pausa por inactividad](https://supabase.com/docs/guides/platform/free-project-pausing), [checklist de producción](https://supabase.com/docs/guides/deployment/going-into-prod).

Render tiene conectividad IPv4 y Supabase Free ofrece conexión directa a Postgres por IPv6. En Supabase, copiar **Connect → Session pooler** (Supavisor, puerto 5432) para Render, no la conexión directa. Usar el hostname y usuario exactos que entrega el dashboard; codificar caracteres reservados de la contraseña. [Modos de conexión Supabase](https://supabase.com/docs/guides/database/connecting-to-postgres).

### A. Preparar el repositorio

El directorio actual aún no contiene `.git`. Primero crear un repositorio GitHub/GitLab privado. Después de revisar que no se añadan `.env`, `backend/test.db`, `backend/storage/`, `private_assets/` ni comprobantes, ejecutar desde la carpeta raíz:

```powershell
git init
git add -A
git commit -m "Preparar Rifa Solidaria para despliegue"
git branch -M main
git remote add origin <URL-del-repositorio>
git push -u origin main
```

El `.gitignore` ya excluye esas rutas.

### B. Crear Postgres y el bucket privado

1. Crear un proyecto Free en Supabase. Guardar de forma segura la contraseña de base.
2. Abrir **Connect** y copiar la cadena de **Session pooler**, puerto 5432. Como referencia de formato, será `postgresql+psycopg2://postgres.<PROJECT_REF>:<PASSWORD>@<POOLER_HOST>:5432/postgres`; usar los valores reales que muestra el panel y URL-encode de la contraseña.
3. Crear un bucket Storage privado, por ejemplo `rifa-comprobantes`. Activar el endpoint S3 en Storage Settings y generar access key/secret. Copiar endpoint y region indicados por Supabase. El código necesita el S3 endpoint, no una URL pública del bucket. Las credenciales S3 tienen acceso amplio y deben guardarse solo en Render. [Compatibilidad S3](https://supabase.com/docs/guides/storage/s3/compatibility) y [autenticación S3](https://supabase.com/docs/guides/storage/s3/authentication).

### C. Crear Pages y reservar el origen HTTPS

En Cloudflare Dashboard elegir **Workers & Pages → Create → Pages → Connect to Git** y seleccionar el repo/branch. Configurar root directory vacío (raíz del repo), Build Command `npm ci && npm run build` y Output Directory `dist`. Guardar y desplegar. Anotar el origen HTTPS, por ejemplo `https://<proyecto>.pages.dev`; el frontend estático carga, pero las llamadas al API quedarán pendientes hasta completar Render.

### D. Desplegar FastAPI en Render

Crear **New → Web Service** conectado al repositorio. Configurar:

- Root Directory: `backend`
- Runtime: Python
- Build Command: `pip install -r requirements.txt && python -m alembic upgrade head && python -m app.db.seed`
- Start Command: `python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Instance Type: Free para una prueba, aceptando el cold start.

Definir variables en Render (no en el repo):

```text
ENVIRONMENT=production
DATABASE_URL=postgresql+psycopg2://...session-pooler...:5432/postgres
SECRET_KEY=<valor aleatorio generado localmente>
ADMIN_SESSION_DAYS=30
ADMIN_EMAIL=<correo del Super Admin inicial>
ADMIN_PASSWORD=<contraseña fuerte inicial>
RAFFLE_ID=1
RESERVATION_EXPIRE_MINUTES=15
CORS_ORIGINS=https://<proyecto>.pages.dev
RECEIPT_STORAGE_BACKEND=s3
RECEIPT_S3_ENDPOINT_URL=<endpoint S3 mostrado por Supabase>
RECEIPT_S3_BUCKET=rifa-comprobantes
RECEIPT_S3_REGION=<region mostrada por Supabase>
RECEIPT_S3_ACCESS_KEY_ID=<clave S3>
RECEIPT_S3_SECRET_ACCESS_KEY=<secreto S3>
MAX_RECEIPT_SIZE_BYTES=5242880
```

Al primer deploy, `alembic upgrade head` crea el esquema versionado y el seed crea los 900 números y el Super Admin. Mantener `ADMIN_EMAIL` apuntando al Super Admin en builds posteriores para que seed lo reconozca; después de crear la cuenta se puede borrar `ADMIN_PASSWORD` de Render. El proceso es idempotente con una base existente.

### E. Conectar el API con Cloudflare Pages

1. En Render, poner en `CORS_ORIGINS` el origen Pages exacto anotado en el paso anterior.
2. En Cloudflare Pages, añadir en **Variables and Secrets → Functions** la variable runtime `BACKEND_ORIGIN=https://<servicio>.onrender.com`, guardar y redeplegar.
3. No definir `VITE_API_BASE_URL`; el frontend usa `/api` y el proxy conserva el origen del sitio para cookies.
4. Comprobar que el build publicó `_routes.json` con `include: ["/api/*"]`. El subdominio gratis es `https://<proyecto>.pages.dev`; Pages proporciona HTTPS.

Para generar el secreto del servidor, ejecutar localmente `python -c "import secrets; print(secrets.token_urlsafe(48))"` y copiar el resultado como valor de `SECRET_KEY` en Render.

El API dormido puede tardar en responder: el usuario verá la demora del primer request tras inactividad. Para un evento en fecha/hora definida, desplegar backend con capacidad siempre activa.

### E. Comprobación de despliegue

1. Revisar el log de Render: build, `alembic upgrade head` y seed deben terminar sin error.
2. Consultar `https://<proyecto>.pages.dev/api/raffles/1/numbers`; debe responder 200 y contener 900 números, del 100 al 999.
3. Abrir la web desde móvil, comprobar disponibilidad y compra de prueba con una base controlada. Verificar carga del comprobante y que solo el Super Admin pueda descargarlo/aprobarlo.
4. Probar login/cierre de sesión, una venta manual y restricciones de ADMIN en preproducción; no registrar una venta de prueba en una rifa con dinero real.
5. Configurar exportación periódica de Postgres y copia sincronizada de comprobantes a otro destino. Probar restauración y reconciliar archivos con `payment_receipts`.

Alternativa de archivos: Cloudflare R2 Standard tiene cuota gratuita de 10 GB-mes, 1 millón de operaciones Clase A, 10 millones Clase B y egress gratuito; el tier gratuito no incluye Infrequent Access y el exceso se factura. El backend ya acepta R2 vía S3 con endpoint `https://<account-id>.r2.cloudflarestorage.com`, región `auto` y bucket privado. [Precios R2](https://developers.cloudflare.com/r2/pricing/). Supabase Storage simplifica la configuración inicial al tenerlo junto con Postgres; R2 da más cuota de archivos, pero añade otra cuenta/proveedor. Verificar el panel de cobro y poner alertas antes de permitir consumo facturable.

**Conclusión sobre $0:** Pages, Render Free y Supabase Free permiten arrancar sin coste bajo sus cuotas, pero Render puede dormir, Supabase puede pausar el proyecto y Free no ofrece una copia descargable de la base. El nivel gratuito es apropiado para un ensayo controlado o una etapa inicial sin exigencia de disponibilidad. Para recibir pagos reales con respaldo y disponibilidad razonable, planear proveedor y backups pagados antes de abrir la venta.
