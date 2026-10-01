# Rifa Solidaria

Aplicación de compra y administración de una rifa con 900 números, del 100 al 999. La reserva de pago vence después de 15 minutos. Las pruebas de pago se guardan en almacenamiento privado y solo un administrador autenticado puede descargarlas.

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

Una base SQLite local debe indicarse explícitamente, por ejemplo `DATABASE_URL=sqlite:///./rifa-local.db`. No existe una URL SQLite predeterminada. La base de producción es PostgreSQL.

Aplica el esquema y crea los datos iniciales:

```powershell
python -m alembic upgrade head
python -m app.db.seed
python -m uvicorn app.main:app --reload
```

El seed agrega únicamente los números que falten, exige que el total final sea 900 y crea el SUPER_ADMIN configurado si todavía no existe. No cambia la contraseña de una cuenta existente.

## Compra y privacidad

La API valida la selección y mantiene la asignación actual de cada número dentro de la base de datos. El token de carga de comprobante se devuelve una vez al crear una orden y se exige para subir su comprobante. Los comprobantes viven en `backend/storage/receipts` por defecto; esa ruta no se publica como contenido estático.

La regla para determinar números ganadores cuando no se hayan vendido sigue pendiente de decisión y no está implementada.

## Validación

```powershell
npm run build
npm run lint
```

Las pruebas backend usan `python -m unittest discover -s tests` desde `backend/` y crean una base temporal en memoria.
