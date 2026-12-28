import { execFile, spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { ownerRoster } from "./squad-owner.mjs";

export function desktop(session) {
  const { browser, actors, host } = session;
  let child;
  let closed;
  return {
    async linkOwner(scope) {
      return session.linkOwner(this.page, scope);
    },
    async enrollVisor(scope) {
      const { agent, botId } = await session.prepareAgent(scope);
      const panel = this.page.getByRole("region", { name: "Squad agent enrollment", exact: true });
      await panel.getByLabel("Agent public key for " + scope.label, { exact: true }).fill(agent);
      await panel.getByRole("button", { name: "Admit contributor for 24 hours" }).click();
      await panel.getByText("Contributor admitted for 24 hours.", { exact: true }).waitFor();
      await panel.getByRole("button", { name: "Approve for 24 hours" }).click();
      const grant = panel.getByRole("listitem").filter({
        has: this.page.getByText(agent + " · active", { exact: true }),
      });
      const delegationId = (await grant.locator("code").innerText()).trim();
      await session.verifyGrant(scope, agent, delegationId);
      return { agent, botId, delegationId };
    },
    delegate(scope, agent) {
      return session.delegate(this.page, scope, agent);
    },
    revokeCreatedDelegation(scope) {
      return session.revokeCreatedDelegation(this.page, scope);
    },
    async openOwnerSession(scope, agent, task) {
      const data = await session.assignmentGrant(scope, agent, task);
      if (data.owner !== scope.owner || data.grant.request.forum_id !== scope.forum ||
          data.grant.request.source_task_id !== task.sourceTaskId ||
          data.grant.task_id !== task.taskId) throw Error();
      child = spawn("/usr/bin/python3", [
        fileURLToPath(new URL("./visor_session.py", import.meta.url)), host,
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
      const { page, scope } = await ownerRoster(browser, actors);
      this.page = page;
      return scope;
    },
    async approveDialog(activity) {
      if (!/^[a-f0-9]{12}$/.test(activity)) throw Error();
      await promisify(execFile)("/usr/bin/python3", [
        fileURLToPath(new URL("./zenity_status.py", import.meta.url)), activity, host,
      ], { timeout: 6000 });
    },
  };
}
