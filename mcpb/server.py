"""Entry point of the Claude Desktop extension (.mcpb).

Claude Desktop runs this with uv inside the unpacked bundle, which installs the
locked dependencies into the bundle's own environment on first start. Arguments
are the server flags from manifest.json, such as the chosen lecture folders.
ANKIPLUSMCP_INSTALL tells the server it runs as an extension, so an update
notice says to install the new .mcpb.
"""
import os
import sys

from ankiplusmcp.__main__ import main

if __name__ == '__main__':
    os.environ.setdefault('ANKIPLUSMCP_INSTALL', 'mcpb')
    sys.exit(main(['serve', *sys.argv[1:]]))
