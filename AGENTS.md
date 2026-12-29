# AGENTS.md

This file provides guidance to AI coding agents when working with code in this repository.

## Overview

This repository contains GitHub Actions and reusable workflows for the CI of [SegmentLinking/cmssw](https://github.com/SegmentLinking/cmssw), which implements the Line Segment Tracking (LST) algorithm for CMS Phase-2. The actions are kept in a separate repo so CI tweaks don't require commits to the main CMSSW repository.

The default branch for PRs in this repo is `main`.

## Repository Structure

Each top-level directory (except `Dockerfiles`) is a self-contained composite GitHub Action:

- **`checks/`** — Runs SCRAM static checks (`code-format`, `code-checks`, `check-headers`) inside a Docker container with CVMFS mounted. Uses `cmssw/el9:x86_64`.
- **`standalone/`** — Builds and runs the standalone LST code (from `RecoTracker/LSTCore/standalone`) against PU200 sample, generates efficiency/fake-rate/duplicate-rate comparison plots between the PR branch and target branch. Uses `ariostas/el9:standalone`.
- **`standalone-maps/`** — Generates the module maps with `RecoTracker/LSTGeometry` (`dumpLSTGeometry.py`) for the reference and PR branches and uploads them as an artifact for `standalone`. Maps are cached by the git tree hash of `RecoTracker/LSTGeometry`, so they are only regenerated when that package changes. Uses `cmssw/el9:x86_64`.
- **`cmssw/`** — Builds the CMSSW integration and runs workflow 34634.712 (Phase-2 tracking reconstruction), generates DQM comparison plots. Uses `ariostas/el9:cmssw`.
- **`hlt/`** — Builds and runs the HLT workflow (Phase2 L1P2GT+HLT:75e33), generates HLT tracking comparison plots. Uses `ariostas/el9:hlt`.
- **`upload-plots/`** — Pushes a plots directory to the archive repo using an SSH deploy key (shallow, sparse clone since the archive is large; retries the push if other jobs push concurrently).
- **`.github/workflows/`** — Reusable caller workflows (`workflow_call`) that wrap the above actions and add GitHub Checks API status reporting via `LouisBrunner/checks-action`.
- **`Dockerfiles/`** — Dockerfiles to build the Docker images used by the actions. Images are based on `cmssw/el9:x86_64` pre-packaged with test data files.

## Action Architecture

Each action follows the same pattern:
1. `action.yml` — Declares inputs/outputs, mounts CVMFS (on hosted runners), pulls a Docker image, and runs `run.sh` inside the container. On `self-hosted` runners (GPU), it runs `run.sh` directly without Docker.
2. `run.sh` — The actual build and test script that runs inside the container. Sets `SCRAM_ARCH=el9_amd64_gcc14` and sources CVMFS CMSSW environment.

The reusable workflows in `.github/workflows/` wrap these actions and additionally:
- Create GitHub App tokens to post Checks API statuses (in-progress and final)
- Upload result plots to the archive repo (`<owner>/lst-performance-plots-archive-2026`) via SSH deploy key
- Post a comment on the PR with embedded plot images

## Key Behaviors in `run.sh` Scripts

**Branch strategy**: Each script constructs two git branches — `reference_branch` (target branch + required PRs merged in) and `pr_branch` (the PR head). It runs the test on both, then generates comparison plots.

**Archived plot format**: All three test actions keep the summary `.png` images in `$ARCHIVE_DIR` for the PR comment and store ROOT files inside `$ARCHIVE_DIR/plots.tar.gz` for `LSTPerformanceWeb` (instead of PDFs):
- `standalone/run.sh` archives `LSTNumDen_after.root` and `LSTNumDen_before.root` (skipping the standalone validation PDF run).
- `cmssw/run.sh` and `hlt/run.sh` run `make_plots.py` (which invokes `Validation.RecoTrack.plotting` with `saveFormat=".root"`), pack the kept category `TDirectory`s of `TCanvas`es (`plots_ootb`, `plots_highPurity`, `plots_building_highPtTripletStep` for CMSSW; `plots_hlt_hltGeneral` for HLT) into `plots.root`, export `effandfakePtEtaPhi.png` from its `TCanvas`, and tar `plots.root`.

**IB vs. master skew** (`cmssw` and `hlt`): The SCRAM area is an IB, but the packages that get checked out (LST, plus everything the PR touches) come from `SegLink/master`, which is only synced from upstream every 12 hours and can therefore be older than the IB. When upstream moves code between packages in that window, the checked-out packages and the IB disagree. For example, cms-sw/cmssw#52080 moved the Phase-2 `keep` statements of FEVTDEBUGHLT from `Configuration/EventContent` to `HLTrigger/Configuration`, so a PR touching `HLTrigger/Configuration` got neither copy and `hltGeneralTracks` was silently dropped from the output, leaving the validation plots empty. To avoid this, the IB commit is merged into `reference_branch` right after checking out master, so the reference is never older than the IB.

**Module maps** (`standalone`): In the `standalone.yml` workflow, a `maps` job (always on `ubuntu-latest`) runs `standalone-maps` before the test job. `prepare.sh` builds `reference_branch` and `pr_branch` (in a blobless, sparse clone) and compares the tree hashes of `RecoTracker/LSTGeometry`; each version's maps are restored from `actions/cache` or generated and saved. If the PR doesn't change LSTGeometry, the reference maps are used for both branches. The test job downloads the artifact and passes it as `maps-dir`, and `run.sh` copies `pr/` or `reference/` into `RecoTracker/LSTCore/data` before each build. Without `maps-dir`, `run.sh` still clones the RecoTracker-LSTCore data repo. The cache key doesn't include the IB, so bump `MAPS_CACHE_VERSION` in `standalone-maps/action.yml` if the tracker geometry changes. The in-progress check is created by the `maps` job (so it shows up right away) and its ID is passed to the test job, which updates that same check (by `check_id`) instead of creating a new one; it only creates one by name if the `maps` job failed before making it. If the `maps` job is cancelled, it closes the check itself, since the test job is skipped.

**`pr-number: 0`**: Special case — uses `master` branch and skips comparison (no target branch, no PR comment).

**`required-prs`**: Comma-separated PR numbers that are merged into the reference branch before testing. Used when a PR depends on another unmerged PR.

**`low-pt`**: When `true`, injects `lowpt_mod.py` into the generated cmsDriver config to set `ptCut = 0.6` on all LST modules.

**`sample`** (`standalone`, `cmssw`, and `hlt`): `ttbar` (default when empty) or `qcd`. With `qcd`, `cmssw` and `hlt` use `step2_qcd_50Events.root` from the `ariostas/el9:qcd` image, and `standalone` uses `trackingNtuple_qcd.root` from the `ariostas/el9:standalone-qcd` image. Standalone passes it to LST as `-i QCD` through a symlink, because the input name ends up in the plot directory names and must not contain slashes. The archive dir, check name, and concurrency group get a `qcd` tag.

**`procmodifiers-pr` / `procmodifiers-target`** (`cmssw` and `hlt`): Comma-separated process modifiers passed to `cmsDriver.py` for the PR and reference runs, so each gets its own generated config. They replace the defaults, so they must list every modifier wanted: in `cmssw` an empty value falls back to `trackingIters01,trackingLST`, and in `hlt` it means no procModifiers.

**`data-prs-pr` / `data-prs-target`** (`cmssw` and `hlt`): Comma-separated data PRs, `[owner/]Subsystem-Package#N` (owner `cms-data` by default), for the PR and reference runs. `common/data_prs.sh` (copied next to `run.sh` by the action) checks out the head of each PR (shallow fetch of `refs/pull/N/head`, no GitHub API) into `$CMSSW_BASE/external/$SCRAM_ARCH/data/Subsystem/Package/data`, which `CMSSW_SEARCH_PATH` has after `$CMSSW_BASE/src` and before the release, so its files are found before the release's copy of the package. At most one PR per data package: the PR head should come with all the files needed. It is called after each build, and each call first removes what the previous one installed. This lets a SegmentLinking/cmssw PR be tested with new data files without carrying them.

**`runs-on: self-hosted`** vs hosted: Self-hosted runners have GPUs and pre-mounted CVMFS + data files at `/data2/segmentlinking/`. Hosted runners use Docker with CVMFS mounted and use `--accelerators cpu`.

**CMSSW release selection**: Defaults to the latest nightly (`CMSSW_XX_Y_X_YYYY-MM-DD-HHMM`) by parsing `scram list CMSSW`. Can be overridden with the `release` input. Both full IBs (`cms/cmssw/`) and patch IBs (`cms/cmssw-patch/`) are matched. Patch IBs only contain the packages that changed w.r.t. their base full IB, so the standalone build sets `CMSSW_RELEASE_BASE=$CMSSW_FULL_RELEASE_BASE` to find the remaining headers (the other actions use a SCRAM developer area, which handles patch releases on its own).

## Docker Images

Built from `Dockerfiles/` directory. Each image pre-packages the necessary ROOT data files:
- `ariostas/el9:standalone` — includes `trackingNtuple_ttbar_PU200.root`
- `ariostas/el9:cmssw` — includes `step2_34634.712_100Events.root`
- `ariostas/el9:hlt` — includes `step1_hlt_100Events.root`
- `ariostas/el9:qcd` — includes `step2_qcd_50Events.root`
- `ariostas/el9:standalone-qcd` — includes `trackingNtuple_qcd.root`

To rebuild and push an image after updating data files, see `Dockerfiles/README.md`.

## Dependabot

Configured to monthly update GitHub Actions pinned versions in `.github/workflows/`, `standalone/`, `standalone-maps/`, `cmssw/`, `hlt/`, and `checks/` directories (grouped as `actions`).
