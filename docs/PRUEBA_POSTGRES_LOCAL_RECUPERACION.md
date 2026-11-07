# Prueba real de recuperación en PostgreSQL local

## Resultado

La recuperación se ejecutó exclusivamente en `rifa-restore-test`, PostgreSQL **17.11**,
con destino `127.0.0.1:55432/rifa_restore_test`. Recuperó **143 órdenes originales** y
**214 números**, con vencimiento `2026-11-13 05:00:00 UTC`.

La aplicación local se ejecutó el 6 de noviembre de 2026, 23:15:19 de Colombia
(`2026-11-07T04:15:19 UTC`). La segunda ejecución modificó **cero registros**.
Producción no se utilizó para leer ni escribir durante esta prueba.

## Archivos y conservación del trabajo anterior

Se crearon:

- `backend/scripts/_local_postgres.py`: destino cerrado, inspección segura del contenedor,
  conexiones locales y comprobaciones de conservación e integridad.
- `backend/scripts/recover_local_postgres_reservations.py`: entrada independiente del laboratorio,
  simulación, aplicación explícita y comparación contra una línea base sin datos personales.
- `backend/tests/test_local_postgres_recovery.py`: aislamiento, rollback y bloqueos PostgreSQL reales.
- Este informe y los archivos de evidencia enlazados más adelante.

No se modificó ningún archivo que ya tuviera cambios al comenzar. Se compararon los hashes SHA-256
de los 11 archivos existentes en el trabajo pendiente; todos permanecen iguales. Tampoco se
modificaron el servicio de recuperación, su manifiesto, la herramienta productiva ni su validación
de Supabase. No se cambió `.env` ni ninguna configuración o secreto de producción.

## Aislamiento

La herramienta productiva continúa resolviendo `settings.DATABASE_URL`, con prioridad del entorno
del proceso sobre `backend/.env`. `--expected-host` únicamente verifica el destino; no lo sustituye.
Por eso se creó una entrada separada que nunca importa `app.core.config`, nunca lee `.env` y nunca
utiliza `DATABASE_URL`.

La entrada local exige simultáneamente PostgreSQL, host `127.0.0.1` o `localhost`, puerto **55432**,
base **rifa_restore_test** e incidente **RIFA-2026-11-06-DRAW-DATE-RECOVERY**. No admite parámetros
de conexión adicionales que puedan cambiar el destino.

Docker se inspecciona solo mediante una named pipe local de Docker Desktop. Se rechazan contextos
remotos. La inspección exige el contenedor exacto, en ejecución, y el mapeo
`127.0.0.1:55432` al puerto interno 5432. El contenedor verificado tiene ID `c67615779aef`.
Las credenciales se leen de su configuración en memoria; no se imprimen ni se guardan en informes.

El driver fija `hostaddr=127.0.0.1`, host, puerto y base. Así, incluso `localhost` no puede resolver
a una dirección externa. Al comenzar cada transacción se verifican base, versión exacta **17.11**,
puerto interno y características de la transacción. Las lecturas usan `READ ONLY / REPEATABLE READ`;
las aplicaciones usan `SERIALIZABLE`. La configuración SSL del laboratorio no modifica la de producción.

## Simulación previa

La simulación confirmó:

- 143 órdenes y 214 números propuestos.
- Cero conflictos adicionales y cero recuperaciones anteriores.
- Exclusiones 85 y 184; 811 y 919 vendidos por 427 y 428.
- Órdenes 289 y 290 y otros 14 timeouts fuera del conjunto recuperable.
- Vencimiento exacto `2026-11-13T05:00:00+00:00`.
- Cero inconsistencias estructurales iniciales.

Se guardó una línea base con cantidades y huellas agregadas; no incluye compradores ni comprobantes.

## Pruebas PostgreSQL antes del commit real

Resultado: **15 pruebas aprobadas**. Doce cubren restricciones de destino, rechazo de contextos
remotos y fijación del driver a loopback. Tres experimentos utilizaron PostgreSQL 17.11 real:

1. Fallo inyectado antes de la segunda actualización de orden, después de modificar la primera
   orden y sus números. Todas las filas volvieron al estado previo.
2. Fallo inyectado después de insertar auditorías, tras las 143 actualizaciones de órdenes y
   sus números. Órdenes, números y auditorías se revirtieron íntegramente.
3. Una sesión competidora intentó bloquear órdenes, elementos y números mientras el servicio
   mantenía sus bloqueos. PostgreSQL devolvió `55P03` en los tres casos. Se confirmó aislamiento
   `serializable` y se revirtió la transacción de prueba.

Cada experimento comparó cantidades y huellas completas de las tablas antes y después.
Las filas permanecieron iguales. Las secuencias PostgreSQL pueden avanzar durante un INSERT
revertido; los huecos de identificadores locales no indican pérdida de auditorías.

Estas pruebas son optativas y requieren `RIFA_RUN_LOCAL_POSTGRES_TESTS=1` dentro del proceso de
pruebas. Exigen la copia anterior a la recuperación. No reinician ni restauran automáticamente el
laboratorio actual, que ya conserva la recuperación aplicada.

## Aplicación y estados finales

Se reutilizó sin modificaciones `run_recovery`, con una sola transacción `SERIALIZABLE`, bloqueo
asesor, `SELECT FOR UPDATE` en orden estable y actualizaciones condicionales. El servicio revalidó
el lote completo y sus invariantes antes del commit.

| Órdenes | Antes | Después |
|---|---:|---:|
| APPROVED | 205 | 205 |
| CANCELLED | 5 | 5 |
| EXPIRED | 161 | 18 |
| RESERVATION | 56 | 199 |

| Números | Antes | Después |
|---|---:|---:|
| AVAILABLE | 555 | 341 |
| RESERVED | 70 | 284 |
| SOLD | 275 | 275 |

Se comprobaron los vencimientos de las 143 órdenes y los 214 números recuperados. Todos coinciden
con `2026-11-13 05:00:00 UTC`, medianoche del 13 de noviembre en Colombia.

## Conservación e integridad

Pasaron las ocho comparaciones agregadas de conservación: campos originales de órdenes,
órdenes excluidas, campos originales de números, números excluidos, `OrderItem`, comprobantes,
rifa e historial de auditoría.

- Se conservan 427 órdenes, 900 números, 601 elementos y 39 comprobantes.
- Las 602 auditorías originales permanecen intactas.
- Se agregaron 143 auditorías de recuperación: total **745**.
- Órdenes 85 y 184 siguen `EXPIRED`; números 811 y 919 siguen `SOLD`, asociados a 427 y 428.
- Órdenes 289 y 290 y las otras 14 expiraciones permanecen intactas.

Los seis controles finales devolvieron cero:

```text
available_with_owner_or_expiry: 0
reserved_without_valid_order: 0
sold_without_approved_order: 0
numbers_without_matching_order_item: 0
reservation_deadline_mismatch: 0
active_orders_with_invalid_claims: 0
```

## Segunda ejecución

La misma herramienta se ejecutó nuevamente con aplicación explícita. Reconoció las 143 órdenes
y 214 números ya recuperados. Modificó cero registros y no agregó auditorías. Las huellas completas
y cantidades de todas las tablas verificadas permanecieron iguales antes y después.

## Comandos locales utilizados

Desde la raíz del repositorio, simulación:

```powershell
.\backend\.venv\Scripts\python.exe -B backend/scripts/recover_local_postgres_reservations.py `
  --incident-id RIFA-2026-11-06-DRAW-DATE-RECOVERY `
  --baseline docs/LOCAL_POSTGRES_RECOVERY_BASELINE.json `
  --report docs/LOCAL_POSTGRES_RECOVERY_DRY_RUN.json
```

Aplicación exclusivamente local:

```powershell
.\backend\.venv\Scripts\python.exe -B backend/scripts/recover_local_postgres_reservations.py `
  --incident-id RIFA-2026-11-06-DRAW-DATE-RECOVERY `
  --baseline docs/LOCAL_POSTGRES_RECOVERY_BASELINE.json `
  --report docs/LOCAL_POSTGRES_RECOVERY_APPLY.json `
  --apply --confirm RIFA-2026-11-06-DRAW-DATE-RECOVERY
```

La segunda ejecución empleó el mismo comando con informe `LOCAL_POSTGRES_RECOVERY_SECOND_APPLY.json`.

## Evidencias

- [Línea base sin datos personales](LOCAL_POSTGRES_RECOVERY_BASELINE.json)
- [Simulación local](LOCAL_POSTGRES_RECOVERY_DRY_RUN.json)
- [Pruebas reales de rollback y bloqueos](LOCAL_POSTGRES_ROLLBACK_PROOF.json)
- [Primera aplicación local](LOCAL_POSTGRES_RECOVERY_APPLY.json)
- [Segunda aplicación local](LOCAL_POSTGRES_RECOVERY_SECOND_APPLY.json)
- [Prueba de idempotencia](LOCAL_POSTGRES_IDEMPOTENCE_PROOF.json)
- [Verificación final](LOCAL_POSTGRES_RECOVERY_VERIFICATION.json)

No se contactó Supabase ni Render. No hubo escrituras externas, commit, push ni deploy.
El respaldo original no se tocó. El volumen del laboratorio se conservó; sus filas locales sí
contienen la recuperación solicitada. La recuperación de producción requiere autorización independiente.
