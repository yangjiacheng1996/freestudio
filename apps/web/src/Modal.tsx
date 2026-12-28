import type { ReactElement, ReactNode } from "react";
import { createPortal } from "react-dom";

interface ModalProps {
  title: string;
  children: ReactNode;
  onClose?: () => void;
  wide?: boolean;
  xwide?: boolean;
  fullscreen?: boolean;
}

export function Modal({
  title,
  children,
  onClose,
  wide = false,
  xwide = false,
  fullscreen = false,
}: ModalProps): ReactElement {
  const className = fullscreen
    ? "modal-card modal-card-fullscreen"
    : xwide
      ? "modal-card modal-card-xwide"
      : wide
        ? "modal-card modal-card-wide"
        : "modal-card";
  return createPortal(
    <div
      className={fullscreen ? "modal-backdrop modal-backdrop-fullscreen" : "modal-backdrop"}
      role="presentation"
    >
      <div
        className={className}
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        <div className="modal-header">
          <h2>{title}</h2>
          {onClose ? (
            <button type="button" className="icon-button" onClick={onClose} aria-label="关闭">
              ×
            </button>
          ) : null}
        </div>
        {children}
      </div>
    </div>,
    document.body,
  );
}
