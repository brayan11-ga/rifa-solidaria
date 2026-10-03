import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, getApiErrorMessage } from "../../api";
import { formatCop } from "../../config/site";
import type { AdminOrder } from "../../types/purchase";
import { AdminOrderDetailSkeleton } from "../../components/skeletons/LoadingSkeletons";
import { Skeleton } from "../../components/skeletons/Skeleton";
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
  const { id } = useParams();
  const [order, setOrder] = useState<AdminOrder | null>(null);
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [receiptPreviewUrl, setReceiptPreviewUrl] = useState<string | null>(null);
  const [receiptPreviewLoading, setReceiptPreviewLoading] = useState(false);
  const [receiptPreviewError, setReceiptPreviewError] = useState("");
  const [showFullReceipt, setShowFullReceipt] = useState(false);
  const [reviewRemainingMs, setReviewRemainingMs] = useState<number | null>(null);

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
      await loadOrder();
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
            <p><strong>Tipo:</strong> {order.sale_type === "MANUAL" ? "Venta presencial/manual" : "Compra en línea"}</p>
            <p><strong>Pago:</strong> {order.sale_type === "PUBLIC" ? "DaviPlata o Bre-B (método utilizado no registrado)" : order.payment_method === "CASH" ? "Efectivo" : "DaviPlata"}</p>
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
