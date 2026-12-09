#!/usr/bin/env python3
"""Attribution that travels with a render, checked before the file is written.

Two datasets sit behind the clips and they have different terms:
  CMU Graphics Lab Motion Capture Database - no restrictions, no attribution
  legally required, credited anyway because it is the right thing to do.
  Open Motion Project (ACCAD, The Ohio State University) - CC BY 3.0, which
  requires the exact credit in the description of anything published.

So a scene that uses an ACCAD clip cannot export without the publisher's own
attribution string in the manifest. That is a hard gate in render.py: the
credit lines are resolved before the encoder starts, and a missing string
stops the export instead of writing a video that cannot be published.

Which dataset a clip came from is read from its clip id, not from a list kept
by hand: CMU ids are `subject_trial` (111_28), ACCAD ids are named takes
(Male2_A10_LieToCrouch). The manifest stays the single source of truth and is
never edited here.
"""
import json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(HERE, 'mocap', 'ACTIONS_MANIFEST.json')
CMU_ID = re.compile(r'^\d+_\d+$')


class CreditError(Exception):
    """the scene needs a credit line the manifest cannot supply"""


def load(path=MANIFEST):
    with open(path) as fh:
        return json.load(fh)


def source_of(clip):
    return 'cmu' if CMU_ID.match(str(clip or '')) else 'accad'


def _source_entry(m, key):
    for s in m.get('sources', []) or []:
        name = (s.get('name') or '').lower()
        if key == 'cmu' and 'cmu' in name:
            return s
        if key == 'accad' and ('accad' in name or 'open motion' in name):
            return s
    return None


def credits_for(clips, manifest=None):
    """(lines, used) for the named rig clips; raises CreditError on a gap"""
    m = manifest or load()
    want = set(clips)
    acts = [a for a in m.get('actions', [])
            if a.get('action') in want or a.get('clip') in want]
    if not acts:
        raise CreditError('none of these clips are in the manifest: %s' % ', '.join(sorted(want)))
    by_src = {}
    for a in acts:
        by_src.setdefault(source_of(a.get('clip')), []).append(a)
    lines, missing = [], []
    for key in ('cmu', 'accad'):
        if key not in by_src:
            continue
        s = _source_entry(m, key) or {}
        text = s.get('attribution_string')
        if not text:
            if key == 'accad':
                # CC BY 3.0: the credit is a licence condition, so the exact
                # publisher wording has to be there. No wording, no export.
                missing.append(s.get('name') or key)
                continue
            # CMU asks for nothing; credit it anyway in plain words.
            text = ('Motion data: %s. %s Source: %s'
                    % (s.get('name') or 'CMU Graphics Lab Motion Capture Database',
                       (s.get('licence') or '').rstrip('.'),
                       s.get('url') or 'http://mocap.cs.cmu.edu/'))
        lines.append(text)
        used = 'Clips used (%s): ' % (s.get('name') or key) + '; '.join(
            '%s = %s' % (a['action'], a.get('clip')) for a in sorted(by_src[key], key=lambda a: a['action']))
        lines.append(used)
    if missing:
        raise CreditError(
            'no publisher-formatted attribution string in the manifest for: %s. '
            'A render that uses these clips cannot be published without it, so it does not export.'
            % ', '.join(missing))
    return lines, by_src


def for_scene(spec, manifest=None):
    clips = set()
    figs = spec.get('figures') or [spec.get('figure')] or []
    for f in figs:
        if f and f.get('clip'):
            clips.add(f['clip'])
    lines, _ = credits_for(clips, manifest)
    return lines


def write_for_scene(spec, out_path, manifest=None):
    lines = for_scene(spec, manifest)
    p = os.path.splitext(out_path)[0] + '.credits.txt'
    with open(p, 'w') as fh:
        fh.write('Credits required for this video. Paste into the description.\n\n')
        for l in lines:
            fh.write(l + '\n')
    return p, lines


if __name__ == '__main__':
    import sys
    m = load()
    for s in m.get('sources', []):
        print('%-42s %s' % (s.get('name'), 'string present' if s.get('attribution_string') else 'NO STRING'))
    for act in m.get('actions', []):
        print('  %-12s %-26s %s' % (act.get('action'), act.get('clip'), source_of(act.get('clip'))))
    for c in sys.argv[1:]:
        print('--', c)
        for l in for_scene({'figure': {'clip': c}}):
            print('  ' + l)


def publish_text(spec, credit_lines):
    """the text that goes out with the file: title, then the description with the
    required credit filled in. A description without the {credits} placeholder
    still gets the credit appended, so it cannot be dropped on the way to the
    upload form."""
    pub = spec.get('publish') or {}
    desc = pub.get('description') or ''
    block = '\n'.join(credit_lines)
    desc = desc.replace('{credits}', block) if '{credits}' in desc else desc.rstrip() + '\n\n' + block
    return 'TITLE\n%s\n\nDESCRIPTION\n%s\n' % ((pub.get('title') or '').strip(), desc.strip())
