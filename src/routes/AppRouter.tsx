import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { SuperAdminOnly } from "./SuperAdminOnly";

const PublicLayout = lazy(() => import("../components/layout/PublicLayout"));
const HomePage = lazy(() => import("../pages/public/HomePage"));
const BuyPage = lazy(() => import("../pages/public/BuyPage"));
const NumberAvailabilityPage = lazy(() => import("../pages/public/NumberAvailabilityPage"));
const ContinueReservation = lazy(() => import("../pages/public/ContinueReservation"));
const PrivacyPage = lazy(() => import("../pages/public/PrivacyPage"));
const TermsPage = lazy(() => import("../pages/public/TermsPage"));
const TicketLookupPage = lazy(() => import("../pages/public/TicketLookupPage"));
const AdminLayout = lazy(() => import("../pages/admin/AdminLayout"));
const AdminLogin = lazy(() => import("../pages/admin/AdminLogin"));
const AdminDashboard = lazy(() => import("../pages/admin/AdminDashboard"));
const AdminOrderDetail = lazy(() => import("../pages/admin/AdminOrderDetail"));
const AdminOrders = lazy(() => import("../pages/admin/AdminOrders"));
const ManualSale = lazy(() => import("../pages/admin/ManualSale"));
const AdminReservation = lazy(() => import("../pages/admin/AdminReservation"));
const AdminSales = lazy(() => import("../pages/admin/AdminSales"));
const AdminAdmins = lazy(() => import("../pages/admin/AdminAdmins"));
const AdminAudit = lazy(() => import("../pages/admin/AdminAudit"));

function AppRouter() {
  return (
    <BrowserRouter>
      <Suspense fallback={<main className="container" role="status" style={{ paddingBlock: "4rem" }}>Cargando…</main>}>
      <Routes>
        <Route element={<PublicLayout />}>
          <Route path="/" element={<HomePage />} />
          <Route path="/comprar" element={<BuyPage />} />
          <Route path="/numeros-disponibles" element={<NumberAvailabilityPage />} />
          <Route path="/privacidad" element={<PrivacyPage />} />
          <Route path="/reglas" element={<TermsPage />} />
          <Route path="/consultar-boleta" element={<TicketLookupPage />} />
          <Route path="/continuar-reserva" element={<ContinueReservation />} />
        </Route>

        <Route path="/admin/login" element={<AdminLogin />} />
        <Route path="/admin" element={<AdminLayout />}>
          <Route index element={<AdminDashboard />} />
          <Route path="sales" element={<AdminSales />}>
            <Route path="manual" element={<ManualSale />} />
            <Route path="reservations/new" element={<AdminReservation />} />
          </Route>
          <Route path="reservations/new" element={<Navigate to="/admin/sales/reservations/new" replace />} />
          <Route path="orders" element={<AdminOrders />} />
          <Route path="orders/:id" element={<AdminOrderDetail />} />
          <Route path="admins" element={<SuperAdminOnly><AdminAdmins /></SuperAdminOnly>} />
          <Route path="audit" element={<SuperAdminOnly><AdminAudit /></SuperAdminOnly>} />
        </Route>

        <Route path="*" element={<main className="container" style={{ paddingBlock: "4rem" }}><h1>No encontramos esa página</h1></main>} />
      </Routes>
      </Suspense>
    </BrowserRouter>
  );
}

export default AppRouter;
