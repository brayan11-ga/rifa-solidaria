import { useEffect, useState } from "react";
import { Menu } from "lucide-react";
import { Outlet, useNavigate } from "react-router-dom";
import { api } from "../../api";
import { AdminConfirmDialog } from "../../components/admin/AdminConfirmDialog";
import type { AdminUser } from "../../types/purchase";
import { AdminSidebar } from "../../components/admin/AdminSidebar";
import styles from "./AdminShell.module.css";

export default function AdminLayout() {
  const navigate = useNavigate();
  const [user, setUser] = useState<AdminUser | null>(null);
  const [loading, setLoading] = useState(true);
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [logoutOpen, setLogoutOpen] = useState(false);
  const [logoutWorking, setLogoutWorking] = useState(false);
  const [logoutError, setLogoutError] = useState("");

  useEffect(() => {
    let active = true;
    const redirectToLogin = () => {
      setUser(null);
      navigate("/admin/login", { replace: true });
    };
    window.addEventListener("admin:unauthorized", redirectToLogin);
    api.get<AdminUser>("/admin/auth/me")
      .then((response) => { if (active) setUser(response.data); })
      .catch(() => {
        if (active) redirectToLogin();
      })
      .finally(() => { if (active) setLoading(false); });

    return () => {
      active = false;
      window.removeEventListener("admin:unauthorized", redirectToLogin);
    };
  }, [navigate]);

  const logout = async () => {
    setLogoutWorking(true);
    setLogoutError("");
    try {
      await api.post("/admin/auth/logout");
      navigate("/admin/login", { replace: true });
    } catch {
      setLogoutError("No fue posible cerrar la sesión. Inténtalo de nuevo.");
    } finally {
      setLogoutWorking(false);
    }
  };

  if (loading || !user) return <main className={styles.loading} role="status">Verificando sesión…</main>;

  return (
    <div className={`${styles.shell} ${collapsed ? styles.collapsed : ""}`}>
      <header className={styles.mobileHeader}>
        <button type="button" className={styles.menuButton} aria-label="Abrir menú" aria-expanded={mobileOpen} aria-controls="admin-navigation" onClick={() => setMobileOpen(true)}>
          <Menu size={21} aria-hidden="true" />
        </button>
        <strong>Rifa Solidaria</strong>
        <span>Administración</span>
      </header>
      <AdminSidebar
        user={user}
        collapsed={collapsed}
        mobileOpen={mobileOpen}
        onToggleCollapsed={() => setCollapsed((value) => !value)}
        onCloseMobile={() => setMobileOpen(false)}
        onLogout={() => { setLogoutError(""); setLogoutOpen(true); }}
      />
      <main className={styles.main}><Outlet context={user} /></main>
      <AdminConfirmDialog
        open={logoutOpen}
        title="¿Cerrar sesión?"
        description="Se cerrará tu acceso al panel de administración en este dispositivo."
        confirmLabel="Cerrar sesión"
        busyLabel="Cerrando sesión…"
        busy={logoutWorking}
        error={logoutError}
        onCancel={() => { setLogoutOpen(false); setLogoutError(""); }}
        onConfirm={logout}
      >
        <p>Para volver a administrar la rifa, tendrás que iniciar sesión nuevamente.</p>
      </AdminConfirmDialog>
    </div>
  );
}
