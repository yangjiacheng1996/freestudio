import type { ReactElement } from "react";

import { Modal } from "./Modal";

export interface TestResultData {
  modelName: string;
  ok: boolean;
  latencyMs: number;
  statusCode: number | null;
  message: string;
}

interface TestResultModalProps {
  result: TestResultData;
  onClose: () => void;
}

export function TestResultModal({ result, onClose }: TestResultModalProps): ReactElement {
  return (
    <Modal title="测试连接结果" onClose={onClose}>
      <div className={result.ok ? "test-result ok" : "test-result failed"}>
        <strong>{result.ok ? "连接成功" : "连接失败"}</strong>
        <p>模型：{result.modelName}</p>
        <p>
          耗时：{result.latencyMs} ms
          {result.statusCode !== null ? ` · HTTP ${result.statusCode}` : ""}
        </p>
        <p className="test-result-message">{result.message}</p>
      </div>
      <div className="modal-actions">
        <button type="button" onClick={onClose}>
          关闭
        </button>
      </div>
    </Modal>
  );
}
