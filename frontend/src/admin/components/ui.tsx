import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Link } from "react-router";
import type { JobStatus, VideoStatus } from "../api";
import { JOB_STATUS, VIDEO_STATUS } from "../labels";

/** Peças visuais do admin, no tema do site público (paper/ink/brass). */

type Variant = "primary" | "secondary" | "danger" | "ghost";
const VARIANTS: Record<Variant, string> = {
  primary: "bg-ink text-white hover:bg-stone-700",
  secondary: "bg-white text-stone-800 ring-1 ring-inset ring-stone-300 hover:bg-stone-50",
  danger: "bg-red-600 text-white hover:bg-red-500",
  ghost: "text-stone-600 hover:bg-stone-100",
};

export function buttonClass(variant: Variant = "secondary", size: "sm" | "md" = "md") {
  return `inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-full font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${
    size === "sm" ? "px-3 py-1 text-xs" : "px-4 py-2 text-sm"
  } ${VARIANTS[variant]}`;
}

export function Button({
  variant = "secondary",
  size = "md",
  busy = false,
  className = "",
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md"; busy?: boolean }) {
  return (
    <button type="button" {...props} disabled={props.disabled || busy} className={`${buttonClass(variant, size)} ${className}`}>
      {busy && <Spinner />}
      {children}
    </button>
  );
}

export function Spinner({ className = "h-3.5 w-3.5" }: { className?: string }) {
  return <span className={`inline-block animate-spin rounded-full border-2 border-current border-r-transparent ${className}`} aria-hidden />;
}

export function Card({ className = "", children }: { className?: string; children: ReactNode }) {
  return <div className={`rounded-2xl bg-white shadow-sm ring-1 ring-stone-200 ${className}`}>{children}</div>;
}

export const inputClass =
  "w-full rounded-lg border-0 bg-white px-3 py-1.5 text-sm text-ink ring-1 ring-inset ring-stone-300 placeholder:text-stone-400 focus:ring-2 focus:ring-brass-500 focus:outline-none disabled:bg-stone-50";

export function Field({ label, children, className = "" }: { label: ReactNode; children: ReactNode; className?: string }) {
  return (
    <label className={`flex flex-col gap-1 text-xs font-medium text-stone-500 ${className}`}>
      {label}
      {children}
    </label>
  );
}

export function Chip({ className, children, title }: { className: string; children: ReactNode; title?: string }) {
  return (
    <span title={title} className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ${className}`}>
      {children}
    </span>
  );
}

export const VideoStatusChip = ({ status }: { status: VideoStatus }) => (
  <Chip className={VIDEO_STATUS[status].chip}>{VIDEO_STATUS[status].label}</Chip>
);

export const JobStatusChip = ({ status }: { status: JobStatus }) => <Chip className={JOB_STATUS[status].chip}>{JOB_STATUS[status].label}</Chip>;

/** Cabeçalho das páginas do admin (mais compacto que o do site). */
export function AdminHeader({ title, back, children }: { title: ReactNode; back?: { to: string; label: string }; children?: ReactNode }) {
  return (
    <div className="mb-5">
      {back && (
        <Link to={back.to} className="text-sm text-stone-500 hover:text-brass-600">
          ← {back.label}
        </Link>
      )}
      <div className="mt-1 flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold sm:text-3xl">{title}</h1>
        {children}
      </div>
    </div>
  );
}

export function ProgressBar({ value }: { value: number }) {
  return (
    <div className="h-2 overflow-hidden rounded-full bg-stone-200">
      <div className="h-2 rounded-full bg-brass-500 transition-all" style={{ width: `${Math.round(value * 1000) / 10}%` }} />
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-6 text-center text-sm text-stone-500">{children}</p>;
}

export function PageSkeleton() {
  return (
    <div className="space-y-4">
      <div className="skeleton h-8 w-64" />
      <div className="skeleton h-40 w-full" />
      <div className="skeleton h-64 w-full" />
    </div>
  );
}
