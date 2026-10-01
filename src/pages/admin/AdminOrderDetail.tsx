import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, getApiErrorMessage } from "../../api";
import { formatCop } from "../../config/site";
import type { AdminOrder } from "../../types/purchase";
import { orderStatusClass, orderStatusLabel } from "../../utils/orderStatus";
import styles from "./Admin.module.css";

export default function AdminOrderDetail() {
  const { id } = useParams();
  const [order, setOrder] = useState<AdminOrder | null>(null);
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadOrder = useCallback(async () => {
    if (!id || !/^\d+$/.test(id)) return;
    try {
      const response = await api.get<AdminOrder>(`/admin/orders/${id}`);
      setOrder(response.data);
      setError("");
    } catch (requestError: unknown) {
      setError(getApiErrorMessage(requestError, "No fue posible cargar esta orden."));
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    if (!id || !/^\d+$/.test(id)) return;
    // oxlint-disable-next-line react/set-state-in-effect -- loadOrder synchronizes the detail route with its API response.
    void loadOrder();
  }, [id, loadOrder]);

  const reviewOrder = async (action: "approve" | "reject") => {
    if (!order || !window.confirm(action === "approve"
      ? "¿Confirmas que el pago de esta orden fue verificado?"
      : "¿Confirmas el rechazo del pago? Los números se liberarán.")) return;
    setWorking(true);
    setError("");
    setNotice("");
    try {
      await api.post(`/admin/orders/${order.id}/${action}`);
      setNotice(action === "approve" ? "Pago aprobado y números marcados como vendidos." : "Pago rechazado y números liberados.");
      await loadOrder();
    } catch (requestError: unknown) {
      setError(getApiErrorMessage(requestError, "No fue posible actualizar la orden."));
    } finally {
      setWorking(false);
    }
  };

  const downloadReceipt = async () => {
    if (!order?.receipt) return;
    setWorking(true);
    setError("");
    try {
      const response = await api.get(order.receipt.url, { responseType: "blob" });
      const url = URL.createObjectURL(response.data);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = order.receipt.filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (requestError: unknown) {
      setError(getApiErrorMessage(requestError, "No fue posible descargar el comprobante."));
    } finally {
      setWorking(false);
    }
  };

  if (!id || !/^\d+$/.test(id)) return <p className={styles.error} role="alert">La orden solicitada no es válida.</p>;
  if (loading) return <p role="status">Cargando orden…</p>;
  if (!order) return <><p className={styles.error} role="alert">{error || "No se encontró la orden."}</p><Link className={styles.tableLink} to="/admin/orders">Volver a órdenes</Link></>;

  const statusClass = orderStatusClass(order.status);
  return (
    <section aria-labelledby="order-detail-title" aria-busy={working}>
      <h1 id="order-detail-title" className={styles.pageTitle}>Orden #{order.id}</h1>
      {error && <p className={styles.error} role="alert">{error}</p>}
      {notice && <p className={styles.notice} role="status">{notice}</p>}
      <article className={styles.detailCard}>
        <div className={styles.detailGrid}>
          <div>
            <p><strong>Comprador:</strong> {order.buyer_name}</p>
            <p><strong>Teléfono:</strong> {order.buyer_phone}</p>
            <p><strong>Correo:</strong> {order.buyer_email || "No informado"}</p>
            <p><strong>Fecha:</strong> {new Date(order.created_at).toLocaleString("es-CO")}</p>
          </div>
          <div>
            <p><strong>Estado:</strong> <span className={`${styles.status} ${styles[statusClass]}`}>{orderStatusLabel[order.status]}</span></p>
            <p><strong>Total:</strong> {formatCop(order.total_amount)}</p>
            <p><strong>Tipo:</strong> {order.sale_type === "MANUAL" ? "Venta presencial/manual" : "Compra en línea"}</p>
            <p><strong>Pago:</strong> {order.payment_method === "CASH" ? "Efectivo" : "DaviPlata"}</p>
            <p><strong>Números:</strong> {order.items.map((item) => item.number).join(", ")}</p>
          </div>
        </div>

        {order.receipt && (
          <div className={styles.actions}>
            <button type="button" className={styles.secondaryButton} onClick={() => void downloadReceipt()} disabled={working}>
              Ver o descargar comprobante
            </button>
          </div>
        )}

        {order.status === "PENDING_REVIEW" && (
          <div className={styles.actions}>
            <button type="button" className={styles.approveButton} onClick={() => void reviewOrder("approve")} disabled={working}>
              {working ? "Actualizando…" : "Aprobar pago"}
            </button>
            <button type="button" className={styles.rejectButton} onClick={() => void reviewOrder("reject")} disabled={working}>
              {working ? "Actualizando…" : "Rechazar pago"}
            </button>
          </div>
        )}
        <div className={styles.actions}><Link className={styles.tableLink} to="/admin/orders">Volver a órdenes</Link></div>
      </article>
    </section>
  );
}
