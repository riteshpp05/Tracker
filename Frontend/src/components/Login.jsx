import React, { useState } from "react";
import { useNavigate, useLocation, Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { Input } from "./ui/input";
import { toast } from "sonner";
import {
  Lock,
  Mail,
  Eye,
  EyeOff,
  ArrowRight,
  Loader2,
} from "lucide-react";

export function Login() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [activePersona, setActivePersona] = useState(null);

  const isDemoMode = import.meta.env.VITE_DEMO_MODE === "true";

  const DEMO_PERSONAS = [
    {
      role: "HR",
      label: "HR Specialist",
      email: "hr@shendeindustries.com",
      password: "password123",
    },
    {
      role: "Admin",
      label: "Super Admin",
      email: "admin@shendeindustries.com",
      password: "password123",
    },
    {
      role: "Manager",
      label: "Module Lead",
      email: "manager@shendeindustries.com",
      password: "password123",
    },
    {
      role: "Employee",
      label: "Staff Member",
      email: "employee@shendeindustries.com",
      password: "password123",
    },
  ];

  const handleSelectPersona = (persona) => {
    setActivePersona(persona.role);
    setEmail(persona.email);
    setPassword(persona.password);
  };

  const handleForgotPassword = () => {
    toast.info("Please contact your HR administrator to reset your credentials.");
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!email || !password) {
      toast.error("Please enter both email and password");
      return;
    }
    try {
      setIsLoading(true);
      const user = await login({ email, password });
      toast.success(`Welcome back, ${user.first_name || user.email}`);

      const from = location.state?.from?.pathname;
      if (from && from !== "/" && from !== "/login") {
        navigate(from, { replace: true });
        return;
      }

      const redirectPath =
        user.role === "ADMIN"
          ? "/admin/dashboard"
          : user.role === "HR"
          ? "/hr/dashboard"
          : user.role === "MANAGER"
          ? "/manager/dashboard"
          : "/employee/dashboard";
      navigate(redirectPath, { replace: true });
    } catch (err) {
      const errData = err?.response?.data;
      const rawMsg =
        (typeof errData?.detail === "string" ? `${errData.error || "Login failed"}: ${errData.detail}` : null) ||
        (typeof errData?.error === "string" ? errData.error : null) ||
        (typeof errData?.message === "string" ? errData.message : null) ||
        (typeof err?.message === "string" ? err.message : null) ||
        "Login failed. Please verify your credentials.";
      toast.error(rawMsg);
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col justify-between bg-slate-50/70 text-slate-900 font-sans p-4 sm:p-6 lg:p-8">
      {/* Top subtle brand bar */}
      <div className="w-full max-w-5xl mx-auto flex items-center justify-between py-2">
        <Link to="/" className="flex items-center gap-2.5 group">
          <div className="w-8 h-8 rounded-lg bg-slate-900 text-white flex items-center justify-center font-bold text-sm tracking-tight transition-transform group-hover:scale-105">
            S
          </div>
          <span className="font-semibold text-sm sm:text-base text-slate-900 tracking-tight">
            Shende Industries
          </span>
        </Link>
        <Link
          to="/careers"
          className="text-xs font-medium text-slate-600 hover:text-slate-900 transition-colors"
        >
          Careers &rarr;
        </Link>
      </div>

      {/* Centered minimalist login card */}
      <div className="w-full max-w-[420px] mx-auto my-auto">
        <div className="bg-white rounded-2xl border border-slate-200/80 shadow-xs p-6 sm:p-8 space-y-6">
          {/* Header */}
          <div className="space-y-1 text-left">
            <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-slate-900">
              Sign in to your account
            </h1>
            <p className="text-xs sm:text-sm text-slate-500">
              Enter your corporate credentials to continue
            </p>
          </div>

          {/* Form */}
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-1.5">
              <label htmlFor="email" className="text-xs font-medium text-slate-700 block">
                Work email
              </label>
              <div className="relative">
                <Mail className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400 pointer-events-none" />
                <Input
                  id="email"
                  type="email"
                  placeholder="name@company.com"
                  value={email}
                  onChange={(e) => {
                    setEmail(e.target.value);
                    setActivePersona(null);
                  }}
                  className="pl-9 h-10 text-xs sm:text-sm bg-white border-slate-200 focus:border-slate-900 focus:ring-1 focus:ring-slate-900 rounded-lg"
                  disabled={isLoading}
                  required
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <label htmlFor="password" className="text-xs font-medium text-slate-700 block">
                  Password
                </label>
                <button
                  type="button"
                  onClick={handleForgotPassword}
                  className="text-[11px] font-medium text-slate-500 hover:text-slate-900 transition-colors"
                >
                  Forgot password?
                </button>
              </div>
              <div className="relative">
                <Lock className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400 pointer-events-none" />
                <Input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  placeholder="••••••••"
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    setActivePersona(null);
                  }}
                  className="pl-9 pr-9 h-10 text-xs sm:text-sm bg-white border-slate-200 focus:border-slate-900 focus:ring-1 focus:ring-slate-900 rounded-lg"
                  disabled={isLoading}
                  required
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700 transition-colors"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={isLoading}
              className="w-full h-10 rounded-lg text-xs sm:text-sm font-semibold text-white bg-slate-900 hover:bg-slate-800 active:scale-[0.99] disabled:opacity-60 transition-all shadow-xs flex items-center justify-center gap-2 cursor-pointer"
            >
              {isLoading ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin text-white" />
                  <span>Signing in...</span>
                </>
              ) : (
                <>
                  <span>Sign in</span>
                  <ArrowRight className="w-4 h-4" />
                </>
              )}
            </button>
          </form>

          {/* Discreet demo role selector — strictly gated behind VITE_DEMO_MODE=true */}
          {isDemoMode && (
            <div className="pt-4 border-t border-slate-100 space-y-2">
              <div className="flex items-center justify-between text-[11px] text-slate-500">
                <span className="font-medium text-slate-400">Demo fill</span>
                <span className="text-[10px] text-slate-400">Click to autofill credentials</span>
              </div>
              <div className="grid grid-cols-4 gap-1.5">
                {DEMO_PERSONAS.map((p) => {
                  const isSelected = activePersona === p.role;
                  return (
                    <button
                      key={p.role}
                      type="button"
                      onClick={() => handleSelectPersona(p)}
                      className={`py-1.5 px-2 rounded-md text-[11px] font-medium border transition-colors text-center truncate ${
                        isSelected
                          ? "bg-slate-900 text-white border-slate-900 shadow-xs"
                          : "bg-slate-50 text-slate-600 border-slate-200/80 hover:bg-slate-100 hover:text-slate-900 hover:border-slate-300"
                      }`}
                    >
                      {p.role}
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        {/* Quiet footer below card */}
        <div className="mt-6 text-center space-y-3">
          <p className="text-xs text-slate-500">
            Looking for career opportunities?{" "}
            <Link to="/careers" className="font-medium text-slate-900 hover:underline">
              View open roles &rarr;
            </Link>
          </p>
          <div className="flex items-center justify-center gap-3 text-[11px] text-slate-400">
            <Link to="/privacy" className="hover:text-slate-600 transition-colors">
              Privacy
            </Link>
            <span>&bull;</span>
            <Link to="/terms" className="hover:text-slate-600 transition-colors">
              Terms
            </Link>
            <span>&bull;</span>
            <span>&copy; {new Date().getFullYear()} Shende Industries Pvt. Ltd.</span>
          </div>
        </div>
      </div>

      {/* Empty bottom spacer for true vertical centering */}
      <div className="w-full max-w-5xl mx-auto py-2 opacity-0 pointer-events-none hidden sm:block">
        &nbsp;
      </div>
    </div>
  );
}

export default Login;
