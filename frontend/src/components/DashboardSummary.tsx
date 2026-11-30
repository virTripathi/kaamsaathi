import { CalendarClock, IndianRupee, Wallet } from "lucide-react";
import { DashboardSnapshot } from "../types";

interface Props {
  dashboard: DashboardSnapshot;
  onCardClick: (tab: "appointments" | "payments") => void;
}

const inr = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });

export function DashboardSummary({ dashboard, onCardClick }: Props) {
  return (
    <div className="grid grid-cols-3 gap-2 px-3 pt-3">
      <button
        type="button"
        onClick={() => onCardClick("appointments")}
        className="text-left rounded-2xl border border-indigo-100 bg-indigo-50/70 p-2.5 hover:bg-indigo-100/70 transition"
      >
        <div className="flex items-center justify-between text-indigo-700 mb-1">
          <span className="text-[11px] font-semibold uppercase tracking-wide">Aaj Kaam</span>
          <CalendarClock className="w-3.5 h-3.5" />
        </div>
        <div className="text-xl font-bold text-slate-900 leading-none">
          {dashboard.today_appointments_count}
        </div>
        <div className="text-[11px] text-indigo-700 mt-1">
          Kal: {dashboard.tomorrow_appointments_count} jobs
        </div>
      </button>

      <button
        type="button"
        onClick={() => onCardClick("payments")}
        className="text-left rounded-2xl border border-amber-200 bg-amber-50 p-2.5 hover:bg-amber-100/80 transition"
      >
        <div className="flex items-center justify-between text-amber-800 mb-1">
          <span className="text-[11px] font-semibold uppercase tracking-wide">Baaki</span>
          <Wallet className="w-3.5 h-3.5" />
        </div>
        <div className="text-lg font-bold text-amber-950 leading-none">
          ₹{inr.format(dashboard.pending_total)}
        </div>
        <div className="text-[11px] text-amber-800 mt-1">Lene baaki hain</div>
      </button>

      <button
        type="button"
        onClick={() => onCardClick("payments")}
        className="text-left rounded-2xl border border-emerald-200 bg-emerald-50 p-2.5 hover:bg-emerald-100/80 transition"
      >
        <div className="flex items-center justify-between text-emerald-800 mb-1">
          <span className="text-[11px] font-semibold uppercase tracking-wide">Kamai</span>
          <IndianRupee className="w-3.5 h-3.5" />
        </div>
        <div className="text-lg font-bold text-emerald-950 leading-none">
          ₹{inr.format(dashboard.monthly_earnings)}
        </div>
        <div className="text-[11px] text-emerald-800 mt-1">
          Aaj: ₹{inr.format(dashboard.today_earnings)}
        </div>
      </button>
    </div>
  );
}
