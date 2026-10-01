import type { ReactNode } from "react";
import { Navigate, useOutletContext } from "react-router-dom";
import type { AdminUser } from "../types/purchase";

export function SuperAdminOnly({ children }: { children: ReactNode }) {
  const user = useOutletContext<AdminUser>();
  return user.role === "SUPER_ADMIN" ? children : <Navigate to="/admin" replace />;
}
