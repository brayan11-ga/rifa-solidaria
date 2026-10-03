export type NumberStatus = "AVAILABLE" | "RESERVED" | "SOLD";

export type OrderStatus =
  | "PENDING_PAYMENT"
  | "RESERVATION"
  | "PENDING_REVIEW"
  | "APPROVED"
  | "REJECTED"
  | "EXPIRED"
  | "CANCELLED";

export type PurchaseMode = "PAY_NOW" | "RESERVE";

export interface RaffleNumber {
  id: number;
  number: string;
  status: NumberStatus;
}

export interface OrderItem {
  number: string;
  unit_price: number;
}

export interface PaymentReceipt {
  id: number;
  filename: string;
  url: string;
  mime_type?: string | null;
}

export interface Order {
  id: number;
  public_code: string;
  status: OrderStatus;
  buyer_name?: string | null;
  buyer_phone?: string | null;
  buyer_email?: string | null;
  total_amount: number;
  created_at: string;
  expires_at: string | null;
  payment_review_expires_at: string | null;
  server_time: string;
  items: OrderItem[];
  receipt: PaymentReceipt | null;
}

export interface PublicTicketSnapshot {
  code: string;
  status: OrderStatus;
  total_amount: number;
  created_at: string;
  expires_at: string | null;
  items: OrderItem[];
}

export interface AdminOrder {
  id: number;
  public_code: string;
  server_time: string;
  buyer_name: string;
  buyer_phone: string;
  buyer_email: string | null;
  status: OrderStatus;
  total_amount: number;
  created_at: string;
  expires_at: string | null;
  payment_review_expires_at: string | null;
  sale_type: "PUBLIC" | "MANUAL";
  payment_method: "DAVIPLATA" | "CASH";
  created_by_admin_id: number | null;
  items: OrderItem[];
  receipt: PaymentReceipt | null;
}

export interface AdminReservationCreated {
  order: AdminOrder;
  recovery_token: string;
}

export interface AdminReservationRecoveryLink {
  public_code: string;
  recovery_token: string;
  expires_at: string;
}

export interface AdminOrderSummary {
  id: number;
  public_code: string;
  buyer_name: string;
  status: OrderStatus;
  total_amount: number;
  created_at: string;
  expires_at: string | null;
  payment_review_expires_at: string | null;
  sale_type: "PUBLIC" | "MANUAL";
  payment_method: "DAVIPLATA" | "CASH";
  created_by_admin_id: number | null;
  numbers: string[];
}

export interface AdminDashboardStats {
  total_numbers: number;
  available_numbers: number;
  pending_numbers: number;
  sold_numbers: number;
  active_reservations: number;
  pending_orders: number;
  total_revenue: number;
  approved_sales: number;
  recent_activity: AdminActivity[];
}

export interface AdminUser {
  id: number;
  email: string;
  display_name: string;
  role: "SUPER_ADMIN" | "ADMIN";
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface AdminActivity {
  id: number;
  action: string;
  entity_type: string | null;
  entity_id: number | null;
  admin_name: string | null;
  created_at: string;
  metadata_json?: Record<string, unknown> | null;
}

export interface ManualSaleValues {
  buyer_name: string;
  buyer_phone: string;
  buyer_email?: string;
  numbers: string[];
  payment_method: "CASH" | "DAVIPLATA";
}

export interface Raffle {
  id: number;
  name: string;
  description: string | null;
  price_per_number: number;
}
