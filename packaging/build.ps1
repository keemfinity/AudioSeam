# Builds dist\AudioSeam (standalone app), dist\AudioSeam-Setup-<ver>.exe and dist\AudioSeam-<ver>-portable.zip
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$py = Join-Path $root ".venv\Scripts\python.exe"
$version = (Select-String -Path (Join-Path $root "audioseam\__init__.py") -Pattern '__version__ = "(.+)"').Matches[0].Groups[1].Value

Push-Location $root
try {
    & $py tools\make_icons.py
    & $py -m PyInstaller packaging\AudioSeam.spec --noconfirm --clean --distpath dist --workpath build\pyinstaller
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

    # The browser extension sits next to the exe so people can point Chrome at it.
    Copy-Item extension dist\AudioSeam\extension -Recurse -Force

    $zip = "dist\AudioSeam-$version-portable.zip"
    if (Test-Path $zip) { Remove-Item $zip }
    Compress-Archive -Path dist\AudioSeam -DestinationPath $zip

    $iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
              "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
              "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $iscc) { throw "Inno Setup 6 not found (https://jrsoftware.org/isinfo.php)" }
    & $iscc /Q "/DAppVersion=$version" packaging\AudioSeam.iss
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }

    Get-ChildItem dist -File | Select-Object Name, @{n = "MB"; e = { [math]::Round($_.Length / 1MB, 1) } }
} finally {
    Pop-Location
}
