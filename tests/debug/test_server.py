from types import SimpleNamespace

import pytest

from platformio.cli import PlatformioCLI
from platformio.debug.process.server import DebugServerProcess


@pytest.mark.parametrize(
    "arguments, stdout, stderr",
    [
        ([], "", 'diagnostic: "message"\r\n'),
        (
            ["--interpreter=mi2"],
            '&"diagnostic: \\"message\\"\\r\\n"\n',
            "",
        ),
    ],
)
def test_debug_server_stderr(arguments, stdout, stderr, monkeypatch, capsys):
    monkeypatch.setattr(PlatformioCLI, "leftover_args", arguments)
    server = DebugServerProcess(SimpleNamespace(server_ready_pattern=None))

    server.stderr_data_received(b'diagnostic: "message"\r\n')

    assert capsys.readouterr() == (stdout, stderr)


def test_gdbmi_server_stderr_terminates_partial_chunks(monkeypatch, capsys):
    monkeypatch.setattr(PlatformioCLI, "leftover_args", ["--interpreter=mi2"])
    server = DebugServerProcess(SimpleNamespace(server_ready_pattern=None))

    server.stderr_data_received(b"first ")
    server.stderr_data_received(b"second\n")

    assert capsys.readouterr() == ('&"first "\n&"second\\n"\n', "")
