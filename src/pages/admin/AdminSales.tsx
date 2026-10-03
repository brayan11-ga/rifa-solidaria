import { useCallback, useEffect, useState } from "react";
import { Link, Outlet, useLocation, useOutletContext } from "react-router-dom";
import { api, getApiErrorMessage } from "../../api";
import type { AdminOrder, AdminReservationRecoveryLink, AdminUser } from "../../types/purchase";
import { AdminConfirmDialog } from "../../components/admin/AdminConfirmDialog";
import { AdminRecordListSkeleton } from "../../components/skeletons/LoadingSkeletons";
import { OrderManagementActions } from "../../components/admin/OrderManagementActions";
import styles from "./Admin.module.css";

export default function AdminSales() {
  const actor = useOutletContext<AdminUser>();
  const location = useLocation();
  const [sales, setSales] = useState<AdminOrder[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [recoveryLinks, setRecoveryLinks] = useState<Record<number, string>>({});
  const [issuingFor, setIssuingFor] = useState<number | null>(null);
  const [saleForNewLink, setSaleForNewLink] = useState<AdminOrder | null>(null);
  const [recoveryLinkError, setRecoveryLinkError] = useState("");

  const loadSales = useCallback(async () => {
    try {
      const response = await api.get<AdminOrder[]>("/admin/sales");
      setSales(response.data);
      setError("");
    } catch (requestError: unknown) {
      setError(getApiErrorMessage(requestError, "No fue posible cargar las ventas."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect -- Load the authenticated admin's records from the server on entry.
    void loadSales();
  }, [loadSales, location.key]);

  const issueRecoveryLink = async () => {
    if (!saleForNewLink) return;
    const sale = saleForNewLink;
    setIssuingFor(sale.id);
    setRecoveryLinkError("");
    setError("");
    try {
      const response = await api.post<AdminReservationRecoveryLink>(`/admin/orders/${sale.id}/recovery-link`);
      const link = new URL("/continuar-reserva", window.location.origin);
      link.hash = `${response.data.public_code}.${response.data.recovery_token}`;
      setRecoveryLinks((current) => ({ ...current, [sale.id]: link.toString() }));
      setSaleForNewLink(null);
    } catch (requestError: unknown) {
      setRecoveryLinkError(getApiErrorMessage(requestError, "No se pudo generar un nuevo enlace."));
    } finally {
      setIssuingFor(null);
    }
  };

  const copyRecoveryLink = async (saleId: number) => {
    const link = recoveryLinks[saleId];
    if (!link) return;
    try {
      await navigator.clipboard.writeText(link);
    } catch {
      setError("No se pudo copiar el enlace. Selecciónalo y cópialo manualmente.");
    }
  };

  return (
    <section aria-labelledby="admin-sales-title">
      <h1 id="admin-sales-title" className={styles.pageTitle}>{actor.role === "SUPER_ADMIN" ? "Ventas y apartados" : "Mis ventas y apartados"}</h1>
      <p className={styles.helperText}>{actor.role === "SUPER_ADMIN" ? "Consulta los registros manuales y crea una venta o un apartado." : "Consulta tus registros y crea una venta o un apartado."} Cada operación conserva su propio historial.</p>
      <div className={styles.operationActions}>
        <Link className={styles.primaryButton} to="manual">Registrar venta manual</Link>
        <Link className={styles.secondaryButton} to="reservations/new">Crear apartado</Link>
      </div>
      {error && <p className={styles.error} role="alert">{error}</p>}
      {loading ? <AdminRecordListSkeleton label="Cargando ventas" count={4} /> : sales.length === 0 ? (
        <div className={styles.detailCard}><p>{actor.role === "SUPER_ADMIN" ? "No hay ventas ni apartados manuales registrados." : "Todavía no has registrado ventas ni apartados."}</p></div>
      ) : (
        <ul className={styles.recordList}>
          {sales.map((sale) => (
            <li className={styles.recordCard} key={sale.id}>
              <div className={styles.recordHeader}><strong>{sale.status === "RESERVATION" ? `Apartado · ${sale.public_code}` : `Venta · ${sale.public_code}`}</strong><time dateTime={sale.created_at}>{new Date(sale.created_at).toLocaleString("es-CO")}</time></div>
              <p className={styles.recordName}>{sale.buyer_name}</p>
              <p className={styles.recordMuted}>{sale.buyer_phone}{sale.buyer_email ? ` · ${sale.buyer_email}` : ""}</p>
              <p><strong>Números:</strong> {sale.items.map((item) => item.number).join(", ")}</p>
              <div className={styles.recordFooter}>
                <span>{recordStatus(sale.status, sale.payment_method)}</span>
                <strong>{sale.total_amount.toLocaleString("es-CO")} COP</strong>
              </div>
              {sale.status === "RESERVATION" && sale.expires_at && (
                <p className={styles.recordMuted}>Apartado disponible hasta {new Date(sale.expires_at).toLocaleString("es-CO", { timeZone: "America/Bogota" })}. No participa hasta que el pago sea confirmado.</p>
              )}
              {sale.status === "RESERVATION" && (
                <div className={styles.manualActions}>
                  <button type="button" className={styles.secondaryButton} disabled={issuingFor !== null} onClick={() => { setRecoveryLinkError(""); setSaleForNewLink(sale); }}>
                    {issuingFor === sale.id ? "Generando enlace…" : "Volver a generar enlace"}
                  </button>
                </div>
              )}
              {recoveryLinks[sale.id] && (
                <>
                  <label className={styles.shareLinkLabel} htmlFor={`reservation-link-${sale.id}`}>Nuevo enlace para la persona</label>
                  <input id={`reservation-link-${sale.id}`} className={styles.shareLinkInput} value={recoveryLinks[sale.id]} readOnly onFocus={(event) => event.currentTarget.select()} />
                  <button type="button" className={styles.secondaryButton} onClick={() => void copyRecoveryLink(sale.id)}>Copiar enlace seguro</button>
                </>
              )}
              <OrderManagementActions order={sale} actor={actor} working={false} onUpdated={loadSales} />
            </li>
          ))}
        </ul>
      )}
      <Outlet context={actor} />
      <AdminConfirmDialog
        open={saleForNewLink !== null}
        title="¿Renovar el enlace del apartado?"
        description="La persona recibirá un enlace nuevo para continuar con su apartado."
        confirmLabel="Renovar enlace"
        busyLabel="Generando enlace…"
        busy={issuingFor !== null}
        error={recoveryLinkError}
        onCancel={() => { setSaleForNewLink(null); setRecoveryLinkError(""); }}
        onConfirm={issueRecoveryLink}
      >
        {saleForNewLink && <>
          <p><strong>Boleta:</strong> {saleForNewLink.public_code}</p>
          <p><strong>Persona:</strong> {saleForNewLink.buyer_name}</p>
          <p><strong>Números:</strong> {saleForNewLink.items.map((item) => item.number).join(" · ")}</p>
          <p>El enlace anterior dejará de funcionar en cuanto se genere el nuevo.</p>
        </>}
      </AdminConfirmDialog>
    </section>
  );
}

function recordStatus(status: AdminOrder["status"], paymentMethod: AdminOrder["payment_method"]): string {
  if (status === "RESERVATION") return "Apartado · pago pendiente · no participa aún";
  if (status === "APPROVED") return paymentMethod === "CASH" ? "Venta confirmada · efectivo" : "Venta confirmada";
  if (status === "PENDING_REVIEW") return "Comprobante en revisión";
  if (status === "PENDING_PAYMENT") return "Pago pendiente";
  if (status === "REJECTED") return "Pago rechazado · números liberados";
  if (status === "EXPIRED") return "Vencida · números liberados";
  return "Cancelada · números liberados";
}
