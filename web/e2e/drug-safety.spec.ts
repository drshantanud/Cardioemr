import { expect, test } from "@playwright/test";
import { registerPatient, signInAs } from "./helpers";

test.describe.configure({ mode: "serial" });

test("cardiologist records a reaction and adherence beside the medicines", async ({ page }) => {
  await signInAs(page, "Dr A");
  await expect(page.getByRole("heading", { name: "Patients" })).toBeVisible();
  await registerPatient(page, "Kavita");

  await page.getByRole("button", { name: "Add medicine" }).click();
  await page.locator("#drug-search").fill("ramip");
  await page.getByRole("option", { name: /Ramipril/ }).click();
  await page.getByLabel("Strength per tablet (mg)").fill("5");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.locator(".med-item", { hasText: "Ramipril" })).toBeVisible();

  const safety = page.locator("section.card", { has: page.getByRole("heading", { name: "Reactions and adherence" }) });
  await expect(safety.getByText("No active reactions recorded.")).toBeVisible();
  await safety.getByRole("button", { name: "Record reaction" }).click();
  await expect(safety.locator("#adr-course")).toHaveValue(/.+/);
  await safety.getByLabel("Reaction").fill("dry cough");
  await safety.getByLabel("Severity").selectOption("mild");
  await safety.getByLabel("What was done").selectOption("switched");
  await safety.getByLabel("Caused by the drug").selectOption("probable");
  await expect(safety.getByText("This records the reaction only. Change Ramipril itself in the medicines list.")).toBeVisible();
  await safety.locator(".subpanel").getByRole("button", { name: "Record reaction" }).click();
  await expect(safety.getByText("dry cough · switched to another drug · probable cause")).toBeVisible();
  // the medicine shows the reaction
  await expect(page.locator(".med-item", { hasText: "Ramipril" }).first().getByText("reaction", { exact: true })).toBeVisible();

  await safety.getByRole("button", { name: "Record adherence" }).click();
  await safety.getByRole("button", { name: "Partial", exact: true }).click();
  await safety.getByRole("button", { name: "Cost", exact: true }).click();
  await safety.getByRole("button", { name: "Forgets doses" }).click();
  await safety.getByLabel("Notes").fill("misses evening doses");
  await safety.locator(".subpanel").getByRole("button", { name: "Record adherence" }).click();
  await expect(safety.getByText("all medicines · patient says · cost, forgets doses")).toBeVisible();

  await safety.getByRole("button", { name: "Resolved", exact: true }).click();
  await safety.getByLabel("Reason for the change").fill("Cough settled after switching to losartan");
  await safety.getByRole("button", { name: "Mark resolved" }).click();
  await expect(safety.getByText("No active reactions recorded.")).toBeVisible();
  await safety.getByRole("button", { name: "Show 1 resolved" }).click();
  await expect(safety.getByText(/resolved \d/)).toBeVisible();
});

test("an assistant sees reactions and adherence but cannot record them", async ({ page }) => {
  await signInAs(page, "Assistant A");
  await page.getByPlaceholder("Name, patient ID or mobile").fill("Kavita");
  await page.getByRole("row", { name: /Kavita/ }).first().click();
  const safety = page.locator("section.card", { has: page.getByRole("heading", { name: "Reactions and adherence" }) });
  await expect(safety.getByText(/Partial/)).toBeVisible();
  await expect(safety.getByRole("button", { name: "Record reaction" })).toHaveCount(0);
  await expect(safety.getByRole("button", { name: "Record adherence" })).toHaveCount(0);
});
