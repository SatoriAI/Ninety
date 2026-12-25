/** How soon after a press elsewhere a press is taken for the rest of the same gesture. */
const SAME_GESTURE_MS = 500;

type Press = { target: EventTarget | null; at: number };

/** The last press on the page, and those that began just before it. */
let presses: Press[] = [];

/**
 * Called once, when the app starts: the press that opens a screen comes before anything on that
 * screen could listen. A phone has no document, and there no press is taken for the rest of another.
 */
export function rememberPresses(): void {
  if (typeof document === 'undefined') return;
  document.addEventListener('pointerdown', remember, true);
}

function remember({ target, timeStamp: at }: Event): void {
  presses = [...presses.filter((press) => at - press.at < SAME_GESTURE_MS), { target, at }];
}

/** Whether the last press began right after one outside `element`. */
export function beganRightAfterAnother(element: object | null): boolean {
  return presses.some(({ target }) => !isInside(element, target));
}

function isInside(element: object | null, target: EventTarget | null): boolean {
  return element instanceof Node && target instanceof Node && element.contains(target);
}
