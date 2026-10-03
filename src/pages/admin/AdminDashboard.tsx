import { useEffect, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { api, getApiErrorMessage } from "../../api";
import type { AdminDashboardStats, AdminUser } from "../../types/purchase";
import { AdminDashboardSkeleton } from "../../components/skeletons/LoadingSkeletons";
import styles from "./Admin.module.css";

const activityLabels: Record<string, string> = {
  LOGIN: "Inició sesión",
  LOGOUT: "Cerró sesión",
  MANUAL_SALE: "Registró una venta manual",
  APPROVE_ORDER: "Aprobó un pago",
  REJECT_ORDER: "Rechazó un pago",
  CREATE_ADMIN: "Creó un administrador",
  ACTIVATE_ADMIN: "Activó un administrador",
  DEACTIVATE_ADMIN: "Desactivó un administrador",
  ADMIN_RESERVATION: "Creó un apartado administrativo",
  ADMIN_ORDER_BUYER_UPDATED: "Corrigió datos del comprador",
  ADMIN_ORDER_NUMBERS_UPDATED: "Corrigió los números de una orden",
  ADMIN_ORDER_CANCELLED: "Canceló una orden",
  ADMIN_RESERVATION_LINK_ROTATED: "Renovó el enlace de un apartado",
};

export default function AdminDashboard() {
  const user = useOutletContext<AdminUser>();
  const [stats, setStats] = useState<AdminDashboardStats | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.get<AdminDashboardStats>("/admin/dashboard")
      .then((response) => setStats(response.data))
      .catch((requestError: unknown) => setError(getApiErrorMessage(requestError, "No fue posible cargar el resumen.")));
  }, []);

  if (error) return <p className={styles.error} role="alert">{error}</p>;
  if (!stats) return <AdminDashboardSkeleton cardCount={user.role === "SUPER_ADMIN" ? 6 : 4} />;

  const cards: Array<{ label: string; value: string | number; highlight?: boolean }> = user.role === "SUPER_ADMIN"
    ? [
        { label: "Recaudo aprobado", value: `${stats.total_revenue.toLocaleString("es-CO")} COP` },
        { label: "Órdenes por revisar", value: stats.pending_orders, highlight: true },
        { label: "Números disponibles", value: stats.available_numbers },
        { label: "Números vendidos", value: stats.sold_numbers },
        { label: "Números reservados", value: stats.pending_numbers + stats.active_reservations },
        { label: "Ventas aprobadas", value: stats.approved_sales },
      ]
    : [
        { label: "Números disponibles", value: stats.available_numbers },
        { label: "Números vendidos", value: stats.sold_numbers },
        { label: "Mis ventas registradas", value: stats.approved_sales },
        { label: "Total de mis ventas", value: `${stats.total_revenue.toLocaleString("es-CO")} COP` },
      ];

  return (
    <section aria-labelledby="admin-dashboard-title">
      <h1 id="admin-dashboard-title" className={styles.pageTitle}>Resumen de la rifa</h1>
      <Link className={styles.sellAction} to="/admin/sales/manual">Vender números</Link>
      <div className={styles.cardGrid}>
        {cards.map((card) => (
          <article key={card.label} className={`${styles.card} ${card.highlight ? styles.highlightCard : ""}`}>
            <h2 className={styles.cardLabel}>{card.label}</h2>
            <p className={styles.cardValue}>{card.value}</p>
          </article>
        ))}
      </div>
      <section className={styles.activitySection} aria-labelledby="activity-title">
        <div className={styles.sectionHeading}>
          <h2 id="activity-title">Actividad reciente</h2>
          {user.role === "SUPER_ADMIN" && <Link className={styles.tableLink} to="/admin/audit">Ver toda la actividad</Link>}
        </div>
        {stats.recent_activity.length === 0 ? <p>Aún no hay actividad para mostrar.</p> : (
          <ul className={styles.activityList}>
            {stats.recent_activity.map((activity) => (
              <li key={activity.id}>
                <span><strong>{activityLabels[activity.action] || "Actualizó la rifa"}</strong>{user.role === "SUPER_ADMIN" && activity.admin_name ? ` · ${activity.admin_name}` : ""}</span>
                <time dateTime={activity.created_at}>{new Date(activity.created_at).toLocaleString("es-CO")}</time>
              </li>
            ))}
          </ul>
        )}
      </section>
    </section>
  );
}
