# FileEver

Multi-host file copies with browser-assisted direct-link minting.

FileEver keeps a per-file ledger and treats Buzzheavier, ZeroFS and VikingFile as
**peer copies**. Each copy can be checked, keep-alive pinged, and used as a source
to rebuild a missing copy. There is no cold-backup tier and no paid API: uploads
go through each host's public API; reads go through a real browser session that
clears Cloudflare/Turnstile, then hands the signed URL to an HTTP Range client.

This is a working MVP intended for a public GitHub repository and free Actions
minutes. It deliberately does not include captcha solving or token forgery: the
browser performs the same verification a human would, and the file bytes never go
through the browser.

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

## Quick start

```bash
cp config.example.yml config.yml
python -m fileever init
python -m fileever add ./some-file.bin
python -m fileever status
```

Upload to specific hosts:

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
- `unknown` — challenge/network error; retry, never repair on this alone.
- `missing` — explicit 404/410.
- `repair_failed` — an upload attempt failed; retry next run.
- `superseded` / `lost` — historical or all copies gone.

A file needs repair when its `ok` copies are below `quorum` (default 3). A missing
copy is repaired from any healthy peer, not from a fixed primary.

## GitHub Actions

The workflow uses a `data` orphan branch as the ledger. Create it once:

```bash
git checkout --orphan data
git rm -rf .
mkdir -p files
git commit --allow-empty -m "init data branch"
git push origin data
git checkout main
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

## Limits and honest caveats

- **No cold backup by design.** If all three hosts delete the file, it is gone.
- **Turnstile is per file page on ZeroFS/VikingFile.** A browser session can be
  reused, but each file's download token is generated on its own page. Browser
  minting, not bandwidth, is the bottleneck for many small files.
- **100 GB is a scheduling problem.** A single job has a 6-hour limit. The ledger
  stores `part_cursor` for future resume; the current MVP includes the field and
  part-level retry, but does not yet resume a partially uploaded destination
  across jobs.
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
