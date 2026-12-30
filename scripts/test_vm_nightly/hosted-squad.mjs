import { execFile, spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { linkOwnerAccount, ownerRoster } from "./squad-owner.mjs";

export function desktop(session) {
  const { context, actors } = session;
  let child;
  let closed;
  let panel;
  let pending;
  async function act(button, notice) {
    await panel.getByRole("button", { name: button, exact: true }).click();
    await panel.getByText(notice, { exact: true }).waitFor();
  }
  return {
    async linkOwner(scope) {
      panel = this.page.getByRole("region", { name: "Agent access", exact: true });
      return linkOwnerAccount(this.page, panel, scope.owner, session.api);
    },
    async enrollVisor(scope) {
      const { agent, botId } = await session.prepareAgent(scope);
      await panel.getByLabel("Agent SEA public key", { exact: true }).fill(agent);
      await panel.getByLabel("Bot ID", { exact: true }).fill(botId);
      if ((await session.activeGrants(scope, agent)).length) throw Error();
      pending = { agent, botId };
      await act("Approve agent", "Agent approved.");
      const grants = await session.activeGrants(scope, agent);
      if (grants.length !== 1 || !grants[0].id) throw Error();
      pending.delegationId = grants[0].id;
      await act("Bind bot", "Bot binding saved.");
      return pending;
    },
    async delegate(scope, agent, prompt = "Reply with the word ready. Do not modify files.") {
      const assignment = await session.assignment(scope, agent);
      await panel.getByText("Delegate a local task", { exact: true }).click();
      for (const [label, value] of Object.entries({
        "Device ID": assignment.device, "Assignment ID": assignment.id,
        "Visor session ID": assignment.session, "Workspace path": assignment.workspace,
        "Model destination": assignment.destination, "Maximum output tokens": "32",
        "Task instructions": prompt,
      })) await panel.getByLabel(label, { exact: true }).fill(value);
      const target = session.api + "/api/v1/hypermesh/bots/" + agent.botId + "/forum/tasks";
      const [response] = await Promise.all([
        this.page.waitForResponse(r => r.url() === target && r.request().method() === "POST"),
        panel.getByRole("button", { name: "Delegate task", exact: true }).click(),
      ]);
      if (!response.ok()) throw Error();
      const task = taskReceipt(scope, agent, assignment,
        response.request().postDataJSON(), await response.json());
      await panel.getByText("Activity " + task.taskId.slice(-12) + " · Requested running",
        { exact: true }).waitFor();
      return task;
    },
    async revokeCreatedDelegation(scope) {
      if (!pending) return;
      const grants = await session.activeGrants(scope, pending.agent);
      if (!grants.length && !pending.delegationId) {
        return session.reconcileApproval(scope, pending.agent);
      }
      if (grants.length !== 1 || (pending.delegationId && grants[0].id !== pending.delegationId) ||
          await panel.getByLabel("Agent SEA public key").inputValue() !== pending.agent) throw Error();
      await act("Revoke agent", "Agent access revoked.");
      if ((await session.activeGrants(scope, pending.agent)).length) throw Error();
    },
    conductorExecution: (...args) => session.conductorExecution(...args),
    modelResult: (...args) => session.modelResult(...args),
    resumeOwnerTask: (...args) => session.resumeOwnerTask(...args),
    visibleOwnerResult: (...args) => session.visibleOwnerResult(...args),
    probeRevokedAgent: (...args) => session.probeRevokedAgent(...args),
    async openOwnerSession(scope, agent, task) {
      const data = await session.assignmentGrant(scope, agent, task);
      if (data.owner !== scope.owner || data.grant.request.forum_id !== scope.forum ||
          data.grant.request.source_task_id !== task.sourceTaskId ||
          data.grant.task_id !== task.taskId) throw Error();
      child = spawn("/usr/bin/python3", [
        fileURLToPath(new URL("./visor_session.py", import.meta.url)),
      ], { stdio: ["pipe", "pipe", "ignore"] });
      closed = new Promise(resolve => child.once("close", resolve));
      await new Promise((resolve, reject) => {
        const timer = setTimeout(reject, 15000);
        timer.unref();
        child.on("error", reject);
        child.stdin.on("error", reject);
        closed.then(() => reject(Error()));
        child.stdout.once("data", line => {
          clearTimeout(timer);
          if (line.toString() === "ready\n") resolve();
          else reject(Error());
        });
        child.stdin.write(JSON.stringify(data) + "\n");
      });
    },
    async close() {
      try {
        if (child) {
          child.stdin.end();
          const timer = setTimeout(() => child.kill(), 15000);
          timer.unref();
          if (await closed !== 0) throw Error();
          clearTimeout(timer);
        }
      } finally {
        await session.close();
      }
    },
    async createAndVerifyRoster() {
      const { page, scope } = await ownerRoster(context, actors);
      this.page = page;
      return scope;
    },
    async approveDialog(activity) {
      if (!/^[a-f0-9]{12}$/.test(activity)) throw Error();
      await promisify(execFile)("/usr/bin/python3", [
        fileURLToPath(new URL("./zenity_status.py", import.meta.url)), activity, "/opt/spanopticon/test-journeys/owner.py",
      ], { timeout: 6000 });
    },
  };
}

export function taskReceipt(scope, agent, assignment, sent, result) {
  if (result.version !== 1 || result.desired !== "running" || result.bot_id !== agent.botId ||
      result.tenant_id !== assignment.tenant || result.assignment_id !== assignment.id ||
      result.session_id !== assignment.session || result.forum?.id !== scope.forum ||
      result.forum.principal !== agent.agent || result.forum.kind !== "local" ||
      !sent.source_task_id || sent.source_task_id !== result.forum.source_task_id ||
      sent.delegation_id !== agent.delegationId || sent.forum_id !== scope.forum ||
      !result.task_id) throw Error();
  return { taskId: result.task_id, sourceTaskId: sent.source_task_id, forum: result.forum.id,
    assignmentId: result.assignment_id, delegationId: sent.delegation_id, botId: result.bot_id };
}
