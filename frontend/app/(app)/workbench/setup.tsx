import { Snippet } from "@/components/copy";
import { Plate } from "@/components/ui";
import type { Workbench } from "@/types/workbench";

const REPO = "blazingarrows1525/opsweave";
const INSTALL = `uv tool install git+https://github.com/${REPO}`;

const workflow = (action: string, inputs: string[]) => `name: ${action}
on: pull_request
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: astral-sh/setup-uv@v7
      - run: ${INSTALL}
      # a step of your own that saves the recordings goes here
      - uses: ${REPO}/.github/actions/${action}@main
        with:
${inputs.map((line) => `          ${line}`).join("\n")}`;

const MCP = `{
  "mcpServers": {
    "opsweave": {
      "command": "opsweave",
      "args": ["mcp"]
    }
  }
}`;

/** The tools of `opsweave mcp`, see `mcp/server.py`. */
const TOOLS = [
  ["opsweave_diff_window", "Compare a system before and after"],
  ["opsweave_check_silence", "Find a service that stopped sending"],
  ["opsweave_investigate_snapshot", "Rank the services behind an incident"],
  ["opsweave_verify_report", "Check a report against a recording"],
  ["opsweave_doctor", "Find gaps in the telemetry"],
  ["opsweave_find_similar", "Look up past incidents that looked alike"],
];

export function Setup({ commands }: { commands: Workbench["commands"] }) {
  return (
    <div className="grid items-start gap-8 xl:grid-cols-2 [&>*]:min-w-0">
      <Plate title="In a terminal" note="It reads files, or Prometheus, Loki, Tempo and Jaeger. It never writes to them.">
        <div className="space-y-6">
          <Snippet title="Install it" what="the command that installs it" text={INSTALL}>
            Needs uv, which also brings the right version of Python.
          </Snippet>
          <Snippet title="Compare a release" what="the command that compares a release" text={commands.diff_files}>
            Add --mode strict for fewer false alarms, or --strict-baseline to refuse less than ten minutes of baseline.
          </Snippet>
          <Snippet title="Check a draft" what="the command that checks a draft" text={commands.verify} />
          <Snippet title="Set the limits from your own healthy days" what="the command that sets the limits" text={commands.calibrate}>
            The built-in limits come from benchmark recordings. Your system has its own noise.
          </Snippet>
          <Snippet title="Compare with your own limits" what="the command that uses your limits" text={commands.calibrated} />
        </div>
      </Plate>
      <Plate title="For an AI assistant" note="Gives Claude Code, Cursor or another MCP client six tools that only read.">
        <Snippet title="Settings for the client" what="the settings for an MCP client" text={MCP} />
        <dl className="mt-5 space-y-2.5">
          {TOOLS.map(([name, does]) => (
            <div key={name}>
              <dt className="font-mono text-[0.82rem] text-ops-lamp [overflow-wrap:anywhere]">{name}</dt>
              <dd className="text-[0.93rem] text-ops-muted">{does}</dd>
            </div>
          ))}
        </dl>
      </Plate>
      <Plate title="In a pull request" note="Two GitHub Actions. Each writes its result into the summary of the run and stops the run if the check fails." className="xl:col-span-2">
        <div className="grid items-start gap-x-8 gap-y-6 xl:grid-cols-2 [&>*]:min-w-0">
          <Snippet
            title="Compare a release"
            what="the workflow that compares a release"
            text={workflow("opsweave-diff", ["before-metrics: before/metrics.csv", "after-metrics: after/metrics.csv", "before-logs: before/logs.jsonl", "after-logs: after/logs.jsonl", "before-traces: before/traces.csv", "after-traces: after/traces.csv"])}
          >
            It uses the balanced setting.
          </Snippet>
          <Snippet
            title="Check a postmortem"
            what="the workflow that checks a postmortem"
            text={workflow("opsweave-verify", ["draft: postmortem.md", "metrics: metrics.csv", "logs: logs.jsonl", "traces: traces.csv", 'split-time: "1766600000"'])}
          />
        </div>
      </Plate>
    </div>
  );
}
