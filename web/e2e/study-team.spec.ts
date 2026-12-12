import { expect, test, type Page } from "@playwright/test";
import { signInAs } from "./helpers";

test.describe.configure({ mode: "serial" });

async function chooseLipid(page: Page) {
  const select = page.getByLabel("Registry protocol");
  const label = await select.locator("option", { hasText: "CEMR-LIPID" }).first().textContent();
  await select.selectOption({ label: label!.trim() });
}

test("the chief investigator gives the coordinator lipid export rights, then revokes them", async ({ browser }) => {
  const pi = await browser.newPage();
  await signInAs(pi, "PI A", "/study-team");
  await expect(pi.getByRole("heading", { name: "Study team" })).toBeVisible();
  await chooseLipid(pi);
  const team = pi.locator("li", { hasText: "Coordinator A" });
  // a rerun against the same database: clear the membership the last run left
  if (await team.getByRole("button", { name: "revoke" }).isVisible().catch(() => false)) {
    await team.getByRole("button", { name: "revoke" }).click();
    await team.getByLabel("Reason for the change").fill("cleanup before test");
    await team.getByRole("button", { name: "Revoke access" }).click();
    await expect(team).toHaveCount(0);
  }
  await expect(pi.locator("li", { hasText: "PI A" }).getByText("Chief investigator")).toBeVisible();

  await pi.getByRole("button", { name: "Add member" }).click();
  await pi.getByLabel("Person").selectOption({ label: (await pi.getByLabel("Person").locator("option", { hasText: "Coordinator A" }).textContent())!.trim() });
  await pi.getByLabel("Study role").selectOption("data_manager");
  await pi.getByLabel(/May request de-identified exports/).check();
  await pi.getByRole("button", { name: "Add member", exact: true }).last().click();
  await expect(team.getByText("Data manager")).toBeVisible();
  await expect(team.getByText("exports", { exact: true })).toBeVisible();
  await expect(team.getByText(/approved by PI A/)).toBeVisible();

  // the coordinator sees their own access and can now ask for a lipid export
  const rc = await browser.newPage();
  await signInAs(rc, "Coordinator A", "/study-team");
  await chooseLipid(rc);
  await expect(rc.getByText("the chief investigator manages the team")).toBeVisible();
  await expect(rc.locator("li", { hasText: "Coordinator A" }).getByText("exports", { exact: true })).toBeVisible();
  await expect(rc.getByRole("button", { name: "revoke" })).toHaveCount(0);
  await rc.goto("/exports");
  await rc.getByRole("button", { name: "Request export" }).click();
  await chooseLipid(rc);
  await rc.getByLabel("Purpose").fill(`Lipid baseline table ${Date.now()}`);
  await rc.getByLabel("Search variables").fill("sex");
  await rc.getByLabel("Sex", { exact: true }).check();
  await rc.getByRole("button", { name: "Baseline", exact: true }).click();
  await rc.getByRole("button", { name: "Send for approval" }).click();
  await expect(rc.getByText("Sent for approval.")).toBeVisible();

  await team.getByRole("button", { name: "revoke" }).click();
  await team.getByLabel("Reason for the change").fill("left the study team");
  await team.getByRole("button", { name: "Revoke access" }).click();
  await expect(team).toHaveCount(0);
  await pi.getByLabel("Show revoked").check();
  await expect(team.getByText("revoked", { exact: true }).first()).toBeVisible();
});
