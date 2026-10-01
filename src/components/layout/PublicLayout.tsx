import { useEffect } from "react";
import { Outlet, useLocation } from "react-router-dom";
import Footer from "./Footer";
import MobileNavigation from "./MobileNavigation";
import Navbar from "./Navbar";
import ScrollToTop from "./ScrollToTop";
import styles from "./PublicLayout.module.css";

export default function PublicLayout() {
  const location = useLocation();

  useEffect(() => {
    if (location.hash) {
      const timer = window.setTimeout(() => {
        document.getElementById(decodeURIComponent(location.hash.slice(1)))?.scrollIntoView({ behavior: "smooth" });
      }, 0);
      return () => window.clearTimeout(timer);
    }
    window.scrollTo({ top: 0, behavior: "auto" });
  }, [location.pathname, location.hash]);

  return (
    <div className={styles.layout}>
      <Navbar />
      <Outlet />
      <Footer />
      {location.pathname !== "/comprar" && <MobileNavigation />}
      <ScrollToTop />
    </div>
  );
}
