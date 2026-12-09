// The goal-mode tools for Pi: measure, submit and watch. Each one only forwards to the PWS harness that
// started Pi (http://127.0.0.1:$PWS_GOAL_PORT, header x-goal-token: $PWS_GOAL_TOKEN) and returns
// the text the harness answers with. The harness does the work: see pws/goal.py.
// Loaded alone (`pi --no-extensions -e goal_tools.ts`); it imports nothing but node's http module.
// The tools are sequential: Pi runs the tool calls of one message in parallel unless a tool says otherwise, and a
// shell command must not run on the agent's clock while a measure in the same message has that clock paused.
import http from "node:http";

const PORT = Number(process.env.PWS_GOAL_PORT || 0);
const TOKEN = process.env.PWS_GOAL_TOKEN || "";

function ask(path: string, body: object, signal?: AbortSignal): Promise<string> {
  return new Promise((resolve) => {
    const data = JSON.stringify(body);
    const req = http.request(
      {
        host: "127.0.0.1", port: PORT, path, method: "POST",
        headers: { "content-type": "application/json", "content-length": Buffer.byteLength(data), "x-goal-token": TOKEN },
      },
      (res) => {
        let out = "";
        res.setEncoding("utf8");
        res.on("data", (chunk) => (out += chunk));
        res.on("end", () => resolve(out));
      },
    );
    req.setTimeout(0); // one measurement can take many minutes
    req.on("error", (e) => resolve(`tool error: ${String(e)}`));
    signal?.addEventListener("abort", () => req.destroy(new Error("aborted")));
    req.end(data);
  });
}

const reply = (text: string) => ({ content: [{ type: "text", text }], details: {} });
const NO_ARGS = { type: "object", properties: {}, additionalProperties: false };

export default function (pi: any) {
  pi.registerTool({
    name: "measure",
    label: "Measure",
    description: "Judge the scored files as they are now against the original code and save the result as a numbered snapshot.",
    parameters: NO_ARGS,
    executionMode: "sequential",
    async execute(_id: string, _params: any, signal?: AbortSignal) {
      return reply(await ask("/measure", {}, signal));
    },
  });
  pi.registerTool({
    name: "submit",
    label: "Submit",
    description: "Make one measured snapshot your answer; the newest accepted submit is the one that counts.",
    parameters: {
      type: "object",
      properties: { snapshot: { type: "integer", description: "A snapshot number given by measure" } },
      required: ["snapshot"],
      additionalProperties: false,
    },
    executionMode: "sequential",
    async execute(_id: string, params: any, signal?: AbortSignal) {
      return reply(await ask("/submit", { snapshot: params?.snapshot }, signal));
    },
  });
  pi.registerTool({
    name: "watch",
    label: "Watch",
    description: "Report the time and money used so far and what is left of the budget.",
    parameters: NO_ARGS,
    executionMode: "sequential",
    async execute(_id: string, _params: any, signal?: AbortSignal) {
      return reply(await ask("/watch", {}, signal));
    },
  });
}
