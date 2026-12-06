# Install the Windows aite shims (PowerShell/cmd and Git Bash) into C:\bin\path. See README.md.
$dest = 'C:\bin\path'
New-Item -ItemType Directory -Force $dest | Out-Null
Copy-Item -Force (Join-Path $PSScriptRoot 'aite.cmd') (Join-Path $dest 'aite.cmd')
# Git Bash needs LF line endings
$sh = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'aite-gitbash')) -replace "`r`n", "`n"
[IO.File]::WriteAllText((Join-Path $dest 'aite'), $sh, [Text.UTF8Encoding]::new($false))
$onPath = ([Environment]::GetEnvironmentVariable('Path', 'User') + ';' + [Environment]::GetEnvironmentVariable('Path', 'Machine')) -split ';' |
    Where-Object { $_.TrimEnd('\') -ieq $dest }
"installed aite.cmd and aite in $dest" + $(if ($onPath) { '' } else { " (not on PATH yet: add $dest to the user PATH)" })
