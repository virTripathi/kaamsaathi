import { CheckCircle2, RotateCcw, Trash2 } from "lucide-react";
import { DashboardSnapshot } from "../types";

interface Props {
  tab: "appointments" | "payments" | "customers";
  dashboard: DashboardSnapshot;
  onTabChange: (tab: "appointments" | "payments" | "customers") => void;
  onCompleteAppointment: (id: number) => void;
  onDeleteAppointment: (id: number) => void;
  onMarkPaid: (id: number) => void;
  onDeleteTransaction: (id: number) => void;
  onResetDemo: () => void;
}

const inr = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });

export function RecordsDrawer({
  tab,
  dashboard,
  onTabChange,
  onCompleteAppointment,
  onDeleteAppointment,
  onMarkPaid,
  onDeleteTransaction,
  onResetDemo,
}: Props) {
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <div className="inline-flex rounded-xl bg-slate-100 p-1 gap-1">
          {(
            [
              ["appointments", "Appointments"],
              ["payments", "Khata / Payments"],
              ["customers", "Customers"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => onTabChange(key)}
              className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
                tab === key ? "bg-white text-slate-900 shadow-sm" : "text-slate-600 hover:text-slate-900"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <button
          type="button"
          onClick={onResetDemo}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2 py-1 text-[11px] font-medium text-slate-600 hover:bg-slate-100"
          title="Demo data reset karein"
        >
          <RotateCcw className="w-3 h-3" />
          Reset
        </button>
      </div>

      {tab === "appointments" && (
        <div className="space-y-2">
          {dashboard.appointments.length === 0 && (
            <p className="text-xs text-slate-500 text-center py-4">Koi appointment nahi hai.</p>
          )}
          {dashboard.appointments.map((appt) => (
            <div
              key={appt.id}
              className="flex items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white p-2.5"
            >
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-sm font-semibold text-slate-900">{appt.customer_name}</span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                      appt.status === "completed"
                        ? "bg-emerald-100 text-emerald-800"
                        : "bg-indigo-100 text-indigo-800"
                    }`}
                  >
                    {appt.status}
                  </span>
                </div>
                <div className="text-xs text-slate-600 mt-0.5">
                  {appt.scheduled_date} · {appt.scheduled_time} — {appt.task_note}
                </div>
              </div>
              <div className="flex items-center gap-1">
                {appt.status === "scheduled" && (
                  <button
                    type="button"
                    onClick={() => onCompleteAppointment(appt.id)}
                    className="rounded-lg p-1.5 text-emerald-700 hover:bg-emerald-50"
                    title="Mark Completed"
                  >
                    <CheckCircle2 className="w-4 h-4" />
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => onDeleteAppointment(appt.id)}
                  className="rounded-lg p-1.5 text-rose-600 hover:bg-rose-50"
                  title="Delete"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {tab === "payments" && (
        <div className="space-y-2">
          {dashboard.transactions.length === 0 && (
            <p className="text-xs text-slate-500 text-center py-4">Koi payment entry nahi hai.</p>
          )}
          {dashboard.transactions.map((tx) => (
            <div
              key={tx.id}
              className="flex items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white p-2.5"
            >
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-sm font-semibold text-slate-900">{tx.customer_name}</span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                      tx.type === "pending"
                        ? "bg-amber-100 text-amber-900"
                        : "bg-emerald-100 text-emerald-800"
                    }`}
                  >
                    {tx.type === "pending" ? "Baaki" : "Kamai"}
                  </span>
                </div>
                <div className="text-xs text-slate-600 mt-0.5">
                  ₹{inr.format(tx.amount)} · {tx.note}
                </div>
              </div>
              <div className="flex items-center gap-1">
                {tx.type === "pending" && (
                  <button
                    type="button"
                    onClick={() => onMarkPaid(tx.id)}
                    className="rounded-lg bg-emerald-600 px-2 py-1 text-[11px] font-semibold text-white hover:bg-emerald-700"
                  >
                    Mark Paid
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => onDeleteTransaction(tx.id)}
                  className="rounded-lg p-1.5 text-rose-600 hover:bg-rose-50"
                  title="Delete"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {tab === "customers" && (
        <div className="space-y-2">
          {dashboard.customers.map((cust) => (
            <div
              key={cust.id}
              className="flex items-center justify-between rounded-xl border border-slate-200 bg-white p-2.5"
            >
              <div>
                <div className="text-sm font-semibold text-slate-900">{cust.name}</div>
                <div className="text-xs text-slate-500">{cust.area || "Local customer"}</div>
              </div>
              <div className="text-right">
                <div className="text-xs font-semibold text-emerald-700">
                  Kamai: ₹{inr.format(cust.total_earned)}
                </div>
                {cust.pending_amount > 0 && (
                  <div className="text-xs font-semibold text-amber-700">
                    Baaki: ₹{inr.format(cust.pending_amount)}
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
