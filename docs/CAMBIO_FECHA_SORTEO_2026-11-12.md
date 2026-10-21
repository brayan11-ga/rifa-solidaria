# Cambio de fecha del sorteo al 12 de noviembre de 2026

La fecha oficial es el **12 de noviembre de 2026**, con la **Lotería de Bogotá**. `RAFFLE_DRAW_DATE` indica el último día de operación, inclusive. Como no existe una hora de cierre separada, el backend cierra a las **00:00 de America/Bogota del 13 de noviembre**. Esto equivale a `2026-11-13 05:00:00 UTC`.

Las reservas sin comprobante vencen al cierre. Los pedidos de pago inmediato conservan su plazo individual de `RESERVATION_EXPIRE_MINUTES`, limitado por el cierre. Los pedidos con comprobante conservan su plazo individual de `PAYMENT_REVIEW_HOURS`, también limitado por el cierre.

## Migración

La migración `b81fe9206d14` cambia únicamente fechas exactas del cierre anterior (`2026-11-06 05:00:00 UTC`) que todavía estén vigentes cuando se ejecuta:

- `RESERVATION`: `expires_at` pasa al nuevo cierre.
- `PENDING_PAYMENT`: `expires_at` se recalcula desde `created_at` con el plazo individual configurado, limitado por el nuevo cierre.
- `PENDING_REVIEW`: `payment_review_expires_at` se recalcula desde la carga del comprobante con el plazo individual configurado, limitado por el nuevo cierre.
- Los números `RESERVED` vinculados al pedido actualizan `reserved_until` solo si aún refleja el vencimiento anterior.

Los pedidos vencidos, rechazados, cancelados o aprobados no se prolongan. La migración conserva estados, números, datos de comprador, importes, comprobantes y fechas históricas. Solo cambia los campos de vencimiento indicados. La tabla de trazabilidad `raffle_draw_deadline_adjustments` registra los cambios para verificar y revertirlos selectivamente. El downgrade restaura una fecha solo si el pedido conserva el estado y vencimiento que dejó esta migración; no reactiva pedidos ya resueltos.

## Aplicación en producción

No ejecutar la migración desde un entorno local conectado a producción. El operador de despliegue debe:

1. Confirmar una copia de seguridad restaurable de PostgreSQL.
2. Verificar en la configuración privada del backend que `RAFFLE_DRAW_DATE=2026-11-12`. No imprimir el entorno ni secretos en logs.
3. Revisar, con una conexión de solo lectura, las cantidades por estado y vencimiento:

   ```sql
   SELECT status, expires_at, payment_review_expires_at, count(*)
   FROM orders
   WHERE status IN ('RESERVATION', 'PENDING_PAYMENT', 'PENDING_REVIEW')
   GROUP BY status, expires_at, payment_review_expires_at
   ORDER BY status, expires_at, payment_review_expires_at;
   ```

4. Ejecutar la migración desde el entorno de release del backend, apuntando al PostgreSQL correcto y sin atender cambios de pedidos durante la ventana de migración:

   ```powershell
   python -m alembic upgrade head
   ```

5. Verificar la revisión, los ajustes y la consistencia entre reservas activas y números:

   ```sql
   SELECT version_num FROM alembic_version;

   SELECT order_id, status_at_adjustment, deadline_column,
          previous_deadline, new_deadline, adjusted_at
   FROM raffle_draw_deadline_adjustments
   ORDER BY order_id;

   SELECT o.id, o.status, o.expires_at, n.reserved_until
   FROM orders AS o
   JOIN raffle_numbers AS n ON n.current_order_id = o.id
   WHERE o.status IN ('RESERVATION', 'PENDING_PAYMENT')
     AND n.status = 'RESERVED'
     AND n.reserved_until IS DISTINCT FROM o.expires_at;
   ```

La consulta final debe devolver cero filas para reservas y pagos pendientes vigentes. La migración omite deliberadamente vencimientos anteriores o iguales a la hora de ejecución; así no reactiva pedidos que ya vencieron bajo la fecha anterior. Después de la migración, desplegar el backend con `RAFFLE_DRAW_DATE=2026-11-12` y verificar el flujo de compra en un entorno no productivo.
