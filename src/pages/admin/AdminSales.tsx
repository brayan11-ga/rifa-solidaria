import { useEffect, useState } from "react";
import { api, getApiErrorMessage } from "../../api";
import type { AdminOrder } from "../../types/purchase";
import { AdminRecordListSkeleton } from "../../components/skeletons/LoadingSkeletons";
import styles from "./Admin.module.css";

export default function AdminSales() {
  const [sales, setSales] = useState<AdminOrder[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    api.get<AdminOrder[]>("/admin/sales")
      .then((response) => setSales(response.data))
      .catch((requestError: unknown) => setError(getApiErrorMessage(requestError, "No fue posible cargar las ventas.")))
      .finally(() => setLoading(false));
  }, []);

  return (
    <section aria-labelledby="admin-sales-title">
      <h1 id="admin-sales-title" className={styles.pageTitle}>Mis ventas manuales</h1>
      {error && <p className={styles.error} role="alert">{error}</p>}
      {loading ? <AdminRecordListSkeleton label="Cargando ventas" count={4} /> : sales.length === 0 ? (
        <div className={styles.detailCard}><p>Todavía no has registrado ventas manuales.</p></div>
      ) : (
        <ul className={styles.recordList}>
          {sales.map((sale) => (
            <li className={styles.recordCard} key={sale.id}>
              <div className={styles.recordHeader}><strong>Venta #{sale.id}</strong><time dateTime={sale.created_at}>{new Date(sale.created_at).toLocaleString("es-CO")}</time></div>
              <p className={styles.recordName}>{sale.buyer_name}</p>
              <p className={styles.recordMuted}>{sale.buyer_phone}{sale.buyer_email ? ` · ${sale.buyer_email}` : ""}</p>
              <p><strong>Números:</strong> {sale.items.map((item) => item.number).join(", ")}</p>
              <div className={styles.recordFooter}>
                <span>{sale.payment_method === "CASH" ? "Efectivo" : "DaviPlata"}</span>
                <strong>{sale.total_amount.toLocaleString("es-CO")} COP</strong>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
