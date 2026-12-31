const http = require("node:http");

const port = 19092;
let callCount = 0;
let scenario = "normal";

function send(response, status, payload) {
  if (response.destroyed) {
    return;
  }
  const body = JSON.stringify(payload);
  response.writeHead(status, { "Content-Type": "application/json", "Content-Length": Buffer.byteLength(body) });
  response.end(body);
}

function finalText(text) {
  return {
    id: "chatcmpl-e2e",
    object: "chat.completion",
    created: Math.floor(Date.now() / 1000),
    model: "e2e-model",
    choices: [{ index: 0, message: { role: "assistant", content: text }, finish_reason: "stop" }],
    usage: { prompt_tokens: 1, completion_tokens: 1, total_tokens: 2 },
  };
}

function toolCall(name, args, id) {
  return {
    id: "chatcmpl-e2e",
    object: "chat.completion",
    created: Math.floor(Date.now() / 1000),
    model: "e2e-model",
    choices: [
      {
        index: 0,
        message: {
          role: "assistant",
          content: "",
          tool_calls: [{ id, type: "function", function: { name, arguments: JSON.stringify(args) } }],
        },
        finish_reason: "tool_calls",
      },
    ],
    usage: { prompt_tokens: 1, completion_tokens: 1, total_tokens: 2 },
  };
}

const server = http.createServer((request, response) => {
  if (request.method === "POST" && request.url === "/reset") {
    callCount = 0;
    scenario = "normal";
    send(response, 200, { ok: true });
    return;
  }
  if (request.method === "GET" && request.url === "/v1/models") {
    send(response, 200, { data: [{ id: "e2e-model", object: "model" }] });
    return;
  }
  if (request.method !== "POST" || request.url !== "/v1/chat/completions") {
    send(response, 404, { error: { message: "not found" } });
    return;
  }
  let body = "";
  request.on("data", (chunk) => {
    body += chunk;
  });
  request.on("end", async () => {
    let payload = {};
    try {
      payload = JSON.parse(body || "{}");
    } catch {
      send(response, 400, { error: { message: "invalid JSON" } });
      return;
    }
    const messages = Array.isArray(payload.messages) ? payload.messages : [];
    const latestUser = [...messages].reverse().find((message) => message.role === "user");
    const content = String(latestUser?.content || "");
    console.log(`E2E model scenario=${scenario} call=${callCount + 1} content=${content.slice(0, 100)}`);
    if (content.startsWith("Summarize the user's request as a short conversation title")) {
      send(response, 200, finalText("E2E Session"));
      return;
    }
    if (content.includes("strict goal reviewer")) {
      send(response, 200, finalText("DONE"));
      return;
    }
    if (content.includes("child task")) {
      send(response, 200, finalText("child completed"));
      return;
    }
    const nextScenario = content.includes("subagent")
      ? "subagent"
      : content.includes("approval")
        ? "approval"
        : content.includes("recover")
          ? "recover"
          : "normal";
    if (nextScenario !== scenario) {
      scenario = nextScenario;
      callCount = 0;
    }
    callCount += 1;
    const callId = `call_${scenario}_${callCount}`;
    if (scenario === "subagent") {
      if (callCount === 1) {
        send(
          response,
          200,
          toolCall(
            "subagent",
            { agent: "general", description: "E2E child", prompt: "child task" },
            callId,
          ),
        );
      } else {
        send(response, 200, finalText("subagent completed"));
      }
      return;
    }
    if (scenario === "approval") {
      if (callCount === 1) {
        send(
          response,
          200,
          toolCall(
            "run_command",
            { command: process.platform === "win32" ? "del hello.txt" : "rm -f hello.txt" },
            callId,
          ),
        );
      } else {
        send(response, 200, finalText("approval completed"));
      }
      return;
    }
    if (callCount === 1) {
      send(response, 200, toolCall("write_file", { path: "hello.txt", content: "hello from e2e" }, callId));
      return;
    }
    if (callCount === 2) {
      send(
        response,
        200,
        toolCall(
          "run_command",
          { command: process.platform === "win32" ? "type hello.txt" : "cat hello.txt" },
          callId,
        ),
      );
      return;
    }
    if (scenario === "recover") {
      await new Promise((resolve) => setTimeout(resolve, 5000));
      send(response, 200, finalText("recovery completed"));
      return;
    }
    send(response, 200, finalText("coding completed"));
  });
});

server.listen(port, "127.0.0.1", () => {
  console.log(`E2E fake model listening on ${port}`);
});
