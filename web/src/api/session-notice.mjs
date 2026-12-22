import { createElement } from "react";

export function SessionNotice({ title, message }) {
  return createElement(
    "div",
    { className: "status-panel error-panel", role: "alert" },
    createElement("span", { className: "status-icon", "aria-hidden": true }, "!"),
    createElement(
      "div",
      null,
      createElement("strong", null, title),
      createElement("p", null, message),
    ),
  );
}
