# commit_one_by_one.ps1
# Commits each file individually with a time gap between commits
# Run from: c:\Users\mmddf\Desktop\Security
# Usage: .\commit_one_by_one.ps1

# ── CONFIG ──────────────────────────────────────────────
$delaySeconds = 30        # gap between commits (change to 60, 120, etc.)
$remote       = "origin"
$branch       = "main"
$pushAfterEach = $false   # set $true to push after every commit, $false to push at end
# ────────────────────────────────────────────────────────

# Define files and their commit messages IN ORDER
$commits = @(
    @{ file = ".gitignore";                              msg = "Add .gitignore to exclude large binary and cache files" },
    @{ file = "docker-compose.yml";                      msg = "Add Docker stack: PostGIS 15, Kafka 7.4, ZooKeeper, Ollama" },
    @{ file = "Research_Summary_V2.md";                  msg = "Add research summary: 8-factor safety model and V2.7b design spec" },
    @{ file = "src/extract_network_pyrosm.py";           msg = "Day 1: OSM network extraction via pyrosm (46k nodes, 55k edges)" },
    @{ file = "src/export_nodes.py";                     msg = "Day 1: Export nodes GeoJSON from GraphML for PostGIS loading" },
    @{ file = "src/db_setup.py";                         msg = "Day 2: PostGIS schema setup - nodes, edges, crimes, crime_edge_influence tables" },
    @{ file = "src/clean_crime_data.py";                 msg = "Day 3: Crime data cleaning - Open City 2023 data, 11-category severity map" },
    @{ file = "src/geocode_crimes.py";                   msg = "Day 4: Nominatim geocoding + 300m Gaussian spatial jitter for 12 stations" },
    @{ file = "src/spatial_join.py";                     msg = "Day 4: Map matching crimes to nearest road edges, lambda=0.01 temporal decay" },
    @{ file = "src/precompute_influence.py";             msg = "Day 5: Bounded Dijkstra 2km radius, sigma=500m Gaussian crime influence decay" },
    @{ file = "src/static_layers.py";                    msg = "Day 6: Extract all 8 static safety layers from OSM (police, medical, telecom, crowd, lighting, traffic)" },
    @{ file = "src/risk_engine.py";                      msg = "Day 7: Full 8-factor risk engine with log-normalization and V2.7 bell-curve crowd model" },
    @{ file = "data/bengaluru_crimes_2023_raw.csv";      msg = "Data: Raw 2023 Bengaluru crime statistics from Open City CKAN portal" },
    @{ file = "data/bengaluru_crimes_2023_cleaned.csv";  msg = "Data: Cleaned crime records with severity scores (1,259 FIR records)" },
    @{ file = "data/bengaluru_crimes_2023_geocoded.csv"; msg = "Data: Geocoded crime records with GPS coordinates and station mapping" },
    @{ file = "data/crime_edge_influence.csv";           msg = "Data: Pre-computed crime influence scores per road edge (674 edges)" }
)

Write-Host "=== Vigilant Minds V2.7b — Sequential Git Commit Script ===" -ForegroundColor Cyan
Write-Host "Files to commit: $($commits.Count) | Delay: ${delaySeconds}s between each" -ForegroundColor Yellow
Write-Host ""

$i = 1
foreach ($entry in $commits) {
    $file = $entry.file
    $msg  = $entry.msg

    # Check file exists
    if (-not (Test-Path $file)) {
        Write-Host "[$i/$($commits.Count)] SKIP: $file not found" -ForegroundColor Red
        $i++
        continue
    }

    Write-Host "[$i/$($commits.Count)] Staging: $file" -ForegroundColor White
    git add $file

    Write-Host "         Committing: $msg" -ForegroundColor Gray
    git commit -m $msg

    if ($pushAfterEach) {
        Write-Host "         Pushing..." -ForegroundColor Gray
        git push $remote $branch
    }

    Write-Host "         Done. Waiting ${delaySeconds}s..." -ForegroundColor Green

    # Don't wait after the last commit
    if ($i -lt $commits.Count) {
        Start-Sleep -Seconds $delaySeconds
    }

    $i++
}

# Final push (if not pushing after each commit)
if (-not $pushAfterEach) {
    Write-Host ""
    Write-Host "Pushing all commits to $remote/$branch..." -ForegroundColor Cyan
    git push -u $remote $branch
}

Write-Host ""
Write-Host "All done! Check: https://github.com/Luci-699/Safe---Routing" -ForegroundColor Green
