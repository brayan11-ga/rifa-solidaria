import {
  ClipboardList,
  History,
  LayoutDashboard,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  ShoppingBag,
  UsersRound,
  X,
} from "lucide-react";
import { NavLink } from "react-router-dom";
import type { AdminUser } from "../../types/purchase";
import styles from "./AdminSidebar.module.css";

interface Props {
  user: AdminUser;
  collapsed: boolean;
  mobileOpen: boolean;
  onToggleCollapsed: () => void;
  onCloseMobile: () => void;
  onLogout: () => void;
}

const navigation = [
  { to: "/admin", label: "Resumen", icon: LayoutDashboard, end: true },
  { to: "/admin/orders", label: "Órdenes", icon: ClipboardList },
  { to: "/admin/sales", label: "Ventas y apartados", icon: ShoppingBag },
] as const;

export function AdminSidebar({ user, collapsed, mobileOpen, onToggleCollapsed, onCloseMobile, onLogout }: Props) {
  const links = user.role === "SUPER_ADMIN"
    ? [...navigation, { to: "/admin/admins", label: "Administradores", icon: UsersRound }, { to: "/admin/audit", label: "Auditoría", icon: History }]
    : navigation;

  return (
    <>
      <button
        type="button"
        className={`${styles.backdrop} ${mobileOpen ? styles.backdropOpen : ""}`}
        aria-label="Cerrar menú"
        tabIndex={mobileOpen ? 0 : -1}
        onClick={onCloseMobile}
      />
      <aside id="admin-navigation" aria-label="Navegación administrativa" className={`${styles.sidebar} ${collapsed ? styles.collapsed : ""} ${mobileOpen ? styles.mobileOpen : ""}`}>
        <div className={styles.brandRow}>
          <span className={styles.brandMark} aria-hidden="true">RS</span>
          <span className={styles.brandName}>Rifa Solidaria<span>Administración</span></span>
          <button
            type="button"
            className={styles.collapseButton}
            onClick={onToggleCollapsed}
            aria-expanded={!collapsed}
            aria-controls="admin-navigation"
            aria-label={collapsed ? "Expandir menú" : "Contraer menú"}
            title={collapsed ? "Expandir menú" : "Contraer menú"}
          >
            {collapsed ? <PanelLeftOpen size={19} /> : <PanelLeftClose size={19} />}
          </button>
          <button type="button" className={styles.mobileClose} onClick={onCloseMobile} aria-label="Cerrar menú"><X size={20} /></button>
        </div>
        <p className={styles.groupLabel}>Gestión</p>
        <nav className={styles.navigation} aria-label="Menú de administración">
          {links.map(({ to, label, icon: Icon, ...routeProps }) => (
            <NavLink
              key={to}
              to={to}
              end={"end" in routeProps ? routeProps.end : false}
              className={({ isActive }) => `${styles.navLink} ${isActive ? styles.active : ""}`}
              aria-label={label}
              title={collapsed ? label : undefined}
              onClick={onCloseMobile}
            >
              <Icon size={20} aria-hidden="true" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>
        <div className={styles.account}>
          <div className={styles.accountText}>
            <strong>{user.display_name}</strong>
            <span>{user.role === "SUPER_ADMIN" ? "Superadministrador" : "Administrador"}</span>
          </div>
          <button type="button" className={styles.logoutButton} onClick={onLogout} aria-label="Cerrar sesión" title="Cerrar sesión">
            <LogOut size={18} aria-hidden="true" />
            <span>Cerrar sesión</span>
          </button>
        </div>
      </aside>
    </>
  );
}
