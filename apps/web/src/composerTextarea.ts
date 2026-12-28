export const COMPOSER_MAX_LINES = 8;

export function composerMaxHeight(
  lineHeight: number,
  verticalPadding: number,
  verticalBorder: number,
): number {
  return lineHeight * COMPOSER_MAX_LINES + verticalPadding + verticalBorder;
}

export function resizeComposerTextarea(textarea: HTMLTextAreaElement | null): void {
  if (!textarea) {
    return;
  }
  textarea.style.height = "auto";
  const style = window.getComputedStyle(textarea);
  const fontSize = Number.parseFloat(style.fontSize) || 16;
  const lineHeight = Number.parseFloat(style.lineHeight) || fontSize * 1.5;
  const verticalPadding =
    (Number.parseFloat(style.paddingTop) || 0) +
    (Number.parseFloat(style.paddingBottom) || 0);
  const verticalBorder =
    (Number.parseFloat(style.borderTopWidth) || 0) +
    (Number.parseFloat(style.borderBottomWidth) || 0);
  const maxHeight = composerMaxHeight(lineHeight, verticalPadding, verticalBorder);
  const contentHeight = textarea.scrollHeight + verticalBorder;
  textarea.style.height = `${Math.min(contentHeight, maxHeight)}px`;
  textarea.style.overflowY = contentHeight > maxHeight + 0.5 ? "auto" : "hidden";
}
