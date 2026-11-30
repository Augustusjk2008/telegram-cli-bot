# Windows x64 portable package: build, verify and (optionally) publish.
# Independent from publish-release.ps1: it never edits VERSION, commits or creates tags.
# Run it for a version whose release commit and tag already exist.
param(
    [Parameter(Mandatory = $true)]
    [string]$Version,
    [string]$Repository = "Augustusjk2008/telegram-cli-bot",
    [string]$ReleaseNotesFile = "",
    [ValidateSet("BuildAndPublish", "BuildOnly", "PublishOnly")]
    [string]$Mode = "BuildAndPublish",
    [switch]$AllowDirtyWorktree,
    [string]$GitRoot = ""
)

$ErrorActionPreference = "Stop"

$script:ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$script:RepoRoot = Split-Path -Parent $script:ScriptDir
$script:ArtifactsDir = Join-Path $script:ScriptDir "artifacts"
$script:PortableBuildScript = Join-Path $script:ScriptDir "portable-win\build-portable.ps1"
$script:VersionFile = Join-Path $script:RepoRoot "VERSION"
$script:PackageBaseName = "orbit-safe-claw"
$script:ReleaseLegalVerifier = Join-Path $script:RepoRoot "scripts\verify_release_legal_files.py"

function Write-Step {
    param([string]$Message)

    Write-Host ("[步骤] {0}" -f $Message) -ForegroundColor Cyan
}

function Write-Info {
    param([string]$Message)

    Write-Host ("[信息] {0}" -f $Message)
}

function Invoke-CheckedCommand {
    param(
        [string]$FilePath,
        [string[]]$Arguments,
        [string]$FailureMessage,
        [string]$WorkingDirectory = $script:RepoRoot
    )

    $originalLocation = Get-Location
    try {
        Set-Location $WorkingDirectory
        & $FilePath @Arguments
        $exitCode = $LASTEXITCODE
    } finally {
        Set-Location $originalLocation
    }

    if ($exitCode -ne 0) {
        throw "{0} (退出码 {1})" -f $FailureMessage, $exitCode
    }
}

function Invoke-Git {
    param(
        [string[]]$Arguments,
        [string]$FailureMessage
    )

    $originalLocation = Get-Location
    try {
        Set-Location $script:RepoRoot
        $output = & git @Arguments 2>&1
        $exitCode = $LASTEXITCODE
    } finally {
        Set-Location $originalLocation
    }

    if ($exitCode -ne 0) {
        $detail = ($output | Out-String).Trim()
        if ($detail) {
            throw "{0}: {1}" -f $FailureMessage, $detail
        }
        throw $FailureMessage
    }
    return @($output)
}

function Invoke-GitResult {
    param([string[]]$Arguments)

    $originalLocation = Get-Location
    try {
        Set-Location $script:RepoRoot
        $output = & git @Arguments 2>&1
        $exitCode = $LASTEXITCODE
    } finally {
        Set-Location $originalLocation
    }

    return [pscustomobject]@{
        ExitCode = $exitCode
        Output = @($output)
    }
}

function Normalize-Version {
    param([string]$Value)

    $text = if ([string]::IsNullOrWhiteSpace($Value)) { "" } else { $Value.Trim() }
    if ($text.StartsWith("v")) {
        return $text.Substring(1)
    }
    return $text
}

function Assert-ValidVersion {
    param([string]$Value)

    if ($Value -notmatch '^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?$') {
        throw "版本号格式无效: $Value。请使用如 1.0.3 或 1.0.3-beta.1。"
    }
}

function Normalize-GitHubRepository {
    param([string]$Value)

    $text = if ([string]::IsNullOrWhiteSpace($Value)) { "" } else { $Value.Trim() }
    $patterns = @(
        '^https://github\.com/(?<owner>[^/\s]+)/(?<repo>[^/\s]+?)(?:\.git)?/?$',
        '^ssh://git@github\.com/(?<owner>[^/\s]+)/(?<repo>[^/\s]+?)(?:\.git)?$',
        '^git@github\.com:(?<owner>[^/\s]+)/(?<repo>[^/\s]+?)(?:\.git)?$',
        '^(?<owner>[^/\s]+)/(?<repo>[^/\s]+?)(?:\.git)?$'
    )

    foreach ($pattern in $patterns) {
        if ($text -match $pattern) {
            return "{0}/{1}" -f $Matches["owner"], $Matches["repo"]
        }
    }

    throw "GitHub 仓库格式无效: $Value"
}

function Assert-OriginMatchesRepository {
    param([string]$ExpectedRepository)

    $fetchUrl = (Invoke-Git -Arguments @("remote", "get-url", "origin") -FailureMessage "读取 origin fetch URL 失败" | Select-Object -First 1).Trim()
    $pushUrl = (Invoke-Git -Arguments @("remote", "get-url", "--push", "origin") -FailureMessage "读取 origin push URL 失败" | Select-Object -First 1).Trim()
    $fetchRepository = Normalize-GitHubRepository $fetchUrl
    $pushRepository = Normalize-GitHubRepository $pushUrl

    if (-not [string]::Equals($fetchRepository, $ExpectedRepository, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "origin fetch URL 指向 $fetchRepository，但发布仓库为 $ExpectedRepository。"
    }
    if (-not [string]::Equals($pushRepository, $ExpectedRepository, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "origin push URL 指向 $pushRepository，但发布仓库为 $ExpectedRepository。"
    }
}

function Get-AppVersion {
    if (-not (Test-Path -LiteralPath $script:VersionFile)) {
        throw "未找到版本文件: $script:VersionFile"
    }
    $value = (Get-Content -LiteralPath $script:VersionFile -Raw -Encoding UTF8).Trim()
    if ([string]::IsNullOrWhiteSpace($value)) {
        throw "版本文件为空: $script:VersionFile"
    }
    return $value
}

function Resolve-ReleaseNotesFile {
    param([string]$PathText)

    if ([string]::IsNullOrWhiteSpace($PathText)) {
        return ""
    }

    $candidate = $PathText
    if (-not [System.IO.Path]::IsPathRooted($candidate)) {
        $candidate = Join-Path $script:RepoRoot $candidate
    }

    if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) {
        throw "未找到 Release Notes 文件: $candidate"
    }

    return (Resolve-Path -LiteralPath $candidate).ProviderPath
}

function Get-WorktreeStatus {
    param(
        [switch]$TrackedOnly
    )

    $arguments = @("status", "--short")
    if ($TrackedOnly) {
        $arguments += "--untracked-files=no"
    }

    $status = Invoke-Git -Arguments $arguments -FailureMessage "无法读取 git 状态。"
    return @($status | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
}

# Publishing attaches the archive to an existing tag, so the tag must name the exact commit
# that is checked out and clean: the archive manifest records that commit.
function Assert-PublishableTag {
    param([string]$ReleaseTag)

    $headCommit = (Invoke-Git -Arguments @("rev-parse", "HEAD") -FailureMessage "读取 HEAD 失败" | Select-Object -First 1).Trim()
    $tagResult = Invoke-GitResult -Arguments @("rev-list", "-n", "1", ("refs/tags/{0}" -f $ReleaseTag))
    $tagCommit = ($tagResult.Output | Select-Object -First 1)
    if ($tagResult.ExitCode -ne 0 -or -not $tagCommit) {
        throw "未找到 tag $ReleaseTag。请先用 publish-release.ps1 创建并推送发布提交与 tag。"
    }
    if (([string]$tagCommit).Trim() -ne $headCommit) {
        throw "tag $ReleaseTag 不指向当前 HEAD，请检出该 tag 的提交后再发布绿色版。"
    }

    $remoteResult = Invoke-GitResult -Arguments @("ls-remote", "--tags", "origin", ("refs/tags/{0}" -f $ReleaseTag))
    if ($remoteResult.ExitCode -ne 0) {
        throw "无法读取 origin 上的 tag $ReleaseTag。"
    }
    if (-not (($remoteResult.Output | Out-String).Trim())) {
        throw "origin 上不存在 tag $ReleaseTag，请先推送 tag。"
    }
    Write-Info ("tag 已校验: {0}" -f $ReleaseTag)
}

function Set-ReleaseSourceIdentity {
    $identityJson = & python (Join-Path $script:RepoRoot "scripts/update_package.py") identity --source-root $script:RepoRoot
    if ($LASTEXITCODE -ne 0) { throw "无法固定绿色版源码身份。" }
    $identity = ($identityJson -join "`n") | ConvertFrom-Json
    $env:TCB_RELEASE_SOURCE_COMMIT = $identity.commit
    $env:TCB_RELEASE_SOURCE_FINGERPRINT = $identity.fingerprint
}

function Invoke-PortableBuild {
    param(
        [string]$NormalizedVersion,
        [string]$ArchivePath
    )

    [void](New-Item -ItemType Directory -Path $script:ArtifactsDir -Force)
    Set-ReleaseSourceIdentity

    Write-Step "创建 Windows 绿色版包"
    $arguments = @(
        "-NoProfile",
        "-ExecutionPolicy", "Bypass",
        "-File", $script:PortableBuildScript,
        "-PackageName", ("{0}-windows-x64-{1}" -f $script:PackageBaseName, $NormalizedVersion),
        "-ArtifactPath", $ArchivePath
    )
    if (-not [string]::IsNullOrWhiteSpace($GitRoot)) {
        $arguments += @("-GitRoot", $GitRoot)
    }
    Invoke-CheckedCommand -FilePath "powershell.exe" -Arguments $arguments -FailureMessage "创建 Windows 绿色版包失败"
}

function Assert-ArchiveContainsLegalFiles {
    param([string]$ArchivePath)

    if (-not (Test-Path -LiteralPath $script:ReleaseLegalVerifier -PathType Leaf)) {
        throw "未找到发布归档法律文件校验器: $($script:ReleaseLegalVerifier)"
    }
    Invoke-CheckedCommand -FilePath "python" -Arguments @($script:ReleaseLegalVerifier, $ArchivePath) -FailureMessage "绿色版法律文件校验失败"
}

function Assert-ArchiveUpdatePayload {
    param(
        [string]$ArchivePath,
        [string]$NormalizedVersion,
        [bool]$RequireClean
    )

    $commit = (Invoke-Git -Arguments @("rev-parse", "HEAD") -FailureMessage "读取待发布提交失败" | Out-String).Trim()
    $arguments = @((Join-Path $script:RepoRoot "scripts/update_package.py"), "verify", "--version", $NormalizedVersion, "--commit", $commit, "--source-root", $script:RepoRoot)
    if ($RequireClean) { $arguments += "--require-clean" }
    $arguments += $ArchivePath
    Invoke-CheckedCommand -FilePath "python" -Arguments $arguments -FailureMessage "绿色版版本、提交或文件完整性校验失败"
}

function New-Sha256File {
    param([string]$Path)

    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash.ToLowerInvariant()
    $checksumPath = "$Path.sha256"
    $line = "{0}  {1}" -f $hash, (Split-Path -Leaf $Path)
    Set-Content -LiteralPath $checksumPath -Value $line -Encoding ASCII
    return $checksumPath
}

function Get-GitHubTokenFromCredentialHelper {
    $payload = "protocol=https`nhost=github.com`n`n"
    $previousTerminalPrompt = $env:GIT_TERMINAL_PROMPT
    $previousGcmInteractive = $env:GCM_INTERACTIVE
    try {
        $env:GIT_TERMINAL_PROMPT = "0"
        $env:GCM_INTERACTIVE = "Never"
        $credentialOutput = $payload | git -c credential.interactive=false credential fill 2>$null
        if ($LASTEXITCODE -ne 0) {
            return $null
        }
    } finally {
        $env:GIT_TERMINAL_PROMPT = $previousTerminalPrompt
        $env:GCM_INTERACTIVE = $previousGcmInteractive
    }

    $values = @{}
    foreach ($line in $credentialOutput) {
        if ($line -match "^(?<key>[^=]+)=(?<value>.*)$") {
            $values[$Matches["key"]] = $Matches["value"]
        }
    }

    $password = [string]$values["password"]
    if ([string]::IsNullOrWhiteSpace($password)) {
        return $null
    }
    return $password
}

function Publish-PortableAsset {
    param(
        [string]$ReleaseTag,
        [string]$Repo,
        [string]$ArchivePath,
        [string]$ChecksumPath,
        [string]$ReleaseNotesPath
    )

    $ghCommand = Get-Command gh -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $ghCommand) {
        throw "未找到 gh 命令，请先安装 GitHub CLI。"
    }

    if (-not $env:GH_TOKEN) {
        $helperToken = Get-GitHubTokenFromCredentialHelper
        if ($helperToken) {
            $env:GH_TOKEN = $helperToken
            Write-Info "已从 git credential helper 载入 GitHub 凭据。"
        }
    }

    Write-Step ("上传绿色版到 Release {0}" -f $ReleaseTag)
    $arguments = @((Join-Path $script:ScriptDir "publish_assets.py"), "--repo", $Repo, "--tag", $ReleaseTag)
    if ($ReleaseNotesPath) { $arguments += @("--notes-file", $ReleaseNotesPath) }
    $arguments += @($ArchivePath, $ChecksumPath)
    Invoke-CheckedCommand -FilePath "python" -Arguments $arguments -FailureMessage "发布 GitHub Release 资源失败"
}

try {
    $normalizedVersion = Normalize-Version $Version
    Assert-ValidVersion -Value $normalizedVersion
    $normalizedRepository = Normalize-GitHubRepository $Repository
    $releaseTag = "v$normalizedVersion"
    $shouldBuild = $Mode -ne "PublishOnly"
    $shouldPublish = $Mode -ne "BuildOnly"
    $releaseNotesPath = ""

    Write-Step "检查工作区状态"
    if ($shouldPublish) {
        # The archive records the commit and a dirty flag; a published archive must come from a clean release commit.
        Assert-OriginMatchesRepository -ExpectedRepository $normalizedRepository
        if (@(Get-WorktreeStatus).Count -gt 0) {
            throw "工作区存在未提交改动，不能发布绿色版；请先用 publish-release.ps1 提交并打 tag，或使用 BuildOnly 本地构建。"
        }
    } elseif ($AllowDirtyWorktree) {
        Write-Info "已允许使用当前未提交改动生成本地产物。"
    } elseif (@(Get-WorktreeStatus -TrackedOnly).Count -gt 0) {
        throw "存在未提交的 tracked 改动，请先提交后再生成本地产物，或显式使用 -AllowDirtyWorktree。"
    }

    $currentVersion = Get-AppVersion
    if ($currentVersion -ne $normalizedVersion) {
        throw "绿色版要求 VERSION 当前即为 $normalizedVersion，当前值为 $currentVersion；本脚本不会修改版本号。"
    }
    if ($shouldPublish) {
        Assert-PublishableTag -ReleaseTag $releaseTag
        $releaseNotesPath = Resolve-ReleaseNotesFile -PathText $ReleaseNotesFile
    }

    $archivePath = Join-Path $script:ArtifactsDir ("{0}-windows-x64-{1}.zip" -f $script:PackageBaseName, $normalizedVersion)
    Write-Info ("当前模式: {0}" -f $Mode)
    if ($shouldBuild) {
        Invoke-PortableBuild -NormalizedVersion $normalizedVersion -ArchivePath $archivePath
    } else {
        Write-Info "PublishOnly 模式，复用现有产物。"
        if (-not (Test-Path -LiteralPath $archivePath -PathType Leaf)) {
            throw "未找到 Windows 绿色版包: $archivePath"
        }
        Set-ReleaseSourceIdentity
    }

    Assert-ArchiveContainsLegalFiles -ArchivePath $archivePath
    Assert-ArchiveUpdatePayload -ArchivePath $archivePath -NormalizedVersion $normalizedVersion -RequireClean $shouldPublish
    Write-Info ("Windows 绿色版包: {0}" -f $archivePath)
    $checksumPath = New-Sha256File -Path $archivePath

    if ($shouldPublish) {
        Invoke-CheckedCommand -FilePath "python" -Arguments @(
            (Join-Path $script:RepoRoot "scripts/update_package.py"), "identity", "--source-root", $script:RepoRoot, "--verify"
        ) -FailureMessage "发布前源码身份发生变化"
        Publish-PortableAsset -ReleaseTag $releaseTag -Repo $normalizedRepository -ArchivePath $archivePath -ChecksumPath $checksumPath -ReleaseNotesPath $releaseNotesPath
    } else {
        Write-Info "已跳过 GitHub Release 发布。"
    }

    Write-Host "[完成] 绿色版流程结束" -ForegroundColor Green
} catch {
    Write-Host ("[错误] {0}" -f $_.Exception.Message) -ForegroundColor Red
    exit 1
}
