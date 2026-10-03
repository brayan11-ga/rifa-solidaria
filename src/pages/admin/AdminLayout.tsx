import { useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { api } from "../../api";
import type { AdminUser } from "../../types/purchase";
import styles from "./Admin.module.css";

export default function AdminLayout() {
  const navigate = useNavigate();
  const [user, setUser] = useState<AdminUser | null>(null);
  const [loading, setLoading] = useState(true);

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
    try {
      await api.post("/admin/auth/logout");
      navigate("/admin/login", { replace: true });
    } catch {
      // Keep the active page visible if the server could not revoke the session.
    }
  };

  if (loading || !user) return <main className={styles.main} role="status">Verificando sesión…</main>;

  return (
    <div className={styles.shell}>
      <header className={styles.header}>
        <span className={styles.brand}>Rifa Solidaria · Administración</span>
        <nav className={styles.navigation} aria-label="Administración">
          <NavLink to="/admin" end className={({ isActive }) => `${styles.navLink} ${isActive ? styles.activeNavLink : ""}`}>Resumen</NavLink>
          <NavLink to="/admin/sales/manual" className={({ isActive }) => `${styles.navLink} ${styles.saleNavLink} ${isActive ? styles.activeNavLink : ""}`}>Vender números</NavLink>
          <NavLink to="/admin/reservations/new" className={({ isActive }) => `${styles.navLink} ${isActive ? styles.activeNavLink : ""}`}>Crear apartado</NavLink>
          <NavLink to="/admin/sales" className={({ isActive }) => `${styles.navLink} ${isActive ? styles.activeNavLink : ""}`}>Mis ventas</NavLink>
          {user.role === "SUPER_ADMIN" && <NavLink to="/admin/orders" className={({ isActive }) => `${styles.navLink} ${isActive ? styles.activeNavLink : ""}`}>Órdenes</NavLink>}
          {user.role === "SUPER_ADMIN" && <NavLink to="/admin/admins" className={({ isActive }) => `${styles.navLink} ${isActive ? styles.activeNavLink : ""}`}>Administradores</NavLink>}
          {user.role === "SUPER_ADMIN" && <NavLink to="/admin/audit" className={({ isActive }) => `${styles.navLink} ${isActive ? styles.activeNavLink : ""}`}>Actividad</NavLink>}
          <button type="button" className={styles.logoutButton} onClick={() => void logout()}>Cerrar sesión</button>
        </nav>
      </header>
      <main className={styles.main}><Outlet context={user} /></main>
    </div>
  );
}
