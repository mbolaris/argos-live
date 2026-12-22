#!/usr/bin/env python3
"""Assess a raw ISO prefix against a saved layout. Never opens a physical device."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat


def assess(image_bytes, layout):
    if not isinstance(layout, dict) or type(layout.get('mounted')) is not bool:
        raise ValueError('Layout must specify whether the device is mounted')
    sector = layout.get('sector_bytes')
    capacity = layout.get('device_bytes')
    if type(sector) is not int or sector <= 0 or sector & (sector - 1):
        raise ValueError('Invalid sector size')
    if type(capacity) is not int or capacity <= 0 or capacity % sector:
        raise ValueError('Invalid device capacity')
    if type(image_bytes) is not int or image_bytes <= 0 or image_bytes % sector:
        raise ValueError('Image must contain whole sectors')
    ranges = layout.get('protected_ranges')
    if not isinstance(ranges, list) or not ranges:
        raise ValueError('At least one protected range is required')
    overlaps = []
    for item in ranges:
        if not isinstance(item, dict) or not isinstance(item.get('name'), str) or not item['name']:
            raise ValueError('Each protected range needs a name')
        start, size = item.get('start_bytes'), item.get('size_bytes')
        if (type(start) is not int or type(size) is not int or start < 0 or size <= 0
                or start % sector or size % sector or start + size > capacity):
            raise ValueError('Invalid protected range')
        length = max(0, min(image_bytes, start + size) - start)
        if length:
            overlaps.append({'name': item['name'], 'overlap_bytes': length})
    blockers = []
    if layout['mounted']:
        blockers.append('device_mounted')
    if image_bytes > capacity:
        blockers.append('image_exceeds_device')
    if overlaps:
        blockers.append('protected_range_overlap')
    return {'schema': 'argos-image-geometry/1', 'image_bytes': image_bytes,
            'device_bytes': capacity, 'sector_bytes': sector, 'overlaps': overlaps,
            'blockers': blockers, 'status': 'blocked' if blockers else 'geometry_clear_review_required',
            'partition_table_review_required': True, 'authorized_to_write': False}


def image_identity(path):
    # Reject devices and symlinks before opening, then check the opened file too.
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError('Image must be a regular file')
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0))
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError('Image must be a regular file')
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
        end = os.fstat(stream.fileno())
        if (info.st_size, info.st_mtime_ns) != (end.st_size, end.st_mtime_ns):
            raise ValueError('Image changed during inspection')
        return info.st_size, digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('--layout', type=Path, required=True, help='Saved, reviewed layout JSON')
    args = parser.parse_args()
    try:
        layout = json.loads(args.layout.read_text(encoding='utf-8'))
        size, digest = image_identity(args.image)
        result = assess(size, layout)
        result['image_sha256'] = digest
    except (OSError, ValueError) as error:
        parser.exit(1, 'Inspection failed: ' + str(error) + '\n')
    print(json.dumps(result, indent=2))
    return 2 if result['status'] == 'blocked' else 0


if __name__ == '__main__':
    raise SystemExit(main())
