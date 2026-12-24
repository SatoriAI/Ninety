/** Moves the focus and the top of the screen to an element. A phone has no document to scroll. */
export function showAtTop(element: object | null): void {
  if (typeof HTMLElement === 'undefined' || !(element instanceof HTMLElement)) return;
  element.focus({ preventScroll: true });
  element.scrollIntoView({ block: 'start' });
}
