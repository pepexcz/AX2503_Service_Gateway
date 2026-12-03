# Windows build of the ASG firmware. Uses the toolchain installed by PlatformIO / VS Code Pico extension
# (override with $env:ASG_TOOLCHAIN / $env:PICO_SDK_PATH) and a host MinGW compiler for the SDK host tools.
$ErrorActionPreference = "Stop"
$pkg = "$env:USERPROFILE\.platformio\packages"
if (-not $env:ASG_TOOLCHAIN) { $env:ASG_TOOLCHAIN = "$pkg\toolchain-rp2040-earlephilhower" }
if (-not $env:PICO_SDK_PATH) { $env:PICO_SDK_PATH = "$pkg\framework-arduinopico\pico-sdk" }
$mingw = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Directory -Filter "BrechtSanders*" -ErrorAction SilentlyContinue |
    ForEach-Object { Get-ChildItem $_.FullName -Recurse -Filter gcc.exe | Select-Object -First 1 } | Select-Object -First 1
if ($mingw) { $env:PATH = "$($mingw.DirectoryName);$env:PATH" }
$env:PATH = "$env:ASG_TOOLCHAIN\bin;$env:PATH"
Set-Location $PSScriptRoot
cmake -S . -B build -G Ninja -DPICO_BOARD=pico -DPICO_NO_PICOTOOL=1 "-DCMAKE_BUILD_TYPE=Release" "-DPICO_TOOLCHAIN_PATH=$env:ASG_TOOLCHAIN"
if ($LASTEXITCODE -ne 0) { exit 1 }
cmake --build build
if ($LASTEXITCODE -ne 0) { exit 1 }
# The SDK's own picotool build is skipped (it crashes under MinGW on Windows); convert with a prebuilt picotool.
$picotool = if ($env:PICOTOOL) { $env:PICOTOOL } else { "$pkg\tool-picotool-rp2040-earlephilhower\picotool.exe" }
& $picotool uf2 convert build\asg.elf build\asg.uf2 --family rp2040 --quiet
if ($LASTEXITCODE -eq 0) { Get-Item build\asg.uf2 | Select-Object FullName, Length }
