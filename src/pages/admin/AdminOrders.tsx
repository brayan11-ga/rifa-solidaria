import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { api, getApiErrorMessage } from "../../api";
import type { AdminOrderSummary, AdminUser, OrderStatus } from "../../types/purchase";
import { AdminRecordListSkeleton } from "../../components/skeletons/LoadingSkeletons";
import { orderStatusClass, orderStatusLabel } from "../../utils/orderStatus";
import styles from "./Admin.module.css";

const filters: Array<{ value: OrderStatus | "ALL"; label: string }> = [
  { value: "ALL", label: "Todas" },
  { value: "PENDING_PAYMENT", label: "Pago pendiente (15 min)" },
  { value: "RESERVATION", label: "Reserva pendiente" },
  { value: "PENDING_REVIEW", label: "Pago en revisión" },
  { value: "APPROVED", label: "Aprobadas" },
  { value: "REJECTED", label: "Rechazadas" },
  { value: "EXPIRED", label: "Vencidas" },
  { value: "CANCELLED", label: "Canceladas" },
];
const PAGE_SIZE = 50;

export default function AdminOrders() {
  const user = useOutletContext<AdminUser>();
  const [orders, setOrders] = useState<AdminOrderSummary[]>([]);
  const [filter, setFilter] = useState<OrderStatus | "ALL">("ALL");
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [searchRevision, setSearchRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    const params = new URLSearchParams();
    if (filter !== "ALL") params.set("order_status", filter);
    if (search) params.set("search", search);
    params.set("limit", String(PAGE_SIZE));
    params.set("offset", String(offset));
    const query = params.size ? `?${params.toString()}` : "";
    api.get<AdminOrderSummary[]>(`/admin/orders${query}`)
      .then((response) => {
        if (!active) return;
        setOrders((current) => offset === 0
          ? response.data
          : [...current, ...response.data.filter((item) => !current.some((existing) => existing.id === item.id))]);
        setHasMore(response.data.length === PAGE_SIZE);
      })
      .catch((requestError: unknown) => { if (active) setError(getApiErrorMessage(requestError, "No fue posible cargar las órdenes.")); })
      .finally(() => {
        if (!active) return;
        setLoading(false);
        setLoadingMore(false);
      });
    return () => { active = false; };
  }, [filter, offset, search, searchRevision]);

  const submitSearch = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setLoading(true);
    setError("");
    setSearch(searchInput.trim());
    setOrders([]);
    setHasMore(false);
    setOffset(0);
    setSearchRevision((current) => current + 1);
  };

  const changeFilter = (value: OrderStatus | "ALL") => {
    setLoading(true);
    setError("");
    setOrders([]);
    setHasMore(false);
    setOffset(0);
    setFilter(value);
  };

  return (
    <section aria-labelledby="admin-orders-title">
      <h1 id="admin-orders-title" className={styles.pageTitle}>Órdenes y participantes</h1>
      {user.role === "ADMIN" && <p className={styles.helperText}>Tienes acceso de consulta a las órdenes de toda la rifa. Las acciones para modificar o confirmar pagos siguen limitadas por tu rol.</p>}
      <form className={styles.orderSearch} onSubmit={submitSearch} role="search">
        <label htmlFor="admin-order-search">Buscar por código, nombre, teléfono o número</label>
        <div>
          <input id="admin-order-search" value={searchInput} onChange={(event) => setSearchInput(event.target.value)} maxLength={120} placeholder="Ej.: RS-K7M4P9Q2X6W8D3H5 o 109" />
          <button type="submit">Buscar</button>
        </div>
      </form>
      <div className={styles.orderFilters} role="group" aria-label="Filtrar órdenes">
        {filters.map((item) => (
          <button key={item.value} type="button" aria-pressed={filter === item.value} className={filter === item.value ? styles.activeFilter : styles.filterButton} onClick={() => changeFilter(item.value)}>{item.label}</button>
        ))}
      </div>
      {error && <p className={styles.error} role="alert">{error}</p>}
      {loading ? <AdminRecordListSkeleton label="Cargando órdenes" count={5} /> : orders.length === 0 ? (
        <p>No hay órdenes en esta categoría.</p>
      ) : (
        <ul className={styles.recordList}>
          {orders.map((order) => {
            const statusClass = orderStatusClass(order.status);
            return (
              <li key={order.id} className={styles.recordCard}>
                <div className={styles.recordHeader}><strong>{order.public_code}</strong><span className={`${styles.status} ${styles[statusClass]}`}>{orderStatusLabel[order.status]}</span></div>
                <p className={styles.recordName}>{order.buyer_name}</p>
                <p className={styles.recordMuted}>{order.sale_type === "MANUAL" ? (order.status === "RESERVATION" ? "Apartado administrativo" : "Registro manual") : "Compra en línea"}</p>
                <p className={styles.recordMuted}>Números: {order.numbers.join(" · ") || "Sin números asociados"}</p>
                <p className={styles.recordMuted}>{new Date(order.created_at).toLocaleString("es-CO")}</p>
                <div className={styles.recordFooter}><strong>{order.total_amount.toLocaleString("es-CO")} COP</strong><Link className={styles.tableLink} to={`/admin/orders/${order.id}`}>Abrir orden</Link></div>
              </li>
            );
          })}
        </ul>
      )}
      {!loading && hasMore && (
        <div className={styles.paginationActions}>
          <p className={styles.recordMuted}>Se muestran {orders.length} órdenes. Puedes cargar el siguiente grupo.</p>
          <button type="button" className={styles.secondaryButton} disabled={loadingMore} onClick={() => { setLoadingMore(true); setOffset((current) => current + PAGE_SIZE); }}>
            {loadingMore ? "Cargando…" : `Cargar siguientes ${PAGE_SIZE}`}
          </button>
        </div>
      )}
    </section>
  );
}
