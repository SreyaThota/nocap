// Plain signs next to words, so no state is told by colour alone. Hidden from screen readers.
import type { ReactNode } from "react";

function Icon({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      aria-hidden="true"
      focusable="false"
      className={className ?? "size-6 shrink-0"}
      fill="none"
      stroke="currentColor"
      strokeWidth="2.5"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {children}
    </svg>
  );
}

export const CheckIcon = ({ className }: { className?: string }) => (
  <Icon className={className}>
    <path d="M5 13l4 4L19 7" />
  </Icon>
);

export const CrossIcon = ({ className }: { className?: string }) => (
  <Icon className={className}>
    <path d="M6 6l12 12M18 6L6 18" />
  </Icon>
);

export const DashIcon = ({ className }: { className?: string }) => (
  <Icon className={className}>
    <path d="M6 12h12" />
  </Icon>
);

export const CircleIcon = ({ className }: { className?: string }) => (
  <Icon className={className}>
    <circle cx="12" cy="12" r="7" />
  </Icon>
);

export const SpinnerIcon = () => (
  <Icon className="size-6 shrink-0 motion-safe:animate-spin">
    <path d="M12 4a8 8 0 1 1-8 8" />
  </Icon>
);
