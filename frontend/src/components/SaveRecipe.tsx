"use client";

import { useState } from "react";

import { ApiError, saveRecipe } from "@/lib/api";
import { ui } from "@/lib/ui";

/** Save this dataset's applied steps to replay on a later upload. */
export default function SaveRecipe({ datasetId }: { datasetId: string }) {
  const [name, setName] = useState("");
  const [message, setMessage] = useState<string | null>(null);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setMessage(null);
    try {
      const { data } = await saveRecipe(datasetId, name);
      setMessage(`Saved "${data.name}". Choose it on the Clean tab of another upload.`);
      setName("");
    } catch (err) {
      setMessage(err instanceof ApiError ? err.message : "Could not save the recipe.");
    }
  }

  return (
    <form onSubmit={(e) => void submit(e)} className="mt-6 flex flex-wrap items-center gap-2">
      <input
        aria-label="Recipe name"
        className={`${ui.input} max-w-xs`}
        maxLength={120}
        placeholder="Name these steps, e.g. Monthly clean"
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <button type="submit" className={`${ui.secondary} ${ui.small}`} disabled={!name.trim()}>
        Save as recipe
      </button>
      {message && <span className="text-sm text-ink-2">{message}</span>}
    </form>
  );
}
