<img src="assets/icon.svg" width="64" height="64" alt="">

# dependabot-settler

Created in [T3 Code](https://t3.codes).

A GitHub Action that settles Dependabot PRs for you. Each run sweeps every open one: asks for a rebase on conflicts, waits for checks, then approves and squash-merges. It runs on new PRs, daily and on demand. See [docs/flow.puml](docs/flow.puml).

Updates to the settler itself, major bumps, refused merges and anything the AI review flags are left open with a comment explaining why. PRs with failing checks are left open; the job fails only if a PR cannot be processed.

PRs that are behind but conflict-free are merged without a rebase, so their checks may have run against an older base.

## Setup per repo

1. Copy [examples/dependabot-settler.yml](examples/dependabot-settler.yml) to `.github/workflows/`, replacing `COMMIT_SHA` with the full SHA of a reviewed commit.
2. AI review is off by default. `ai-review: "true"` uses GitHub Models (also grant `models: read`); PRs stay open if it is unavailable.
3. Dependabot ignores `@dependabot rebase` from bot accounts, so add a `DEPENDABOT_REBASE_TOKEN` Actions secret that acts as you: either a fine-grained PAT with Pull requests: read and write, or a user access token from a GitHub App with only that permission, installed on the repo, with device flow enabled and "Expire user authorization tokens" off.
4. Repo settings: Actions → Workflow permissions → tick "Allow GitHub Actions to create and approve pull requests" (otherwise approval is skipped and the merge still happens).
5. Optional, to merge past branch rules or merge workflow file changes: [create a GitHub App](https://github.com/settings/apps/new?name=dependabot-settler-merger&url=https://github.com/oliverphardman/dependabot-settler&public=false&webhook_active=false&contents=write&pull_requests=write&workflows=write), install it on the repo, and set the `SETTLER_APP_CLIENT_ID` Actions variable and `SETTLER_APP_PRIVATE_KEY` secret. To bypass a ruleset, add the App to its bypass list as "For pull requests only". Merges by the App trigger `push` workflows.

Public repositories block `pull_request_target` by default. Add an Actions policy (Settings → Actions → Policies) for `dependabot-settler.yml` that allows the `pull_request_target`, `schedule` and `workflow_dispatch` events, with `dependabot[bot]` and yourself as actors.

The workflow uses `pull_request_target` and never checks out PR code, so Dependabot PRs get a write token and secrets safely.

## Tests

```sh
python3 -m unittest
```
