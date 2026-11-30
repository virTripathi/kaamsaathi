export type LanguageHint = "auto" | "hinglish" | "hi" | "en";
export type LanguageUsed = "hinglish" | "hi" | "en";

export type VoiceState =
  | "idle"
  | "listening"
  | "processing"
  | "speaking"
  | "awaiting_confirmation"
  | "awaiting_slot"
  | "saved"
  | "answered"
  | "clarify"
  | "error";

export interface AppointmentItem {
  id: number;
  customer_id: number | null;
  customer_name: string;
  scheduled_date: string;
  scheduled_time: string;
  task_note: string;
  status: "scheduled" | "completed" | "cancelled";
  created_at: string;
}

export interface TransactionItem {
  id: number;
  customer_id: number | null;
  customer_name: string;
  amount: number;
  type: "earned" | "pending";
  note: string;
  settled_at: string | null;
  created_at: string;
}

export interface CustomerSummaryItem {
  id: number;
  name: string;
  area: string;
  pending_amount: number;
  total_earned: number;
}

export interface DashboardSnapshot {
  monthly_earnings: number;
  today_earnings: number;
  pending_total: number;
  today_appointments_count: number;
  tomorrow_appointments_count: number;
  appointments: AppointmentItem[];
  transactions: TransactionItem[];
  customers: CustomerSummaryItem[];
}

export interface PendingActionCard {
  action_type:
    | "CREATE_APPOINTMENT"
    | "RECORD_PENDING_PAYMENT"
    | "RECORD_PAYMENT_RECEIVED"
    | "DELETE_LAST";
  summary_text: string;
  customer_name?: string | null;
  amount?: number | null;
  date_iso?: string | null;
  time_24h?: string | null;
  note?: string | null;
  is_duplicate: boolean;
}

export interface VoiceTurnResponse {
  trace_id?: string;
  session_id: string;
  transcript: string;
  reply_text: string;
  language_used: LanguageUsed;
  intent: string;
  state: "idle" | "awaiting_confirmation" | "awaiting_slot" | "saved" | "answered" | "clarify" | "error";
  pending_action: PendingActionCard | null;
  confidence: number;
  provider: string;
  dashboard: DashboardSnapshot;
}

export interface HealthResponse {
  status: string;
  active_provider: string;
  whisper_model_size: string;
  gemini_configured: boolean;
  db_ready: boolean;
}

export interface ChatTurn {
  id: string;
  userText: string;
  assistantText: string;
  languageUsed: LanguageUsed;
  stateLabel: string;
  provider?: string;
  traceId?: string;
  timestamp: string;
}
