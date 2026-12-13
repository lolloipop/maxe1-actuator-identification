"""Static (AST) guarantee that hardware_readonly/*.py can only issue READ / PING instructions.

This inspects source code; it does not prove behaviour of the SDK or the firmware, and it is not a
substitute for a physical stop.  Any new attribute call on a port/packet object must be added to the
allow-list deliberately (and reviewed) or this test fails.
"""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HW = sorted((ROOT / 'hardware_readonly').glob('*.py'))

SDK_ALLOWED = {'read1ByteTxRx', 'read2ByteTxRx', 'read4ByteTxRx', 'readTxRx', 'ping', 'getTxRxResult',
               'getRxPacketError', 'openPort', 'closePort', 'setBaudRate', 'PortHandler', 'PacketHandler'}
FORBIDDEN_SUBSTR = ('write', 'Write', 'reg', 'Reg', 'sync', 'Sync', 'bulk', 'Bulk', 'reboot', 'Reboot',
                    'factoryReset', 'action', 'Action', 'clearMultiTurn', 'broadcastPing', 'txPacket',
                    'txRxPacket', 'writeTxOnly')
# file / csv / string methods that contain a forbidden substring but cannot touch the bus
NON_BUS_OK = {'writerow', 'writeheader', 'write_text', 'write', 'write_row', 'writerows', 'DictWriter', 'writer'}
BUS_OBJECT_HINTS = ('pk', 'packet', 'port', 'ph', 'handler', 'dxl', 'pkt')


def _calls(tree: ast.AST):
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
            base = n.func.value
            name = base.id if isinstance(base, ast.Name) else type(base).__name__
            yield name, n.func.attr, n.lineno


def test_hardware_dir_not_empty():
    assert HW, 'hardware_readonly/*.py not found'


def test_no_forbidden_sdk_call():
    bad = []
    for f in HW:
        tree = ast.parse(f.read_text(encoding='utf-8'))
        for obj, attr, ln in _calls(tree):
            bus_like = any(h in obj.lower() for h in BUS_OBJECT_HINTS)
            if any(s in attr for s in FORBIDDEN_SUBSTR):
                if attr in NON_BUS_OK and not bus_like:
                    continue
                bad.append(f'{f.name}:{ln} {obj}.{attr}')
    assert not bad, f'forbidden (write-like) calls found: {bad}'


def test_bus_object_calls_are_allow_listed():
    bad = []
    for f in HW:
        tree = ast.parse(f.read_text(encoding='utf-8'))
        for obj, attr, ln in _calls(tree):
            if obj.lower() in ('pk', 'port', 'ph', 'packethandler', 'porthandler', 'packet_handler',
                               'port_handler'):
                if attr not in SDK_ALLOWED:
                    bad.append(f'{f.name}:{ln} {obj}.{attr}')
    assert not bad, f'non-allow-listed SDK calls: {bad}'


def test_no_sdk_import_of_write_symbols():
    bad = []
    for f in HW:
        tree = ast.parse(f.read_text(encoding='utf-8'))
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom) and n.module and 'dynamixel' in n.module:
                for a in n.names:
                    if any(s in a.name for s in ('Group', 'Sync', 'Bulk', 'write', 'Write')):
                        bad.append(f'{f.name}:{n.lineno} {a.name}')
    assert not bad, bad
