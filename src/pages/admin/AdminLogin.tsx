import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api, getApiErrorMessage } from "../../api";
import type { AdminUser } from "../../types/purchase";
import styles from "./Admin.module.css";

export default function AdminLogin() {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const handleLogin = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const formData = new URLSearchParams({ username: email.trim(), password });
      await api.post<AdminUser>("/admin/auth/login", formData, {
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
      });
      navigate("/admin", { replace: true });
    } catch (loginError: unknown) {
      setError(getApiErrorMessage(loginError, "No fue posible iniciar sesión. Revisa tus datos e inténtalo de nuevo."));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className={styles.loginPage}>
      <section className={styles.loginCard} aria-labelledby="admin-login-title">
        <h1 id="admin-login-title" className={styles.loginTitle}>Acceso de administración</h1>
        {error && <p className={styles.error} role="alert">{error}</p>}
        <form onSubmit={handleLogin} className={styles.loginForm}>
          <label htmlFor="admin-email">
            Correo electrónico
            <input id="admin-email" name="email" type="email" autoComplete="username" required value={email} onChange={(event) => setEmail(event.target.value)} />
          </label>
          <label htmlFor="admin-password">
            Contraseña
            <input id="admin-password" name="password" type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} />
          </label>
          <button type="submit" disabled={submitting}>{submitting ? "Ingresando…" : "Ingresar"}</button>
        </form>
      </section>
    </main>
  );
}
