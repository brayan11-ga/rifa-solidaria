import { useState, type FormEvent } from "react";
import { api, getApiErrorMessage } from "../../api";
import { raffleSite } from "../../config/site";
import type { AdminOrder, AdminUser, RaffleNumber } from "../../types/purchase";
import { AdminDialog } from "./AdminDialog";
import {
  canCancelOrder,
  canEditOrderBuyer,
  canEditOrderNumbers,
  editableNumberLimit,
  requiresCancellationConfirmation,
} from "../../utils/adminOrderActions";
import { ManualSaleNumberSelector } from "./ManualSaleNumberSelector";
import styles from "../../pages/admin/Admin.module.css";

type ActionMode = "buyer" | "numbers" | "cancel" | null;

interface Props {
  order: AdminOrder;
  actor: AdminUser;
  working: boolean;
  onUpdated: () => Promise<void>;
}

export function OrderManagementActions({ order, actor, working: parentWorking, onUpdated }: Props) {
  const [mode, setMode] = useState<ActionMode>(null);
  const [numbers, setNumbers] = useState<RaffleNumber[]>([]);
  const [selectedNumbers, setSelectedNumbers] = useState<string[]>([]);
  const [buyerName, setBuyerName] = useState(order.buyer_name);
  const [buyerPhone, setBuyerPhone] = useState(order.buyer_phone);
  const [buyerEmail, setBuyerEmail] = useState(order.buyer_email || "");
  const [reason, setReason] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [loadingNumbers, setLoadingNumbers] = useState(false);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");

  const maxNumbers = editableNumberLimit(order);
  const needsPhrase = requiresCancellationConfirmation(order);

  const openNumberEditor = async () => {
    setMode("numbers");
    setLoadingNumbers(true);
    setError("");
    setSelectedNumbers(order.items.map((item) => item.number));
    try {
      const response = await api.get<RaffleNumber[]>(`/raffles/${raffleSite.id}/numbers`);
      const ownedNumbers = new Set(order.items.map((item) => item.number));
      setNumbers(response.data.map((number) => ownedNumbers.has(number.number) ? { ...number, status: "AVAILABLE" } : number));
    } catch (requestError: unknown) {
      setError(getApiErrorMessage(requestError, "No fue posible cargar los números."));
    } finally {
      setLoadingNumbers(false);
    }
  };

  const close = () => {
    if (working) return;
    setMode(null);
    setError("");
    setReason("");
    setConfirmation("");
  };

  const toggleNumber = (number: string) => {
    setSelectedNumbers((current) => current.includes(number)
      ? current.filter((item) => item !== number)
      : current.length < maxNumbers ? [...current, number] : current);
  };

  const runAction = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!mode) return;
    setWorking(true);
    setError("");
    try {
      if (mode === "buyer") {
        await api.patch(`/admin/orders/${order.id}/buyer`, {
          buyer_name: buyerName,
          buyer_phone: buyerPhone,
          buyer_email: buyerEmail.trim() || null,
          reason,
        });
      } else if (mode === "numbers") {
        await api.put(`/admin/orders/${order.id}/numbers`, { numbers: selectedNumbers, reason });
      } else {
        await api.post(`/admin/orders/${order.id}/cancel`, { reason, confirmation: confirmation || null });
      }
      setMode(null);
      setReason("");
      setConfirmation("");
      await onUpdated();
    } catch (requestError: unknown) {
      setError(getApiErrorMessage(requestError, "No se pudo completar el cambio."));
    } finally {
      setWorking(false);
    }
  };

  const canEditBuyer = canEditOrderBuyer(order, actor);
  const canEditNumbers = canEditOrderNumbers(order, actor);
  const canCancel = canCancelOrder(order, actor);
  if (!canEditBuyer && !canEditNumbers && !canCancel) return null;

  return (
    <>
      <div className={styles.actions} aria-label="Acciones de administración de la orden">
        {canEditBuyer && <button type="button" className={styles.secondaryButton} disabled={parentWorking} onClick={() => { setBuyerName(order.buyer_name); setBuyerPhone(order.buyer_phone); setBuyerEmail(order.buyer_email || ""); setMode("buyer"); }}>Editar comprador</button>}
        {canEditNumbers && <button type="button" className={styles.secondaryButton} disabled={parentWorking} onClick={() => void openNumberEditor()}>Cambiar números</button>}
        {canCancel && <button type="button" className={styles.rejectButton} disabled={parentWorking} onClick={() => setMode("cancel")}>{needsPhrase ? "Anular venta manual" : "Cancelar apartado"}</button>}
      </div>

      {mode && (
        <AdminDialog open title={mode === "buyer" ? "Corregir datos del comprador" : mode === "numbers" ? "Cambiar números de la orden" : "Cancelar orden"} closeDisabled={working} onClose={close}>
            {mode === "buyer" ? (
              <form className={styles.adminCreateForm} onSubmit={(event) => void runAction(event)}>
                <h2 id="order-edit-title">Corregir datos del comprador</h2>
                <p>Orden {order.public_code} · {orderStatusText(order.status)}</p>
                <p><strong>Números:</strong> {order.items.map((item) => item.number).join(" · ")}</p>
                <p><strong>Tipo:</strong> {orderTypeText(order)} · <strong>Total:</strong> {formatAmount(order.total_amount)}</p>
                <p><strong>Vencimiento o revisión:</strong> {formatOrderDeadline(order)}</p>
                <label>Nombre completo<input required minLength={2} maxLength={120} value={buyerName} onChange={(event) => setBuyerName(event.target.value)} /></label>
                <label>Teléfono<input required type="tel" minLength={7} maxLength={32} value={buyerPhone} onChange={(event) => setBuyerPhone(event.target.value)} /></label>
                <label>Correo electrónico<input type="email" maxLength={254} value={buyerEmail} onChange={(event) => setBuyerEmail(event.target.value)} /></label>
                <label>Motivo de la corrección<textarea required minLength={5} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} /></label>
                <p>El cambio quedará registrado en auditoría. Los datos del comprador no se copiarán al registro de auditoría.</p>
                {error && <p className={styles.error} role="alert">{error}</p>}
                <ModalActions working={working} onCancel={close} submitLabel="Guardar datos" />
              </form>
            ) : mode === "numbers" ? (
              <form className={styles.adminCreateForm} onSubmit={(event) => void runAction(event)}>
                <h2 id="order-edit-title">Confirmar cambio de números</h2>
                <p><strong>Orden:</strong> {order.public_code} · {orderStatusText(order.status)}</p>
                <p><strong>Comprador:</strong> {order.buyer_name}</p>
                <p><strong>Actuales:</strong> {order.items.map((item) => item.number).join(" · ")}</p>
                <p><strong>Nuevos:</strong> {[...selectedNumbers].sort().join(" · ") || "Selecciona al menos uno"}</p>
                <p><strong>Tipo:</strong> {orderTypeText(order)} · <strong>Total actual:</strong> {formatAmount(order.total_amount)}</p>
                <p><strong>Nuevo total:</strong> {formatAmount(selectedNumbers.length * (order.items[0]?.unit_price || 0))}</p>
                <p><strong>Vencimiento o revisión:</strong> {formatOrderDeadline(order)}</p>
                {loadingNumbers ? <p role="status">Cargando disponibilidad…</p> : (
                  <ManualSaleNumberSelector numbers={numbers} selectedNumbers={selectedNumbers} onSelect={toggleNumber} maxNumbers={maxNumbers} purpose={order.status === "RESERVATION" ? "reservation" : "sale"} />
                )}
                {mode === "numbers" && selectedNumbers.length >= maxNumbers && maxNumbers <= 5 && <p role="status">Llegaste al máximo de {maxNumbers}. Quita uno para elegir otro.</p>}
                <label>Motivo del cambio<textarea required minLength={5} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} /></label>
                <p>La operación actualizará el vínculo de los números y quedará registrada en auditoría. Si algún número no está disponible, no se cambiará ninguno.</p>
                {error && <p className={styles.error} role="alert">{error}</p>}
                <ModalActions working={working || loadingNumbers} disabled={selectedNumbers.length === 0} onCancel={close} submitLabel="Confirmar cambio" />
              </form>
            ) : (
              <form className={styles.adminCreateForm} onSubmit={(event) => void runAction(event)}>
                <h2 id="order-edit-title">¿Cancelar esta orden?</h2>
                <p><strong>Orden:</strong> {order.public_code}</p>
                <p><strong>Comprador:</strong> {order.buyer_name}</p>
                <p><strong>Números:</strong> {order.items.map((item) => item.number).join(" · ")}</p>
                <p><strong>Estado:</strong> {orderStatusText(order.status)} · <strong>Tipo:</strong> {orderTypeText(order)}</p>
                <p><strong>Total:</strong> {formatAmount(order.total_amount)} · <strong>Vencimiento o revisión:</strong> {formatOrderDeadline(order)}</p>
                <p>Los números controlados por esta orden volverán a estar disponibles. La orden y su auditoría se conservarán.</p>
                {needsPhrase && <label>Escribe CANCELAR para anular esta venta<input required value={confirmation} onChange={(event) => setConfirmation(event.target.value)} /></label>}
                <label>Motivo de la cancelación<textarea required minLength={5} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} /></label>
                {error && <p className={styles.error} role="alert">{error}</p>}
                <ModalActions working={working} disabled={needsPhrase && confirmation !== "CANCELAR"} onCancel={close} submitLabel={needsPhrase ? "Anular venta y liberar números" : "Sí, cancelar apartado"} danger />
              </form>
            )}
        </AdminDialog>
      )}
    </>
  );
}

function orderTypeText(order: AdminOrder): string {
  return order.status === "RESERVATION" && order.sale_type === "MANUAL"
    ? "Apartado administrativo"
    : order.sale_type === "MANUAL" ? "Venta manual" : "Compra pública";
}

function formatAmount(amount: number): string {
  return `${amount.toLocaleString("es-CO")} COP`;
}

function formatOrderDeadline(order: AdminOrder): string {
  const deadline = order.payment_review_expires_at || order.expires_at;
  return deadline
    ? new Intl.DateTimeFormat("es-CO", { dateStyle: "medium", timeStyle: "short", timeZone: "America/Bogota" }).format(new Date(deadline))
    : "No aplica";
}

function orderStatusText(status: AdminOrder["status"]): string {
  const labels: Record<AdminOrder["status"], string> = {
    PENDING_PAYMENT: "Pago pendiente",
    RESERVATION: "Apartado · pago pendiente",
    PENDING_REVIEW: "Pago en revisión",
    APPROVED: "Pago confirmado",
    REJECTED: "Pago rechazado",
    EXPIRED: "Vencida",
    CANCELLED: "Cancelada",
  };
  return labels[status];
}

function ModalActions({
  working,
  disabled = false,
  onCancel,
  submitLabel,
  danger = false,
}: {
  working: boolean;
  disabled?: boolean;
  onCancel: () => void;
  submitLabel: string;
  danger?: boolean;
}) {
  return (
    <div className={styles.manualActions}>
      <button type="button" className={styles.secondaryButton} onClick={onCancel} disabled={working}>Volver</button>
      <button type="submit" className={danger ? styles.rejectButton : styles.approveButton} disabled={working || disabled}>
        {working ? "Guardando…" : submitLabel}
      </button>
    </div>
  );
}
