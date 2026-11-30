import { AlertTriangle, Check, X } from "lucide-react";
import { PendingActionCard } from "../types";

interface Props {
  pending: PendingActionCard;
  disabled: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmationCard({ pending, disabled, onConfirm, onCancel }: Props) {
  return (
    <div className="mx-3 mb-2 rounded-2xl border-2 border-amber-400 bg-amber-50 p-3 shadow-sm">
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="text-[11px] font-bold uppercase tracking-wider text-amber-800">
            Confirm Before Saving
          </div>
          <div className="text-sm font-semibold text-slate-900 mt-0.5">{pending.summary_text}</div>
        </div>
        {pending.is_duplicate && (
          <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2 py-0.5 text-[11px] font-semibold text-rose-800">
            <AlertTriangle className="w-3 h-3" />
            Duplicate?
          </span>
        )}
      </div>

      <div className="grid grid-cols-2 gap-2 mt-2.5">
        <button
          type="button"
          disabled={disabled}
          onClick={onConfirm}
          className="flex items-center justify-center gap-1.5 rounded-xl bg-emerald-600 py-2.5 text-sm font-semibold text-white hover:bg-emerald-700 active:scale-[0.99] disabled:opacity-50"
        >
          <Check className="w-4 h-4" />
          Haan, Save Karo
        </button>
        <button
          type="button"
          disabled={disabled}
          onClick={onCancel}
          className="flex items-center justify-center gap-1.5 rounded-xl border border-slate-300 bg-white py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50 active:scale-[0.99] disabled:opacity-50"
        >
          <X className="w-4 h-4" />
          Cancel
        </button>
      </div>
    </div>
  );
}
