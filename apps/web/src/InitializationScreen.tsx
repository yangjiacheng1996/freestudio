import type { ReactElement } from "react";

const INIT_TIP = "正在准备本地智能体运行时，首次启动可能需要几秒钟";

interface InitializationScreenProps {
  phase: string;
  error: string | null;
  onRetry: () => void;
}

export function InitializationScreen({
  phase,
  error,
  onRetry,
}: InitializationScreenProps): ReactElement {
  return (
    <div className="init-screen">
      <div className="init-card">
        <div className={error ? "init-logo failed" : "init-logo"}>
          <span>fs</span>
        </div>
        <h1>freestudio</h1>
        {error ? (
          <>
            <p className="init-title">初始化遇到问题</p>
            <p className="error init-error">{error}</p>
            <button type="button" onClick={onRetry}>
              重试初始化
            </button>
          </>
        ) : (
          <>
            <p className="init-title">正在初始化应用</p>
            <p className="init-phase">{phase}</p>
            <div className="init-progress" aria-hidden="true">
              <div className="init-progress-bar" />
            </div>
            <p className="init-tip">{INIT_TIP}</p>
          </>
        )}
      </div>
    </div>
  );
}
