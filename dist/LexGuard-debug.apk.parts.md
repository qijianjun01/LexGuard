# LexGuard debug APK recovery

The debug APK is split into nine repository files because the APK is larger than GitHub's 100 MB normal-file limit and the Git LFS upload endpoint was unavailable during the initial upload.

Join the files in lexicographic order to recreate LexGuard-debug.apk.

PowerShell:

`powershell
Get-ChildItem .\dist\LexGuard-debug.apk.apk20-*.part | Sort-Object Name | ForEach-Object { [IO.File]::OpenRead($_.FullName) } # see the command below
`

`powershell
 = [IO.File]::Create('.\dist\LexGuard-debug.apk')
try { Get-ChildItem .\dist\LexGuard-debug.apk.apk20-*.part | Sort-Object Name | ForEach-Object { $in = [IO.File]::OpenRead($_.FullName); try { $in.CopyTo($out) } finally { $in.Dispose() } } } finally { $out.Dispose() }
`

SHA-256: $hash