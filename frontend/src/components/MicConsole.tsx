import { Keyboard, Loader2, Mic, Send, Square, Volume2 } from "lucide-react";
import { FormEvent, useState } from "react";
import { VoiceState } from "../types";

interface Props {
  voiceState: VoiceState;
  audioLevel: number;
  onMicToggle: () => void;
  onSendText: (text: string) => void;
  onStopSpeaking: () => void;
}

const SAMPLE_COMMANDS = [
  "Ramesh se kal subah 10 baje milna hai",
  "Haan, kar do",
  "Ramesh se 800 rupaye lene baaki hain",
  "Is mahine kitni kamai hui?",
  "Kal mujhe kya kya kaam karna hai?",
];

export function MicConsole({
  voiceState,
  audioLevel,
  onMicToggle,
  onSendText,
  onStopSpeaking,
}: Props) {
  const [showTextBar, setShowTextBar] = useState(false);
  const [draft, setDraft] = useState("");

  const isListening = voiceState === "listening";
  const isProcessing = voiceState === "processing";
  const isSpeaking = voiceState === "speaking";

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = draft.trim();
    if (!trimmed || isProcessing || isListening) return;
    onSendText(trimmed);
    setDraft("");
  };

  let statusText = "Bolne ke liye mic dabayein";
  if (isListening) statusText = "Sun raha hoon... Bolne ke baad dabayein";
  else if (isProcessing) statusText = "Samajh raha hoon...";
  else if (isSpeaking) statusText = "Bol raha hoon...";
  else if (voiceState === "awaiting_confirmation") statusText = '"Haan" bolein ya Confirm dabayein';
  else if (voiceState === "awaiting_slot") statusText = "Jawab bolne ke liye mic dabayein";

  const ringScale = 1 + Math.min(0.45, audioLevel * 0.45);

  return (
    <div className="border-t border-slate-200 bg-white px-3 pt-2.5 pb-3">
      {showTextBar && (
        <div className="mb-2.5 space-y-2 rounded-2xl border border-slate-200 bg-slate-50 p-2.5">
          <div className="flex flex-wrap gap-1.5">
            {SAMPLE_COMMANDS.map((cmd) => (
              <button
                key={cmd}
                type="button"
                disabled={isProcessing || isListening}
                onClick={() => onSendText(cmd)}
                className="rounded-full border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:border-indigo-300 hover:text-indigo-700 disabled:opacity-50"
              >
                {cmd}
              </button>
            ))}
          </div>
          <form onSubmit={handleSubmit} className="flex gap-1.5">
            <input
              type="text"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder="Hindi, Hinglish ya English mein likhein..."
              className="flex-1 rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={!draft.trim() || isProcessing || isListening}
              className="rounded-xl bg-slate-900 px-3.5 py-2 text-white hover:bg-slate-800 disabled:opacity-40"
              aria-label="Send text"
            >
              <Send className="w-4 h-4" />
            </button>
          </form>
        </div>
      )}

      <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => setShowTextBar((prev) => !prev)}
          className={`flex flex-col items-center justify-center rounded-xl px-2.5 py-2 text-[11px] font-medium transition ${
            showTextBar ? "bg-indigo-100 text-indigo-800" : "text-slate-600 hover:bg-slate-100"
          }`}
        >
          <Keyboard className="w-4 h-4 mb-0.5" />
          Type
        </button>

        <div className="flex flex-col items-center">
          <div className="relative flex items-center justify-center">
            {isListening && (
              <span
                style={{ transform: `scale(${ringScale})` }}
                className="absolute w-20 h-20 rounded-full bg-rose-400/30 transition-transform duration-75 pointer-events-none"
              />
            )}
            <button
              type="button"
              disabled={isProcessing}
              onClick={onMicToggle}
              aria-label={isListening ? "Stop recording" : "Start speaking"}
              className={`relative z-10 flex h-16 w-16 items-center justify-center rounded-full shadow-lg transition active:scale-95 disabled:opacity-60 ${
                isListening
                  ? "bg-rose-600 text-white hover:bg-rose-700"
                  : isProcessing
                    ? "bg-indigo-500 text-white"
                    : "bg-indigo-600 text-white hover:bg-indigo-700"
              }`}
            >
              {isProcessing ? (
                <Loader2 className="w-7 h-7 animate-spin" />
              ) : isListening ? (
                <Square className="w-6 h-6 fill-current" />
              ) : (
                <Mic className="w-7 h-7" />
              )}
            </button>
          </div>
          <span className="mt-1.5 text-xs font-medium text-slate-700 text-center">{statusText}</span>
        </div>

        <button
          type="button"
          onClick={onStopSpeaking}
          disabled={!isSpeaking}
          className={`flex flex-col items-center justify-center rounded-xl px-2.5 py-2 text-[11px] font-medium transition ${
            isSpeaking
              ? "bg-amber-100 text-amber-900 hover:bg-amber-200"
              : "text-slate-400 cursor-default"
          }`}
        >
          <Volume2 className="w-4 h-4 mb-0.5" />
          Mute
        </button>
      </div>
    </div>
  );
}
