import { Volume2 } from "lucide-react";
import { ChatTurn, LanguageUsed } from "../types";

interface Props {
  turns: ChatTurn[];
  onReplay: (text: string, lang: LanguageUsed) => void;
}

export function TranscriptFeed({ turns, onReplay }: Props) {
  if (turns.length === 0) {
    return (
      <div className="rounded-2xl border border-dashed border-slate-200 bg-slate-50 p-4 text-center">
        <p className="text-sm font-semibold text-slate-800">
          Namaste! Mic dabayein aur apna kaam bolein.
        </p>
        <p className="text-xs text-slate-500 mt-1">
          Try: &ldquo;Kal subah 10 baje [naam] se milna hai&rdquo; ya &ldquo;Is mahine kitni kamai hui?&rdquo;
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {turns.map((turn) => (
        <div key={turn.id} className="space-y-1.5">
          {turn.userText && (
            <div className="flex justify-end">
              <div className="max-w-[85%] rounded-2xl rounded-br-sm bg-slate-900 px-3.5 py-2 text-sm text-white shadow-sm">
                <div className="text-[10px] uppercase tracking-wider text-slate-400 mb-0.5">
                  Aapne kaha ({turn.timestamp})
                </div>
                {turn.userText}
              </div>
            </div>
          )}

          <div className="flex justify-start">
            <div className="max-w-[90%] rounded-2xl rounded-bl-sm border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-sm">
              <div className="flex items-center justify-between gap-2 mb-1">
                <span className="text-[10px] font-semibold uppercase tracking-wider text-indigo-700">
                  KaamSaathi · {turn.stateLabel}
                </span>
                <button
                  type="button"
                  onClick={() => onReplay(turn.assistantText, turn.languageUsed)}
                  className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-medium text-indigo-700 hover:bg-indigo-50"
                  title="Sunne ke liye click karein"
                >
                  <Volume2 className="w-3.5 h-3.5" />
                  Suno
                </button>
              </div>
              <p className="leading-relaxed">{turn.assistantText}</p>
              {(turn.provider || turn.traceId) && (
                <div className="mt-1.5 pt-1 border-t border-slate-100 flex items-center justify-between gap-2 text-[10px] font-mono text-slate-400">
                  <span>{turn.provider || ""}</span>
                  {turn.traceId && (
                    <span title={`Trace ID: ${turn.traceId}`}>trace:{turn.traceId.slice(0, 8)}</span>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}
