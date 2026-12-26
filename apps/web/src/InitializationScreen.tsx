import { useEffect, useState, type ReactElement } from "react";

const TIPS = [
  "正在准备本地智能体运行时，首次启动可能需要几秒钟",
  "所有数据保存在你的本地存储目录中",
  "运行时会自动检测空闲端口并写入实例配置",
  "连接使用实例 UUID 与本地令牌进行安全校验",
];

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
  const [tipIndex, setTipIndex] = useState(0);

  useEffect(() => {
    const timer = window.setInterval(() => {
      setTipIndex((current) => (current + 1) % TIPS.length);
    }, 2600);
    return () => window.clearInterval(timer);
  }, []);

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
            <p className="init-tip">{TIPS[tipIndex]}</p>
          </>
        )}
      </div>
    </div>
  );
}
