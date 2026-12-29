import { Navigate, Route, Routes } from "react-router-dom";

import App from "../App";
import { CustomerShell } from "./CustomerShell";
import { NotificationsPage } from "./NotificationsPage";
import { OrderDetailPage } from "./OrderDetailPage";
import { OrdersPage } from "./OrdersPage";
import { ReturnDetailPage } from "./ReturnDetailPage";
import { ReturnFormPage } from "./ReturnFormPage";
import { ReturnsPage } from "./ReturnsPage";

export function CustomerRoutes() {
  return (
    <Routes>
      <Route path="/assistant" element={<App />} />
      <Route element={<CustomerShell />}>
        <Route path="/" element={<Navigate replace to="/orders" />} />
        <Route path="/orders" element={<OrdersPage />} />
        <Route path="/orders/:orderId" element={<OrderDetailPage />} />
        <Route
          path="/orders/:orderId/return"
          element={<ReturnFormPage />}
        />
        <Route path="/returns" element={<ReturnsPage />} />
        <Route path="/returns/:ticketNo" element={<ReturnDetailPage />} />
        <Route path="/notifications" element={<NotificationsPage />} />
        <Route path="*" element={<Navigate replace to="/orders" />} />
      </Route>
    </Routes>
  );
}
