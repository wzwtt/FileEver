# FileEver

Multi-host file copies with browser-assisted direct-link minting.

## Desktop uploader · 图形上传工具

Double-click **FileEver.cmd** on Windows or **FileEver.command** on macOS.
On Linux, open **FileEver.command** as an executable script. The launcher
uses the project virtual environment and can install dependencies on first
use. Install Python 3.11+ with Tk, Git with SHA-256 repository support,
Chrome or Edge, and configure Git authentication and GPG signing first.
On Linux, the Tk package may be named `python3-tk`.

1. Enter your personal GitHub repository as `owner/repo`. It needs a
   `data` branch. The app remembers the destination on this computer.
2. Click **选择文件**, select one or more files, then **上传并推送**.
   Confirm the destination. Keep the browser open and respond to the GPG
   prompt. Only verified records and the manifest go into the signed commit.
3. Wait for scheduled replication or click **打开 Actions** and run
   **FileEver sync** with the defaults. Use **云端账本 → 刷新账本** to
   check the result. Double-click a row to inspect and copy links.

Keep the originals until replication is complete. If signing or pushing
fails, select the same files and retry. Local progress stays under
`%LOCALAPPDATA%/FileEver` on Windows or `~/.local/share/FileEver` elsewhere.
The app uses temporary Git checkouts and never force-pushes. File hosts
and public ledgers expose filenames and links. Only share public material.

## Quick start · 上传一个文件

Use **PowerShell 7**, Python 3.11+, Chrome or Edge, Git with SHA-256 repository
support, and a configured Git signing key. Use your **personal repository** for
both branches. Keep the original file outside the ledger directory.

### 1. Set up once

If you already have a clone of your personal repository, open its root and
skip the first two commands. Otherwise replace the URL with your own.

```powershell
git clone https://github.com/YOUR-NAME/YOUR-REPO.git FileEver-local
Set-Location FileEver-local
git remote get-url origin
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Check that `origin` points to your personal repository. Enable GitHub Actions.
If the remote has no `data` branch, follow [Create the ledger](#github-actions)
first. Then run this once to keep the ledger in a separate checkout.

```powershell
git clone --single-branch --branch data (git remote get-url origin) ../fileever-data
```

Public ledgers expose filenames and download links. Only upload files suitable for public sharing.

### 2. Upload one file

Run from the code checkout. Replace the example path with your file's path.
Leave the browser open while FileEver verifies the first Buzzheavier link.

```powershell
$file = 'D:\Backups\example.zip'
git -C ../fileever-data pull --ff-only && .\.venv\Scripts\python.exe -m fileever --data-dir ../fileever-data add "$file"
.\.venv\Scripts\python.exe -m fileever --data-dir ../fileever-data status
```

Look for one ID and `buzzheavier:ok`. **1/2 is expected here.** If interrupted,
rerun the command with the same file and ledger on the same computer.
Keep the original until Actions confirms all required links.

### 3. Publish the ledger and verify

Review the changes, then push only the JSON records and manifest.

```powershell
git -C ../fileever-data status --short
git -C ../fileever-data add -- files manifest.json && git -C ../fileever-data commit -S -m "Record FileEver upload" && git -C ../fileever-data push origin HEAD:data
```

In **Actions → FileEver sync → Run workflow**, select `main`, leave the host
empty and **verify_only** unchecked. Or wait for the six-hour schedule.
Actions creates the second Buzzheavier link, then uploads one copy each to
ZeroFS and VikingFile. Once the first run ends, pull the ledger and check
the result.

```powershell
git -C ../fileever-data pull --ff-only && .\.venv\Scripts\python.exe -m fileever --data-dir ../fileever-data status
```

During the first 72 hours, **2/2** plus `zerofs:present` and
`vikingfile:present` is healthy. The latter two confirm listings only.
The first sync at or after the deadline creates a third distinct Buzzheavier
link, bringing the readable count to **3/3**. The desktop shows the deadline
in the file details. Keep the original until the third link is verified.

For another file, repeat steps 2 and 3. Commands without `--data-dir` use a separate local
`./data` ledger by default.

## Overview

FileEver builds up to three readable Buzzheavier links and one listing each on
ZeroFS and VikingFile. Configure `replica_policy` in `config.yml` to change
platform roles. The gitignored config only applies locally. Use the same
roles on the runner when customizing the defaults. A readable sibling is the preferred repair source. Only
verified readable links can supply bytes for automatic recovery. Presence
checks do not guarantee retention or download access.

This is a working MVP intended for a public GitHub repository and free Actions
minutes. It deliberately does not include captcha solving or token forgery: the
browser performs the same verification a human would, and the file bytes never go
through the browser.

**Documentation**: the full example-driven manual lives in
[docs/USAGE.md](docs/USAGE.md) — setup walkthroughs, large-file guidance,
public ledger visibility, and a complete command/configuration
reference. AI agents: this repo ships a universal skill at
`.agents/skills/fileever/` (mirrored to `.claude/skills/`), so any
Agent Skills-compatible agent can operate FileEver out of the box.

## Why the browser only mints links

A 100 GB file cannot be downloaded to a GitHub runner with a 14 GB disk. The
browser is used only to:

1. open the file page and clear Cloudflare/Turnstile;
2. read the signed direct URL (or an in-page JSON response);
3. hand cookies/UA plus that URL to an `httpx` Range client.

The transfer itself is chunked: source `Range` → target upload part. No whole-file
download, no whole-file temporary file.

## Install

```bash
python -m pip install -r requirements.txt
```

`patchright` drives the system Chrome/Edge. On Linux CI, run headful under Xvfb:

```bash
xvfb-run -a -s "-screen 0 1280x1024x24" python -m fileever ...
```

## More commands

Local `add` uploads one seed to a readable host. After you push the ledger,
Actions fills every due slot. Healthy links keep their IDs.
The default daily patrol checks each link separately. One HTTP 404 or two
consecutive HTTP 410 responses confirm loss. Challenges and transient failures defer the check.

Select a single readable seed host if needed.

```bash
python -m fileever add ./some-file.bin --host buzzheavier
```

Adopt files that already live on a host (the common migration path). This mints
the page once to learn name/size, records a sample hash from the first/last 64 KiB,
then optionally fills the other hosts:

```bash
python -m fileever adopt --host buzzheavier --id <file-id> --repair
```

Or migrate a whole `links.txt` from Buzzheavier-Keeper:

```bash
python -m fileever adopt-links --file links.txt --host buzzheavier --limit 20
```

Check / keep-alive:

```bash
python -m fileever check --due --limit 20
python -m fileever keepalive --due --limit 20
```

Repair missing copies:

```bash
python -m fileever repair --limit 5
```

Rerun the same upload on the same computer and ledger path to resume a
valid session. FileEver stores temporary credentials in the local user cache
(`%LOCALAPPDATA%/FileEver/resume` or `~/.cache/FileEver/resume`). Keep that
directory private. Public records and change artifacts omit upload sessions.

For files of at least 1 GiB, set the optional repository secret
`FILEEVER_RESUME_KEY` to 32 random bytes encoded as 64 hex digits.
Actions caches only authenticated encrypted upload checkpoints. Reuse
requires a matching file, slot and region, a checkpoint under 24 hours old
and a live provider session. Cache loss, key rotation, a hard runner stop
before cache save or an expired session can require a fresh upload.
The key is unrelated to filenames, which remain public.

Process due checks and repairs.

```bash
python -m fileever sync --limit 20
```

Debug a single direct link (no file bytes downloaded):

```bash
python -m fileever mint buzzheavier <file-id>
```

## Ledger layout

```
data/
  files/
    f_/
      f_7c1a9e....json
  manifest.json
  runs/
```

Each file has its own JSON record. A run updates only the records it touched, so
Git diffs stay small even with thousands of files. `manifest.json` is a compact
index for planning.

Copy statuses:

- `ok` — readable, size verified, Range probe succeeded.
- `present` — confirmed listing on a write-only host, excluded from readable sources.
- `unknown` — challenge/network error; retry, never repair on this alone.
- `missing` — one HTTP 404 or two consecutive HTTP 410 responses.
- `repair_failed` — an upload attempt failed; retry next run.
- `superseded` / `lost` — historical or all copies gone.

Each readable host has its own 72-hour timer. It starts when two distinct
links pass verification. Routine checks and repairs do not reset it. Once
the third link exists, sync restores any missing links immediately from a
verified survivor. Links on one provider still share outage risk.

If all readable links are confirmed gone, Actions saves the ledger, fails
the health check and lists the remaining confirmed file pages in its error
and job summary. Download the original manually from a surviving host,
verify its SHA-256 against the ledger, then upload it through the desktop
app or `add`. This starts a new three-day cycle. A listing alone cannot
guarantee a successful download.

## Public ledger

Uploads use the supplied filename. A public ledger exposes filenames,
sizes, file IDs, page links and checksums. Anyone with a link may be able
to download the contents. Only upload files suitable for public sharing.

Old aliases cannot be reversed. Legacy keyed samples cannot be verified:
re-add the original file to create a fresh record. Old encrypted upload
sessions are ignored. SHA-256 integrity checks remain enabled.

## GitHub Actions

Only for a fresh, clean clone with no existing `data` branch, create the ledger once:

```bash
git switch --orphan data
git commit -S --allow-empty -m "Initialize FileEver ledger"
git push -u origin data
git switch main
```

Each Actions worker owns one file on one provider. It publishes checks,
new IDs and verification results directly to the `data` branch. Other jobs can
continue during a slow upload. One readable seed gets priority over mirrors.
Write-only uploads wait for two readable IDs and a later sync. ZeroFS is
limited to one upload candidate per run. Two distinct files reporting lost
multipart sessions within 24 hours pause uploads while listing checks continue.

The repository report lists every gap. A missing verified source fails the run.
A sync job fails for unresolved slots on its assigned provider. Other files'
gaps remain visible as warnings. Use `python -m fileever status --health`
for strict whole-ledger validation. The workflow uses `xvfb-run`, system Chrome, and
`patchright`, matching the approach proven by
[Buzzheavier-Keeper](https://github.com/wzwtt/Buzzheavier-Keeper).

Secrets (all optional for anonymous uploads):

- `BUZZHEAVIER_ACCOUNT_ID`
- `VIKINGFILE_USER`
- `FILEEVER_PROXY` (only if you already have one; not required by the code)

## Limits and honest caveats

- **No cold backup by design.** If all three hosts delete the file, it is gone.
- **Turnstile is per file page on ZeroFS/VikingFile.** A browser session can be
  reused, but each file's download token is generated on its own page. Browser
  minting, not bandwidth, is the bottleneck for many small files.
- The `keepalive` alias performs the same checks as `check`. Accessing a
  listing does not prove that the provider extended its retention period.
  Upload checkpoints cannot restore an expired provider session.
- **Host pages change.** The selectors in `browser.py` are the fragile part. If a
  host changes its download button, update that adapter.
- **Public repository metadata.** The ledger stores file names and host ids. If
  the repository is public, the `data` branch is public too. Use opaque names, or
  keep the data branch in a private repository, if filenames are sensitive.
- **Automation may conflict with host terms.** Keep request rates low and respect
  each service's rules.

## Attribution

The two-tier curl_cffi + Patchright approach and several Cloudflare/Turnstile
handling details are adapted from
[Buzzheavier-Keeper](https://github.com/wzwtt/Buzzheavier-Keeper) (MIT).
