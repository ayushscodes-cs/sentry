<#
.SYNOPSIS
    Push GridGuard to a Hugging Face Docker Space (without cluttering GitHub main README.md).
.EXAMPLE
    .\scripts\deploy_hf_space.ps1 -SpaceRepo "https://huggingface.co/spaces/<your-hf-username>/gridguard"
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$SpaceRepo
)

$ErrorActionPreference = "Stop"

Write-Host "Preparing temporary hf-space branch..." -ForegroundColor Cyan
git branch -D hf-space 2>$null
git checkout -b hf-space

$hfHeader = @"
---
title: GridGuard — Sentry Agent Tracing
emoji: ⚡
colorFrom: blue
colorTo: green
sdk: docker
app_port: 7860
pinned: false
short_description: Multi-agent city microgrid with Sentry 3.1.0 Agent Tracing & MCP
---

"@

$readme = Get-Content -Raw -Path "README.md"
Set-Content -Path "README.md" -Value ($hfHeader + $readme) -NoNewline -Encoding UTF8

git add README.md
git commit -m "chore: add Hugging Face Spaces Docker frontmatter"

Write-Host "Pushing to Hugging Face Space: $SpaceRepo ..." -ForegroundColor Green
git push --force $SpaceRepo hf-space:main

git checkout main
git branch -D hf-space
Write-Host "Done! Now add Secrets in HF Space Settings -> Variables and secrets:" -ForegroundColor Yellow
Write-Host "  SENTRY_DSN, SENTRY_ORG_SLUG, SENTRY_PROJECT_SLUG, GROQ_API_KEY, GEMINI_API_KEY"
