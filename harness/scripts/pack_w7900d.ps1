# 本机打包：Harness 栈 + mc-agent-api 源码（不含 node_modules / 大权重）
$ErrorActionPreference = 'Stop'
$root = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$out = Join-Path $root '_upload_harness_w7900d.zip'

python -c @"
import zipfile
from pathlib import Path
root = Path(r'$($root -replace '\\','\\\\')')
out = Path(r'$($out -replace '\\','\\\\')')
include = ['harness', 'actor', 'planner', 'perceiver', 'tripartite', 'RULES.md', 'mc-agent-api']
skip_parts = {'__pycache__', '.git', 'node_modules', 'outputs', 'sft_data', 'bases', 'runs', '.venv', 'venv', 'runs'}
skip_suffix = {'.pyc', '.pt', '.bin', '.safetensors', '.gguf', '.zip'}
skip_names = {'config.json', '.deepseek-api-key', 'package-lock.json'}
count = 0
with zipfile.ZipFile(out, 'w', compression=zipfile.ZIP_DEFLATED) as z:
    for name in include:
        p = root / name
        if p.is_file():
            z.write(p, arcname=name.replace('\\\\', '/'))
            count += 1
            continue
        for f in p.rglob('*'):
            if not f.is_file():
                continue
            rel = f.relative_to(root)
            if any(part in skip_parts for part in rel.parts):
                continue
            if f.name in skip_names and 'mc-agent-api' in rel.parts:
                # 不把本机含密 config.json 打进包；用 example
                if f.name == 'config.json':
                    continue
            if f.suffix.lower() in skip_suffix:
                continue
            if f.stat().st_size > 30_000_000:
                continue
            # 跳过磁盘残留 competition/coe（可不传）
            if 'src' in rel.parts and rel.parts[-2] in {'coe', 'competition'}:
                continue
            z.write(f, arcname=rel.as_posix())
            count += 1
print('files', count, '->', out, 'bytes', out.stat().st_size)
"@

Write-Host "OK: $out"
