"""Read-only local Git inventory for the eventual three-lane release.

Does not merge, fetch, push, run tests, CI, replay, or benchmark. Run only
when the three agents have supplied their local commit IDs. Prints a manifest
for manual review; this manifest does not authorize integration or establish
measurement correctness.
"""
from argparse import ArgumentParser
import json
from pathlib import Path
import subprocess


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('checkout', type=Path)
    p.add_argument('--base', required=True)
    for lane in ('a', 'b', 'c'):
        p.add_argument('--lane-' + lane, required=True)
    p.add_argument('--performance', required=True)
    p.add_argument('--mapper', required=True)
    args = p.parse_args()
    root = args.checkout.resolve()

    def git(*cmd):
        return subprocess.check_output(['git', '-C', str(root), *cmd], stderr=subprocess.PIPE)

    def commit(ref):
        return git('rev-parse', '--verify', '--end-of-options', ref + '^{commit}').decode().strip()

    def files(base, head):
        return sorted(set(x.decode('utf-8', 'surrogateescape') for x in
                          git('diff', '--no-renames', '--name-only', '-z', base, head).split(b'\0') if x))

    def ancestry(base, head):
        return subprocess.run(['git', '-C', str(root), 'merge-base', '--is-ancestor', base, head],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0

    base = commit(args.base)
    heads = {k: commit(v) for k, v in {'A': args.lane_a, 'B': args.lane_b,
             'C': args.lane_c, 'performance': args.performance, 'mapper': args.mapper}.items()}
    changes = {}
    for lane, head in heads.items():
        fork = git('merge-base', base, head).decode().strip()
        changes[lane] = {'head': head, 'fork': fork, 'base_ancestor': ancestry(base, head),
                         'paths': files(fork, head)}
    overlaps = {}
    labels = list(changes)
    for i, a in enumerate(labels):
        for b in labels[i+1:]:
            shared = sorted(set(changes[a]['paths']) & set(changes[b]['paths']))
            if shared:
                overlaps[a + ':' + b] = shared
    # Exact tree comparison is useful for the overlapping performance PRs;
    # distinct trees must NOT be treated as proof that one subsumes the other.
    perf_paths = set(changes['mapper']['paths'])
    mismatches = sorted(path for path in perf_paths if
                        git('ls-tree', '-z', heads['performance'], '--', path) !=
                        git('ls-tree', '-z', heads['mapper'], '--', path))
    truth_paths = {lane: [path for path in row['paths'] if path.startswith('benchmarks/frozen_holdout/')]
                   for lane, row in changes.items()}
    print(json.dumps({'schema': 'lane3-local-release-inputs-v1', 'base': base,
                      'inputs': changes, 'overlapping_paths_require_review': overlaps,
                      'mapper_paths_with_different_final_blobs': mismatches,
                      'truth_paths_require_separate_owner_evidence_review': truth_paths,
                      'dirty_worktree': bool(git('status', '--porcelain', '-z')),
                      'integration_performed': False, 'validation_performed': False,
                      'release_authorized': False}, indent=2, ensure_ascii=True))


if __name__ == '__main__':
    main()
