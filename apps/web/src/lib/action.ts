"use client";

import { useState } from "react";

/** One write at a time, with a status line that says what happened. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  async function run(action: () => Promise<string>) {
    setBusy(true);
    setMessage("Working…");
    try {
      setMessage(await action());
    } catch (e) {
      setMessage(`Not done: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setBusy(false);
    }
  }
  return { busy, message, run };
}

/** The filled fields of a submitted form. An empty optional field is left out. */
export function fields(form: HTMLFormElement): Record<string, string> {
  const all = [...new FormData(form)].filter((e): e is [string, string] => typeof e[1] === "string");
  return Object.fromEntries(all.map(([k, v]) => [k, v.trim()]).filter(([, v]) => v !== ""));
}
