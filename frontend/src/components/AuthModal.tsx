import { useEffect, useState, type FormEvent } from "react";
import { ArrowRight, Github, KeyRound, Lock, Mail, User, X } from "lucide-react";

import { BorderBeamButton } from "@/components/ui/border-beam-button";
import { navigatorApi } from "@/lib/api";
import type { AuthResponse } from "@/types/navigator";

interface AuthModalProps {
  open: boolean;
  initialMode?: "login" | "register";
  externalError?: string | null;
  onClose: () => void;
  onAuthenticated: (res: AuthResponse) => void;
  onGitHubOAuth: () => Promise<void>;
}

export function AuthModal({
  open,
  initialMode = "login",
  externalError = null,
  onClose,
  onAuthenticated,
  onGitHubOAuth,
}: AuthModalProps) {
  const [mode, setMode] = useState<"login" | "register">(initialMode);
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [showPat, setShowPat] = useState(false);
  const [pat, setPat] = useState("");
  const [loading, setLoading] = useState(false);
  const [ghLoading, setGhLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setMode(initialMode);
      setError(externalError ?? null);
    }
  }, [open, initialMode, externalError]);

  if (!open) return null;

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res =
        mode === "register"
          ? await navigatorApi.authRegister({ email, name, password })
          : await navigatorApi.authLogin({ email, password });
      onAuthenticated(res);
    } catch (err: any) {
      setError(err?.message || "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  const handleGitHub = async () => {
    setError(null);
    setGhLoading(true);
    try {
      await onGitHubOAuth();
    } catch (err: any) {
      setError(err?.message || "GitHub OAuth is not available");
      setGhLoading(false);
    }
  };

  const handlePatSubmit = async () => {
    if (!pat.trim()) return;
    setError(null);
    setLoading(true);
    try {
      const res = await navigatorApi.authGitHubToken(pat.trim());
      onAuthenticated(res);
    } catch (err: any) {
      setError(err?.message || "Invalid GitHub token");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#141414]/45 px-4 backdrop-blur-sm">
      <div className="relative w-full max-w-md rounded-3xl border border-[#e6e3dc] bg-[#fbfaf7] p-7 shadow-[0_24px_64px_-20px_rgba(20,20,20,0.3)]">
        <button
          type="button"
          onClick={onClose}
          aria-label="Close authentication modal"
          className="absolute right-5 top-5 grid h-8 w-8 place-items-center rounded-full border border-[#e6e3dc] bg-white text-[#6f6e6b] transition hover:bg-[#f1efea] hover:text-[#141414]"
        >
          <X className="h-4 w-4" />
        </button>

        <div className="mb-5">
          <div className="mb-2 inline-flex items-center gap-1.5 rounded-full border border-[#ebe9e4] bg-white px-3 py-1 text-[11px] font-medium text-[#6f6e6b]">
            Navigator Workspace Access
          </div>
          <h2 className="font-serif text-3xl font-medium tracking-tight text-[#121212]">
            {mode === "login" ? (
              <>
                Welcome back, <span className="italic font-normal">explorer.</span>
              </>
            ) : (
              <>
                Start onboarding, <span className="italic font-normal">faster.</span>
              </>
            )}
          </h2>
          <p className="mt-1.5 text-sm text-[#6f6e6b]">
            Sign in to unlock your 3-level ELKjs architecture map, guided walkthroughs, and Hybrid GraphRAG workspace.
          </p>
        </div>

        {/* Mode Switcher matching OrbitHero nav pill */}
        <div className="mb-5 grid grid-cols-2 rounded-full border border-[#ebe9e4] bg-[#f3f1ec] p-1">
          <button
            type="button"
            onClick={() => {
              setMode("login");
              setError(null);
            }}
            className={`rounded-full py-1.5 text-xs font-medium transition ${
              mode === "login"
                ? "bg-white text-[#141414] shadow-[0_1px_3px_rgba(0,0,0,0.08)]"
                : "text-[#6f6e6b] hover:text-[#141414]"
            }`}
          >
            Sign in
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("register");
              setError(null);
            }}
            className={`rounded-full py-1.5 text-xs font-medium transition ${
              mode === "register"
                ? "bg-white text-[#141414] shadow-[0_1px_3px_rgba(0,0,0,0.08)]"
                : "text-[#6f6e6b] hover:text-[#141414]"
            }`}
          >
            Create account
          </button>
        </div>

        {/* GitHub OAuth + optional PAT */}
        <div className="space-y-2">
          <BorderBeamButton
            variant="ivory"
            size="default"
            beamDuration={4}
            beamSize={28}
            hoverSpeedup
            onClick={handleGitHub}
            isLoading={ghLoading}
            leftIcon={<Github className="h-4 w-4" />}
            className="w-full"
          >
            Continue with GitHub OAuth
          </BorderBeamButton>

          <div className="text-center">
            <button
              type="button"
              onClick={() => setShowPat((s) => !s)}
              className="text-[11px] font-medium text-[#6f6e6b] underline-offset-2 hover:text-[#141414] hover:underline"
            >
              {showPat ? "Hide GitHub Token sign-in" : "Or sign in directly with a GitHub Token (PAT)"}
            </button>
          </div>

          {showPat && (
            <div className="space-y-2 rounded-2xl border border-[#e6e3dc] bg-white p-3">
              <div className="flex items-center gap-2 rounded-xl border border-[#e6e3dc] bg-[#fbfaf7] px-3 py-1.5 focus-within:border-[#141414]">
                <KeyRound className="h-3.5 w-3.5 text-[#8b8a87]" />
                <input
                  type="password"
                  value={pat}
                  onChange={(e) => setPat(e.target.value)}
                  placeholder="ghp_... or github_pat_..."
                  className="w-full bg-transparent text-xs text-[#141414] outline-none placeholder:text-[#a6a49e]"
                />
              </div>
              <BorderBeamButton
                variant="obsidian"
                size="sm"
                beamDuration={3.5}
                beamSize={28}
                hoverSpeedup
                onClick={handlePatSubmit}
                disabled={!pat.trim()}
                isLoading={loading}
                className="w-full"
              >
                Verify Token &amp; Enter Dashboard
              </BorderBeamButton>
            </div>
          )}
        </div>

        <div className="my-4 flex items-center gap-3 text-[11px] uppercase tracking-wider text-[#8b8a87]">
          <span className="h-px flex-1 bg-[#e6e3dc]" />
          <span>or continue with email</span>
          <span className="h-px flex-1 bg-[#e6e3dc]" />
        </div>

        <form onSubmit={handleSubmit} className="space-y-3">
          {mode === "register" && (
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-[#4a4946]">Full name</span>
              <div className="flex items-center gap-2 rounded-xl border border-[#e6e3dc] bg-white px-3 py-2 focus-within:border-[#141414]">
                <User className="h-4 w-4 text-[#8b8a87]" />
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Alex Rivera"
                  className="w-full bg-transparent text-sm text-[#141414] outline-none placeholder:text-[#a6a49e]"
                />
              </div>
            </label>
          )}

          <label className="block">
            <span className="mb-1 block text-xs font-medium text-[#4a4946]">Work or personal email</span>
            <div className="flex items-center gap-2 rounded-xl border border-[#e6e3dc] bg-white px-3 py-2 focus-within:border-[#141414]">
              <Mail className="h-4 w-4 text-[#8b8a87]" />
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@company.com"
                className="w-full bg-transparent text-sm text-[#141414] outline-none placeholder:text-[#a6a49e]"
              />
            </div>
          </label>

          <label className="block">
            <span className="mb-1 block text-xs font-medium text-[#4a4946]">Password</span>
            <div className="flex items-center gap-2 rounded-xl border border-[#e6e3dc] bg-white px-3 py-2 focus-within:border-[#141414]">
              <Lock className="h-4 w-4 text-[#8b8a87]" />
              <input
                type="password"
                required
                minLength={6}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="At least 6 characters"
                className="w-full bg-transparent text-sm text-[#141414] outline-none placeholder:text-[#a6a49e]"
              />
            </div>
          </label>

          {error && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
              {error}
            </div>
          )}

          <BorderBeamButton
            type="submit"
            variant="obsidian"
            size="default"
            beamDuration={4}
            beamSize={28}
            hoverSpeedup
            isLoading={loading}
            rightIcon={<ArrowRight className="h-4 w-4" />}
            className="mt-2 w-full"
          >
            {mode === "login" ? "Sign in to Navigator" : "Create account & enter"}
          </BorderBeamButton>
        </form>
      </div>
    </div>
  );
}
