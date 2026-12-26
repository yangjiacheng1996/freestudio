import type { ReactElement } from "react";

import { Modal } from "./Modal";

interface AlertModalProps {
  message: string;
  onClose: () => void;
}

export function AlertModal({ message, onClose }: AlertModalProps): ReactElement {
  return (
    <Modal title="提示" onClose={onClose}>
      <p className="modal-message">{message}</p>
      <div className="modal-actions">
        <button type="button" onClick={onClose}>
          知道了
        </button>
      </div>
    </Modal>
  );
}
