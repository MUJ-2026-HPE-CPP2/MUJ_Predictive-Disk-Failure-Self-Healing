import { AlertCircle, FlaskConical, Inbox, Loader2 } from "lucide-react";
import type { ReactNode } from "react";

interface BannerProps {
  variant: "demo" | "empty" | "error" | "loading";
  title: string;
  description: string;
  action?: ReactNode;
}

export function StateBanner({ variant, title, description, action }: BannerProps) {
  if (variant === "empty") {
    return (
      <div className="state-banner empty" role="status">
        <Inbox size={24} color="#9aa4af" />
        <div className="state-banner-title">{title}</div>
        <div className="state-banner-body" style={{ maxWidth: 520 }}>
          {description}
        </div>
        {action ? <div style={{ marginTop: 8 }}>{action}</div> : null}
      </div>
    );
  }

  const icon =
    variant === "demo" ? (
      <FlaskConical size={18} color="#f3b83f" style={{ flexShrink: 0, marginTop: 2 }} />
    ) : variant === "error" ? (
      <AlertCircle size={18} color="#f27475" style={{ flexShrink: 0, marginTop: 2 }} />
    ) : (
      <Loader2 size={18} color="#01a982" style={{ flexShrink: 0, marginTop: 2 }} />
    );

  return (
    <div className={`state-banner ${variant}`} role={variant === "error" ? "alert" : "status"}>
      <div className="state-banner-left">
        {icon}
        <div>
          <div className="state-banner-title">{title}</div>
          <div className="state-banner-body">{description}</div>
        </div>
      </div>
      {action ? <div>{action}</div> : null}
    </div>
  );
}
