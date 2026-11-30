import { LanguageUsed } from "../types";

let activeAudio: HTMLAudioElement | null = null;

export function stopSpeaking(): void {
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
  if (activeAudio) {
    activeAudio.pause();
    activeAudio = null;
  }
}

function pickIndianVoice(voices: SpeechSynthesisVoice[], lang: LanguageUsed): SpeechSynthesisVoice | undefined {
  const lower = (s: string) => s.toLowerCase();
  if (lang === "en") {
    return (
      voices.find((v) => lower(v.lang) === "en-in") ||
      voices.find((v) => lower(v.lang).startsWith("en-gb")) ||
      voices.find((v) => lower(v.lang).startsWith("en"))
    );
  }
  return (
    voices.find((v) => lower(v.lang) === "hi-in") ||
    voices.find((v) => lower(v.lang).startsWith("hi")) ||
    voices.find((v) => lower(v.lang) === "en-in")
  );
}

export async function speakReply(
  text: string,
  language: LanguageUsed,
  onStart?: () => void,
  onEnd?: () => void
): Promise<void> {
  stopSpeaking();
  if (!text.trim()) {
    onEnd?.();
    return;
  }

  const hasBrowserSpeech = typeof window !== "undefined" && "speechSynthesis" in window;
  if (hasBrowserSpeech) {
    let voices = window.speechSynthesis.getVoices();
    if (!voices.length) {
      await new Promise<void>((resolve) => {
        const timer = window.setTimeout(resolve, 250);
        window.speechSynthesis.onvoiceschanged = () => {
          window.clearTimeout(timer);
          resolve();
        };
      });
      voices = window.speechSynthesis.getVoices();
    }

    const chosen = pickIndianVoice(voices, language);
    if (voices.length > 0 && chosen) {
      await new Promise<void>((resolve) => {
        const utter = new SpeechSynthesisUtterance(text);
        utter.voice = chosen;
        utter.lang = chosen.lang;
        utter.rate = 0.98;
        utter.pitch = 1.0;
        utter.onstart = () => onStart?.();
        utter.onend = () => {
          onEnd?.();
          resolve();
        };
        utter.onerror = () => {
          onEnd?.();
          resolve();
        };
        window.speechSynthesis.speak(utter);
      });
      return;
    }
  }

  // Fallback to server lightweight multi-arch TTS if OS/browser has no local Indian voices
  try {
    onStart?.();
    const res = await fetch("/api/tts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, language }),
    });
    if (res.status === 200) {
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      await new Promise<void>((resolve) => {
        activeAudio = new Audio(url);
        activeAudio.onended = () => {
          URL.revokeObjectURL(url);
          activeAudio = null;
          onEnd?.();
          resolve();
        };
        activeAudio.onerror = () => {
          URL.revokeObjectURL(url);
          activeAudio = null;
          onEnd?.();
          resolve();
        };
        void activeAudio.play().catch(() => {
          onEnd?.();
          resolve();
        });
      });
      return;
    }
  } catch {
    // Silent graceful fallback to visual transcript
  }
  onEnd?.();
}
