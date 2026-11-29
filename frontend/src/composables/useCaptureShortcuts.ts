import { onBeforeUnmount, onMounted } from 'vue'

import { SHORTCUTS, type ShortcutAction } from '@/constants/shortcuts'

/**
 * Keyboard shortcuts for the Capture screen. Call it from that view only:
 * the listener lives exactly as long as the view is mounted, so the keys do
 * nothing on History or Settings.
 */
/** A handler returns false when the key did nothing, leaving it to the browser and other listeners. */
export function useCaptureShortcuts(handlers: Record<ShortcutAction, () => boolean | void>) {
  function onKeydown(event: KeyboardEvent) {
    if (event.ctrlKey || event.metaKey || event.altKey || event.repeat) return
    if (isTyping(event.target) || document.querySelector(BLOCKING_OVERLAYS)) return
    const shortcut = SHORTCUTS.find((s) => s.keys.includes(event.code))
    if (!shortcut) return
    if (handlers[shortcut.action]() !== false) event.preventDefault()
  }

  onMounted(() => window.addEventListener('keydown', onKeydown))
  onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
}

// Any open dialog, menu or dropdown owns the keyboard, except a dialog marked
// data-capture-shortcuts (the maximized preview), where capturing goes on.
const BLOCKING_OVERLAYS = [
  '[role="dialog"]:not([data-capture-shortcuts])',
  '[role="alertdialog"]',
  '[role="listbox"]',
  '[role="menu"]',
].join(', ')

function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  if (target.isContentEditable) return true
  const tag = target.tagName
  // A focused button would also fire on Space; the shortcut takes over instead of a double shot.
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT'
}
