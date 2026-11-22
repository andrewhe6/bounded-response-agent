# Install the bounded response agent on Windows (plan task Q7, decision D26).
#
#   powershell -ExecutionPolicy ByPass -c "irm https://github.com/andrewhe6/bounded-response-agent/releases/latest/download/install.ps1 | iex"
#
# Or, with this file and a wheel you were given:
#
#   powershell -ExecutionPolicy ByPass -File install.ps1 .\bounded_response_agent-4.0.0-py3-none-any.whl
#
# It installs uv if this computer has none (pinned below, from astral.sh), and uv installs Python
# 3.14 if needed and the agent in a folder of its own, with the `bounded-agent` command on your PATH.
# Then it checks for Docker and runs `bounded-agent setup`. It needs no administrator rights and
# changes nothing outside your user's folders. BRA_WHEEL names another wheel (a file or a URL);
# BRA_NO_SETUP=1 skips the setup. Run it again to upgrade or repair: your settings are kept, and the
# running agents are stopped first (`bounded-agent stop --all`); start each again afterwards.
# Everything runs inside the block below, so nothing is left behind in your PowerShell session.

& {
    $Version = "4.0.0"
    $UvVersion = "0.13.7"
    $Repository = "https://github.com/andrewhe6/bounded-response-agent"
    $Wheel = "$Repository/releases/download/v$Version/bounded_response_agent-$Version-py3-none-any.whl"
    if ($args.Count -gt 0) { $Wheel = $args[0] } elseif ($env:BRA_WHEEL) { $Wheel = $env:BRA_WHEEL }

    function Stop-Install([string]$Why) {
        Write-Host "Install stopped: $Why" -ForegroundColor Red
        throw "bounded-agent install stopped"
    }

    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        Write-Host "Installing uv $UvVersion (it installs Python 3.14 and the agent in folders of their own) ..."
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

    if (Get-Command bounded-agent -ErrorAction SilentlyContinue) {
        # An upgrade: a running agent holds its files open, and Windows won't replace them.
        Write-Host "Stopping the running agents for the upgrade ..."
        & bounded-agent stop --all
    }
    Write-Host "Installing the agent from $Wheel ..."
    & uv tool install --force --python 3.14 $Wheel
    if ($LASTEXITCODE -ne 0) {
        # A stopped agent's process may still be releasing the program's files: try once more.
        Start-Sleep -Seconds 5
        & uv tool install --force --python 3.14 $Wheel
    }
    if ($LASTEXITCODE -ne 0) { Stop-Install "uv couldn't install the agent (its message is above). If a bounded-agent command still runs in another terminal (follow, dashboard, serve), stop it with Ctrl+C and run the installer again." }
    $Bin = "$(& uv tool dir --bin)".Trim()
    $env:Path = "$Bin;$env:Path"
    & uv tool update-shell | Out-Null
    & bounded-agent version
    if ($LASTEXITCODE -ne 0) { Stop-Install "bounded-agent doesn't run (its message is above)." }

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
    } else {
        & bounded-agent setup
    }
    Write-Host ""
    Write-Host "Next: start your system in Docker, then run: bounded-agent attach"
    Write-Host "(In a new terminal, if bounded-agent isn't found in this one.)"
} @args
