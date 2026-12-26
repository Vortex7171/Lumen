$ErrorActionPreference = 'Stop'
$RepoName = if ($args.Count -gt 0) { $args[0] } else { 'Lumen' }

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    throw 'GitHub CLI (gh) is required. Install it, then run: gh auth login'
}
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw 'Git is required. Install Git and reopen PowerShell.'
}
gh auth status | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Sign in first with: gh auth login' }

$Owner = if ($env:GITHUB_OWNER) { $env:GITHUB_OWNER } else { (gh api user --jq .login).Trim() }
if ($LASTEXITCODE -ne 0 -or -not $Owner) { throw 'Could not determine the GitHub account.' }
$Remote = "https://github.com/$Owner/$RepoName.git"

if (-not (Test-Path '.git')) { git init -b main }
git add .
if ($LASTEXITCODE -ne 0) { throw 'git add failed.' }
git diff --cached --quiet
if ($LASTEXITCODE -eq 1) {
    git commit -m 'Initial Lumen 0.1.0 preview'
    if ($LASTEXITCODE -ne 0) { throw 'git commit failed. Configure your Git author first.' }
}

$Visibility = if ($env:GITHUB_VISIBILITY) { $env:GITHUB_VISIBILITY } else { 'private' }
gh repo view "$Owner/$RepoName" | Out-Null
$RepoExists = ($LASTEXITCODE -eq 0)
if (-not $RepoExists) {
    if ($Visibility -eq 'public') {
        gh repo create "$Owner/$RepoName" --public --source=. --remote=origin
    } else {
        gh repo create "$Owner/$RepoName" --private --source=. --remote=origin
    }
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the GitHub repository.' }
} else {
    $Existing = git remote get-url origin 2>$null
    if ($LASTEXITCODE -eq 0 -and $Existing -and $Existing.Trim() -ne $Remote) {
        throw "The existing origin points to $Existing, not $Remote. Fix it manually before publishing."
    }
    if ($LASTEXITCODE -ne 0) { git remote add origin $Remote }
}
git push -u origin main
if ($LASTEXITCODE -ne 0) { throw 'git push failed.' }
Write-Host "Repository published: https://github.com/$Owner/$RepoName"
Write-Host 'Build the first release with: git tag v0.1.0; git push origin v0.1.0'
