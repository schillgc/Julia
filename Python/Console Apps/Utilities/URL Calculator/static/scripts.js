/**
 * URL Calculator hint.
 *
 * Loaded as a classic script from templates/index.html
 * (`<script src="/static/scripts.js"></script>`); it intentionally has no
 * exports and defines no globals — its only contract is showing this hint.
 */
(() => {
  "use strict";

  const MESSAGE =
    "You can add, subtract, multiply, or divide directly in the URL!";

  // Optional chaining keeps this a no-op in non-browser contexts
  // (e.g. a syntax/smoke check under Node) instead of throwing.
  globalThis.alert?.(MESSAGE);
})();
