# Install Bounded Response on Windows (plan task Q7, decision D26).
#
# In PowerShell; it runs in your own session, so `bounded-agent` works in it at once:
#
#   irm https://github.com/andrewhe6/bounded-response-agent/releases/latest/download/install.ps1 | iex
#
# From a clone of the repository, with no argument, it builds and installs that clone:
#
#   powershell -ExecutionPolicy ByPass -File install\install.ps1
#
# Or with a wheel you were given (BRA_WHEEL names one too, a file or a URL):
#
#   powershell -ExecutionPolicy ByPass -File install.ps1 .\bounded_response_agent-5.0.0-py3-none-any.whl
#
# It installs uv if this computer has none (pinned below, from astral.sh), and uv installs Python
# 3.14 if needed and Bounded Response in a folder of its own, with the `bounded-agent` command on your PATH.
# Every dependency is the version the release's lock names (config/requirements.lock, carried in the wheel),
# checked against its hash; a mismatch installs nothing.
# Then it checks for Docker and runs `bounded-agent setup`; on a first install, setup offers to
# attach a Compose project that is running. It needs no administrator rights and changes nothing
# outside your user's folders (a clone keeps the build's own output, which git ignores).
# BRA_NO_SETUP=1 skips the setup. Run it again to upgrade or repair: your settings are kept, and
# the instances it stops for the upgrade start again afterwards. Everything runs inside the block
# below, so nothing is left behind in your PowerShell session but the PATH that finds Bounded Response.

& {
    $Version = "5.0.0"
    $UvVersion = "0.13.7"
    $Repository = "https://github.com/andrewhe6/bounded-response-agent"
    $Wheel = "$Repository/releases/download/v$Version/bounded_response_agent-$Version-py3-none-any.whl"
    $Clone = $null
    if ($args.Count -gt 0) {
        $Wheel = $args[0]
    } elseif ($env:BRA_WHEEL) {
        $Wheel = $env:BRA_WHEEL
    } elseif ($PSScriptRoot) {
        # Run as a file from a clone's install folder: install that clone.
        $Project = Join-Path $PSScriptRoot "..\pyproject.toml"
        if ((Test-Path $Project) -and (Select-String -Path $Project -Pattern '^name = "bounded-response-agent"$' -Quiet)) {
            $Clone = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
        }
    }
    $PathBefore = $env:Path

    function Stop-Install([string]$Why) {
        Write-Host "Install stopped: $Why" -ForegroundColor Red
        throw "bounded-agent install stopped"
    }

    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        Write-Host "Installing uv $UvVersion (it installs Python 3.14 and Bounded Response in folders of their own) ..."
        try {
            $UvInstaller = Invoke-RestMethod "https://astral.sh/uv/$UvVersion/install.ps1" -ErrorAction Stop
        } catch {
            Stop-Install "uv's installer couldn't be downloaded: $($_.Exception.Message)"
        }
        Invoke-Expression $UvInstaller
        $env:Path = "$HOME\.local\bin;$env:Path"
        if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
            Stop-Install "uv was installed but isn't on PATH yet: open a new terminal and run this again."
        }
    }

    $Upgrade = [bool](Get-Command bounded-agent -ErrorAction SilentlyContinue)
    if ($Upgrade) {
        # A running instance holds its files open, and Windows won't replace them. `stop --all`
        # remembers which it stopped, and `start --again` starts those again after the install.
        Write-Host "Stopping the running instances for the upgrade ..."
        & bounded-agent stop --all
    }
    $Out = $null
    try {
        if ($Clone) {
            $Out = Join-Path ([System.IO.Path]::GetTempPath()) ("bounded-agent-build-" + [guid]::NewGuid().ToString("N"))
            Write-Host "Building Bounded Response from the clone $Clone ..."
            & uv build --quiet --python 3.14 --out-dir $Out $Clone
            $Built = Get-ChildItem -Path $Out -Filter *.whl -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($LASTEXITCODE -ne 0 -or -not $Built) { Stop-Install "uv couldn't build Bounded Response from the clone (its message is above)." }
            $Wheel = $Built.FullName
        }
        # The release's lock (H3a) comes from the wheel itself: every runtime dependency, pinned with its hashes.
        if (-not $Out) { $Out = Join-Path ([System.IO.Path]::GetTempPath()) ("bounded-agent-install-" + [guid]::NewGuid().ToString("N")) }
        New-Item -ItemType Directory -Force $Out | Out-Null
        if ($Wheel -match '^https?://') {
            Write-Host "Downloading $Wheel ..."
            $File = Join-Path $Out ([System.IO.Path]::GetFileName(([Uri]$Wheel).AbsolutePath))
            try { Invoke-WebRequest -Uri $Wheel -OutFile $File -UseBasicParsing -ErrorAction Stop } catch { Stop-Install "the wheel couldn't be downloaded: $($_.Exception.Message)" }
            $Wheel = $File
        }
        $Lock = Join-Path $Out "requirements.lock"
        & uv run --no-project --quiet --python 3.14 python -c 'import sys, zipfile; open(sys.argv[2], ''wb'').write(zipfile.ZipFile(sys.argv[1]).read(''config/requirements.lock''))' $Wheel $Lock
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path $Lock)) { Stop-Install "the wheel carries no dependency lock (config/requirements.lock): install a release that has one." }
        Write-Host "Installing Bounded Response from $Wheel ..."
        & uv tool install --force --python 3.14 --constraints $Lock $Wheel
        if ($LASTEXITCODE -ne 0) {
            # A stopped agent's process may still be releasing the program's files: try once more.
            Start-Sleep -Seconds 5
            & uv tool install --force --python 3.14 --constraints $Lock $Wheel
        }
        if ($LASTEXITCODE -ne 0) { Stop-Install "uv couldn't install Bounded Response (its message is above). If a bounded-agent command still runs in another terminal (follow, dashboard, serve), stop it with Ctrl+C and run the installer again." }
        # uv's tool install reads the lock's versions but not its hashes: reinstall each locked package, checked
        # against its hash, so two installs of one release get the same bytes.
        Write-Host "Checking every dependency against the release's lock ..."
        $ToolPython = Join-Path "$(& uv tool dir)".Trim() "bounded-response-agent\Scripts\python.exe"
        & uv pip install --quiet --python $ToolPython --require-hashes --reinstall --no-deps -r $Lock
        if ($LASTEXITCODE -ne 0) {
            & uv tool uninstall bounded-response-agent | Out-Null
            Stop-Install "a dependency doesn't match the release's lock (its message is above), so nothing is installed. Run the installer again; if it says the same, tell the project."
        }
    } finally {
        if ($Out) { Remove-Item -Recurse -Force $Out -ErrorAction SilentlyContinue }
    }
    $Bin = "$(& uv tool dir --bin)".Trim()
    $env:Path = "$Bin;$env:Path"
    & uv tool update-shell | Out-Null
    & bounded-agent version
    if ($LASTEXITCODE -ne 0) { Stop-Install "bounded-agent doesn't run (its message is above)." }
    if ($Upgrade) { & bounded-agent start --again }

    $DockerFound = $false
    if (Get-Command docker -ErrorAction SilentlyContinue) {
        & docker compose version | Out-Null
        $DockerFound = ($LASTEXITCODE -eq 0)
    }
    if (-not $DockerFound) {
        Write-Host "Docker with Compose v2 isn't found: install Docker Desktop (https://docs.docker.com/desktop/) before you attach a system." -ForegroundColor Yellow
    }

    if ($env:BRA_NO_SETUP) {
        Write-Host "Next: bounded-agent setup, then bounded-agent attach."
    } elseif ($Upgrade) {
        & bounded-agent setup
    } else {
        & bounded-agent setup --offer-attach
    }

    # Run as a file, this is a child of your terminal, which keeps the PATH it had.
    $Known = @($PathBefore -split ';' | Where-Object { $_ -and ($_.TrimEnd('\') -ieq $Bin.TrimEnd('\')) })
    if ($PSScriptRoot -and $Known.Count -eq 0) {
        Write-Host ""
        Write-Host "This terminal can't find bounded-agent yet: open a new terminal, or run it here as $Bin\bounded-agent.exe"
    }
} @args
