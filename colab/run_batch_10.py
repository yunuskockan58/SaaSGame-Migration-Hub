#!/usr/bin/env python3
"""SaaSGame Godot 4 -> Unity 6 (C#) 10-file batch runner for Google Colab (L4 + Qwen2.5-Coder-14B-Instruct-AWQ)."""

from __future__ import annotations

import json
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

# Always pull latest rules/contracts/code before starting a batch
subprocess.run(['git', '-C', str(hub), 'pull', '--ff-only'], check=True)
subprocess.run(['git', '-C', str(tgt_repo), 'pull', '--ff-only'], check=True)

client = OpenAI(base_url='http://127.0.0.1:8000/v1', api_key='local')
manifest_path = hub / 'migration' / 'manifest.json'
contracts_path = hub / 'migration' / 'api_contracts.json'
logs_dir = hub / 'migration' / 'logs'
logs_dir.mkdir(parents=True, exist_ok=True)
glossary = (hub / 'migration' / 'glossary.md').read_text(encoding='utf-8')

manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
contracts = json.loads(contracts_path.read_text(encoding='utf-8'))

MODEL_ID = 'Qwen/Qwen2.5-Coder-14B-Instruct-AWQ'
MAX_CTX = 16384
MAX_TOTAL = 10
LAYER_ORDER = ['core_office', 'sim', 'office', 'ui', 'qa', 'tests']


def extract_csharp_block(text: str) -> str:
    blocks = re.findall(r'```(?:csharp|cs)?\s*\n(.*?)```', text, re.DOTALL)
    code = (max(blocks, key=len) if blocks else text).strip() + '\n'
    return code.replace('res://data/', 'Data/').replace('res://assets/', 'Art/').replace('res://', '')


def extract_signatures(cs_code: str) -> str:
    sig_re = re.compile(
        r'^\s*(namespace\s+[\w.]+|public\s+(?:sealed\s+|abstract\s+|readonly\s+|partial\s+|virtual\s+|override\s+)*'
        r'(?:class|struct|interface|enum|[\w<>?,\s]+\s+\w+\s*[\({=]))'
    )
    lines = [ln.strip()[:160] for ln in cs_code.splitlines() if sig_re.match(ln) and not ln.strip().startswith('//')]
    return '\n'.join(lines[:120])


def check_code_quality(cs_code: str, layer: str) -> str:
    bad = []
    if layer in ('sim', 'core_office', 'tests') and 'using UnityEngine' in cs_code:
        bad.append('Forbidden `using UnityEngine` in Core/Tests layer.')
    for tok in ('GD.Print', 'PackedScene', 'extends RefCounted', 'NotImplementedException', 'public static class '):
        if tok in cs_code:
            bad.append(f'Forbidden token `{tok}` found. Remove it and implement properly.')
    return '\n'.join(bad)


def run_verify(layer: str):
    if layer in ('sim', 'core_office'):
        return subprocess.run(
            ['dotnet', 'build', 'dotnet/SaaSGame.Core.csproj', '--no-restore'],
            cwd=tgt_repo,
            capture_output=True,
            text=True,
        )
    if layer == 'tests':
        return subprocess.run(
            ['dotnet', 'test', 'dotnet/SaaSGame.Tests.csproj', '--no-restore'],
            cwd=tgt_repo,
            capture_output=True,
            text=True,
        )
    return None


def safe_push_checkpoint(item: dict, ok: bool) -> None:
    try:
        if ok:
            subprocess.run(['git', '-C', str(tgt_repo), 'add', item['target']], check=True)
            subprocess.run(
                ['git', '-C', str(tgt_repo), 'commit', '-m', f"migrate({item['layer']}): {item['source']} -> {item['target']}"],
                check=True,
            )
            subprocess.run(['git', '-C', str(tgt_repo), 'push'], check=True)
        subprocess.run(['git', '-C', str(hub), 'add', 'migration/manifest.json', 'migration/api_contracts.json', 'migration/logs'], check=True)
        subprocess.run(['git', '-C', str(hub), 'commit', '-m', f"checkpoint({item['status']}): {item['source']}"], check=True)
        subprocess.run(['git', '-C', str(hub), 'push'], check=True)
    except Exception as e:
        print(f"  [PUSH UYARI] {item['source']}: {e}")


def save_state() -> None:
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    contracts_path.write_text(json.dumps(contracts, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def migrate_one(item: dict, max_retries: int = 2) -> bool:
    gd_code = (src_repo / item['source']).read_text(encoding='utf-8', errors='replace')
    dep_sigs = {'CoreRuntime': contracts['contracts'].get('CoreRuntime', '')}
    for d in item['depends_on']:
        if d in contracts['contracts']:
            dep_sigs[d] = contracts['contracts'][d][:1200]

    out_file = tgt_repo / item['target']
    out_file.parent.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / (item['source'].replace('/', '__') + '.log')

    sys_msg = (
        'You are a strict Godot 4 GDScript to Unity 6 C#/.NET migration engine. '
        'Output ONLY a single valid, complete C# code block.\n\n' + glossary
    )
    base_prompt = (
        f"Convert `{item['source']}` (layer: {item['layer']}) to `{item['target']}`.\n"
        "Rules: No Godot APIs, no `: RefCounted`, no `public static class`, no `NotImplementedException`, no `// TODO`.\n"
        "Use `public static readonly` (NOT `const`) for Dictionary/List/Vector/array fields.\n"
        "Use `DictExtensions` (`GetOrDefault`, `GetInt`, `GetDouble`, `GetBool`, `GetString`, `GetDict`, `GetList`) for Dictionary access.\n"
        f"Dependent C# contracts:\n{json.dumps(dep_sigs, indent=2)}\n\n"
        f"Source GDScript:\n```gdscript\n{gd_code}\n```\n"
    )
    est_base_tokens = (len(sys_msg) + len(base_prompt)) // 3
    if est_base_tokens > MAX_CTX - 1500:
        msg = f'CONTEXT_TOO_LARGE: ~{est_base_tokens} tokens > {MAX_CTX - 1500}'
        item['status'] = 'blocked'
        item['last_error'] = msg
        log_file.write_text(msg, encoding='utf-8')
        return False

    error_feedback = ''
    for attempt in range(1, max_retries + 1):
        user_prompt = base_prompt
        if error_feedback:
            user_prompt += f'\nPrevious validation/build error (attempt {attempt - 1}):\n{error_feedback[-2000:]}\nFix ALL errors completely.'

        est_in = (len(sys_msg) + len(user_prompt)) // 3
        max_out = max(1024, min(6144, MAX_CTX - 256 - est_in))

        try:
            resp = client.chat.completions.create(
                model=MODEL_ID,
                temperature=0.0,
                max_tokens=max_out,
                timeout=300,
                messages=[
                    {'role': 'system', 'content': sys_msg},
                    {'role': 'user', 'content': user_prompt},
                ],
            )
            cs_code = extract_csharp_block(resp.choices[0].message.content)
        except Exception as e:
            error_feedback = f'LLM_ERROR: {e}'
            item['retries'] = attempt
            item['last_error'] = error_feedback
            log_file.write_text(error_feedback + '\n' + traceback.format_exc(), encoding='utf-8')
            continue

        leak_err = check_code_quality(cs_code, item['layer'])
        if leak_err:
            error_feedback = leak_err
            item['retries'] = attempt
            item['last_error'] = error_feedback
            log_file.write_text(error_feedback, encoding='utf-8')
            continue

        out_file.write_text(cs_code, encoding='utf-8')
        res = run_verify(item['layer'])
        if res is None or res.returncode == 0:
            item['status'] = 'done'
            item['retries'] = attempt - 1
            item['last_error'] = None
            contracts['contracts'][item['source']] = extract_signatures(cs_code)
            if log_file.exists():
                log_file.unlink()
            return True

        error_feedback = (res.stdout + '\n' + res.stderr)[-4000:]
        item['retries'] = attempt
        item['last_error'] = error_feedback
        log_file.write_text(error_feedback, encoding='utf-8')

    if item['layer'] in ('sim', 'core_office', 'tests') and out_file.exists():
        out_file.unlink()
    item['status'] = 'blocked'
    return False


def main() -> None:
    t0 = time.time()
    processed = 0
    for layer in LAYER_ORDER:
        if processed >= MAX_TOTAL:
            break
        layer_items = [it for it in manifest['files'] if it['layer'] == layer and it['status'] == 'pending']
        if not layer_items:
            continue
        print(f'\n=== KATMAN: {layer} ({len(layer_items)} bekleyen) ===')
        for item in layer_items:
            ft0 = time.time()
            print(f"[{item['order']}/320] {layer}: {item['source']} ({item['line_count']}L)...")
            try:
                ok = migrate_one(item)
            except Exception as e:
                ok = False
                item['status'] = 'blocked'
                item['last_error'] = f'UNEXPECTED: {e}'
                print(f'  [HATA] {e}')
            save_state()
            safe_push_checkpoint(item, ok)
            print(f"  -> {item['status'].upper()} (retries={item['retries']}, sure={time.time() - ft0:.1f} sn)")
            processed += 1
            if processed >= MAX_TOTAL:
                break

    print(f'\n=== PARTI BITTI! Islenen: {processed} | Sure: {(time.time() - t0) / 60:.1f} dk ===')
    print('Durum ozeti:', Counter(f['status'] for f in manifest['files']))


if __name__ == '__main__':
    main()
