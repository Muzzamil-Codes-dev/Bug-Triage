export const ANNOUNCER_ID = "announcer";

/** Say something politely to screen readers without moving focus. */
export function announce(message) {
  const region = document.getElementById(ANNOUNCER_ID);
  if (region) region.textContent = message;
}
