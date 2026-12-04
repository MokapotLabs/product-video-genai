#!/usr/bin/env python3
"""Prove that the PHP, Node and Python editions share one pipeline contract.

1. The repository tracks exactly one pipeline.yaml (at the root).
2. Compiling it for PHP, TypeScript and Python yields an identical pipeline contract and the same
   step manifest; only the manifest's language `target` differs.
3. Any edition that has already been built (`<edition>/generated/`) is not stale.
"""
import json
import os
import pathlib
import shlex
import subprocess
import tempfile

root = pathlib.Path(__file__).resolve().parents[1]
tpf = shlex.split(os.getenv('TPF_BIN', 'tpf'))
editions = {'php': 'php', 'node': 'ts', 'python': 'py'}
contract_path = 'META-INF/pipeline/pipeline-contract.json'
manifest_path = 'META-INF/pipeline/polyglot-manifest.json'

tracked = subprocess.run(['git', 'ls-files', '*pipeline.yaml', '*pipeline.yml'], cwd=root,
                         capture_output=True, text=True, check=True).stdout.split()
assert tracked == ['pipeline.yaml'], f'Expected only the shared root pipeline.yaml, found {tracked}'


def without_target(manifest: dict) -> dict:
    return {key: value for key, value in manifest.items() if key != 'target'}


with tempfile.TemporaryDirectory(prefix='product-video-contract-') as scratch:
    contracts, manifests = {}, {}
    for edition, lang in editions.items():
        out = pathlib.Path(scratch) / edition
        subprocess.run([*tpf, 'generate', '--lang', lang, '-p', str(root / 'pipeline.yaml'), '-o', str(out)],
                       check=True, capture_output=True)
        contracts[edition] = (out / contract_path).read_bytes()
        manifests[edition] = json.loads((out / manifest_path).read_text())
        assert manifests[edition]['target'] in ('php', 'typescript', 'python'), manifests[edition]['target']

    assert len(set(contracts.values())) == 1, 'pipeline-contract.json differs between editions'
    reference = without_target(manifests['php'])
    for edition, manifest in manifests.items():
        assert without_target(manifest) == reference, f'{edition} step manifest differs from PHP'
    version = reference['contractVersion']
    print(f'PASS one pipeline.yaml compiles to one contract for php, node and python ({version})')

    for edition in editions:
        built = root / edition / 'generated' / manifest_path
        if built.is_file():
            current = json.loads(built.read_text())['contractVersion']
            assert current == version, f'{edition}/generated is stale ({current}); run {edition}/bin/build'
            print(f'PASS {edition}/generated matches the shared contract')
        else:
            print(f'SKIP {edition}/generated has not been built yet')
