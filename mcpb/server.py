"""Entry point of the Claude Desktop extension (.mcpb).

Claude Desktop runs this with uv inside the unpacked bundle, which installs the
locked dependencies into the bundle's own environment on first start. Arguments
are the server flags from manifest.json, such as the chosen lecture folders.
"""
import sys

from ankiplusmcp.__main__ import main

if __name__ == '__main__':
    sys.exit(main(['serve', *sys.argv[1:]]))
