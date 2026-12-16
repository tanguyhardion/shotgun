# Downloads Anthropic's public document skills (Apache 2.0) from
# https://github.com/anthropics/skills and copies docx, xlsx, pptx and pdf into .\skills
# Run from the shotgun folder:  powershell -ExecutionPolicy Bypass -File .\get_skills.ps1
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$tmp = Join-Path $env:TEMP ("shotgun-skills-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $names = 'docx', 'xlsx', 'pptx', 'pdf'
    $src = $null
    try {
        $zip = Join-Path $tmp 'skills.zip'
        Write-Host 'Downloading anthropics/skills (main branch)...'
        Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/anthropics/skills/archive/refs/heads/main.zip' -OutFile $zip
        Expand-Archive -Path $zip -DestinationPath $tmp
        $src = Join-Path $tmp 'skills-main\skills'
    } catch {
        Write-Warning "Zip download failed: $($_.Exception.Message)"
        Write-Host 'Falling back to single files from raw.githubusercontent.com...'
        # Latest commit and its file tree, then each file at that commit, so all files come from one snapshot
        $branch = Invoke-RestMethod -UseBasicParsing -Uri 'https://api.github.com/repos/anthropics/skills/branches/main'
        $commit = $branch.commit.sha
        $tree = Invoke-RestMethod -UseBasicParsing -Uri "https://api.github.com/repos/anthropics/skills/git/trees/$($branch.commit.commit.tree.sha)?recursive=1"
        if ($tree.truncated) { throw 'The repository tree is too large for one API response (truncated).' }
        $src = Join-Path $tmp 'raw'
        $files = @($tree.tree | Where-Object { $_.type -eq 'blob' -and $_.path -match '^skills/(docx|xlsx|pptx|pdf)/' })
        if ($files.Count -eq 0) { throw 'No skill files found in the repository tree; the layout may have changed.' }
        $i = 0
        foreach ($f in $files) {
            $i++
            $rel = $f.path.Substring('skills/'.Length)
            $target = Join-Path $src ($rel -replace '/', '\')
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
            $url = "https://raw.githubusercontent.com/anthropics/skills/$commit/" + (($f.path -split '/' | ForEach-Object { [uri]::EscapeDataString($_) }) -join '/')
            Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $target
            if ($i % 25 -eq 0 -or $i -eq $files.Count) { Write-Host "  $i/$($files.Count) files" }
        }
    }
    $dest = Join-Path $here 'skills'
    New-Item -ItemType Directory -Force -Path $dest | Out-Null
    foreach ($name in $names) {
        $from = Join-Path $src $name
        if (Test-Path $from) {
            $to = Join-Path $dest $name
            if (Test-Path $to) { cmd /c rmdir /s /q "`"$to`"" }
            # robocopy copes with paths over 260 characters (the skills contain deep schema folders)
            robocopy $from $to /E /NFL /NDL /NJH /NJS /NP | Out-Null
            if ($LASTEXITCODE -ge 8) { throw "robocopy failed for $name (exit $LASTEXITCODE)" }
            Write-Host "Installed skill: $name"
        } else {
            Write-Warning "Skill '$name' not found in the download; the repository layout may have changed."
        }
    }
    Write-Host "Done. Skills are in $dest. Re-copy the session prompt in Shotgun so the AI sees them."
} finally {
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}
