import { createElement } from "react";
import { AlertCircle } from "lucide-react";

export function SessionNotice({ title, message }) {
  return createElement(
    "div",
    { className: "status-panel error-panel", role: "alert" },
    createElement(
      "span",
      { className: "status-icon", "aria-hidden": true },
      createElement(AlertCircle, { size: 16, strokeWidth: 2 }),
    ),
    createElement(
      "div",
      null,
      createElement("strong", null, title),
      createElement("p", null, message),
    ),
  );
}
