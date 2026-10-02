import { Link } from "react-router-dom";
import { useState } from "react";
import { raffleSite, whatsappLink } from "../../config/site";
import styles from "./Footer.module.css";

function Footer() {
  const [currentYear] = useState(() => new Date().getFullYear());
  const contactUrl = whatsappLink("Hola, tengo una consulta sobre la Rifa Solidaria.");
  return (
    <footer className={styles.footer}>
      <div className="container">
        <div className={styles.main}>
          <div className={styles.brand}>
            <Link to="/" className={styles.logo}>Rifa Solidaria</Link>
            <p>Una ayuda puede cambiar una historia.</p>
          </div>
          <nav className={styles.navigation} aria-label="Navegación del pie de página">
            <div className={styles.linkGroup}>
              <h2>Rifa</h2>
              <Link to="/comprar">Comprar números</Link>
              <Link to="/#participar">Cómo participar</Link>
              <Link to="/#preguntas">Preguntas frecuentes</Link>
            </div>
            <div className={styles.linkGroup}>
              <h2>Información</h2>
              <Link to="/reglas">Reglas de participación</Link>
              <Link to="/privacidad">Privacidad</Link>
            </div>
            <div className={styles.linkGroup}>
              <h2>Contacto</h2>
              <a href={contactUrl} target="_blank" rel="noopener noreferrer">WhatsApp</a>
            </div>
          </nav>
        </div>
        <div className={styles.bottom}>
          <p>© {currentYear} Rifa Solidaria. Una iniciativa familiar.</p>
          <p>Sorteo: {raffleSite.drawDate} · {raffleSite.lottery}.</p>
          <a href="https://brayan11-ga.github.io/mi-portafolio/" target="_blank" rel="noopener noreferrer">Desarrollado por Brayan</a>
        </div>
      </div>
    </footer>
  );
}

export default Footer;
