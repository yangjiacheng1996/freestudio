import type { ReactElement, ReactNode } from "react";
import { createPortal } from "react-dom";

interface ModalProps {
  title: string;
  children: ReactNode;
  onClose?: () => void;
  wide?: boolean;
  xwide?: boolean;
  fullscreen?: boolean;
  backLabel?: string;
}

export function Modal({
  title,
  children,
  onClose,
  wide = false,
  xwide = false,
  fullscreen = false,
  backLabel = "返回",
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
          <div className="modal-header-left">
            {fullscreen && onClose ? (
              <button
                type="button"
                className="modal-back-button"
                onClick={onClose}
                aria-label={backLabel}
                title={backLabel}
              >
                <span className="modal-back-arrow" aria-hidden="true">
                  ←
                </span>
                <span>{backLabel}</span>
              </button>
            ) : null}
            <h2>{title}</h2>
          </div>
          {onClose ? (
            <button
              type="button"
              className="icon-button"
              onClick={onClose}
              aria-label={fullscreen ? "关闭编辑页面" : "关闭"}
            >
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
