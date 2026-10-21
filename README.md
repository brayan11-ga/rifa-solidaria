# Rifa Solidaria

Aplicación de compra y administración de una rifa con 900 números, del 100 al 999. La persona puede pagar ahora (15 minutos para enviar el comprobante) o reservar para pagar después. El sorteo vigente es el 12 de noviembre de 2026 por la Lotería de Bogotá, y las reservas sin comprobante vencen a medianoche del día siguiente en hora de Colombia. Después de cargar un comprobante, los números permanecen retenidos durante el plazo de revisión administrativa o hasta ese cierre, lo que ocurra primero. Reservar no crea una participación: solo los pagos confirmados antes del sorteo participan. Los comprobantes se guardan en almacenamiento privado y solo un administrador autenticado puede descargarlos.

## Requisitos

- Node.js compatible con Vite 8.
- Python 3.11 o posterior.
- PostgreSQL para producción. SQLite puede configurarse explícitamente para desarrollo local y pruebas.

## Frontend

```powershell
npm install
npm run dev
```

Vite envía las peticiones `/api` al backend en `http://localhost:8000`. Para apuntar el navegador a otra API, define `VITE_API_BASE_URL` en un archivo `.env.local` (por ejemplo, `https://api.example.com/api`). `VITE_RAFFLE_ID` permite seleccionar la rifa pública y vale `1` si no se define.

## Backend

Desde `backend/`, crea un entorno virtual, instala `requirements.txt` y copia `.env.example` a `.env`. Cambia `SECRET_KEY`, `ADMIN_PASSWORD` y las credenciales de PostgreSQL antes de usar el entorno fuera de desarrollo. En producción configura `ENVIRONMENT=production`, una URL `postgresql+psycopg2://...` y los orígenes frontend exactos en `CORS_ORIGINS`.

La cookie de recuperación usa `SameSite=Lax`; publica el frontend y la API bajo el mismo sitio HTTPS (pueden ser subdominios del mismo dominio registrable) para que el navegador la envíe en las peticiones de compra. CORS por sí solo no habilita cookies entre sitios distintos.

Una base SQLite local debe indicarse explícitamente, por ejemplo `DATABASE_URL=sqlite:///./rifa-local.db`. No existe una URL SQLite predeterminada. La base de producción es PostgreSQL.

El sorteo vigente es el 12 de noviembre de 2026. La fecha es inclusiva y las ventas cierran a medianoche de Bogotá del día siguiente. El procedimiento de producción y la migración de vencimientos existentes están en [docs/CAMBIO_FECHA_SORTEO_2026-11-12.md](docs/CAMBIO_FECHA_SORTEO_2026-11-12.md).

Aplica el esquema y crea los datos iniciales:

```powershell
python -m alembic upgrade head
python -m app.db.seed
python -m uvicorn app.main:app --reload
```

El seed agrega únicamente los números que falten, exige que el total final sea 900 y crea el SUPER_ADMIN configurado si todavía no existe. No cambia la contraseña de una cuenta existente.

## Compra y privacidad

La API valida la selección y mantiene la asignación actual de cada número dentro de la base de datos. Cada orden tiene un código público aleatorio `RS-…` para consultar una boleta sin exponer datos personales; los códigos secuenciales anteriores se reemplazan durante la migración `c9f82d71a3e4`. La credencial de recuperación de la orden se almacena como hash y se entrega únicamente en una cookie `HttpOnly`; es independiente del código público. El backend conserva la autoridad sobre los vencimientos. `RESERVATION_EXPIRE_MINUTES` configura el plazo para pagar ahora (15 minutos por defecto), `RAFFLE_DRAW_DATE` determina el último día de venta inclusive para las reservas que se pagan después (cierre exclusivo a las 00:00 de Bogotá del día siguiente), `PAYMENT_REVIEW_HOURS` configura el período máximo para revisar el pago (24 horas por defecto) y `ORDER_RECOVERY_GRACE_MINUTES` configura el período adicional de recuperación de la boleta. Los comprobantes viven en `backend/storage/receipts` por defecto; esa ruta no se publica como contenido estático. No hay actualmente un servicio de envío automático de recordatorios.

Para el premio mayor se utilizan las últimas tres cifras del número ganador de cuatro cifras del premio mayor de la Lotería de Bogotá. Para el segundo, tercero y cuarto premio se usan, en orden, las últimas tres cifras del primer seco y de los dos siguientes secos. Si el número correspondiente a un premio no fue vendido, ese premio no se entrega, no se reasigna y no se realiza otro sorteo automáticamente. El proyecto no implementa un algoritmo de selección automática de ganadores.

La responsable de la rifa y del tratamiento de los datos es Alix Yanith Vera Leal. El canal para consultas sobre la rifa y el tratamiento de datos es WhatsApp 3123785250. Las páginas `/privacidad` y `/reglas` documentan la información confirmada; los plazos de conservación, los proveedores tecnológicos de producción y la revisión legal externa siguen pendientes.

## Validación

```powershell
npm run build
npm run lint
```

Las pruebas backend usan `python -m unittest discover -s tests` desde `backend/` y crean una base temporal en memoria.
