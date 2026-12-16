# E-commerce Support Copilot v0.2.0

**Internal demo · 16 December 2026**  
Use synthetic data on a local Windows machine. The ZIP contains source, static assets, demonstration records, regression tests and results. Python and dependencies must be installed separately. The offline demo uses no API key. No Git tag or external release is required to run it.

## What changed since RC4

- The assistant distinguishes local and inter-city address changes, keeps the full IPX4 warning and answers cancellation, deadline and pickup questions without optional checklists. The source viewer still exposes the full active record.
- The order benchmark checks tracking availability plus the estimated date for Bob, and product plus total for Carol. The original benchmark remains reproducible.
- Additional regression coverage checks collection coverage, no-charge split shipments, COD refund methods, order exclusions, return forms and weekend support hours. [Evaluation results](reports/week8/README.md) include the initial misses.

## Verify and start

Place the ZIP and its matching `.sha256` file together in a new folder. Run PowerShell there. The commands below create a separate virtual environment and a new database. Use Python 3.12 or 3.14. Initial dependency installation needs package access or a populated local cache.

```powershell
$zip = "support-copilot-0.2.0.zip"
$expected = ((Get-Content -LiteralPath "$zip.sha256" -Raw) -split "\s+")[0]
if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne $expected) { throw "ZIP checksum mismatch" }
$root = "support-copilot-0.2.0-" + [guid]::NewGuid().ToString("N")
Expand-Archive -LiteralPath $zip -DestinationPath $root
Set-Location $root
python -m venv .venv
$py = (Resolve-Path .venv/Scripts/python.exe).Path
& $py -m pip install -r requirements-ci.txt
if ($LASTEXITCODE) { throw "Dependency installation failed" }
$env:COPILOT_PROVIDER = "extractive"
$env:COPILOT_RETRIEVAL = "lexical"
$env:COPILOT_BUSINESS_DATE = "2026-12-13"
$env:COPILOT_TOP_K = "4"
$env:GEMINI_API_KEY = ""
$env:COPILOT_DATA_DIR = Join-Path (Get-Location) ("data/runtime/demo-" + [guid]::NewGuid().ToString("N"))
Write-Output $env:COPILOT_DATA_DIR
& $py -m support_copilot --host 127.0.0.1 --port 8001
```

Open [health](http://127.0.0.1:8001/api/health) and verify version `0.2.0`, provider `extractive`, retrieval mode `lexical` and business date `2026-12-13`. Open the [review console](http://127.0.0.1:8001).

## Demonstration checklist

| Context | Ask | Check |
|---|---|---|
| Alice | What is the water resistance rating of Bluetooth Headphones Pro X1? Can I use them for swimming? | Inspect IPX4 and the immersion warning. Open the original source. Approve and hand off the draft once. |
| Bob | Does ORD-2001 have a tracking number yet and what is the estimated delivery date? | No recorded tracking number and an estimate of 2026-12-16. |
| Carol | Check the products and total amount for ORD-3001. | Eye-Care LED Desk Lamp B2 and 420000 VND. |
| Alice | Show me the total for ORD-3001. | Access denied without Carol's purchase details. |
| Alice | Has my refund for ORD-1002 actually arrived in my bank account? | No confirmation of settlement. Escalate for reconciliation. |

## Stop and recover

Stop the server with Ctrl+C. Use the same PowerShell session to create a snapshot and verify recovery into a new location. The tool refuses to overwrite any existing destination.

```powershell
$backup = "data/runtime/backup-" + [guid]::NewGuid().ToString("N")
$restore = "data/runtime/restore-" + [guid]::NewGuid().ToString("N")
& $py -m tools.snapshot_db $env:COPILOT_DATA_DIR $backup
if ($LASTEXITCODE) { throw "Backup failed" }
& $py -m tools.snapshot_db $backup $restore
if ($LASTEXITCODE) { throw "Restore failed" }
& $py -m support_copilot --host 127.0.0.1 --port 8001 --data-dir $restore
```

To roll back, stop this process and run the previous verified package with its own pre-upgrade database copy. Keep the original data directory intact. Demo identities are selectable and the handoff ticket is local. Do not expose the service publicly or enter real customer data.
