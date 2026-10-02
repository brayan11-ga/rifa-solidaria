import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import styles from "./Navbar.module.css";

const sections = [
  { id: "historia", label: "La causa" },
  { id: "premios", label: "Premios" },
  { id: "participar", label: "Cómo participar" },
];

function Navbar() {
  const location = useLocation();
  const [isScrolled, setIsScrolled] = useState(false);

  useEffect(() => {
    const handleScroll = () => setIsScrolled(window.scrollY > 20);
    window.addEventListener("scroll", handleScroll, { passive: true });
    handleScroll();
    return () => window.removeEventListener("scroll", handleScroll);
  }, []);

  const sectionLink = (id: string) => location.pathname === "/" ? `#${id}` : `/#${id}`;

  return (
    <header className={`${styles.navbar} ${isScrolled ? styles.scrolled : ""}`}>
      <nav className={`container ${styles.container}`} aria-label="Navegación principal">
        <Link to="/" className={styles.logo} aria-label="Rifa Solidaria — Inicio">Rifa Solidaria</Link>
        <div className={styles.links}>
          {sections.map((section) => (
            <Link key={section.id} to={sectionLink(section.id)} className={styles.link}>{section.label}</Link>
          ))}
          <Link to="/consultar-boleta" className={styles.link}>Consultar mi boleta</Link>
        </div>
        <Link to="/comprar" className={styles.cta}>Comprar número</Link>
      </nav>
    </header>
  );
}

export default Navbar;
