# Supercedric Prototype

- **Clarify the outcome.** Read the relevant project context first. For substantial features, agree on what users should be able to do and how to check it. Break multi-step work into steps with a concrete check for each.
- **Keep changes focused.** Reuse existing patterns and preserve behavior outside the requested scope. Make routine, reversible decisions independently. Discuss choices that materially affect scope, architecture, or user experience before implementing them.
- **Investigate before fixing.** Reproduce the problem when possible and trace the failure to its source. When the cause is unclear, test one hypothesis at a time.
- **Test behavior changes.** When a change needs a new automated test, run it before implementing the change and confirm it fails for the expected reason. After implementing, confirm the test passes. Use a repeatable manual check when automated coverage is impractical.
- **Review the diff.** Compare the changes with the task requirements, check for regressions and unrelated edits, and fix issues introduced by the change.
- **Verify before calling it done.** Run the relevant checks after the last change that affects them. Read the results and report what passed, what failed, and any gaps in verification.

Adapted from [Superpowers](https://github.com/obra/superpowers#the-basic-workflow).
