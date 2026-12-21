"use client";

import { useEffect, useState } from "react";

import { listRecipes } from "@/lib/api";
import type { Recipe } from "@/lib/types";
import { ui } from "@/lib/ui";

/** Replay saved steps: they open in the preview like any other change. */
export default function RecipePicker({ busy, onUse }: { busy: boolean; onUse: (recipe: Recipe) => void }) {
  const [recipes, setRecipes] = useState<Recipe[]>([]);
  const [chosen, setChosen] = useState("");

  useEffect(() => {
    let cancelled = false;
    listRecipes()
      .then(({ data }) => !cancelled && setRecipes(data))
      .catch(() => undefined); // recipes are optional; cleaning works without them
    return () => {
      cancelled = true;
    };
  }, []);

  if (recipes.length === 0) return null;
  const recipe = recipes.find((r) => r.id === chosen);
  return (
    <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3">
      <span className="text-sm text-ink-2">Or replay saved steps:</span>
      <select aria-label="Saved recipe" className={`${ui.input} max-w-xs`} value={chosen} onChange={(e) => setChosen(e.target.value)}>
        <option value="">Use a saved recipe…</option>
        {recipes.map((r) => (
          <option key={r.id} value={r.id}>
            {r.name} ({r.steps.length} step(s))
          </option>
        ))}
      </select>
      <button type="button" className={`${ui.secondary} ${ui.small}`} disabled={busy || !recipe} onClick={() => recipe && onUse(recipe)}>
        Preview recipe
      </button>
    </div>
  );
}
