import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, getApiErrorMessage } from "../../api";
import type { AdminOrderSummary, OrderStatus } from "../../types/purchase";
import { orderStatusClass, orderStatusLabel } from "../../utils/orderStatus";
import styles from "./Admin.module.css";

const filters: Array<{ value: OrderStatus | "ALL"; label: string }> = [
  { value: "ALL", label: "Todas" },
  { value: "PENDING_REVIEW", label: "Por revisar" },
  { value: "APPROVED", label: "Aprobadas" },
  { value: "REJECTED", label: "Rechazadas" },
];

export default function AdminOrders() {
  const [orders, setOrders] = useState<AdminOrderSummary[]>([]);
  const [filter, setFilter] = useState<OrderStatus | "ALL">("PENDING_REVIEW");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    const query = filter === "ALL" ? "" : `?order_status=${filter}`;
    api.get<AdminOrderSummary[]>(`/admin/orders${query}`)
      .then((response) => { if (active) setOrders(response.data); })
      .catch((requestError: unknown) => { if (active) setError(getApiErrorMessage(requestError, "No fue posible cargar las órdenes.")); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [filter]);

  const changeFilter = (value: OrderStatus | "ALL") => {
    setLoading(true);
    setError("");
    setFilter(value);
  };

  return (
    <section aria-labelledby="admin-orders-title">
      <h1 id="admin-orders-title" className={styles.pageTitle}>Órdenes de compra</h1>
      <div className={styles.orderFilters} role="group" aria-label="Filtrar órdenes">
        {filters.map((item) => (
          <button key={item.value} type="button" aria-pressed={filter === item.value} className={filter === item.value ? styles.activeFilter : styles.filterButton} onClick={() => changeFilter(item.value)}>{item.label}</button>
        ))}
      </div>
      {error && <p className={styles.error} role="alert">{error}</p>}
      {loading ? <p role="status">Cargando órdenes…</p> : orders.length === 0 ? (
        <p>No hay órdenes en esta categoría.</p>
      ) : (
        <ul className={styles.recordList}>
          {orders.map((order) => {
            const statusClass = orderStatusClass(order.status);
            return (
              <li key={order.id} className={styles.recordCard}>
                <div className={styles.recordHeader}><strong>Orden #{order.id}</strong><span className={`${styles.status} ${styles[statusClass]}`}>{orderStatusLabel[order.status]}</span></div>
                <p className={styles.recordName}>{order.buyer_name}</p>
                <p className={styles.recordMuted}>{new Date(order.created_at).toLocaleString("es-CO")}</p>
                <div className={styles.recordFooter}><strong>{order.total_amount.toLocaleString("es-CO")} COP</strong><Link className={styles.tableLink} to={`/admin/orders/${order.id}`}>Abrir orden</Link></div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
