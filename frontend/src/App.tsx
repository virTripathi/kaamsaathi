import { ListChecks, MessageSquareText, Sparkles } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { ConfirmationCard } from "./components/ConfirmationCard";
import { DashboardSummary } from "./components/DashboardSummary";
import { LanguageSelector } from "./components/LanguageSelector";
import { MicConsole } from "./components/MicConsole";
import { RecordsDrawer } from "./components/RecordsDrawer";
import { TranscriptFeed } from "./components/TranscriptFeed";
import {
  ChatTurn,
  DashboardSnapshot,
  HealthResponse,
  LanguageHint,
  LanguageUsed,
  PendingActionCard,
  VoiceState,
  VoiceTurnResponse,
} from "./types";
import { AudioRecorderController } from "./utils/audioCapture";
import { speakReply, stopSpeaking } from "./utils/speechOutput";

const EMPTY_DASHBOARD: DashboardSnapshot = {
  monthly_earnings: 0,
  today_earnings: 0,
  pending_total: 0,
  today_appointments_count: 0,
  tomorrow_appointments_count: 0,
  appointments: [],
  transactions: [],
  customers: [],
};

function getSessionId(): string {
  const key = "kaamsaathi_session_id";
  const existing = window.sessionStorage.getItem(key);
  if (existing) return existing;
  const created =
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID()
      : `sess-${Date.now()}`;
  window.sessionStorage.setItem(key, created);
  return created;
}

export function App() {
  const [sessionId] = useState<string>(() => getSessionId());
  const [language, setLanguage] = useState<LanguageHint>("auto");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [dashboard, setDashboard] = useState<DashboardSnapshot>(EMPTY_DASHBOARD);
  const [pendingAction, setPendingAction] = useState<PendingActionCard | null>(null);
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [audioLevel, setAudioLevel] = useState(0);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [viewMode, setViewMode] = useState<"chat" | "records">("chat");
  const [recordsTab, setRecordsTab] = useState<"appointments" | "payments" | "customers">("appointments");

  const recorderRef = useRef<AudioRecorderController | null>(null);

  const loadInitial = useCallback(async () => {
    try {
      const [hRes, dRes] = await Promise.all([fetch("/api/health"), fetch("/api/dashboard")]);
      if (hRes.ok) setHealth((await hRes.json()) as HealthResponse);
      if (dRes.ok) setDashboard((await dRes.json()) as DashboardSnapshot);
    } catch {
      setErrorBanner("Server se connect nahi ho paaya. Check karein backend chal raha hai.");
    }
  }, []);

  useEffect(() => {
    void loadInitial();
    return () => {
      recorderRef.current?.cleanup();
      stopSpeaking();
    };
  }, [loadInitial]);

  const handleTurnResult = useCallback((res: VoiceTurnResponse) => {
    setDashboard(res.dashboard);
    setPendingAction(res.pending_action);
    setErrorBanner(null);

    const timeLabel = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    setTurns((prev) => [
      ...prev.slice(-15),
      {
        id: `${Date.now()}-${Math.random()}`,
        userText: res.transcript,
        assistantText: res.reply_text,
        languageUsed: res.language_used,
        stateLabel: res.state.replace("_", " "),
        provider: res.provider,
        traceId: res.trace_id,
        timestamp: timeLabel,
      },
    ]);

    setViewMode("chat");
    void speakReply(
      res.reply_text,
      res.language_used,
      () => setVoiceState("speaking"),
      () => setVoiceState(res.state === "awaiting_confirmation" ? "awaiting_confirmation" : "idle")
    );
  }, []);

  const handleMicToggle = async () => {
    setErrorBanner(null);
    stopSpeaking();

    if (voiceState === "listening" && recorderRef.current) {
      setVoiceState("processing");
      setAudioLevel(0);
      const capture = await recorderRef.current.stop();
      if (!capture.ok || !capture.blob) {
        const msg =
          capture.reason === "too_short"
            ? "Aawaz bahut chhoti thi — bolte samay mic dabayein aur 1-2 second bolein."
            : "Mic se aawaz sunai nahi di — thoda paas bolkar dobara try karein.";
        setErrorBanner(msg);
        setVoiceState("idle");
        return;
      }

      const form = new FormData();
      form.append("audio", capture.blob, "utterance.webm");
      form.append("session_id", sessionId);
      form.append("language", language);

      try {
        const resp = await fetch("/api/voice/turn", { method: "POST", body: form });
        if (!resp.ok) {
          const errData = (await resp.json().catch(() => ({}))) as { detail?: string };
          throw new Error(errData.detail || `Server error (${resp.status})`);
        }
        handleTurnResult((await resp.json()) as VoiceTurnResponse);
      } catch (err) {
        setErrorBanner(err instanceof Error ? err.message : "Voice turn failed.");
        setVoiceState("error");
      }
      return;
    }

    const controller = new AudioRecorderController();
    recorderRef.current = controller;
    const started = await controller.start((lvl) => setAudioLevel(lvl));
    if (!started.ok) {
      const msg =
        started.reason === "permission_denied"
          ? "Mic permission denied hai. Browser lock icon se microphone allow karein ya Type fallback use karein."
          : "Is browser mein microphone support nahi mila. Type fallback use karein.";
      setErrorBanner(msg);
      setVoiceState("error");
      return;
    }
    setVoiceState("listening");
  };

  const handleSendText = async (text: string) => {
    setErrorBanner(null);
    stopSpeaking();
    setVoiceState("processing");
    try {
      const resp = await fetch("/api/voice/text", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId, text, language }),
      });
      if (!resp.ok) {
        const errData = (await resp.json().catch(() => ({}))) as { detail?: string };
        throw new Error(errData.detail || "Request failed");
      }
      handleTurnResult((await resp.json()) as VoiceTurnResponse);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Request failed");
      setVoiceState("error");
    }
  };

  const handleConfirmDecision = async (decision: "confirm" | "cancel") => {
    setErrorBanner(null);
    stopSpeaking();
    setVoiceState("processing");
    try {
      const resp = await fetch("/api/voice/confirm", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId, decision }),
      });
      if (!resp.ok) throw new Error("Confirm failed");
      handleTurnResult((await resp.json()) as VoiceTurnResponse);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Confirmation failed");
      setVoiceState("error");
    }
  };

  const handleCompleteAppointment = async (id: number) => {
    const resp = await fetch(`/api/appointments/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: "completed" }),
    });
    if (resp.ok) {
      const data = (await resp.json()) as { dashboard: DashboardSnapshot };
      setDashboard(data.dashboard);
    }
  };

  const handleDeleteAppointment = async (id: number) => {
    const resp = await fetch(`/api/appointments/${id}`, { method: "DELETE" });
    if (resp.ok) {
      const data = (await resp.json()) as { dashboard: DashboardSnapshot };
      setDashboard(data.dashboard);
    }
  };

  const handleMarkPaid = async (id: number) => {
    const resp = await fetch(`/api/transactions/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ type: "earned" }),
    });
    if (resp.ok) {
      const data = (await resp.json()) as { dashboard: DashboardSnapshot };
      setDashboard(data.dashboard);
    }
  };

  const handleDeleteTransaction = async (id: number) => {
    const resp = await fetch(`/api/transactions/${id}`, { method: "DELETE" });
    if (resp.ok) {
      const data = (await resp.json()) as { dashboard: DashboardSnapshot };
      setDashboard(data.dashboard);
    }
  };

  const handleResetDemo = async () => {
    const resp = await fetch("/api/demo/reset", { method: "POST" });
    if (resp.ok) {
      setDashboard((await resp.json()) as DashboardSnapshot);
      setTurns([]);
      setPendingAction(null);
      setErrorBanner(null);
    }
  };

  const handleReplay = (text: string, lang: LanguageUsed) => {
    void speakReply(
      text,
      lang,
      () => setVoiceState("speaking"),
      () => setVoiceState(pendingAction ? "awaiting_confirmation" : "idle")
    );
  };

  const providerLabel = health
    ? health.active_provider.startsWith("gemini")
      ? "Gemini Cloud Voice"
      : `Local Whisper (${health.whisper_model_size})`
    : "Connecting...";

  return (
    <div className="min-h-screen bg-slate-200 flex justify-center">
      <div className="w-full max-w-[440px] min-h-screen bg-slate-50 shadow-2xl flex flex-col">
        <header className="bg-slate-900 text-white px-3.5 pt-3 pb-3 rounded-b-2xl shadow-md">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h1 className="text-lg font-bold tracking-tight flex items-center gap-1.5">
                KaamSaathi
                <span className="rounded-md bg-amber-400 px-1.5 py-0.5 text-[10px] font-extrabold text-slate-950">
                  VOICE AI
                </span>
              </h1>
              <p className="text-[11px] text-slate-400">Aapka business, bolkar manage karein</p>
            </div>
            <span className="inline-flex items-center gap-1 rounded-full bg-slate-800 px-2.5 py-1 text-[10px] font-semibold text-emerald-300">
              <Sparkles className="w-3 h-3" />
              {providerLabel}
            </span>
          </div>

          <div className="mt-2.5 flex items-center justify-between gap-2">
            <LanguageSelector value={language} onChange={setLanguage} />
            <div className="inline-flex rounded-xl bg-slate-800 p-0.5">
              <button
                type="button"
                onClick={() => setViewMode("chat")}
                className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium ${
                  viewMode === "chat" ? "bg-white text-slate-900" : "text-slate-300"
                }`}
              >
                <MessageSquareText className="w-3.5 h-3.5" />
                Baat
              </button>
              <button
                type="button"
                onClick={() => setViewMode("records")}
                className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium ${
                  viewMode === "records" ? "bg-white text-slate-900" : "text-slate-300"
                }`}
              >
                <ListChecks className="w-3.5 h-3.5" />
                Khata
              </button>
            </div>
          </div>
        </header>

        <DashboardSummary
          dashboard={dashboard}
          onCardClick={(tab) => {
            setRecordsTab(tab);
            setViewMode("records");
          }}
        />

        {errorBanner && (
          <div className="mx-3 mt-2.5 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-800">
            {errorBanner}
          </div>
        )}

        <main className="flex-1 overflow-y-auto px-3 py-3">
          {viewMode === "chat" ? (
            <TranscriptFeed turns={turns} onReplay={handleReplay} />
          ) : (
            <RecordsDrawer
              tab={recordsTab}
              dashboard={dashboard}
              onTabChange={setRecordsTab}
              onCompleteAppointment={handleCompleteAppointment}
              onDeleteAppointment={handleDeleteAppointment}
              onMarkPaid={handleMarkPaid}
              onDeleteTransaction={handleDeleteTransaction}
              onResetDemo={handleResetDemo}
            />
          )}
        </main>

        <div className="sticky bottom-0 bg-gradient-to-t from-slate-50 via-slate-50 pt-1">
          {pendingAction && (
            <ConfirmationCard
              pending={pendingAction}
              disabled={voiceState === "processing"}
              onConfirm={() => void handleConfirmDecision("confirm")}
              onCancel={() => void handleConfirmDecision("cancel")}
            />
          )}

          <MicConsole
            voiceState={voiceState}
            audioLevel={audioLevel}
            onMicToggle={() => void handleMicToggle()}
            onSendText={(txt) => void handleSendText(txt)}
            onStopSpeaking={() => {
              stopSpeaking();
              setVoiceState(pendingAction ? "awaiting_confirmation" : "idle");
            }}
          />
        </div>
      </div>
    </div>
  );
}

export default App;
