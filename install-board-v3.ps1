param([string]$Device = '192.0.2.10', [switch]$CareOnly)
$ErrorActionPreference = 'Stop'
$opts = @('-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=6')
$board = Join-Path $PSScriptRoot 'board'
if ($Device -notmatch '^\d{1,3}(\.\d{1,3}){3}$' -or -not ([ipaddress]::TryParse($Device, [ref]$null))) { throw 'Use a CAM IPv4 address' }
$remote = "root@$Device"

$models = if ($env:PINE_FALL_MODELS) { $env:PINE_FALL_MODELS } else { Join-Path $PSScriptRoot '../work/fall-detection-vison/models/exports' }
$weights = @('fall_detector.onnx','fall_detector.onnx.data')
foreach ($file in $weights) {
  if (-not (Test-Path -LiteralPath (Join-Path $models $file) -PathType Leaf)) { throw "Missing $file. Set PINE_FALL_MODELS to your authorized ONNX exports folder." }
}
$stage = ([string](& ssh @opts $remote 'mktemp -d /root/pinesight-v3-stage.XXXXXX')).Trim()
if ($LASTEXITCODE -ne 0 -or $stage -notmatch '^/root/pinesight-v3-stage\.[A-Za-z0-9]{6}$') {
  throw 'Could not create a safe CAM staging directory; no installed app was changed.'
}
$ok = $false
try {
  & ssh @opts $remote "mkdir -p '$stage/pinesight' '$stage/caremotion'"
  if ($LASTEXITCODE -ne 0) { throw 'Could not create CAM staging subdirectories.' }

  $uploads = @(
    @{ From='hub_profile.py'; To='pinesight/hub_profile.py' },
    @{ From='main.py'; To='pinesight/main.py' },
    @{ From='pull.py'; To='pinesight/pull.py' },
    @{ From='catalog.py'; To='pinesight/catalog.py' },
    @{ From='profiles.py'; To='pinesight/profiles.py' },
    @{ From='vision.py'; To='pinesight/vision.py' },
    @{ From='pinesight_sdk.py'; To='pinesight/pinesight_sdk.py' },
    @{ From='app.yaml'; To='pinesight/app.yaml' },
    @{ From='pinesight_app.json'; To='pinesight/pinesight_app.json' },
    @{ From='icon.png'; To='pinesight/icon.png' },
    @{ From='caremotion_main.py'; To='caremotion/main.py' },
    @{ From='activity.py'; To='caremotion/activity.py' },
    @{ From='care_review.py'; To='caremotion/care_review.py' },
    @{ From='fall_core.py'; To='caremotion/fall_core.py' },
    @{ From='cam_lstm.py'; To='caremotion/cam_lstm.py' },
    @{ From='pose_track.py'; To='caremotion/pose_track.py' },
    @{ From='scene_observer.py'; To='caremotion/scene_observer.py' },
    @{ From='caremotion.py'; To='caremotion/caremotion.py' },
    @{ From='profiles.py'; To='caremotion/profiles.py' },
    @{ From='vision.py'; To='caremotion/vision.py' },
    @{ From='pinesight_sdk.py'; To='caremotion/pinesight_sdk.py' },
    @{ From='caremotion.yaml'; To='caremotion/app.yaml' },
    @{ From='caremotion_app.json'; To='caremotion/pinesight_app.json' },
    @{ From='icon.png'; To='caremotion/icon.png' }
  )
  foreach ($item in $uploads) {
    $source = Join-Path $board $item.From
    if (-not (Test-Path -LiteralPath $source -PathType Leaf)) { throw "Required board file missing: $source" }
    & scp @opts $source "${remote}:$stage/$($item.To)"
    if ($LASTEXITCODE -ne 0) { throw "Upload failed: $($item.From)" }
  }
  foreach ($file in $weights) {
    & scp @opts (Join-Path $models $file) "${remote}:$stage/caremotion/$file"
    if ($LASTEXITCODE -ne 0) { throw "Upload failed: $file" }
  }
  $smoke = Join-Path $PSScriptRoot 'tools/care_smoke.py'
  & scp @opts $smoke "${remote}:$stage/care_smoke.py"
  if ($LASTEXITCODE -ne 0) { throw 'Could not upload synthetic CareMotion check.' }
  $script = Join-Path $board 'deploy-v3.sh'
  & scp @opts $script "${remote}:$stage/deploy-v3.sh"
  if ($LASTEXITCODE -ne 0) { throw 'Could not upload deployment verifier.' }
  $scope = if ($CareOnly) { 'care' } else { 'all' }
  & ssh @opts $remote "sh '$stage/deploy-v3.sh' '$stage' '$scope'"
  if ($LASTEXITCODE -ne 0) { throw 'CAM-side validation or installation failed; the script attempted rollback.' }
  $ok = $true
} finally {
  if ($ok) { & ssh @opts $remote "rm -rf '$stage'" | Out-Null }
}
