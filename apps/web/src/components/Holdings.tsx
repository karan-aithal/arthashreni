"use client";

import { useState } from "react";
import { SignedBar } from "@/components/Bars";
import { Num } from "@/components/M";
import { Notes } from "@/components/Notes";
import { compareDecimal } from "@/lib/format";
import type { Holding, M } from "@/lib/types";

type Key = "name" | "value" | "return";
const FIGURE: Record<Exclude<Key, "name">, (h: Holding) => M> = { value: (h) => h.value_inr, return: (h) => h.unrealised_pct };

/** Sorted copy; a holding without the figure always comes last. */
export function sorted(items: Holding[], key: Key, up: boolean): Holding[] {
  const turn = up ? 1 : -1;
  return [...items].sort((a, b) => {
    if (key === "name") return turn * a.position.asset.name.localeCompare(b.position.asset.name);
    const [x, y] = [FIGURE[key](a).value, FIGURE[key](b).value];
    if (x === null || y === null) return Number(x === null) - Number(y === null);
    return turn * compareDecimal(x, y);
  });
}

export function Holdings({ items }: { items: Holding[] }) {
  const [by, setBy] = useState<{ key: Key; up: boolean }>({ key: "value", up: false });
  const size = (s: string) => s.replace("-", "");
  const largest = items.map((h) => h.unrealised_inr.value).filter((v) => v !== null).map(size).sort(compareDecimal).at(-1) ?? null;
  const heading = (key: Key, label: string) => (
    <th scope="col" className={key === "name" ? undefined : "n"} aria-sort={by.key === key ? (by.up ? "ascending" : "descending") : undefined}>
      <button type="button" className="sorter" onClick={() => setBy({ key, up: by.key === key ? !by.up : key === "name" })}>{label}</button>
    </th>
  );
  return (
    <>
      <div className="scroll"><table>
        <caption>Holdings</caption>
        <thead><tr>
          {heading("name", "Holding")}<th scope="col" className="n">Units</th><th scope="col" className="n">Price</th>{heading("value", "Value")}
          <th scope="col" className="n">Cost</th><th scope="col" className="n">Unrealised</th><th scope="col">Loss or gain</th>{heading("return", "Return")}
        </tr></thead>
        <tbody>{sorted(items, by.key, by.up).map((h) => (
          <tr key={h.position.asset.id}>
            <th scope="row">{h.position.asset.name}</th>
            <td><Num m={h.units} dp={3} /></td><td><Num m={h.price} dp={4} /></td>
            <td><Num m={h.value_inr} kind="inr" /></td><td><Num m={h.cost_inr} kind="inr" /></td>
            <td><Num m={h.unrealised_inr} kind="inr" /></td><td><SignedBar m={h.unrealised_inr} max={largest} /></td>
            <td><Num m={h.unrealised_pct} kind="pct" /></td>
          </tr>))}
        </tbody>
      </table></div>
      <Notes of={items.flatMap((h) => [h.units, h.price, h.value_inr, h.cost_inr, h.unrealised_inr, h.unrealised_pct])} />
    </>
  );
}
