/**
 * Global test setup: DOM matchers, browser APIs Mantine needs, and the mock API.
 */
import "@testing-library/jest-dom/vitest";
import { File as NodeFile } from "node:buffer";
import { createRequire } from "node:module";
import { notifications } from "@mantine/notifications";
import { cleanup, configure, prettyDOM } from "@testing-library/react";
import { afterAll, afterEach, beforeAll } from "vitest";
import { server } from "./msw/server";

// findBy* and waitFor give up after 1 s by default. Under load (the parallel gate, a 2-core CI
// runner) a render after a mocked fetch can take longer, and a correct test fails on timing alone:
// CI run 93 on main and 7 tests in a loaded local run did. Waiting longer costs nothing when the
// element is already there, so only a real bug reaches the limit.
configure({ asyncUtilTimeout: 5_000 });

/**
 * Make Request send jsdom FormData uploads with their real bytes and file names.
 *
 * Developer note: Vitest copies jsdom FormData into Node's FormData as nameless blobs,
 * and Node's FormData wraps those with the global File, which is jsdom's, so the
 * request carries empty files named "blob". Here each file part becomes a Node File
 * up front. jsdom only exposes Blob bytes synchronously through its internal bindings,
 * the same ones Vitest reads.
 */
async function sendRealUploads() {
  const { implForWrapper } = createRequire(import.meta.url)("jsdom/lib/generated/idl/utils.js");
  const JsdomFormData = FormData;
  const JsdomFile = File;
  const BaseRequest = Request;
  // Node's FormData is not a global under jsdom; a parsed body is an instance of it.
  const parsed = await new Response(new URLSearchParams()).formData();
  const NodeFormData = parsed.constructor as typeof FormData;
  globalThis.Request = class extends BaseRequest {
    /** Convert a jsdom FormData body before Vitest's own conversion sees it. */
    constructor(input: RequestInfo | URL, init?: RequestInit) {
      if (init?.body instanceof JsdomFormData) {
        const form = new NodeFormData();
        init.body.forEach((value, name) => {
          if (value instanceof JsdomFile) {
            const bytes: Uint8Array<ArrayBuffer> = implForWrapper(value)._bytes;
            form.append(name, new NodeFile([bytes], value.name, { type: value.type }) as File);
          } else form.append(name, value);
        });
        super(input, { ...init, body: form });
      } else super(input, init);
    }

    /** Parse with Node's File as the global, which Node's multipart parser requires. */
    async formData() {
      globalThis.File = NodeFile as typeof File;
      try {
        return await super.formData();
      } finally {
        globalThis.File = JsdomFile;
      }
    }
  };
}
await sendRealUploads();

// jsdom lacks matchMedia and ResizeObserver, which Mantine reads on mount.
window.matchMedia ??= (query: string) =>
  ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  }) as MediaQueryList;

// jsdom lacks document.fonts, which Mantine's autosize textarea listens to for font loads.
if (!document.fonts) Object.defineProperty(document, "fonts", { value: new EventTarget() });

// jsdom has no layout, so Mantine's combobox cannot scroll options into view.
Element.prototype.scrollIntoView ??= () => {};

globalThis.ResizeObserver ??= class {
  /** No-op: layout is not measured in jsdom. */
  observe() {}
  /** No-op. */
  unobserve() {}
  /** No-op. */
  disconnect() {}
};

/**
 * Characters of DOM a failed query prints. The library default (7,000, in color, from the top of
 * the body) is mostly Mantine's six empty notification roots, so one failed query cost about
 * 16 KB of test output. The excerpt shows the page's <main> when it has one. Set
 * DEBUG_PRINT_LIMIT to see more of it.
 */
const FAILED_QUERY_DOM_CHARS = Number(process.env.DEBUG_PRINT_LIMIT ?? 2500);
/** Nodes left out of that excerpt: icon paths and empty roots never hold what a query looks for. */
const DUMP_NOISE = "script, style, svg, .mantine-Notifications-root";

/**
 * Keep a node in the failed-query DOM excerpt unless it is a comment or page chrome.
 *
 * @param node - A node of the rendered page.
 * @returns Whether the excerpt prints it.
 */
function keepInDump(node: Node) {
  if (node.nodeType === Node.COMMENT_NODE) return false;
  return !(node instanceof Element && node.matches(DUMP_NOISE));
}

/** The page's own content; the side navigation around it is the same in every test. */
const PAGE_CONTENT = "main";

configure({
  getElementError: (message, container) => {
    const dom = prettyDOM(
      container.querySelector(PAGE_CONTENT) ?? container,
      FAILED_QUERY_DOM_CHARS,
      {
        filterNode: keepInDump,
        highlight: false,
      },
    );
    const error = new Error([message, dom].filter(Boolean).join("\n\n"));
    error.name = "TestingLibraryElementError";
    return error;
  },
});

// Unhandled requests fail the test, so every call a test makes is deliberate.
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterEach(() => {
  cleanup();
  // The toast store is global: an error toast (autoClose false) left by one test fills the
  // visible limit, so the next test's toast waits in the queue and never renders.
  notifications.clean();
  localStorage.clear();
  server.resetHandlers();
});
afterAll(() => server.close());
