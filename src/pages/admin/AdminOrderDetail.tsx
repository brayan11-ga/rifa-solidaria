import { useCallback, useEffect, useState } from "react";
import { Link, useOutletContext, useParams } from "react-router-dom";
import { api, getApiErrorMessage } from "../../api";
import { formatCop } from "../../config/site";
import type { AdminActivity, AdminOrder, AdminUser } from "../../types/purchase";
import { AdminConfirmDialog } from "../../components/admin/AdminConfirmDialog";
import { AdminOrderDetailSkeleton } from "../../components/skeletons/LoadingSkeletons";
import { Skeleton } from "../../components/skeletons/Skeleton";
import { OrderManagementActions } from "../../components/admin/OrderManagementActions";
import { orderStatusClass, orderStatusLabel } from "../../utils/orderStatus";
import styles from "./Admin.module.css";

const PREVIEWABLE_RECEIPT_TYPES = new Set(["image/jpeg", "image/png", "image/webp", "application/pdf"]);

function formatReviewRemaining(milliseconds: number | null): string {
  if (milliseconds === null) return "Calculando…";
  if (milliseconds <= 0) return "Actualizando el estado…";
  const seconds = Math.ceil(milliseconds / 1000);
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const remainder = seconds % 60;
  if (hours > 0) return `${hours} h ${minutes.toString().padStart(2, "0")} min`;
  return `${minutes} min ${remainder.toString().padStart(2, "0")} s`;
}

export default function AdminOrderDetail() {
  const actor = useOutletContext<AdminUser>();
  const { id } = useParams();
  const [order, setOrder] = useState<AdminOrder | null>(null);
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState(false);
  const [reviewAction, setReviewAction] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [auditLogs, setAuditLogs] = useState<AdminActivity[]>([]);
  const [auditLoading, setAuditLoading] = useState(true);
  const [auditError, setAuditError] = useState("");
  const [receiptPreviewUrl, setReceiptPreviewUrl] = useState<string | null>(null);
  const [receiptPreviewLoading, setReceiptPreviewLoading] = useState(false);
  const [receiptPreviewError, setReceiptPreviewError] = useState("");
  const [showFullReceipt, setShowFullReceipt] = useState(false);
  const [reviewRemainingMs, setReviewRemainingMs] = useState<number | null>(null);

  const loadOrder = useCallback(async (): Promise<AdminOrder | null> => {
    if (!id || !/^\d+$/.test(id)) return null;
    try {
      const response = await api.get<AdminOrder>(`/admin/orders/${id}`);
      setOrder(response.data);
      setError("");
      return response.data;
    } catch (requestError: unknown) {
      setError(getApiErrorMessage(requestError, "No fue posible cargar esta orden."));
      return null;
    } finally {
      setLoading(false);
    }
  }, [id]);

  const loadAudit = useCallback(async () => {
    if (!id || !/^\d+$/.test(id)) return;
    const params = new URLSearchParams({ entity_type: "ORDER", entity_id: id, limit: "100" });
    setAuditLoading(true);
    setAuditError("");
    try {
      const response = await api.get<AdminActivity[]>(`/admin/audit-logs?${params.toString()}`);
      setAuditLogs(response.data);
    } catch (requestError: unknown) {
      setAuditError(getApiErrorMessage(requestError, "No fue posible cargar el historial de la orden."));
    } finally {
      setAuditLoading(false);
    }
  }, [id]);

  const loadOrderAndAudit = useCallback(async () => {
    const loadedOrder = await loadOrder();
    if (loadedOrder && (actor.role === "SUPER_ADMIN" || loadedOrder.created_by_admin_id === actor.id)) {
      await loadAudit();
      return;
    }
    setAuditLogs([]);
    setAuditError("");
    setAuditLoading(false);
  }, [actor.id, actor.role, loadAudit, loadOrder]);

  useEffect(() => {
    if (!id || !/^\d+$/.test(id)) return;
    // oxlint-disable-next-line react/set-state-in-effect -- Load the order first, then its audit trail after expiry maintenance.
    void loadOrderAndAudit();
  }, [id, loadOrderAndAudit]);

  useEffect(() => {
    if (order?.status !== "PENDING_REVIEW" || !order.payment_review_expires_at) {
      // oxlint-disable-next-line react/set-state-in-effect -- Remove the countdown when review is no longer pending.
      setReviewRemainingMs(null);
      return;
    }

    const expiresAt = Date.parse(order.payment_review_expires_at);
    const serverTime = Date.parse(order.server_time);
    if (!Number.isFinite(expiresAt) || !Number.isFinite(serverTime)) {
      // oxlint-disable-next-line react/set-state-in-effect -- Avoid leaving a stale countdown for invalid timestamps.
      setReviewRemainingMs(null);
      return;
    }

    const clientStart = Date.now();
    let active = true;
    let expiryRefreshRequested = false;
    const updateCountdown = () => {
      if (!active) return;
      const estimatedServerNow = serverTime + (Date.now() - clientStart);
      const remaining = expiresAt - estimatedServerNow;
      setReviewRemainingMs(Math.max(0, remaining));
      if (remaining <= 0 && !expiryRefreshRequested) {
        expiryRefreshRequested = true;
        void loadOrder();
      }
    };

    // oxlint-disable-next-line react/set-state-in-effect -- Start the display from the server timestamp returned with this order.
    setReviewRemainingMs(Math.max(0, expiresAt - serverTime));
    const timer = window.setInterval(updateCountdown, 1000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [loadOrder, order?.payment_review_expires_at, order?.server_time, order?.status]);

  const receiptId = order?.receipt?.id;
  const receiptMimeType = order?.receipt?.mime_type;
  useEffect(() => {
    if (!receiptId || !receiptMimeType || !PREVIEWABLE_RECEIPT_TYPES.has(receiptMimeType)) {
      // oxlint-disable-next-line react/set-state-in-effect -- Clear preview state when the protected resource is unavailable.
      setReceiptPreviewUrl(null);
      setReceiptPreviewLoading(false);
      setReceiptPreviewError("");
      return;
    }

    let active = true;
    let objectUrl: string | null = null;
    setReceiptPreviewUrl(null);
    setReceiptPreviewLoading(true);
    setReceiptPreviewError("");
    void api.get<Blob>(`/admin/receipts/${receiptId}/preview`, { responseType: "blob" })
      .then((response) => {
        objectUrl = URL.createObjectURL(new Blob([response.data], { type: receiptMimeType }));
        if (active) setReceiptPreviewUrl(objectUrl);
        else URL.revokeObjectURL(objectUrl);
      })
      .catch((requestError: unknown) => {
        if (active) setReceiptPreviewError(getApiErrorMessage(requestError, "No fue posible mostrar la vista previa."));
      })
      .finally(() => {
        if (active) setReceiptPreviewLoading(false);
      });

    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [receiptId, receiptMimeType]);

  const reviewOrder = async () => {
    if (!order || !reviewAction) return;
    const action = reviewAction;
    setWorking(true);
    setError("");
    setNotice("");
    try {
      await api.post(`/admin/orders/${order.id}/${action}`);
      setNotice(action === "approve" ? "Pago aprobado y números marcados como vendidos." : "Pago rechazado y números liberados.");
      setReviewAction(null);
      await loadOrderAndAudit();
    } catch (requestError: unknown) {
      setError(getApiErrorMessage(requestError, "No fue posible actualizar la orden."));
      setReviewAction(null);
      await loadOrderAndAudit();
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
  if (loading) return <AdminOrderDetailSkeleton />;
  if (!order) return <><p className={styles.error} role="alert">{error || "No se encontró la orden."}</p><Link className={styles.tableLink} to="/admin/orders">Volver a órdenes</Link></>;

  const statusClass = orderStatusClass(order.status);
  const canViewAudit = actor.role === "SUPER_ADMIN" || order.created_by_admin_id === actor.id;
  return (
    <section aria-labelledby="order-detail-title" aria-busy={working}>
      <h1 id="order-detail-title" className={styles.pageTitle}>Orden #{order.id}</h1>
      <p>Boleta: <strong>{order.public_code}</strong></p>
      {error && <p className={styles.error} role="alert">{error}</p>}
      {notice && <p className={styles.notice} role="status">{notice}</p>}
      <article className={styles.detailCard}>
        <div className={styles.detailGrid}>
          <div>
            <p><strong>Comprador:</strong> {order.buyer_name}</p>
            <p><strong>Teléfono:</strong> {order.buyer_phone}</p>
            <p><strong>Correo:</strong> {order.buyer_email || "No informado"}</p>
            <p><strong>Fecha:</strong> {new Date(order.created_at).toLocaleString("es-CO")}</p>
            {order.expires_at && ["PENDING_PAYMENT", "RESERVATION"].includes(order.status) && (
              <p><strong>{order.status === "RESERVATION" ? "Fecha límite de la reserva:" : "Fecha límite para enviar el comprobante:"}</strong> {new Date(order.expires_at).toLocaleString("es-CO", { timeZone: "America/Bogota" })}</p>
            )}
            {order.payment_review_expires_at && <p><strong>Fecha límite de revisión:</strong> {new Date(order.payment_review_expires_at).toLocaleString("es-CO", { timeZone: "America/Bogota" })}</p>}
            {order.status === "PENDING_REVIEW" && order.payment_review_expires_at && (
              <p><strong>Tiempo restante para revisar:</strong> {formatReviewRemaining(reviewRemainingMs)}</p>
            )}
          </div>
          <div>
            <p><strong>Estado:</strong> <span className={`${styles.status} ${styles[statusClass]}`}>{orderStatusLabel[order.status]}</span></p>
            <p><strong>Total:</strong> {formatCop(order.total_amount)}</p>
            <p><strong>Tipo:</strong> {order.status === "RESERVATION" && order.sale_type === "MANUAL" ? "Apartado creado desde administración" : order.sale_type === "MANUAL" ? "Venta presencial/manual" : "Compra en línea"}</p>
            <p><strong>Pago:</strong> {order.status === "RESERVATION" || order.status === "PENDING_PAYMENT" ? "Pendiente; todavía no recibido" : order.sale_type === "PUBLIC" ? "DaviPlata o Bre-B (método utilizado no registrado)" : order.payment_method === "CASH" ? "Efectivo" : "DaviPlata"}</p>
            <p><strong>Números:</strong> {order.items.map((item) => item.number).join(", ")}</p>
          </div>
        </div>

        {order.receipt && (
          <section className={styles.receiptSection} aria-labelledby="receipt-preview-title">
            <h2 id="receipt-preview-title" className={styles.subheading}>Comprobante de pago</h2>
            {!PREVIEWABLE_RECEIPT_TYPES.has(order.receipt.mime_type || "") && (
              <p className={styles.helperText}>Comprobante disponible para descargar. Este formato no tiene vista previa.</p>
            )}
            {receiptPreviewLoading && (
              <div className={styles.receiptFrame} role="status" aria-label="Cargando vista previa del comprobante" aria-busy="true">
                <Skeleton width="100%" height={receiptMimeType === "application/pdf" ? "min(68vh, 680px)" : "min(52vh, 520px)"} />
              </div>
            )}
            {receiptPreviewError && <p className={styles.error} role="alert">{receiptPreviewError}</p>}
            {receiptPreviewUrl && order.receipt.mime_type?.startsWith("image/") && (
              <div className={styles.receiptFrame}>
                <img className={styles.receiptImage} src={receiptPreviewUrl} alt={`Vista previa del comprobante de la orden ${order.id}`} />
              </div>
            )}
            {receiptPreviewUrl && order.receipt.mime_type === "application/pdf" && (
              <iframe
                className={styles.receiptPdf}
                src={receiptPreviewUrl}
                title={`Vista previa del comprobante PDF de la orden ${order.id}`}
                sandbox="allow-scripts"
              />
            )}
            <div className={styles.actions}>
              {receiptPreviewUrl && (
                <button type="button" className={styles.secondaryButton} onClick={() => setShowFullReceipt(true)}>
                  Ver comprobante completo
                </button>
              )}
              <button type="button" className={styles.secondaryButton} onClick={() => void downloadReceipt()} disabled={working}>
                Descargar comprobante
              </button>
            </div>
          </section>
        )}

        {showFullReceipt && receiptPreviewUrl && order.receipt && (
          <dialog className={styles.receiptDialog} open aria-label="Vista completa del comprobante">
            <div className={styles.receiptDialogHeader}>
              <strong>Comprobante de pago · Orden #{order.id}</strong>
              <button type="button" className={styles.secondaryButton} onClick={() => setShowFullReceipt(false)}>Cerrar</button>
            </div>
            {order.receipt.mime_type?.startsWith("image/") ? (
              <img className={styles.receiptImageFull} src={receiptPreviewUrl} alt={`Comprobante completo de la orden ${order.id}`} />
            ) : (
              <iframe
                className={styles.receiptPdfFull}
                src={receiptPreviewUrl}
                title={`Comprobante PDF completo de la orden ${order.id}`}
                sandbox="allow-scripts"
              />
            )}
          </dialog>
        )}

        {actor.role === "SUPER_ADMIN" && order.status === "PENDING_REVIEW" && (
          <div className={styles.actions}>
            <button type="button" className={styles.approveButton} onClick={() => { setError(""); setReviewAction("approve"); }} disabled={working}>
              Aprobar pago
            </button>
            <button type="button" className={styles.rejectButton} onClick={() => { setError(""); setReviewAction("reject"); }} disabled={working}>
              Rechazar pago
            </button>
          </div>
        )}
        {actor.role === "ADMIN" && order.status === "PENDING_REVIEW" && (
          <p className={styles.helperText}>El comprobante está protegido. La aprobación o el rechazo corresponden a SUPER_ADMIN.</p>
        )}
        <OrderManagementActions order={order} actor={actor} working={working} onUpdated={loadOrderAndAudit} />
        {canViewAudit && (
          <section className={styles.receiptSection} aria-labelledby="order-audit-title">
          <h2 id="order-audit-title" className={styles.subheading}>Historial de cambios</h2>
          {auditError && <p className={styles.error} role="alert">{auditError}</p>}
          {auditLoading ? <p role="status">Cargando historial…</p> : auditLogs.length === 0 ? <p>No hay cambios administrativos registrados para esta orden.</p> : (
            <ul className={styles.recordList}>
              {auditLogs.map((log) => (
                <li className={styles.recordCard} key={log.id}>
                  <div className={styles.recordHeader}><strong>{orderAuditLabels[log.action] || log.action}</strong><time dateTime={log.created_at}>{new Date(log.created_at).toLocaleString("es-CO")}</time></div>
                  <p className={styles.recordMuted}>{log.admin_name || "Cuenta desactivada"}</p>
                  {auditSummary(log) && <p className={styles.recordMuted}>{auditSummary(log)}</p>}
                </li>
              ))}
            </ul>
          )}
          </section>
        )}
        <div className={styles.actions}><Link className={styles.tableLink} to="/admin/orders">Volver a órdenes</Link></div>
      </article>
      <AdminConfirmDialog
        open={reviewAction !== null}
        title={reviewAction === "approve" ? "¿Confirmar el pago?" : "¿Rechazar el pago?"}
        description={reviewAction === "approve"
          ? "Confirma únicamente si verificaste que el dinero fue recibido. Al aprobar, los números quedarán vendidos a nombre del comprador."
          : "Al rechazar, los números de esta orden volverán a estar disponibles. La orden y su historial se conservarán."}
        confirmLabel={reviewAction === "approve" ? "Confirmar pago" : "Rechazar y liberar números"}
        busyLabel={reviewAction === "approve" ? "Confirmando pago…" : "Rechazando pago…"}
        busy={working}
        tone={reviewAction === "approve" ? "positive" : "danger"}
        onCancel={() => setReviewAction(null)}
        onConfirm={reviewOrder}
      >
        <p><strong>Boleta:</strong> {order.public_code}</p>
        <p><strong>Comprador:</strong> {order.buyer_name}</p>
        <p><strong>Números:</strong> {order.items.map((item) => item.number).join(" · ")}</p>
        <p><strong>Total:</strong> {formatCop(order.total_amount)}</p>
      </AdminConfirmDialog>
    </section>
  );
}

const orderAuditLabels: Record<string, string> = {
  ADMIN_RESERVATION: "Apartado administrativo creado",
  ADMIN_RESERVATION_LINK_ROTATED: "Enlace seguro renovado",
  ADMIN_ORDER_BUYER_UPDATED: "Datos del comprador corregidos",
  ADMIN_ORDER_NUMBERS_UPDATED: "Números asociados corregidos",
  ADMIN_ORDER_CANCELLED: "Orden cancelada",
  MANUAL_SALE: "Venta manual registrada",
  APPROVE_ORDER: "Pago aprobado",
  REJECT_ORDER: "Pago rechazado",
  EXPIRE_ORDER: "Orden vencida",
};

function auditSummary(log: AdminActivity): string | null {
  const metadata = log.metadata_json;
  if (!metadata) return null;
  if (log.action === "ADMIN_RESERVATION") {
    const numbers = Array.isArray(metadata.numbers) ? metadata.numbers.join(" · ") : "—";
    return `Números: ${numbers} · Total: ${formatCop(Number(metadata.total_amount) || 0)} · Vence: ${metadata.expires_at || "—"}`;
  }
  if (log.action === "ADMIN_ORDER_NUMBERS_UPDATED") {
    const previous = Array.isArray(metadata.old_numbers) ? metadata.old_numbers.join(" · ") : "—";
    const current = Array.isArray(metadata.new_numbers) ? metadata.new_numbers.join(" · ") : "—";
    return `Números: ${previous} → ${current}${metadata.reason ? ` · Motivo: ${metadata.reason}` : ""}`;
  }
  if (log.action === "ADMIN_ORDER_BUYER_UPDATED") {
    const fields = Array.isArray(metadata.changed_fields) ? metadata.changed_fields.join(", ") : "datos del comprador";
    return `Campos: ${fields}${metadata.reason ? ` · Motivo: ${metadata.reason}` : ""}`;
  }
  if (log.action === "ADMIN_ORDER_CANCELLED") {
    const numbers = Array.isArray(metadata.numbers_released) ? metadata.numbers_released.join(" · ") : "—";
    return `Números liberados: ${numbers}${metadata.reason ? ` · Motivo: ${metadata.reason}` : ""}`;
  }
  if (log.action === "ADMIN_RESERVATION_LINK_ROTATED") return "El enlace anterior quedó invalidado.";
  if (log.action === "EXPIRE_ORDER") return `Motivo: ${metadata.reason || "venció el plazo"}`;
  return null;
}
