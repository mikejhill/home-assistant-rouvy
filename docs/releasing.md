# Releasing

Releases are automatic. [Release Please](https://github.com/googleapis/release-please)
keeps one release pull request open, and merging it publishes the release. HACS
offers the GitHub release to users as an update.

## How a Release Happens

1. Merge changes into `main` with [Conventional Commit](https://www.conventionalcommits.org/)
   titles. `feat`, `fix`, `perf`, `revert`, and breaking changes (`!`) cut a
   release. Other types ship with the next one.
2. The Release workflow opens or updates the pull request `chore: release X.Y.Z`.
   It sets the version in every file that carries it and writes `CHANGELOG.md`
   from the commit titles. Don't edit either by hand.
3. The pull request runs the same checks as any other. With the repository
   variable `RELEASE_AUTO_MERGE` set to `true`, it merges itself when they pass.
4. The merge creates the tag `vX.Y.Z` and a draft release. The tag starts the
   workflow again, which waits for `main`'s CI run on that commit, stops unless it
   passed, builds that commit, attests the wheel, sdist, and integration ZIP, attaches
   them, and publishes the release.

To choose a version yourself, add the footer `Release-As: 3.0.0` to a commit.

## Setup

A GitHub App opens the pull request and creates the tag, so both start their
workflows without approval. A missing credential fails the Release run.

| Setting | Value |
| --- | --- |
| Repository variable `RELEASE_APP_CLIENT_ID` | The App's client ID |
| Secret `RELEASE_APP_PRIVATE_KEY` in environment `main` | The App's private key |
| Environment `main` | Only the `main` branch |
| Tag rulesets on `v*` | Only the App creates tags; nobody changes or deletes them |
| Branch ruleset on `release-please--branches--*` | Only the App writes the release branch |

## Recovery

If a tag run fails for a passing reason such as an outage, re-run its failed jobs.
That reuses the files it already built:

```bash
gh run rerun <run id> --failed
```

If it stopped because CI failed, re-run CI's failed jobs first. If the commit has
no CI run, start one with `gh workflow run ci.yml --ref vX.Y.Z`.

If those files have expired, run the workflow again on the same tag. It rebuilds
them, never creates a tag or a release, and stops if a file differs from one
that is already attached:

```bash
gh workflow run release.yml --ref vX.Y.Z
```

If the tagged code is at fault, fix it on `main` and ship the next patch release.
Live smoke tests and the contract canary retain their own schedules.
