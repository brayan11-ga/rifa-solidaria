# Recuperación controlada de reservas: 6 de noviembre de 2026

## Alcance y autorización

Esta fase prepara código, pruebas y una simulación. No autoriza aplicar cambios en producción.
No se ejecutó `--apply`, ninguna migración, commit, push ni despliegue.
Los tres archivos de CSRF se conservan sin modificaciones: `backend/app/core/dependencies.py`,
`backend/app/api/routes/auth.py` y `backend/tests/test_admin_api.py`. Al comenzar, Git estaba limpio.

Identificador fijo: `RIFA-2026-11-06-DRAW-DATE-RECOVERY`.

## Evidencia y selección

El manifiesto `backend/app/services/reservation_recovery_manifest.py` conserva los 145 IDs de
órdenes y los 216 números observados durante la auditoría. Contiene identificadores internos;
no contiene compradores, contactos, credenciales ni códigos de acceso.

La herramienta contrasta el estado actual con ese manifiesto y las auditorías originales
454–598. Exige acción `EXPIRE_ORDER`, entidad `ORDER`, motivo `unpaid_reservation_deadline`
y la ventana UTC del lote del 6 de noviembre, 05:24:55–05:24:56.

Cada candidato debe seguir `EXPIRED`, en la rifa 1, con vencimiento `2026-11-06T05:00:00+00:00`.
Sus números y precios deben coincidir con el manifiesto; el total debe coincidir con sus elementos.
No puede tener comprobante, plazo de revisión, otra recuperación ni cambios posteriores que
requieran revisión. Todos sus números deben estar `AVAILABLE`, sin propietario ni vencimiento.
Una relación histórica `OrderItem` nunca se considera prueba de propiedad actual.

Las órdenes 85 y 184 quedan excluidas incondicionalmente. Los números 811 y 919 pertenecen
actualmente a las ventas aprobadas 427 y 428. Las órdenes 289 y 290, junto con los otros 14
timeouts individuales, quedan fuera del manifiesto recuperable.

Los conflictos conocidos de las dos exclusiones no autorizan nuevos conflictos. Cualquier
desviación adicional o un recuento distinto de 143 órdenes y 214 números bloquea toda aplicación.
No existe un argumento para omitir esa validación ni recuperar parcialmente.

## Regla única de cierre

`RAFFLE_DRAW_DATE` representa el último día completo de reserva, inclusive, en Colombia.
La función `draw_deadline_utc` centraliza la conversión: medianoche local del día siguiente,
convertida a UTC. Para el sorteo del 12 de noviembre de 2026:

```text
2026-11-13 05:00:00 UTC = 2026-11-13 00:00:00 America/Bogota
```

La fecha del sorteo no especifica una hora del evento. Si se necesita cerrar antes del evento,
esa regla comercial requiere una decisión separada; esta recuperación conserva el cierre solicitado.

## Identidad segura de la base

La conexión efectiva de `backend/.env` corresponde a:

```text
host: aws-0-us-east-1.pooler.supabase.com
proyecto: kszjvtiakxatobjwajst
huella: d19fa005ed6e7c8bfa2ff9189137e549fc21952be11f5dc9c2c5166785e0d05b
```

La huella identifica proyecto y nombre lógico de base mediante SHA-256. No incluye contraseñas.
El mismo host de pooler puede atender varios proyectos: comparar solo el host es insuficiente.
Una conexión directa y una conexión por pooler pueden tener hosts distintos y la misma huella.
La etiqueta local `ENVIRONMENT=development` no demuestra que la base sea de desarrollo.

Consultar la identidad local, sin abrir conexión:

```powershell
.\backend\.venv\Scripts\python.exe -B .\backend\scripts\recover_draw_date_reservations.py --identity-only
```

### Verificación pendiente en Render

Abrir la Shell del servicio backend correcto, sin cambiar variables. Ejecutar este código con
su Python del servicio. Lee solamente `DATABASE_URL`; no abre una conexión ni imprime la URL:

```bash
python - <<'PY'
import hashlib, json, os, re
from sqlalchemy.engine import make_url
try:
    u = make_url(os.environ["DATABASE_URL"])
    host = (u.host or "").lower()
    direct = re.fullmatch(r"db\.([a-z0-9]{20})\.supabase\.co", host)
    pooled = re.fullmatch(r"postgres\.([a-z0-9]{20})", u.username or "")
    project = direct[1] if direct else (pooled[1] if host.endswith(".pooler.supabase.com") and pooled else None)
    assert project is not None
    fingerprint = hashlib.sha256(f"{project}|{u.database or ''}".encode()).hexdigest()
    print(json.dumps({"host": host, "supabase_project_ref": project, "database_fingerprint": fingerprint}))
except Exception:
    print("No se pudo identificar la base; detalles sensibles omitidos.")
    raise SystemExit(2)
PY
```

Exigir que proyecto y huella coincidan con los valores anteriores. Verificar también que se
trata del servicio que atiende el sitio real y que cada instancia usa la configuración vigente.
Una discrepancia bloquea la recuperación. No copiar usuarios, contraseñas ni la URL al chat.
Esta verificación en Render todavía no se realizó.

## Simulación

Desde la raíz del repositorio:

```powershell
.\backend\.venv\Scripts\python.exe -B .\backend\scripts\recover_draw_date_reservations.py `
  --expected-host aws-0-us-east-1.pooler.supabase.com `
  --expected-project kszjvtiakxatobjwajst `
  --report docs/RECOVERY_SIMULATION_2026-11-06.json
```

Sin `--apply`, el cliente fuerza transacciones PostgreSQL `READ ONLY`, usa aislamiento
`REPEATABLE READ` y verifica `transaction_read_only=on` antes de las consultas de negocio.
No importa la aplicación FastAPI, no llama endpoints ni ejecuta rutinas de expiración.
El archivo de informe es local; no contiene información personal.

La simulación comprobó 143 órdenes y 214 números recuperables, cero conflictos adicionales y
cero órdenes aplicadas. El JSON conserva el estado de cada candidato y las exclusiones.
El resultado es una instantánea, no una garantía de disponibilidad futura.

## Aplicación futura: comando preparado, no ejecutado

Requiere revisión, autorización posterior, respaldo restaurable y verificación de Render.
Coordinar una ventana sin modificaciones de órdenes. No desactivar validaciones ni expiraciones.
Volver a simular inmediatamente antes de aplicar.

```powershell
.\backend\.venv\Scripts\python.exe -B .\backend\scripts\recover_draw_date_reservations.py `
  --expected-host aws-0-us-east-1.pooler.supabase.com `
  --expected-project kszjvtiakxatobjwajst `
  --apply `
  --confirm RIFA-2026-11-06-DRAW-DATE-RECOVERY `
  --render-verified-fingerprint d19fa005ed6e7c8bfa2ff9189137e549fc21952be11f5dc9c2c5166785e0d05b
```

La huella pasada por el operador es una confirmación explícita de la comprobación externa;
el script no consulta Render ni puede sustituir esa comprobación.

En PostgreSQL, `--apply` utiliza una sola transacción `SERIALIZABLE`, exclusión mutua mediante
`pg_advisory_xact_lock`, y `SELECT FOR UPDATE` sobre órdenes, elementos y números en orden estable.
Valida el lote completo antes de escribir. Cada actualización comprueba nuevamente estado,
vencimiento y propiedad; también verifica las invariantes finales antes del commit.
Cualquier conflicto, fallo, timeout de bloqueo o error de serialización revierte toda la operación.
No reintenta automáticamente una escritura fallida.

Solo cambiaría estado, vencimiento y actualización técnica de las 143 órdenes originales y
sus 214 números. Añadiría 143 auditorías `RECOVER_DRAW_DATE_RESERVATION` con el ID del incidente,
auditoría original, huella del manifiesto, estados, números y vencimientos anteriores y nuevos.
No modificaría comprador, importes, códigos, hashes, `OrderItem`, comprobantes ni auditorías existentes.

Una repetición exacta devuelve 143 órdenes ya recuperadas y cero modificaciones. Una recuperación
parcial, una auditoría incompatible o cambios posteriores producen bloqueo y revisión manual.
Después de cambios legítimos posteriores, como un pago aprobado, una nueva ejecución también
requiere revisión: la herramienta no intenta revertir esos cambios.

## Cambios futuros de fecha

Cambiar `RAFFLE_DRAW_DATE` no actualiza filas existentes. Antes del cierre anterior:

1. Preparar respaldo y una ventana de cambio controlada, con todas las instancias coordinadas.
2. Preparar la nueva fecha inclusiva en el entorno de mantenimiento autorizado.
3. Ejecutar `backend/scripts/extend_draw_deadlines.py` sin `--apply`, indicando `--previous-close`
   con el cierre anterior exacto y los mismos argumentos de identidad.
4. Revisar todas las propuestas y conflictos. La herramienta no admite acortar fechas.
5. Tras autorización, aplicar con `--apply --confirm EXTEND-DRAW-DEADLINES` y la huella verificada.
6. Verificar reservas y números antes de reanudar tráfico con todas las instancias actualizadas.

La extensión solo considera órdenes activas con vencimiento exactamente limitado por el cierre
anterior y todavía vigente. `RESERVATION` se extiende al nuevo cierre. `PENDING_PAYMENT` conserva
`created_at + RESERVATION_EXPIRE_MINUTES`; `PENDING_REVIEW` conserva
`uploaded_at + PAYMENT_REVIEW_HOURS`. Ambos plazos quedan limitados por el nuevo cierre.
Revisar que esos límites configurados correspondan a las reglas originales antes de aprobar.
No se extienden órdenes aprobadas, canceladas, rechazadas ni expiradas. No se reactivan reservas
solo porque el cierre anterior haya pasado. Esos casos requieren investigación específica.

La expiración ahora detecta cierres históricos obsoletos antes de modificar datos y responde
HTTP 409 con `RAFFLE_DEADLINES_OUT_OF_SYNC`. Incluye pagos y revisiones recortados por el cierre,
sin bloquear timeouts individuales normales. Esta protección exige la actualización controlada;
no prolonga datos automáticamente ni convierte un pedido de pago inmediato en una reserva larga.

No se refactorizaron los endpoints. La separación completa entre consultas y mantenimiento,
la presentación pública de la fecha desde la API y la trazabilidad de peticiones quedan como
mejoras posteriores. Hasta entonces, un desajuste detectado puede bloquear temporalmente consultas.

## Pruebas y límites

Resultado final: **117 pruebas aprobadas**, incluyendo recuperación, reglas existentes y API.
Los tres archivos de CSRF conservan exactamente sus hashes SHA-256 iniciales.

Las pruebas nuevas crean SQLite en memoria. La suite existente usa bases SQLite temporales.
Nunca debe apuntarse la suite a Supabase. Las consultas reales de esta fase fueron solo simulación.
La sintaxis de bloqueo PostgreSQL se comprueba sobre las consultas reales emitidas por el servicio;
la escritura concurrente PostgreSQL no se ensayó contra producción y requiere una base aislada.

La prueba histórica de migración fija un reloj anterior al 6 de noviembre. No cambia la migración;
evita que el paso del tiempo convierta su escenario previo al cierre en otro escenario diferente.

Para ejecutar las tres suites usando temporales dentro del workspace y una conexión de prueba:

```powershell
Push-Location backend
@'
import os, tempfile, pytest
from pathlib import Path
test_temp = Path('.tmp').resolve()
test_temp.mkdir(exist_ok=True)
tempfile.tempdir = str(test_temp)
os.environ['DATABASE_URL'] = 'sqlite+pysqlite:///:memory:'
raise SystemExit(pytest.main([
    'tests/test_order_flow.py', 'tests/test_reservation_recovery.py', 'tests/test_admin_api.py',
    '-q', '-p', 'no:cacheprovider', '--basetemp', str(test_temp / 'recovery-verification')
]))
'@ | & .\.venv\Scripts\python.exe -B -
Pop-Location
```

La variable del ejemplo solo cambia dentro del proceso aislado de pruebas. No modifica `.env`,
Render, Cloudflare, Supabase ni variables persistentes del sistema.

Antes de aplicar siguen pendientes: identidad de Render, respaldo restaurable, revisión de las
dos reasignaciones y validación PostgreSQL aislada de concurrencia. La recuperación no restaura
cookies perdidas ni hashes que otras operaciones hayan eliminado; esos datos no se modifican.

Si hay un fallo antes del commit, se conserva el estado previo mediante rollback. Después de un
commit no debe hacerse una reversión masiva: primero revisar ventas o pagos posteriores y preparar
una compensación separada usando las auditorías nuevas. Nunca borrar historia ni sobrescribir ventas.
