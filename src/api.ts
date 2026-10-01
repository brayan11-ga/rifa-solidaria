import axios, { type AxiosError } from "axios";


const baseURL = import.meta.env.VITE_API_BASE_URL?.trim() || "/api";

export const api = axios.create({ baseURL, withCredentials: true });

api.interceptors.request.use((config) => {
  const isAdminRequest = config.url?.startsWith("/admin/") ?? false;
  const method = (config.method || "get").toUpperCase();
  if (isAdminRequest && !["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrfCookie = document.cookie.split(";").map((part) => part.trim()).find((part) => part.startsWith("rifa_admin_csrf="));
    if (csrfCookie) config.headers["X-CSRF-Token"] = decodeURIComponent(csrfCookie.slice("rifa_admin_csrf=".length));
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error: AxiosError<{ detail?: string }>) => {
    const isLoginRequest = error.config?.url?.startsWith("/admin/auth/login") ?? false;
    if (error.response?.status === 401 && !isLoginRequest) {
      window.dispatchEvent(new Event("admin:unauthorized"));
    }
    return Promise.reject(error);
  },
);

export function getApiErrorMessage(error: unknown, fallback: string): string {
  if (axios.isAxiosError<{ detail?: string }>(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === "string") return detail;
    if (!error.response) return "No fue posible conectar con el servidor. Inténtalo de nuevo.";
  }
  return fallback;
}
