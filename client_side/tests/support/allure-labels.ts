/** The Allure labels of one spec file (RULES §10.3). */
interface SpecFileLabels {
  feature: string;
  /** The PRD ids when they apply, otherwise the document rule. */
  stories: string[];
}

/**
 * The feature and the stories of every Playwright spec file that writes
 * Allure results. The key is the path from `tests/`. A unit test fails when
 * a spec file is missing here, a line has no file, or a story is in no
 * document. `web_app` is the shared look and frame of all pages.
 */
export const labelsBySpecFile: Record<string, SpecFileLabels> = {
  "e2e/accent-word.spec.ts": { feature: "web_app", stories: ["MEMORY D-324"] },
  "e2e/accessibility.spec.ts": {
    feature: "web_app",
    stories: ["UI_DESIGN §12"],
  },
  "e2e/admin-authorities.spec.ts": {
    feature: "authorities",
    stories: ["AD-01"],
  },
  "e2e/admin-gate-page.spec.ts": { feature: "admin", stories: ["AD-12"] },
  "e2e/admin-knowledge-sources.spec.ts": {
    feature: "knowledge",
    stories: ["AD-02", "AD-03", "AD-04", "AD-05"],
  },
  "e2e/admin-layout.spec.ts": { feature: "admin", stories: ["AD-12"] },
  "e2e/admin-lists.spec.ts": {
    feature: "admin",
    stories: ["AD-08", "AD-09", "AD-13"],
  },
  "e2e/admin-mcp-tokens.spec.ts": { feature: "mcp_access", stories: ["AD-14"] },
  "e2e/admin-two-factor-gate.spec.ts": { feature: "admin", stories: ["AD-12"] },
  "e2e/aurora-field.spec.ts": { feature: "web_app", stories: ["UI_DESIGN §12"] },
  "e2e/auth-time-limit.spec.ts": {
    feature: "users",
    stories: ["SECURITY §4.2"],
  },
  "e2e/case-lookup.spec.ts": { feature: "cases", stories: ["C-02", "C-03"] },
  "e2e/complete-profile-page.spec.ts": { feature: "users", stories: ["A-09"] },
  "e2e/data-export.spec.ts": { feature: "users", stories: ["H-06"] },
  "e2e/design-system.spec.ts": { feature: "web_app", stories: ["UI_DESIGN §9"] },
  "e2e/error-summary-bullets.spec.ts": {
    feature: "web_app",
    stories: ["UI_DESIGN §11"],
  },
  "e2e/field-structure.spec.ts": {
    feature: "web_app",
    stories: ["UI_DESIGN §11"],
  },
  "e2e/fonts.spec.ts": { feature: "web_app", stories: ["UI_DESIGN §16"] },
  "e2e/form-pages.spec.ts": { feature: "web_app", stories: ["UI_DESIGN §11"] },
  "e2e/guard-self-test.spec.ts": { feature: "web_app", stories: ["RULES §10.2"] },
  "e2e/home-page.spec.ts": { feature: "web_app", stories: ["SCREENS S-09"] },
  "e2e/letter-history.spec.ts": { feature: "letters", stories: ["H-01"] },
  "e2e/loading-texts.spec.ts": { feature: "web_app", stories: ["UI_DESIGN §10"] },
  "e2e/login-error-summary.spec.ts": {
    feature: "users",
    stories: ["UI_DESIGN §11"],
  },
  "e2e/login-page.spec.ts": { feature: "users", stories: ["A-01"] },
  "e2e/logout-requests.spec.ts": { feature: "users", stories: ["A-01"] },
  "e2e/logout.spec.ts": { feature: "users", stories: ["A-01"] },
  "e2e/mock-probes.spec.ts": { feature: "web_app", stories: ["RULES §10.2"] },
  "e2e/not-found-page.spec.ts": { feature: "web_app", stories: ["SCREENS S-25"] },
  "e2e/page-titles.spec.ts": { feature: "web_app", stories: ["SCREENS §2.5"] },
  "e2e/profile-page.spec.ts": { feature: "users", stories: ["A-04"] },
  "e2e/profile-security.spec.ts": { feature: "users", stories: ["A-03"] },
  "e2e/push-devices.spec.ts": {
    feature: "notifications",
    stories: ["N-02", "P-03"],
  },
  "e2e/read-only-banner.spec.ts": { feature: "billing", stories: ["B-09"] },
  "e2e/register-page.spec.ts": { feature: "users", stories: ["A-01", "A-06"] },
  "e2e/reminder-settings.spec.ts": {
    feature: "notifications",
    stories: ["N-03"],
  },
  "e2e/reset-password-page.spec.ts": { feature: "users", stories: ["A-02"] },
  "e2e/session-end.spec.ts": { feature: "users", stories: ["SECURITY §4.2"] },
  "e2e/site-footer.spec.ts": { feature: "web_app", stories: ["SCREENS §2.1"] },
  "e2e/site-header.spec.ts": { feature: "web_app", stories: ["SCREENS §2.1"] },
  "e2e/submit-button-press.spec.ts": {
    feature: "web_app",
    stories: ["UI_DESIGN §11"],
  },
  "e2e/subscription-page.spec.ts": {
    feature: "billing",
    stories: ["B-02", "B-07", "B-08", "B-09"],
  },
  "e2e/theme-switch.spec.ts": { feature: "web_app", stories: ["UI_DESIGN §3"] },
  "e2e/two-factor.spec.ts": { feature: "users", stories: ["A-03"] },
  "e2e/upload-editing.spec.ts": {
    feature: "letters",
    stories: ["U-05", "U-06", "U-07"],
  },
  "e2e/upload-page.spec.ts": {
    feature: "letters",
    stories: ["U-01", "U-02", "U-03", "U-04", "U-05", "U-08", "U-09"],
  },
  "e2e/upload-sending.spec.ts": {
    feature: "letters",
    stories: ["U-09", "B-07"],
  },
  "e2e/user-navigation.spec.ts": {
    feature: "web_app",
    stories: ["SCREENS §2.1"],
  },
  "e2e/verify-code-page.spec.ts": { feature: "users", stories: ["A-08"] },
  "full-stack/account.spec.ts": {
    feature: "users",
    stories: ["A-01", "A-07", "A-08", "A-09", "B-01"],
  },
  "full-stack/reminders.spec.ts": {
    feature: "notifications",
    stories: ["N-02", "N-03", "P-03"],
  },
};
