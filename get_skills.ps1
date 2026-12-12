# Downloads Anthropic's public document skills (Apache 2.0) from
# https://github.com/anthropics/skills and copies docx, xlsx, pptx and pdf into .\skills
# Run from the sidecar folder:  powershell -ExecutionPolicy Bypass -File .\get_skills.ps1
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$tmp = Join-Path $env:TEMP ("sidecar-skills-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
    $zip = Join-Path $tmp 'skills.zip'
    Write-Host 'Downloading anthropics/skills (main branch)...'
    Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/anthropics/skills/archive/refs/heads/main.zip' -OutFile $zip
    Expand-Archive -Path $zip -DestinationPath $tmp
    $src = Join-Path $tmp 'skills-main\skills'
    $dest = Join-Path $here 'skills'
    New-Item -ItemType Directory -Force -Path $dest | Out-Null
    foreach ($name in 'docx', 'xlsx', 'pptx', 'pdf') {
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
    Write-Host "Done. Skills are in $dest. Re-copy the session prompt in Sidecar so the AI sees them."
} finally {
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}
