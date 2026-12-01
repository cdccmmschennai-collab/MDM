param(
    [string]$SourcePath = "D:\excercise\ex3\myproject",
    [string]$DeployPath = "D:\excercise\ex3\myproject_deploy"
)

Write-Host "`n[Step 0] Validating paths..."

# Ensure SourcePath exists
$SourcePath = (Resolve-Path $SourcePath).Path

# Create DeployPath if it doesn't exist
if (-not (Test-Path $DeployPath)) {
    New-Item -ItemType Directory -Path $DeployPath -Force | Out-Null
}

# Step 1: Compile all .py files to .pyc except manage.py
Write-Host "[Step 1/6] Compiling .py files to .pyc..."
Get-ChildItem -Path $SourcePath -Recurse -Include *.py | ForEach-Object {
    if ($_.Name -ne "manage.py") {
        python -m compileall -b $_.FullName | Out-Null
    }
}

# Step 2: Copy folders recursively preserving structure
Write-Host "[Step 2/6] Copying project and app folders with folder structure preserved..."

function Copy-FolderPreserveStructure($src, $dst) {
    # Create the folder if it doesn't exist
    if (-not (Test-Path $dst)) { New-Item -ItemType Directory -Path $dst -Force | Out-Null }

    # Copy __init__.py and manage.py as .py
    Get-ChildItem -Path $src -File -Include manage.py, __init__.py | ForEach-Object {
        Copy-Item $_.FullName -Destination (Join-Path $dst $_.Name) -Force
    }

    # Copy .pyc files
    Get-ChildItem -Path $src -File -Include *.pyc | ForEach-Object {
        Copy-Item $_.FullName -Destination (Join-Path $dst $_.Name) -Force
    }

    # Recurse into subfolders (apps or other folders)
    Get-ChildItem -Path $src -Directory | ForEach-Object {
        $newDst = Join-Path $dst $_.Name
        Copy-FolderPreserveStructure $_.FullName $newDst
    }
}

Copy-FolderPreserveStructure $SourcePath $DeployPath

# Step 3: Copy static and templates folders
Write-Host "[Step 3/6] Copying static and templates folders..."
foreach ($folder in @("static","templates")) {
    $srcFolder = Join-Path $SourcePath $folder
    if (Test-Path $srcFolder) {
        Copy-Item -Path $srcFolder -Destination $DeployPath -Recurse
    }
}

Write-Host "[Step 4/6] Deployment folder structure created successfully!"
Write-Host "[Step 5/6] Deployment folder location: $DeployPath"
Write-Host "[Step 6/6] You can now run:"
Write-Host "`tcd $DeployPath"
Write-Host "`tpython manage.py runserver"
