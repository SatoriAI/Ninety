/** Moves the focus and nothing else: a page that scrolls puts another control under the pointer. */
export function focusInPlace(element: object | null): void {
  if (typeof HTMLElement === 'undefined' || !(element instanceof HTMLElement)) return;
  element.focus({ preventScroll: true });
}
