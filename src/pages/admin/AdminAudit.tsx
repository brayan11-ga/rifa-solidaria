import { useEffect, useState } from "react";
import { api, getApiErrorMessage } from "../../api";
import type { AdminActivity } from "../../types/purchase";
import { AdminRecordListSkeleton } from "../../components/skeletons/LoadingSkeletons";
import styles from "./Admin.module.css";

const labels: Record<string, string> = {
  LOGIN: "Inició sesión",
  LOGOUT: "Cerró sesión",
  MANUAL_SALE: "Venta manual registrada",
  APPROVE_ORDER: "Pago aprobado",
  REJECT_ORDER: "Pago rechazado",
  CREATE_ADMIN: "Administrador creado",
  ACTIVATE_ADMIN: "Administrador activado",
  DEACTIVATE_ADMIN: "Administrador desactivado",
  EXPIRE_ORDER: "Reserva vencida",
  ADMIN_RESERVATION: "Apartado administrativo creado",
  ADMIN_ORDER_BUYER_UPDATED: "Datos del comprador corregidos",
  ADMIN_ORDER_NUMBERS_UPDATED: "Números de la orden corregidos",
  ADMIN_ORDER_CANCELLED: "Orden cancelada",
  ADMIN_RESERVATION_LINK_ROTATED: "Enlace de apartado renovado",
};

export default function AdminAudit() {
  const [logs, setLogs] = useState<AdminActivity[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    api.get<AdminActivity[]>("/admin/audit-logs?limit=100")
      .then((response) => setLogs(response.data))
      .catch((requestError: unknown) => setError(getApiErrorMessage(requestError, "No fue posible cargar la actividad.")))
      .finally(() => setLoading(false));
  }, []);

  return (
    <section aria-labelledby="admin-audit-title">
      <h1 id="admin-audit-title" className={styles.pageTitle}>Actividad administrativa</h1>
      <p className={styles.helperText}>Las acciones recientes quedan registradas para consulta.</p>
      {error && <p className={styles.error} role="alert">{error}</p>}
      {loading ? <AdminRecordListSkeleton label="Cargando actividad administrativa" count={5} /> : logs.length === 0 ? <p>No hay actividad registrada.</p> : (
        <ul className={styles.recordList}>
          {logs.map((log) => (
            <li className={styles.recordCard} key={log.id}>
              <div className={styles.recordHeader}><strong>{labels[log.action] || log.action}</strong><time dateTime={log.created_at}>{new Date(log.created_at).toLocaleString("es-CO")}</time></div>
              <p className={styles.recordMuted}>{log.admin_name || "Cuenta desactivada"}{log.entity_id ? ` · Registro #${log.entity_id}` : ""}</p>
              {log.action === "MANUAL_SALE" && log.metadata_json && (
                <p className={styles.recordMuted}>Números: {Array.isArray(log.metadata_json.numbers) ? log.metadata_json.numbers.join(", ") : "—"} · Pago: {log.metadata_json.payment_method === "CASH" ? "Efectivo" : "DaviPlata"}</p>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
