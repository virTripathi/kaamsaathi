import { LanguageHint } from "../types";

interface Props {
  value: LanguageHint;
  onChange: (lang: LanguageHint) => void;
}

const OPTIONS: { value: LanguageHint; label: string }[] = [
  { value: "auto", label: "Auto / Hinglish" },
  { value: "hi", label: "हिंदी" },
  { value: "en", label: "English" },
];

export function LanguageSelector({ value, onChange }: Props) {
  return (
    <div className="inline-flex rounded-xl bg-slate-800/80 p-1 gap-1" role="group" aria-label="Language selector">
      {OPTIONS.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            onClick={() => onChange(opt.value)}
            className={`px-2.5 py-1 rounded-lg text-xs font-medium transition ${
              active
                ? "bg-amber-400 text-slate-950 shadow-sm"
                : "text-slate-300 hover:text-white"
            }`}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}
