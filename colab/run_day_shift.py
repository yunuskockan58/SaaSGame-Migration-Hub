#!/usr/bin/env python3
"""SaaSGame 08:00-16:00 single-pass day-shift migration runner for Google Colab.

Translates every pending file in dependency order:
  core_office -> sim -> office -> ui -> qa -> tests
Uses single-pass translation (no wasted per-file retries on missing sibling classes),
applies deterministic C# cleanup, pushes every file to GitHub, and runs a full
`dotnet build` report right after `core_office` + `sim` complete.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
import traceback
from collections import Counter
from pathlib import Path

from openai import OpenAI

WORK = Path('/content/migration_work')
hub = WORK / 'hub'
src_repo = WORK / 'source'
tgt_repo = WORK / 'target'

# Always pull latest rules, GlobalUsings.cs, and manifest
subprocess.run(['git', '-C', str(hub), 'pull', '--rebase'], check=True)
subprocess.run(['git', '-C', str(tgt_repo), 'pull', '--rebase'], check=True)

client = OpenAI(base_url='http://127.0.0.1:8000/v1', api_key='local')
manifest_path = hub / 'migration' / 'manifest.json'
contracts_path = hub / 'migration' / 'api_contracts.json'
logs_dir = hub / 'migration' / 'logs'
logs_dir.mkdir(parents=True, exist_ok=True)
glossary = (hub / 'migration' / 'glossary.md').read_text(encoding='utf-8')

manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
contracts = json.loads(contracts_path.read_text(encoding='utf-8'))

MODEL_ID = os.environ.get('MODEL_ID', 'Qwen/Qwen2.5-Coder-32B-Instruct-AWQ')
MAX_CTX = int(os.environ.get('MAX_CTX', '32768'))
MAX_HOURS = float(os.environ.get('MAX_HOURS', '7.5'))  # Soft stop so final git push completes cleanly
ONLY_LAYER = os.environ.get('ONLY_LAYER', '').strip() or None
MAX_FILES = int(os.environ.get('MAX_FILES', '0'))  # 0 = unlimited
LAYER_ORDER = [ONLY_LAYER] if ONLY_LAYER else ['core_office', 'sim', 'office', 'ui', 'qa', 'tests']


def extract_and_clean_csharp(text: str) -> str:
    blocks = re.findall(r'```(?:csharp|cs)?\s*\n(.*?)```', text, re.DOTALL)
    code = max(blocks, key=len) if blocks else text
    # Strip any stray markdown fences inside/around code
    code = re.sub(r'^```[a-zA-Z]*\s*$', '', code, flags=re.MULTILINE).strip() + '\n'
    # Deterministic GDScript-ism fixes
    code = code.replace('res://data/', 'Data/').replace('res://assets/', 'Art/').replace('res://', '')
    code = code.replace('public static class ', 'public class ')
    code = re.sub(r'\.Keys\(\)', '.Keys', code)
    code = re.sub(r'\.Values\(\)', '.Values', code)
    code = re.sub(r'\.Size\(\)', '.Count', code)
    code = re.sub(r'\bVariant\b', 'object', code)
    return code


def extract_signatures(cs_code: str) -> str:
    sig_re = re.compile(
        r'^\s*(namespace\s+[\w.]+|public\s+(?:sealed\s+|abstract\s+|readonly\s+|partial\s+|virtual\s+|override\s+)*'
        r'(?:class|struct|interface|enum|[\w<>?,\s]+\s+\w+\s*[\({=]))'
    )
    lines = [ln.strip()[:160] for ln in cs_code.splitlines() if sig_re.match(ln) and not ln.strip().startswith('//')]
    return '\n'.join(lines[:120])


def save_state() -> None:
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    contracts_path.write_text(json.dumps(contracts, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def push_all(commit_msg: str, tgt_file: str | None = None) -> None:
    try:
        if tgt_file:
            subprocess.run(['git', '-C', str(tgt_repo), 'add', tgt_file], check=True)
            subprocess.run(['git', '-C', str(tgt_repo), 'commit', '-m', commit_msg], check=True)
            subprocess.run(['git', '-C', str(tgt_repo), 'push'], check=True)
        subprocess.run(['git', '-C', str(hub), 'add', 'migration/manifest.json', 'migration/api_contracts.json', 'migration/logs'], check=True)
        subprocess.run(['git', '-C', str(hub), 'commit', '-m', commit_msg], check=True)
        subprocess.run(['git', '-C', str(hub), 'push'], check=True)
    except Exception as e:
        print(f'  [PUSH UYARI] {e}')


def translate_one(item: dict) -> bool:
    gd_code = (src_repo / item['source']).read_text(encoding='utf-8', errors='replace')
    dep_sigs = {'CoreRuntime': contracts['contracts'].get('CoreRuntime', '')}
    for d in item['depends_on']:
        if d in contracts['contracts']:
            dep_sigs[d] = contracts['contracts'][d][:1000]

    out_file = tgt_repo / item['target']
    out_file.parent.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / (item['source'].replace('/', '__') + '.log')

    sys_msg = (
        'You are a strict Godot 4 GDScript to Unity 6 C#/.NET migration engine. '
        'Output ONLY a single valid, complete C# code block with NO explanation.\n\n' + glossary
    )
    user_prompt = (
        f"Convert `{item['source']}` (layer: {item['layer']}) to `{item['target']}`.\n"
        "Rules:\n"
        "- No Godot APIs, no `: RefCounted`, no `public static class`, no `NotImplementedException`, no `// TODO`, no `Variant`.\n"
        "- Use `public static readonly` (NOT `const`) for Dictionary/List/Vector/array fields.\n"
        "- Use `DictExtensions` (`GetOrDefault`, `GetInt`, `GetDouble`, `GetBool`, `GetString`, `GetDict`, `GetList`) for Dictionary access.\n"
        "- Use `list.Count` (NOT `.Size()`) and `dict.Keys` (NOT `.Keys()`).\n"
        f"Dependent C# contracts:\n{json.dumps(dep_sigs, indent=2)}\n\n"
        f"Source GDScript:\n```gdscript\n{gd_code}\n```\n"
    )
    est_in = (len(sys_msg) + len(user_prompt)) // 3
    if est_in > MAX_CTX - 1500:
        msg = f'CONTEXT_TOO_LARGE: ~{est_in} tokens > {MAX_CTX - 1500}'
        item['status'] = 'blocked'
        item['last_error'] = msg
        log_file.write_text(msg, encoding='utf-8')
        return False

    max_out = max(1024, min(12288, MAX_CTX - 512 - est_in))
    try:
        resp = client.chat.completions.create(
            model=MODEL_ID,
            temperature=0.0,
            max_tokens=max_out,
            timeout=600,
            messages=[
                {'role': 'system', 'content': sys_msg},
                {'role': 'user', 'content': user_prompt},
            ],
        )
        cs_code = extract_and_clean_csharp(resp.choices[0].message.content)
        out_file.write_text(cs_code, encoding='utf-8')
        item['status'] = 'translated' if item['layer'] in ('core_office', 'sim', 'tests') else 'done'
        item['retries'] = 0
        item['last_error'] = None
        contracts['contracts'][item['source']] = extract_signatures(cs_code)
        if log_file.exists():
            log_file.unlink()
        return True
    except Exception as e:
        msg = f'LLM_ERROR: {e}\n{traceback.format_exc()}'
        item['status'] = 'blocked'
        item['last_error'] = msg[-2000:]
        log_file.write_text(msg, encoding='utf-8')
        return False


def run_core_build_report() -> None:
    print('\n=== CORE TOPLU DERLEME RAPORU (dotnet build) ===')
    res = subprocess.run(
        ['dotnet', 'build', 'dotnet/SaaSGame.Core.csproj', '--no-restore'],
        cwd=tgt_repo,
        capture_output=True,
        text=True,
    )
    report = (res.stdout + '\n' + res.stderr)[-30000:]
    report_path = logs_dir / '_core_build_report.log'
    report_path.write_text(report, encoding='utf-8')
    err_lines = [ln for ln in report.splitlines() if ': error CS' in ln]
    print(f'Core build exit={res.returncode} | Toplam error CS sayisi: {len(err_lines)}')
    push_all(f'report: core_build exit={res.returncode} errors={len(err_lines)}')


def main() -> None:
    t0 = time.time()
    deadline = t0 + MAX_HOURS * 3600
    processed = 0
    core_report_done = False

    for layer in LAYER_ORDER:
        if time.time() >= deadline:
            print(f'\n[SURE DOLDU] {MAX_HOURS} saat sinirina ulasildi, temiz cikis yapiliyor.')
            break
        if layer == 'office' and not core_report_done:
            run_core_build_report()
            core_report_done = True

        layer_items = [it for it in manifest['files'] if it['layer'] == layer and it['status'] == 'pending']
        if not layer_items:
            continue
        print(f'\n=== KATMAN: {layer} ({len(layer_items)} bekleyen dosya) ===')
        for item in layer_items:
            if time.time() >= deadline or (MAX_FILES > 0 and processed >= MAX_FILES):
                print(f'\n[LIMIT] Sure veya MAX_FILES ({MAX_FILES}) sinirina ulasildi.')
                break
            ft0 = time.time()
            print(f"[{item['order']}/320] {layer}: {item['source']} ({item['line_count']}L)...")
            ok = translate_one(item)
            save_state()
            push_all(
                f"migrate({item['layer']}): {item['source']} -> {item['status']}",
                tgt_file=item['target'] if ok else None,
            )
            elapsed = time.time() - ft0
            total_min = (time.time() - t0) / 60
            print(f"  -> {item['status'].upper()} ({elapsed:.1f} sn | toplam {total_min:.1f} dk | islenen: {processed + 1})")
            processed += 1

    print(f'\n=== GUNLUK VARDIYA BITTI! Islenen: {processed} | Sure: {(time.time() - t0) / 3600:.2f} saat ===')
    print('Durum ozeti:', Counter(f['status'] for f in manifest['files']))


if __name__ == '__main__':
    main()
