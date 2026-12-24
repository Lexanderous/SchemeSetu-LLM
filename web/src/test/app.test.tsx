import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { ProofTree } from "../components/scheme";
import { Bridge, Dialog } from "../components/ui";
import { I18nProvider } from "../lib/i18n";
import { AppProvider } from "../lib/store";
import type { Trace } from "../lib/types";
import { Prose } from "../pages/Assistant";

type Handler = (method: string, path: string, body: unknown) => unknown;

/** Route API calls to a function, through the same hook the browser-only demo uses. */
function serve(handler: Handler) {
  const calls: [string, string, unknown][] = [];
  window.SchemeSetuLocal = async (method, path, _headers, raw) => {
    const body = raw ? (() => { try { return JSON.parse(new TextDecoder().decode(raw)); } catch { return "binary"; } })() : undefined;
    const short = path.replace("/api/v1", "");
    calls.push([method, short, body]);
    const out = short === "/catalog/meta" ? META : handler(method, short, body);
    const status = out === undefined ? 404 : 200;
    return { status, headers: { "content-type": "application/json" }, body: new TextEncoder().encode(JSON.stringify(out === undefined ? { detail: "not found" } : out)) };
  };
  return calls;
}
const META = { categories: ["pension"], document_kinds: { income_certificate: "Income certificate" }, states: [{ id: "west_bengal", schemes: 6 }], stats: { active: 23 }, engine: { ocr: "tesseract", demo: false } };
const USER = { id: "u", is_guest: true, role: "citizen", name: "", email: null, language: "en" };
const open = (path: string) =>
  render(<I18nProvider lang="en"><MemoryRouter initialEntries={[path]}><AppProvider><App /></AppProvider></MemoryRouter></I18nProvider>);

const leaf = (field: string, op: string, expected: number | boolean, status: "true" | "false" | "unknown", observed: number | boolean | null): Trace =>
  ({ type: "condition", status, field, op, expected, observed, section: "3.1", quote: `quote for ${field}`, children: [] }) as unknown as Trace;

describe("bridge", () => {
  it("counts only the conditions that matter and says so to screen readers", () => {
    render(<Bridge spans={[{ outcome: "passed", needed: true }, { outcome: "unknown", needed: true }, { outcome: "failed", needed: false }]} />);
    const img = screen.getByRole("img");
    expect(img.className).toContain("open");
    expect(img.querySelectorAll("i")).toHaveLength(2);
    expect(img.getAttribute("aria-label")).toMatch(/1.*2/);
  });
});

describe("proof tree", () => {
  it("reads an exclusion the way a person would say it and opens to the clause", async () => {
    const tree = { type: "all", status: "true", children: [{ type: "not", status: "true", children: [leaf("is_income_taxpayer", "eq", true, "false", false)] }] } as unknown as Trace;
    render(<I18nProvider lang="en"><ProofTree node={tree} /></I18nProvider>);
    const row = screen.getByRole("button", { name: /Pays income tax: No/ });
    expect(within(row).getByLabelText("Met")).toBeInTheDocument();
    expect(screen.queryByText(/quote for/)).toBeNull();
    await userEvent.click(row);
    expect(screen.getByText(/quote for is_income_taxpayer/)).toBeInTheDocument();
  });
});

describe("assistant text", () => {
  it("shows markup as text and makes citations clickable", async () => {
    const cite = vi.fn();
    const { container } = render(<Prose text={'<img src=x onerror="alert(1)"> Rs 3,000 a month [2]\n- one\n- two'} open={null} onCite={cite} />);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelectorAll("li")).toHaveLength(2);
    await userEvent.click(screen.getByRole("button", { name: /2/ }));
    expect(cite).toHaveBeenCalledWith(2);
  });
});

describe("dialog", () => {
  it("closes on Escape and gives focus back", () => {
    const close = vi.fn();
    const before = document.body.appendChild(document.createElement("button"));
    before.focus();
    const { unmount } = render(<Dialog title="Title" onClose={close}><button>inside</button></Dialog>);
    expect(screen.getByRole("dialog")).toHaveFocus();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(close).toHaveBeenCalled();
    unmount();
    expect(before).toHaveFocus();
  });
});

describe("pages", () => {
  it("starts a guest session, saves an answer and moves on; skipping asks for another question", async () => {
    let step = 0;
    const q = (field: string) => ({ facts: step ? { age: 63 } : {}, provenance: {}, completion: { known: step, total: 15 }, next_question: { field, undecided_schemes: 9 } });
    const calls = serve((method, path) => {
      if (path === "/me") return null;
      if (path === "/auth/guest") return USER;
      if (path.startsWith("/recommendations")) return { counts: { eligible: 1, needs_info: 9, not_eligible: 2 } };
      if (path.startsWith("/profile")) { if (method === "PUT") step = 1; return q(step ? (path.includes("skip=gender") ? "is_bpl" : "gender") : "age"); }
    });
    open("/start");
    await userEvent.type(await screen.findByLabelText(/old are you/), "63{Enter}");
    await screen.findByText(/your gender/);
    expect(calls).toContainEqual(["PUT", "/profile?skip=", { facts: { age: 63 }, source: "interview" }]);
    await userEvent.click(screen.getByRole("button", { name: "I am not sure" }));
    await screen.findByText(/BPL/);
    expect(calls.filter(([, p]) => p === "/auth/guest")).toHaveLength(1);
  });

  it("refreshes the list after an upload made before any session existed", async () => {
    // jsdom's FormData cannot be encoded by Node's Request; the bytes do not matter here
    vi.stubGlobal("Request", class { headers = new Headers(); arrayBuffer = async () => new ArrayBuffer(1); });
    let uploaded = false;
    serve((method, path) => {
      if (path === "/me") return null;
      if (path === "/auth/guest") return USER;
      if (path === "/documents" && method === "POST") { uploaded = true; return { id: "d" }; }
      if (path === "/documents") return uploaded ? [{ id: "d", file_name: "a.png", status: "needs_review", doc_type: "income_certificate", expiry: null, error: null }] : [];
    });
    const { container } = open("/documents");
    await screen.findByText(/Drop/);
    await userEvent.upload(container.querySelector("input[type=file]") as HTMLInputElement, new File(["x"], "a.png", { type: "image/png" }));
        expect(await screen.findByText("Income certificate")).toBeInTheDocument();
  });

  it("keeps the admin console closed to citizens", async () => {
    const calls = serve((_, path) => (path === "/me" ? USER : path === "/catalog" ? { schemes: [] } : undefined));
    open("/admin");
    expect(await screen.findByText("Administrators only")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Administration" })).toBeNull();
    expect(calls.some(([, p]) => p.startsWith("/admin"))).toBe(false);
  });

  it("shows a readable error with a retry", async () => {
    let fail = true;
    serve((_, path) => (path === "/me" ? USER : path === "/applications" ? (fail ? undefined : []) : path === "/catalog" ? { schemes: [] } : undefined));
    open("/applications");
    const retry = await screen.findByRole("button", { name: /again/i });
    fail = false;
    await userEvent.click(retry);
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  });
});
