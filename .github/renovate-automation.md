# Renovate runtime updates

The [Renovate rule](../renovate.json) groups Red Hat rebuilds on `renovate/ubi-rebuilds`. For example, `1.24-6` to `1.24-7` qualifies. A move to `1.25-1` needs review. The group can open on any Renovate scan. Other updates keep their existing schedules. Renovate maintains [dashboard #11](https://github.com/IBM/ibm-developer-java/issues/11) and closes it when the queue clears.

[Runtime images](workflows/runtime.yml) checks the PR author, repository and exact tag edits for this group. Each selected Dockerfile gets a fresh package and a running image.

| Sample | Eligible formats | Smoke check |
| --- | --- | --- |
| Alloy, Java 25 | JVM, legacy JAR and native | Import a local question, verify `/round` and check that pgvector stores a 384-dimensional embedding and the round is encrypted. |
| Regulatory assistant, Java 21 | JVM, legacy JAR and native | Verify the empty question and a chat response through `/copilot` with a local Ollama fixture. |

Both use real pgvector. These checks skip Maven tests, live models and document ingestion. See [Alloy's native build notes](../alloy-pgvector-integration/README.md#creating-a-native-executable) when updating its Java bindings. Other updates, including native micro images, require review.

## Enable in order

1. Merge the preparation PR with auto-merge off. Check the image jobs, **Runtime gate** and **DCO** on the PR and run **Runtime images** on `main`. Manual runs test every supported image.
2. In [Rulesets](https://github.com/IBM/ibm-developer-java/settings/rules), require PRs and up-to-date branches for `main`. Require the observed **Runtime gate** from GitHub Actions and **DCO** from the DCO app. Verify that a broken smoke assertion blocks merging. Keep both bots subject to checks. If approval is required, only Renovate may bypass that separate review rule. Require a maintainer to review Bob drafts.
3. In [General](https://github.com/IBM/ibm-developer-java/settings), enable **Allow auto-merge**. In a reviewed change, set `automerge` to `true` only in the `ubi-rebuilds` package rule. Confirm GitHub waits for both checks on the first update. [Renovate auto-merge guidance](https://docs.renovatebot.com/key-concepts/automerge/)
4. For [Bob repairs](workflows/renovate-bob.yml), use a GitHub environment named `renovate-bob` restricted to the `main` branch, with the Actions secret `BOB_API_KEY`. A general key also needs the environment variable `BOB_TEAM_ID`. Keep the default workflow token read-only and allow Actions to create PRs. After reviewing `bob --show-license` and authorizing the cost, set the repository variable `ENABLE_RENOVATE_BOB` to `true`. [IBM Bob Shell](https://bob.ibm.com/docs/shell/getting-started/start-bobshell-non-interactive) · [Key types](https://bob.ibm.com/docs/shell/account/api-keys)

## When a check fails

Bob runs once per eligible PR, marked by `bob-attempted`. It sees the failing Dockerfiles, previous base images and selected error signatures. The limit is three turns and 0.50 Bobcoins. A diagnosis appears in the Actions summary. If no repair fits or the tests fail again, the original PR stays open for a maintainer.

A separate runner tests the proposed Dockerfiles without credentials for Bob or repository writes. Only a passing revision can become a draft on `bob/renovate-<number>`. GitHub may ask a maintainer to [approve the draft’s CI run](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow). Review the update, repair and fresh checks together. Merge the draft if approved. If the original update already landed, close the draft.

To pause Bob, set `ENABLE_RENOVATE_BOB` to `false` and cancel active repair runs. To pause merging, restore `automerge: false` on the group and disable auto-merge on queued PRs.
