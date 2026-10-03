import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api, getApiErrorMessage } from "../../api";
import { AdminConfirmDialog } from "../../components/admin/AdminConfirmDialog";
import { AdminDialog } from "../../components/admin/AdminDialog";
import type { AdminUser } from "../../types/purchase";
import { AdminRecordListSkeleton } from "../../components/skeletons/LoadingSkeletons";
import styles from "./Admin.module.css";

interface NewAdminValues { display_name: string; email: string; password: string; }
const blankAdmin: NewAdminValues = { display_name: "", email: "", password: "" };

export default function AdminAdmins() {
  const [admins, setAdmins] = useState<AdminUser[]>([]);
  const [values, setValues] = useState(blankAdmin);
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [adminToChange, setAdminToChange] = useState<AdminUser | null>(null);
  const [statusWorking, setStatusWorking] = useState(false);
  const [statusError, setStatusError] = useState("");

  const loadAdmins = useCallback(async () => {
    try {
      const response = await api.get<AdminUser[]>("/admin/admins");
      setAdmins(response.data);
      setError("");
    } catch (requestError: unknown) {
      setError(getApiErrorMessage(requestError, "No fue posible cargar los administradores."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect -- loadAdmins syncs this page with the administrators API.
    void loadAdmins();
  }, [loadAdmins]);

  const createAdmin = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError("");
    setNotice("");
    setWorking(true);
    try {
      await api.post<AdminUser>("/admin/admins", { ...values, email: values.email.trim().toLowerCase() });
      setValues(blankAdmin);
      setNotice("El administrador quedó creado. Entrégale la contraseña inicial de forma privada.");
      setCreateOpen(false);
      await loadAdmins();
    } catch (requestError: unknown) {
      setError(getApiErrorMessage(requestError, "No fue posible crear el administrador."));
    } finally {
      setWorking(false);
    }
  };

  const changeStatus = async () => {
    if (!adminToChange) return;
    const admin = adminToChange;
    setError("");
    setStatusError("");
    setNotice("");
    setStatusWorking(true);
    try {
      await api.patch(`/admin/admins/${admin.id}/status`, { is_active: !admin.is_active });
      setNotice(admin.is_active ? "Acceso desactivado." : "Acceso activado.");
      setAdminToChange(null);
      await loadAdmins();
    } catch (requestError: unknown) {
      setStatusError(getApiErrorMessage(requestError, "No fue posible actualizar el acceso."));
    } finally {
      setStatusWorking(false);
    }
  };

  return (
    <section aria-labelledby="admin-admins-title">
      <h1 id="admin-admins-title" className={styles.pageTitle}>Administradores</h1>
      {error && !createOpen && <p className={styles.error} role="alert">{error}</p>}
      {notice && <p className={styles.notice} role="status">{notice}</p>}
      <button type="button" className={styles.primaryButton} onClick={() => { setError(""); setCreateOpen(true); }}>Agregar administrador</button>
      <AdminDialog open={createOpen} title="Agregar administrador" closeDisabled={working} onClose={() => setCreateOpen(false)}>
        <form className={styles.adminCreateForm} onSubmit={(event) => void createAdmin(event)}>
          <h2>Agregar administrador</h2>
          {error && <p className={styles.error} role="alert">{error}</p>}
          <label>Nombre<input required minLength={2} maxLength={120} autoComplete="name" value={values.display_name} onChange={(event) => setValues((current) => ({ ...current, display_name: event.target.value }))} /></label>
          <label>Correo electrónico<input required type="email" maxLength={254} autoComplete="email" value={values.email} onChange={(event) => setValues((current) => ({ ...current, email: event.target.value }))} /></label>
          <label>Contraseña inicial<input required type="password" minLength={12} maxLength={72} autoComplete="new-password" value={values.password} onChange={(event) => setValues((current) => ({ ...current, password: event.target.value }))} /><small>Debe tener al menos 12 caracteres. Entrégala en privado.</small></label>
          <div className={styles.manualActions}>
            <button className={styles.secondaryButton} type="button" onClick={() => setCreateOpen(false)} disabled={working}>Cancelar</button>
            <button className={styles.approveButton} type="submit" disabled={working}>{working ? "Creando…" : "Crear administrador"}</button>
          </div>
        </form>
      </AdminDialog>
      <h2 className={styles.subheading}>Accesos existentes</h2>
      {loading ? <AdminRecordListSkeleton label="Cargando administradores" count={3} /> : (
        <ul className={styles.recordList}>
          {admins.map((admin) => (
            <li className={styles.recordCard} key={admin.id}>
              <div className={styles.recordHeader}><strong>{admin.display_name}</strong><span className={`${styles.status} ${admin.is_active ? styles.approvedStatus : styles.rejectedStatus}`}>{admin.is_active ? "Activo" : "Inactivo"}</span></div>
              <p className={styles.recordMuted}>{admin.email}</p>
              <p className={styles.recordMuted}>{admin.role === "SUPER_ADMIN" ? "Super Admin" : "Administrador"} · creado {new Date(admin.created_at).toLocaleDateString("es-CO")}</p>
              {admin.role === "ADMIN" && <button type="button" className={admin.is_active ? styles.secondaryButton : styles.primaryButton} onClick={() => { setStatusError(""); setAdminToChange(admin); }} disabled={statusWorking}>{admin.is_active ? "Desactivar acceso" : "Activar acceso"}</button>}
            </li>
          ))}
        </ul>
      )}
      <AdminConfirmDialog
        open={adminToChange !== null}
        title={adminToChange?.is_active ? "¿Desactivar este acceso?" : "¿Activar este acceso?"}
        description={adminToChange?.is_active
          ? "Esta cuenta dejará de poder ingresar al panel de administración."
          : "Esta cuenta podrá volver a ingresar al panel de administración."}
        confirmLabel={adminToChange?.is_active ? "Desactivar acceso" : "Activar acceso"}
        busyLabel={adminToChange?.is_active ? "Desactivando…" : "Activando…"}
        busy={statusWorking}
        tone={adminToChange?.is_active ? "danger" : "positive"}
        error={statusError}
        onCancel={() => { setAdminToChange(null); setStatusError(""); }}
        onConfirm={changeStatus}
      >
        {adminToChange && <>
          <p><strong>Administrador:</strong> {adminToChange.display_name}</p>
          <p><strong>Correo:</strong> {adminToChange.email}</p>
        </>}
      </AdminConfirmDialog>
    </section>
  );
}
