import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { SessionNotice } from "./session-notice.mjs";

test("renders the closed-session notice as an accessible alert", () => {
  const markup = renderToStaticMarkup(
    createElement(SessionNotice, {
      title: "Session unavailable",
      message: "Your local session has expired. Open a new session to continue.",
    }),
  );

  assert.match(markup, /role="alert"/);
  assert.match(markup, /Session unavailable/);
  assert.match(markup, /Your local session has expired/);
});
