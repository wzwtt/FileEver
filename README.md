# FileEver

Multi-host file copies with browser-assisted direct-link minting.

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

**Before uploading**, set the same `FILEEVER_NAME_KEY` locally and in the
repository's Actions secrets. For an existing ledger, use the original value.
In each new PowerShell session, load it without putting it in shell history.

```powershell
$env:FILEEVER_NAME_KEY = Read-Host "FILEEVER_NAME_KEY" -MaskInput
```

This protects filenames and upload checkpoints. Anyone with a public file
link may still access the contents. Encrypt sensitive files before uploading.

### 2. Upload one file

Run from the code checkout. Replace the example path with your file's path.
Leave the browser open while FileEver verifies the two Buzzheavier links.

```powershell
$file = 'D:\Backups\example.zip'
git -C ../fileever-data pull --ff-only && .\.venv\Scripts\python.exe -m fileever --data-dir ../fileever-data add "$file"
.\.venv\Scripts\python.exe -m fileever --data-dir ../fileever-data status
```

Look for two distinct IDs in the upload output and `buzzheavier:ok` plus
`buzzheavier#2:ok` in status. If interrupted, repeat the upload with the same
file and key. A successful command alone does not prove both links work.

### 3. Publish the ledger and verify

Review the changes, then push only the JSON records and manifest.

```powershell
git -C ../fileever-data status --short
git -C ../fileever-data add -- files manifest.json && git -C ../fileever-data commit -S -m "Record FileEver upload" && git -C ../fileever-data push origin HEAD:data
```

In **Actions → FileEver sync → Run workflow**, select `main`, leave the host
empty and **verify_only** unchecked. Or wait for the six-hour schedule.
Actions uses a verified link to fill ZeroFS and VikingFile. Once the run ends,
pull the ledger and check the result.

```powershell
git -C ../fileever-data pull --ff-only && .\.venv\Scripts\python.exe -m fileever --data-dir ../fileever-data status
```

A complete entry shows **2/2** readable links **and** `zerofs:present` and
`vikingfile:present`. The latter two confirm listings only. For another file,
repeat steps 2 and 3. Commands without `--data-dir` use a separate local
`./data` ledger by default.

## Overview

FileEver keeps two readable Buzzheavier links and one listing each on
ZeroFS and VikingFile. Configure `replica_policy` in `config.yml` to change
platform roles. A readable sibling is the preferred repair source. Only
verified readable links can supply bytes for automatic recovery. Presence
checks do not guarantee retention or download access.

This is a working MVP intended for a public GitHub repository and free Actions
minutes. It deliberately does not include captcha solving or token forgery: the
browser performs the same verification a human would, and the file bytes never go
through the browser.

**Documentation**: the full example-driven manual lives in
[docs/USAGE.md](docs/USAGE.md) — setup walkthroughs, large-file guidance,
privacy hardening for public repos, and a complete command/configuration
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

By default `add` uploads twice to Buzzheavier. `add_hosts` counts platforms.
After the ledger is pushed, Actions populates ZeroFS and VikingFile once each.
The default daily patrol checks each link separately. One HTTP 404 or two
consecutive HTTP 410 responses confirm loss. Challenges and transient failures defer the check.

Upload to specific hosts yourself:

```bash
python -m fileever add ./some-file.bin --hosts buzzheavier,zerofs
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

With `FILEEVER_NAME_KEY` set, transfers record encrypted per-part progress in the
ledger (`part_cursor`). If a job dies mid-upload (6-hour Actions limit, network
drop), the next run skips the parts the host already accepted and continues. If
the host expired the upload session in the meantime, the stale cursor is
discarded and the transfer restarts cleanly. All three hosts support this
(Buzzheavier PATCH sessions, ZeroFS and VikingFile presigned multipart URLs).

Process due work (checks, refreshes, repairs):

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

A complete record has two distinct verified links per readable host and
one confirmed listing per write-only host. A write-only listing cannot
rebuild a file. If both readable links fail, recovery requires another
readable source. Two links on one provider share the same outage risk.

## Filename privacy

The `data` branch is public: its records contain file names. To publish the
ledger without exposing them, set `FILEEVER_NAME_KEY` (any random string, e.g.
a GitHub Actions secret). File names are then stored as deterministic
pseudonyms — `anon:` + the first 16 hex chars of `HMAC-SHA256(key, name)`:

- deterministic: the same name always maps to the same pseudonym, so Git diffs
  stay small and re-saves do not churn;
- irreversible: the plaintext cannot be recovered from the ledger, so keep your
  own `name → pseudonym` note if you need the mapping;
- with the default `upload_anon_names: auto`, a configured key also
  pseudonymizes filenames on the upload hosts.

Leave the variable unset to store plain names (the previous behaviour).

## GitHub Actions

Only for a fresh, clean clone with no existing `data` branch, create the ledger once:

```bash
git switch --orphan data
git commit -S --allow-empty -m "Initialize FileEver ledger"
git push -u origin data
git switch main
```

Then enable the workflow. `plan` selects due files and writes `batches/batch-N.json`;
`run` processes one batch per matrix job; `commit` merges the changed records back
into the `data` branch. The workflow uses `xvfb-run`, system Chrome, and
`patchright`, matching the approach proven by
[Buzzheavier-Keeper](https://github.com/wzwtt/Buzzheavier-Keeper).

Secrets (all optional for anonymous uploads):

- `BUZZHEAVIER_ACCOUNT_ID`
- `VIKINGFILE_USER`
- `FILEEVER_PROXY` (only if you already have one; not required by the code)
- `FILEEVER_NAME_KEY` (optional; set it to pseudonymize file names in the public ledger)

## Limits and honest caveats

- **No cold backup by design.** If all three hosts delete the file, it is gone.
- **Turnstile is per file page on ZeroFS/VikingFile.** A browser session can be
  reused, but each file's download token is generated on its own page. Browser
  minting, not bandwidth, is the bottleneck for many small files.
- **100 GB is a scheduling problem.** A single job has a 6-hour limit. Uploads
  record per-part progress (`part_cursor`) and resume across jobs; if the host
  expires the upload session before the resume, the transfer restarts from
  scratch (the ledger marks the attempt `repair_failed` and retries next run).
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
