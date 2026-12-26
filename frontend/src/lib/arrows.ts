import type { KeyboardEvent } from "react";

/** Arrow keys, Home and End for a row of tabs or choices. With `choose`, moving also selects, as long as that is cheap and keeps the focus. */
export const arrows = (choose = true) => (e: KeyboardEvent<HTMLElement>) => {
  const items = [...e.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"], [role="radio"]')].filter((x) => !x.disabled);
  const at = items.indexOf(document.activeElement as HTMLButtonElement), last = items.length - 1;
  if (at < 0) return;
  const to = { ArrowRight: at === last ? 0 : at + 1, ArrowLeft: at === 0 ? last : at - 1, Home: 0, End: last }[e.key];
  if (to === undefined) return;
  e.preventDefault();
  items[to]!.focus();
  if (choose) items[to]!.click();
};
